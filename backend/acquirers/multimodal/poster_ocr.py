"""Poster OCR adapter with pluggable Vision API & local host OCR + caption merger."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import shutil
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlsplit

import httpx

from acquirers.instagram.base import assert_allowed_platform_url
from acquirers.multimodal.conflict_guard import ConflictEvidence, ConflictGuard, FieldClaim
from acquirers.multimodal.social_post_parser import (
    BookingStatus,
    ParsedSocialEvent,
    classify_activity,
    detect_booking_status,
    detect_event_lifecycle,
    extract_booking_link,
    extract_date_window,
    extract_drivers,
    extract_location_and_region,
    norm_ws,
)
from paddock_service.intelligence import ActivityCategory, EventKind, EventLifecycle

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class PosterOCRStatus(StrEnum):
    OK = "ok"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class PosterImage:
    """Poster image input supplied to PosterOCRAdapter."""

    source_id: str
    source_url: str
    observed_at: datetime
    image_url: str | None = None
    image_bytes: bytes | None = None
    local_path: Path | None = None
    mime_type: str = "image/jpeg"

    def __post_init__(self) -> None:
        assert_allowed_platform_url(self.source_url)
        if self.image_url is not None:
            assert_allowed_platform_url(self.image_url)

    def content_sha256(self) -> str:
        if self.image_bytes is not None:
            return hashlib.sha256(self.image_bytes).hexdigest()
        if self.local_path is not None and self.local_path.is_file():
            return hashlib.sha256(self.local_path.read_bytes()).hexdigest()
        basis = self.image_url or self.source_url
        return hashlib.sha256(basis.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class PosterOCRResult:
    """Output returned by a PosterOCRBackend."""

    status: PosterOCRStatus
    backend_name: str
    extracted_text: str
    lines: tuple[str, ...]
    image_sha256: str
    confidence: float | None = None
    language: str | None = None
    error_reason: str | None = None


@runtime_checkable
class PosterOCRBackend(Protocol):
    """Pluggable poster OCR backend interface."""

    backend_name: str

    def is_available(self) -> bool: ...

    async def extract_text(self, image: PosterImage) -> PosterOCRResult: ...


def _validate_vision_api_url(url: str) -> str:
    cleaned = url.strip()
    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError(f"Invalid PADDOCK_VISION_API_URL: {url!r}")
    if scheme == "https":
        return cleaned
    if scheme == "http" and host in LOOPBACK_HOSTS:
        return cleaned
    raise ValueError("PADDOCK_VISION_API_URL must use https:// (or loopback http://)")


@dataclass(frozen=True, slots=True)
class VisionOCRConfig:
    """Configuration for OpenAICompatibleVisionOCR (zero hardcoded keys)."""

    api_url: str | None = None
    api_key: str | None = None
    model: str = "gpt-4o-mini"
    timeout_seconds: float = 20.0

    @classmethod
    def from_env(cls) -> VisionOCRConfig:
        raw_url = os.environ.get("PADDOCK_VISION_API_URL", "").strip() or None
        raw_key = os.environ.get("PADDOCK_VISION_API_KEY", "").strip() or None
        model = os.environ.get("PADDOCK_VISION_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        return cls(
            api_url=_validate_vision_api_url(raw_url) if raw_url else None,
            api_key=raw_key,
            model=model,
        )


class OpenAICompatibleVisionOCR:
    """HTTPS OpenAI-compatible Vision OCR backend (fail-closed when unconfigured)."""

    backend_name = "openai_compatible_vision"

    def __init__(
        self,
        config: VisionOCRConfig | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config if config is not None else VisionOCRConfig.from_env()
        self._http_client = http_client

    def is_available(self) -> bool:
        return bool(self._config.api_url and self._config.api_key)

    async def extract_text(self, image: PosterImage) -> PosterOCRResult:
        img_sha = image.content_sha256()
        if not self.is_available():
            return PosterOCRResult(
                status=PosterOCRStatus.UNAVAILABLE,
                backend_name=self.backend_name,
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason="PADDOCK_VISION_API_URL or PADDOCK_VISION_API_KEY is not configured.",
            )

        assert self._config.api_url is not None
        assert self._config.api_key is not None
        endpoint = _validate_vision_api_url(self._config.api_url)

        image_ref: str | None = None
        if image.image_bytes is not None:
            b64 = base64.b64encode(image.image_bytes).decode("ascii")
            image_ref = f"data:{image.mime_type};base64,{b64}"
        elif image.local_path is not None and image.local_path.is_file():
            b64 = base64.b64encode(image.local_path.read_bytes()).decode("ascii")
            image_ref = f"data:{image.mime_type};base64,{b64}"
        elif image.image_url is not None:
            image_ref = image.image_url

        if image_ref is None:
            return PosterOCRResult(
                status=PosterOCRStatus.UNAVAILABLE,
                backend_name=self.backend_name,
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason="No image bytes, local_path, or image_url provided.",
            )

        payload: dict[str, Any] = {
            "model": self._config.model,
            "temperature": 0.0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Extract ONLY the exact verbatim visible text from this event poster. "
                        "Never guess or invent missing dates, venues, or URLs."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Transcribe all visible text line by line."},
                        {"type": "image_url", "image_url": {"url": image_ref}},
                    ],
                },
            ],
        }
        headers = {
            "Authorization": f"Bearer {self._config.api_key}",
            "Content-Type": "application/json",
        }

        owns_client = self._http_client is None
        client = (
            self._http_client
            if self._http_client is not None
            else httpx.AsyncClient(timeout=self._config.timeout_seconds)
        )
        try:
            resp = await client.post(endpoint, json=payload, headers=headers)
            if resp.status_code >= 400:
                return PosterOCRResult(
                    status=PosterOCRStatus.ERROR,
                    backend_name=self.backend_name,
                    extracted_text="",
                    lines=(),
                    image_sha256=img_sha,
                    error_reason=f"Vision API HTTP {resp.status_code}",
                )
            data = resp.json()
            text = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
            )
            cleaned_lines = tuple(norm_ws(ln) for ln in str(text).splitlines() if norm_ws(ln))
            return PosterOCRResult(
                status=PosterOCRStatus.OK,
                backend_name=self.backend_name,
                extracted_text="\n".join(cleaned_lines),
                lines=cleaned_lines,
                image_sha256=img_sha,
            )
        except Exception as exc:  # noqa: BLE001
            return PosterOCRResult(
                status=PosterOCRStatus.ERROR,
                backend_name=self.backend_name,
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason=f"Vision OCR request failed: {type(exc).__name__}",
            )
        finally:
            if owns_client:
                await client.aclose()


class LocalHostOCR:
    """Host OCR backend probing tesseract or Windows.Media.Ocr, degrading cleanly to unavailable."""

    backend_name = "local_host_ocr"

    def __init__(self, *, enable_windows_ocr: bool = True) -> None:
        self._enable_windows_ocr = enable_windows_ocr

    def has_tesseract(self) -> bool:
        return shutil.which("tesseract") is not None

    def has_windows_media_ocr(self) -> bool:
        return self._enable_windows_ocr and sys.platform == "win32"

    def is_available(self) -> bool:
        return self.has_tesseract() or self.has_windows_media_ocr()

    async def _run_tesseract(self, file_path: Path, img_sha: str) -> PosterOCRResult:
        exe = shutil.which("tesseract")
        if exe is None:
            return PosterOCRResult(
                status=PosterOCRStatus.UNAVAILABLE,
                backend_name=self.backend_name,
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason="tesseract binary not found",
            )
        proc = await asyncio.create_subprocess_exec(
            exe,
            str(file_path),
            "stdout",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            return PosterOCRResult(
                status=PosterOCRStatus.ERROR,
                backend_name=self.backend_name,
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason=stderr.decode("utf-8", errors="replace").strip() or "tesseract error",
            )
        raw_text = stdout.decode("utf-8", errors="replace")
        lines = tuple(norm_ws(ln) for ln in raw_text.splitlines() if norm_ws(ln))
        return PosterOCRResult(
            status=PosterOCRStatus.OK,
            backend_name="tesseract",
            extracted_text="\n".join(lines),
            lines=lines,
            image_sha256=img_sha,
        )

    async def _run_windows_media_ocr(self, file_path: Path, img_sha: str) -> PosterOCRResult:
        ps_script = (
            "$ErrorActionPreference='Stop';"
            "[Windows.Storage.StorageFile, Windows.Storage, "
            "ContentType=WindowsRuntime]|Out-Null;"
            "[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, "
            "ContentType=WindowsRuntime]|Out-Null;"
            "[Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, "
            "ContentType=WindowsRuntime]|Out-Null;"
            f"$file=[Windows.Storage.StorageFile]::GetFileFromPathAsync("
            f"'{str(file_path).replace(chr(39), chr(39) * 2)}').GetAwaiter().GetResult();"
            "$stream=$file.OpenAsync([Windows.Storage.FileAccessMode]::Read)"
            ".GetAwaiter().GetResult();"
            "$dec=[Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)"
            ".GetAwaiter().GetResult();"
            "$bmp=$dec.GetSoftwareBitmapAsync().GetAwaiter().GetResult();"
            "$ocr=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages();"
            "if($null -eq $ocr){throw 'OcrEngine unavailable'};"
            "$res=$ocr.RecognizeAsync($bmp).GetAwaiter().GetResult();"
            "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
            "Write-Output $res.Text"
        )
        proc = await asyncio.create_subprocess_exec(
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            ps_script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            return PosterOCRResult(
                status=PosterOCRStatus.UNAVAILABLE,
                backend_name="windows_media_ocr",
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason=stderr.decode("utf-8", errors="replace").strip()
                or "Windows.Media.Ocr failed",
            )
        raw_text = stdout.decode("utf-8", errors="replace")
        lines = tuple(norm_ws(ln) for ln in raw_text.splitlines() if norm_ws(ln))
        return PosterOCRResult(
            status=PosterOCRStatus.OK,
            backend_name="windows_media_ocr",
            extracted_text="\n".join(lines),
            lines=lines,
            image_sha256=img_sha,
        )

    async def extract_text(self, image: PosterImage) -> PosterOCRResult:
        img_sha = image.content_sha256()
        if not self.is_available():
            return PosterOCRResult(
                status=PosterOCRStatus.UNAVAILABLE,
                backend_name=self.backend_name,
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason="Neither tesseract nor Windows.Media.Ocr is available on host.",
            )

        temp_file: Path | None = None
        target_path = image.local_path
        try:
            if target_path is None:
                if image.image_bytes is None:
                    return PosterOCRResult(
                        status=PosterOCRStatus.UNAVAILABLE,
                        backend_name=self.backend_name,
                        extracted_text="",
                        lines=(),
                        image_sha256=img_sha,
                        error_reason="LocalHostOCR requires local_path or image_bytes.",
                    )
                suffix = ".png" if "png" in image.mime_type else ".jpg"
                fd, tmp_name = tempfile.mkstemp(suffix=suffix)
                os.close(fd)
                temp_file = Path(tmp_name)
                temp_file.write_bytes(image.image_bytes)
                target_path = temp_file

            if self.has_tesseract():
                return await self._run_tesseract(target_path, img_sha)
            if self.has_windows_media_ocr():
                return await self._run_windows_media_ocr(target_path, img_sha)
            return PosterOCRResult(
                status=PosterOCRStatus.UNAVAILABLE,
                backend_name=self.backend_name,
                extracted_text="",
                lines=(),
                image_sha256=img_sha,
                error_reason="No local OCR engine available.",
            )
        finally:
            if temp_file is not None and temp_file.exists():
                temp_file.unlink(missing_ok=True)


class PosterOCRAdapter:
    """Orchestrates configured PosterOCRBackends with clean fallback and zero fabrication."""

    def __init__(self, backends: Sequence[PosterOCRBackend] | None = None) -> None:
        self._backends: tuple[PosterOCRBackend, ...] = (
            tuple(backends)
            if backends is not None
            else (OpenAICompatibleVisionOCR(), LocalHostOCR())
        )

    async def extract_text(self, image: PosterImage) -> PosterOCRResult:
        last_result: PosterOCRResult | None = None
        for backend in self._backends:
            if not backend.is_available():
                continue
            res = await backend.extract_text(image)
            last_result = res
            if res.status is PosterOCRStatus.OK:
                return res

        if last_result is not None:
            return last_result
        return PosterOCRResult(
            status=PosterOCRStatus.UNAVAILABLE,
            backend_name="none",
            extracted_text="",
            lines=(),
            image_sha256=image.content_sha256(),
            error_reason="No poster OCR backend is available on this runtime.",
        )


@dataclass(frozen=True, slots=True)
class MergedMultimodalFields:
    """Result of merging social/web structured fields with poster OCR text."""

    title: str | None
    activity_category: ActivityCategory
    kind: EventKind
    organizer: str | None
    region: str | None
    venue: str | None
    location: str | None
    start_date: Any
    end_date: Any
    starts_at: datetime | None
    ends_at: datetime | None
    time_zone: str | None
    drivers: tuple[str, ...]
    official_announcement_url: str | None
    booking_url: str | None
    booking_channel: str | None
    booking_status: BookingStatus
    lifecycle: EventLifecycle
    conflict_evidence: tuple[ConflictEvidence, ...]
    requires_review: bool


class StructuredCaptionPosterMerger:
    """Merges social caption metadata with poster OCR output while preserving unknown fields."""

    def __init__(self, conflict_guard: ConflictGuard | None = None) -> None:
        self._guard = conflict_guard if conflict_guard is not None else ConflictGuard()

    def merge(
        self,
        social: ParsedSocialEvent,
        ocr: PosterOCRResult | None,
        *,
        source_id: str,
        observed_at: datetime,
    ) -> MergedMultimodalFields:
        ocr_ok = ocr is not None and ocr.status is PosterOCRStatus.OK
        ocr_text = (
            ocr.extracted_text
            if (ocr is not None and ocr.status is PosterOCRStatus.OK)
            else ""
        )
        ocr_sha = ocr.image_sha256 if ocr is not None else None
        obs_utc = observed_at.astimezone(UTC)

        ocr_title = (
            norm_ws(ocr.lines[0])[:160]
            if (ocr_ok and ocr is not None and ocr.lines)
            else None
        )
        ocr_dw = extract_date_window(ocr_text) if ocr_text else extract_date_window("")
        ocr_venue, ocr_region = (
            extract_location_and_region(ocr_text, None) if ocr_text else (None, None)
        )
        ocr_drivers = extract_drivers(ocr_text) if ocr_text else ()
        ocr_booking_url, ocr_booking_channel = (
            extract_booking_link(ocr_text) if ocr_text else (None, None)
        )
        ocr_booking_status = (
            detect_booking_status(ocr_text) if ocr_text else BookingStatus.UNKNOWN
        )
        ocr_lifecycle = (
            detect_event_lifecycle(ocr_text) if ocr_text else EventLifecycle.SCHEDULED
        )
        ocr_kind, ocr_cat = (
            classify_activity(ocr_text)
            if ocr_text
            else (EventKind.OTHER, ActivityCategory.OTHER)
        )

        claims_by_field: dict[str, list[FieldClaim]] = {
            "title": [],
            "venue": [],
            "region": [],
            "start_date": [],
            "end_date": [],
            "booking_url": [],
            "booking_status": [],
            "lifecycle": [],
        }

        def _add(field_name: str, val: Any, rank: int, modality: str, sha: str | None) -> None:
            if val is None:
                return
            claims_by_field[field_name].append(
                FieldClaim(
                    source_id=source_id,
                    field=field_name,
                    value=val,
                    source_url=social.official_announcement_url,
                    observed_at=obs_utc,
                    evidence_sha256=sha,
                    authority_rank=rank,
                    modality=modality,
                )
            )

        _add("title", social.title, 70, "caption", None)
        _add("title", ocr_title, 50, "poster_ocr", ocr_sha)

        _add("venue", social.venue, 70, "caption", None)
        _add("venue", ocr_venue, 60, "poster_ocr", ocr_sha)

        _add("region", social.region, 70, "caption", None)
        _add("region", ocr_region, 60, "poster_ocr", ocr_sha)

        _add("start_date", social.start_date, 70, "caption", None)
        _add("start_date", ocr_dw.start_date, 65, "poster_ocr", ocr_sha)

        _add("end_date", social.end_date, 70, "caption", None)
        _add("end_date", ocr_dw.end_date, 65, "poster_ocr", ocr_sha)

        _add("booking_url", social.booking_url, 75, "caption", None)
        _add("booking_url", ocr_booking_url, 60, "poster_ocr", ocr_sha)

        if social.booking_status is not BookingStatus.UNKNOWN:
            _add("booking_status", social.booking_status.value, 75, "caption", None)
        if ocr_booking_status is not BookingStatus.UNKNOWN:
            _add("booking_status", ocr_booking_status.value, 65, "poster_ocr", ocr_sha)

        _add("lifecycle", social.lifecycle.value, 75, "caption", None)
        if ocr_text and ocr_lifecycle is not EventLifecycle.SCHEDULED:
            _add("lifecycle", ocr_lifecycle.value, 65, "poster_ocr", ocr_sha)

        # Preserve title/venue/booking conflicts only when non-trivial disagreements occur
        resolved, evidence, requires_review = self._guard.evaluate_all(
            {k: v for k, v in claims_by_field.items() if k != "title"}
        )

        # Title is informative rather than conflict-triggering across poster header vs caption line
        title = social.title or ocr_title
        venue = resolved.get("venue")
        region = resolved.get("region")
        location = (
            f"{venue}, {region}"
            if venue and region and str(region).lower() not in str(venue).lower()
            else (venue or region or social.location)
        )

        merged_drivers = tuple(dict.fromkeys([*social.drivers, *ocr_drivers]))
        merged_category = (
            social.activity_category
            if social.activity_category is not ActivityCategory.OTHER
            else ocr_cat
        )
        merged_kind = social.kind if social.kind is not EventKind.OTHER else ocr_kind
        merged_booking_status = BookingStatus(
            resolved.get("booking_status", BookingStatus.UNKNOWN.value)
        )
        merged_lifecycle = EventLifecycle(
            resolved.get("lifecycle", social.lifecycle.value)
        )

        return MergedMultimodalFields(
            title=title,
            activity_category=merged_category,
            kind=merged_kind,
            organizer=social.organizer,
            region=region,
            venue=venue,
            location=location,
            start_date=resolved.get("start_date"),
            end_date=resolved.get("end_date"),
            starts_at=social.starts_at or ocr_dw.starts_at,
            ends_at=social.ends_at or ocr_dw.ends_at,
            time_zone=social.time_zone or ocr_dw.time_zone,
            drivers=merged_drivers,
            official_announcement_url=social.official_announcement_url,
            booking_url=resolved.get("booking_url"),
            booking_channel=social.booking_channel or ocr_booking_channel,
            booking_status=merged_booking_status,
            lifecycle=merged_lifecycle,
            conflict_evidence=tuple(evidence),
            requires_review=requires_review,
        )
