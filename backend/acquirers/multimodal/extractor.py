"""Unified MultimodalEventExtractor converting Web, IG, and Poster inputs to v1.2 Observations."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from acquirers.instagram.base import InstagramPost, assert_allowed_platform_url
from acquirers.multimodal.conflict_guard import ConflictEvidence, ConflictGuard, FieldClaim
from acquirers.multimodal.poster_ocr import (
    PosterImage,
    PosterOCRAdapter,
    PosterOCRResult,
    StructuredCaptionPosterMerger,
)
from acquirers.multimodal.social_post_parser import (
    BookingStatus,
    SocialPostParser,
    infer_team_livery,
)
from acquirers.multimodal.web_event_parser import ParsedWebEvent, WebEventParser
from paddock_service.intelligence import ActivityCategory, EventKind, EventLifecycle, TeamLivery
from paddock_service.schemas import ObservationIn

EXTRACTOR_VERSION = "multimodal-extractor-v1.2"
SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str, *, max_len: int = 48) -> str:
    slug = SLUG_RE.sub("-", value.lower()).strip("-")
    return slug[:max_len] or "event"


def _clean_source_id(raw: str) -> str:
    slug = _slugify(raw, max_len=64)
    if not slug or not slug[0].isalpha():
        slug = f"s-{slug}"[:64]
    return slug


def _https_only_or_none(url: str | None) -> str | None:
    if not url:
        return None
    cleaned = url.strip()
    if len(cleaned) <= 2048 and cleaned.startswith("https://"):
        return cleaned
    return None


def _clamp_str(value: str | None, max_len: int) -> str | None:
    if not value:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    return stripped[:max_len]


@dataclass(frozen=True, slots=True)
class WebCaptureInput:
    """Raw web/RSS/iCal document passed into MultimodalEventExtractor."""

    source_id: str
    source_url: str
    observed_at: datetime
    content: str
    content_type: str | None = None
    body_sha256: str | None = None
    css_selectors: Mapping[str, str] | None = None
    authority_rank: int = 85

    def __post_init__(self) -> None:
        assert_allowed_platform_url(self.source_url)

    def resolved_sha256(self) -> str:
        if self.body_sha256 and len(self.body_sha256) == 64:
            return self.body_sha256
        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class MultimodalExtractionResult:
    """Canonical extraction output ready for POST /v1/observations (Paddock v1.2)."""

    source_id: str
    external_key: str
    source_url: str
    observed_at: datetime
    body_sha256: str
    extractor_version: str
    quality_score: Decimal | None
    facts: dict[str, Any]
    conflict_evidence: tuple[ConflictEvidence, ...] = ()
    requires_review: bool = False
    ocr_results: tuple[PosterOCRResult, ...] = ()

    def to_observation_payload(self) -> dict[str, Any]:
        """Serialize as Paddock v1.2 POST /v1/observations JSON payload."""
        facts_clean = {k: v for k, v in self.facts.items() if v is not None}
        payload: dict[str, Any] = {
            "source_id": self.source_id,
            "external_key": self.external_key,
            "source_url": self.source_url,
            "observed_at": self.observed_at.astimezone(UTC).isoformat(),
            "body_sha256": self.body_sha256,
            "extractor_version": self.extractor_version,
            "facts": facts_clean,
        }
        if self.quality_score is not None:
            payload["quality_score"] = str(self.quality_score)
        return payload

    def to_observation_in(self) -> ObservationIn:
        """Validate against paddock_service.schemas.ObservationIn (v1.1/v1.2 FactsIn)."""
        from paddock_service.schemas import FactsIn

        allowed_fields = set(FactsIn.model_fields.keys())
        payload = self.to_observation_payload()
        payload["facts"] = {
            k: v for k, v in payload["facts"].items() if k in allowed_fields
        }
        return ObservationIn.model_validate(payload)


def _serialize_date_or_dt(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _compute_quality_score(facts: Mapping[str, Any], has_conflict: bool) -> Decimal:
    score = Decimal("0.40")
    for field_name, weight in (
        ("title", Decimal("0.15")),
        ("start_date", Decimal("0.15")),
        ("venue", Decimal("0.10")),
        ("region", Decimal("0.05")),
        ("organizer", Decimal("0.05")),
        ("booking_url", Decimal("0.05")),
        ("official_announcement_url", Decimal("0.05")),
    ):
        if facts.get(field_name):
            score += weight
    if has_conflict:
        score = max(Decimal("0.30"), score - Decimal("0.10"))
    return min(Decimal("1.00"), score).quantize(Decimal("0.0001"))


class MultimodalEventExtractor:
    """High-throughput multimodal extractor fusing Web, Instagram, and Poster OCR evidence."""

    def __init__(
        self,
        *,
        web_parser: WebEventParser | None = None,
        social_parser: SocialPostParser | None = None,
        poster_ocr: PosterOCRAdapter | None = None,
        conflict_guard: ConflictGuard | None = None,
    ) -> None:
        self._web_parser = web_parser if web_parser is not None else WebEventParser()
        self._social_parser = social_parser if social_parser is not None else SocialPostParser()
        self._poster_ocr = poster_ocr if poster_ocr is not None else PosterOCRAdapter()
        self._conflict_guard = conflict_guard if conflict_guard is not None else ConflictGuard()
        self._merger = StructuredCaptionPosterMerger(self._conflict_guard)

    def _build_external_key(
        self,
        prefix: str,
        title: str | None,
        start_date: date | None,
        fallback_id: str,
    ) -> str:
        year_part = str(start_date.year) if start_date else "undated"
        slug = _slugify(title or fallback_id, max_len=40)
        digest = hashlib.sha256(f"{prefix}:{fallback_id}".encode()).hexdigest()[:8]
        return f"{prefix}-{year_part}-{slug}-{digest}"[:120]

    async def extract_from_instagram_post(
        self,
        post: InstagramPost,
        *,
        source_id: str | None = None,
        poster_images: Sequence[PosterImage] = (),
        run_poster_ocr: bool = True,
    ) -> MultimodalExtractionResult:
        """Extract a single InstagramPost (+ optional PosterImages) into a v1.2 Observation."""
        sid = _clean_source_id(
            source_id or f"ig-{post.account_handle.replace('.', '-').replace('_', '-')}"
        )
        social = self._social_parser.parse(post)

        ocr_results: list[PosterOCRResult] = []
        primary_ocr: PosterOCRResult | None = None
        if run_poster_ocr and poster_images:
            for img in poster_images:
                res = await self._poster_ocr.extract_text(img)
                ocr_results.append(res)
                if primary_ocr is None and res.extracted_text:
                    primary_ocr = res

        merged = self._merger.merge(
            social,
            primary_ocr,
            source_id=sid,
            observed_at=post.published_at,
        )
        title = _clamp_str(merged.title, 300) or f"Instagram Event @{post.account_handle}"
        facts: dict[str, Any] = {
            "kind": merged.kind.value,
            "activity_category": merged.activity_category.value,
            "title": title,
            "organizer": _clamp_str(merged.organizer, 300),
            "team": social.team.value if social.team is not None else None,
            "region": _clamp_str(merged.region, 200),
            "venue": _clamp_str(merged.venue, 300),
            "location": _clamp_str(merged.location, 400),
            "start_date": _serialize_date_or_dt(merged.start_date),
            "end_date": _serialize_date_or_dt(merged.end_date),
            "starts_at": _serialize_date_or_dt(merged.starts_at),
            "ends_at": _serialize_date_or_dt(merged.ends_at),
            "time_zone": merged.time_zone,
            "booking_channel": _clamp_str(merged.booking_channel, 200),
            "booking_url": _https_only_or_none(merged.booking_url),
            "booking_status": merged.booking_status.value,
            "official_announcement_url": _https_only_or_none(merged.official_announcement_url),
            "drivers": list(merged.drivers),
            "conflict_evidence": [ev.to_dict() for ev in merged.conflict_evidence],
            "announced_at": post.published_at.astimezone(UTC).isoformat(),
            "poster_url": _https_only_or_none(social.poster_url),
            "summary": social.summary,
            "lifecycle": merged.lifecycle.value,
        }
        return MultimodalExtractionResult(
            source_id=sid,
            external_key=self._build_external_key(
                f"ig-{post.account_handle.replace('.', '-')}",
                title,
                merged.start_date,
                post.post_id,
            ),
            source_url=post.permalink,
            observed_at=post.published_at.astimezone(UTC),
            body_sha256=post.raw_sha256,
            extractor_version=EXTRACTOR_VERSION,
            quality_score=_compute_quality_score(facts, bool(merged.conflict_evidence)),
            facts=facts,
            conflict_evidence=merged.conflict_evidence,
            requires_review=merged.requires_review,
            ocr_results=tuple(ocr_results),
        )

    async def extract_fused_event(
        self,
        *,
        external_key: str,
        primary_source_id: str,
        primary_source_url: str,
        observed_at: datetime,
        web_inputs: Sequence[WebCaptureInput] = (),
        instagram_posts: Sequence[InstagramPost] = (),
        poster_images: Sequence[PosterImage] = (),
    ) -> MultimodalExtractionResult:
        """Fuse Web, Instagram, and PosterOCR inputs into one conflict-guarded v1.2 Observation."""
        assert_allowed_platform_url(primary_source_url)
        claims: dict[str, list[FieldClaim]] = {
            "title": [],
            "organizer": [],
            "region": [],
            "venue": [],
            "location": [],
            "start_date": [],
            "end_date": [],
            "starts_at": [],
            "ends_at": [],
            "time_zone": [],
            "booking_url": [],
            "booking_channel": [],
            "booking_status": [],
            "official_announcement_url": [],
            "poster_url": [],
            "summary": [],
            "lifecycle": [],
        }
        all_drivers: list[str] = []
        raw_hashes: list[str] = []
        chosen_kind = EventKind.OTHER
        chosen_category = ActivityCategory.OTHER
        chosen_team: TeamLivery | None = None
        ocr_results: list[PosterOCRResult] = []

        def _push(
            field_name: str,
            val: Any,
            *,
            source_id: str,
            source_url: str,
            obs_at: datetime,
            sha: str,
            rank: int,
            modality: str,
        ) -> None:
            if val is None:
                return
            claims[field_name].append(
                FieldClaim(
                    source_id=source_id,
                    field=field_name,
                    value=val,
                    source_url=source_url,
                    observed_at=obs_at.astimezone(UTC),
                    evidence_sha256=sha,
                    authority_rank=rank,
                    modality=modality,
                )
            )

        def _ingest_web_parsed(
            parsed: ParsedWebEvent, w_in: WebCaptureInput, strategy_bonus: int
        ) -> None:
            nonlocal chosen_kind, chosen_category, chosen_team
            rank = w_in.authority_rank + strategy_bonus
            sha = parsed.raw_sha256
            for fname, val in (
                ("title", parsed.title),
                ("organizer", parsed.organizer),
                ("region", parsed.region),
                ("venue", parsed.venue),
                ("location", parsed.location),
                ("start_date", parsed.start_date),
                ("end_date", parsed.end_date),
                ("starts_at", parsed.starts_at),
                ("ends_at", parsed.ends_at),
                ("time_zone", parsed.time_zone),
                ("booking_url", parsed.booking_url),
                ("booking_channel", parsed.booking_channel),
                ("official_announcement_url", parsed.official_announcement_url),
                ("poster_url", parsed.poster_url),
                ("summary", parsed.summary),
                ("lifecycle", parsed.lifecycle.value),
            ):
                _push(
                    fname,
                    val,
                    source_id=w_in.source_id,
                    source_url=w_in.source_url,
                    obs_at=w_in.observed_at,
                    sha=sha,
                    rank=rank,
                    modality=f"web_{parsed.strategy}",
                )
            if parsed.booking_status is not BookingStatus.UNKNOWN:
                _push(
                    "booking_status",
                    parsed.booking_status.value,
                    source_id=w_in.source_id,
                    source_url=w_in.source_url,
                    obs_at=w_in.observed_at,
                    sha=sha,
                    rank=rank,
                    modality=f"web_{parsed.strategy}",
                )
            for drv in parsed.drivers:
                if drv not in all_drivers:
                    all_drivers.append(drv)
            if (
                chosen_category is ActivityCategory.OTHER
                and parsed.activity_category is not ActivityCategory.OTHER
            ):
                chosen_category = parsed.activity_category
                chosen_kind = parsed.kind
            if chosen_team is None and parsed.title:
                chosen_team = infer_team_livery(f"{parsed.title} {parsed.organizer or ''}")

        strategy_ranks = {
            "json_ld": 15,
            "ical_vevent": 14,
            "scrapling_css": 10,
            "opengraph": 8,
            "rss_atom": 6,
        }

        for w_in in web_inputs:
            raw_hashes.append(w_in.resolved_sha256())
            parsed_items = self._web_parser.parse(
                w_in.content,
                w_in.source_url,
                content_type=w_in.content_type,
                css_selectors=w_in.css_selectors,
            )
            for parsed in parsed_items:
                _ingest_web_parsed(parsed, w_in, strategy_ranks.get(parsed.strategy, 5))

        for post in instagram_posts:
            raw_hashes.append(post.raw_sha256)
            ig_sid = f"ig-{post.account_handle.replace('.', '-').replace('_', '-')}"
            social = self._social_parser.parse(post)
            ig_rank = max(30, 80 - (post.account_tier * 5))
            for fname, val in (
                ("title", social.title),
                ("organizer", social.organizer),
                ("region", social.region),
                ("venue", social.venue),
                ("location", social.location),
                ("start_date", social.start_date),
                ("end_date", social.end_date),
                ("starts_at", social.starts_at),
                ("ends_at", social.ends_at),
                ("time_zone", social.time_zone),
                ("booking_url", social.booking_url),
                ("booking_channel", social.booking_channel),
                ("official_announcement_url", social.official_announcement_url),
                ("poster_url", social.poster_url),
                ("summary", social.summary),
                ("lifecycle", social.lifecycle.value),
            ):
                _push(
                    fname,
                    val,
                    source_id=ig_sid,
                    source_url=post.permalink,
                    obs_at=post.published_at,
                    sha=post.raw_sha256,
                    rank=ig_rank,
                    modality="instagram_caption",
                )
            if social.booking_status is not BookingStatus.UNKNOWN:
                _push(
                    "booking_status",
                    social.booking_status.value,
                    source_id=ig_sid,
                    source_url=post.permalink,
                    obs_at=post.published_at,
                    sha=post.raw_sha256,
                    rank=ig_rank,
                    modality="instagram_caption",
                )
            for drv in social.drivers:
                if drv not in all_drivers:
                    all_drivers.append(drv)
            if (
                chosen_category is ActivityCategory.OTHER
                and social.activity_category is not ActivityCategory.OTHER
            ):
                chosen_category = social.activity_category
                chosen_kind = social.kind
            if chosen_team is None and social.team is not None:
                chosen_team = social.team

        from acquirers.multimodal.social_post_parser import (
            classify_activity,
            detect_booking_status,
            detect_event_lifecycle,
            extract_booking_link,
            extract_date_window,
            extract_drivers,
            extract_location_and_region,
        )

        for img in poster_images:
            ocr_res = await self._poster_ocr.extract_text(img)
            ocr_results.append(ocr_res)
            raw_hashes.append(ocr_res.image_sha256)
            if not ocr_res.extracted_text:
                continue
            txt = ocr_res.extracted_text
            dw = extract_date_window(txt)
            p_venue, p_region = extract_location_and_region(txt, None)
            p_booking_url, p_booking_channel = extract_booking_link(txt)
            p_booking_status = detect_booking_status(txt)
            p_lifecycle = detect_event_lifecycle(txt)
            p_kind, p_cat = classify_activity(txt)
            for drv in extract_drivers(txt):
                if drv not in all_drivers:
                    all_drivers.append(drv)
            if chosen_category is ActivityCategory.OTHER and p_cat is not ActivityCategory.OTHER:
                chosen_category = p_cat
                chosen_kind = p_kind
            for fname, val in (
                ("venue", p_venue),
                ("region", p_region),
                ("start_date", dw.start_date),
                ("end_date", dw.end_date),
                ("starts_at", dw.starts_at),
                ("ends_at", dw.ends_at),
                ("time_zone", dw.time_zone),
                ("booking_url", p_booking_url),
                ("booking_channel", p_booking_channel),
            ):
                _push(
                    fname,
                    val,
                    source_id=img.source_id,
                    source_url=img.source_url,
                    obs_at=img.observed_at,
                    sha=ocr_res.image_sha256,
                    rank=60,
                    modality="poster_ocr",
                )
            if p_booking_status is not BookingStatus.UNKNOWN:
                _push(
                    "booking_status",
                    p_booking_status.value,
                    source_id=img.source_id,
                    source_url=img.source_url,
                    obs_at=img.observed_at,
                    sha=ocr_res.image_sha256,
                    rank=60,
                    modality="poster_ocr",
                )
            if p_lifecycle is not EventLifecycle.SCHEDULED:
                _push(
                    "lifecycle",
                    p_lifecycle.value,
                    source_id=img.source_id,
                    source_url=img.source_url,
                    obs_at=img.observed_at,
                    sha=ocr_res.image_sha256,
                    rank=60,
                    modality="poster_ocr",
                )

        # Evaluate conflicts strictly on semantic event-truth fields
        conflict_fields = (
            "organizer",
            "region",
            "venue",
            "start_date",
            "end_date",
            "booking_url",
            "booking_status",
            "lifecycle",
        )
        resolved_all, conflict_evidence, requires_review = self._conflict_guard.evaluate_all(
            {k: v for k, v in claims.items() if k in conflict_fields},
            fields=conflict_fields,
        )
        # Resolve remaining non-conflict fields by highest rank
        for fname in (
            "title",
            "location",
            "starts_at",
            "ends_at",
            "time_zone",
            "booking_channel",
            "official_announcement_url",
            "poster_url",
            "summary",
        ):
            res = self._conflict_guard.evaluate_field(fname, claims[fname])
            if res.resolved_value is not None:
                resolved_all[fname] = res.resolved_value

        venue_val = resolved_all.get("venue")
        region_val = resolved_all.get("region")
        location_val = resolved_all.get("location") or (
            f"{venue_val}, {region_val}"
            if venue_val and region_val and str(region_val).lower() not in str(venue_val).lower()
            else (venue_val or region_val)
        )

        combined_sha = hashlib.sha256(
            json.dumps(sorted(raw_hashes)).encode("utf-8")
        ).hexdigest()
        title = (
            _clamp_str(str(resolved_all.get("title") or ""), 300)
            or f"F1 Event ({external_key})"
        )

        facts: dict[str, Any] = {
            "kind": chosen_kind.value,
            "activity_category": chosen_category.value,
            "title": title,
            "organizer": _clamp_str(resolved_all.get("organizer"), 300),
            "team": chosen_team.value if chosen_team is not None else None,
            "region": _clamp_str(region_val, 200),
            "venue": _clamp_str(venue_val, 300),
            "location": _clamp_str(location_val, 400),
            "start_date": _serialize_date_or_dt(resolved_all.get("start_date")),
            "end_date": _serialize_date_or_dt(resolved_all.get("end_date")),
            "starts_at": _serialize_date_or_dt(resolved_all.get("starts_at")),
            "ends_at": _serialize_date_or_dt(resolved_all.get("ends_at")),
            "time_zone": resolved_all.get("time_zone"),
            "booking_channel": _clamp_str(resolved_all.get("booking_channel"), 200),
            "booking_url": _https_only_or_none(resolved_all.get("booking_url")),
            "booking_status": resolved_all.get("booking_status", BookingStatus.UNKNOWN.value),
            "official_announcement_url": _https_only_or_none(
                resolved_all.get("official_announcement_url") or primary_source_url
            ),
            "drivers": all_drivers,
            "conflict_evidence": [ev.to_dict() for ev in conflict_evidence],
            "announced_at": observed_at.astimezone(UTC).isoformat(),
            "poster_url": _https_only_or_none(resolved_all.get("poster_url")),
            "summary": resolved_all.get("summary"),
            "lifecycle": resolved_all.get("lifecycle", EventLifecycle.SCHEDULED.value),
        }

        return MultimodalExtractionResult(
            source_id=_clean_source_id(primary_source_id),
            external_key=external_key,
            source_url=primary_source_url,
            observed_at=observed_at.astimezone(UTC),
            body_sha256=combined_sha,
            extractor_version=EXTRACTOR_VERSION,
            quality_score=_compute_quality_score(facts, bool(conflict_evidence)),
            facts=facts,
            conflict_evidence=tuple(conflict_evidence),
            requires_review=requires_review,
            ocr_results=tuple(ocr_results),
        )
