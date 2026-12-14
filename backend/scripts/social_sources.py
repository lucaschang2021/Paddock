"""Strict validation and canonicalization for trusted social direct post URLs.

Supported platforms (4 only):
- ``instagram``: ``https://www.instagram.com/(p|reel|tv)/<shortcode>/``
  (accepts ``instagram.com`` / ``www.instagram.com`` and ``/p/``, ``/reel/``,
  ``/reels/``, ``/tv/``; canonicalizes host to ``www.instagram.com``, ``reels``
  to ``reel``, and enforces a single trailing slash).
- ``xiaohongshu``: ``https://www.xiaohongshu.com/explore/<24-hex-id>``
  (accepts ``xiaohongshu.com`` / ``www.xiaohongshu.com`` and ``/explore/<id>``
  or ``/discovery/item/<id>``; canonicalizes host to ``www.xiaohongshu.com``,
  path to ``/explore/<id>``, with no trailing slash).
- ``douyin``: ``https://www.douyin.com/(video|note)/<16-to-20-digit-id>``
  (accepts ``douyin.com`` / ``www.douyin.com`` and ``/video/<id>`` or
  ``/note/<id>``; canonicalizes host to ``www.douyin.com``, preserves media
  route ``video``/``note``, with no trailing slash).
- ``threads``: ``https://www.threads.com/@<handle>/post/<shortcode>``
  (accepts ``threads.com`` / ``www.threads.com`` / ``threads.net`` /
  ``www.threads.net``; canonicalizes host to ``www.threads.com``, lowercases
  handle, preserves case-sensitive shortcode, with no trailing slash).

All functions are stateless, thread-safe, ReDoS-safe, and pure Python 3.12 stdlib.
"""

from __future__ import annotations

import re
from enum import StrEnum
from urllib.parse import urlsplit

MAX_URL_LENGTH = 2048

_MAX_PLATFORM_LENGTH = 32

_SHORTCODE_RE = re.compile(r"\A[A-Za-z0-9_-]{5,64}\Z")
_XHS_NOTE_ID_RE = re.compile(r"\A[0-9a-f]{24}\Z")
_DOUYIN_ITEM_ID_RE = re.compile(r"\A[1-9][0-9]{15,19}\Z")
_THREADS_HANDLE_RE = re.compile(r"\A[A-Za-z0-9_](?:[A-Za-z0-9._]{0,28}[A-Za-z0-9_])?\Z")

_INSTAGRAM_POST_TYPES = frozenset({"p", "reel", "reels", "tv"})
_DOUYIN_POST_TYPES = frozenset({"video", "note"})


class SocialPlatform(StrEnum):
    """Exact allowlist of supported social platforms."""

    INSTAGRAM = "instagram"
    XIAOHONGSHU = "xiaohongshu"
    DOUYIN = "douyin"
    THREADS = "threads"


SUPPORTED_PLATFORMS: frozenset[str] = frozenset(p.value for p in SocialPlatform)

_PLATFORM_HOSTS: dict[SocialPlatform, frozenset[str]] = {
    SocialPlatform.INSTAGRAM: frozenset({"www.instagram.com", "instagram.com"}),
    SocialPlatform.XIAOHONGSHU: frozenset({"www.xiaohongshu.com", "xiaohongshu.com"}),
    SocialPlatform.DOUYIN: frozenset({"www.douyin.com", "douyin.com"}),
    SocialPlatform.THREADS: frozenset(
        {"www.threads.com", "threads.com", "www.threads.net", "threads.net"}
    ),
}

_HOST_TO_PLATFORM: dict[str, SocialPlatform] = {
    host: platform for platform, hosts in _PLATFORM_HOSTS.items() for host in hosts
}


class SocialSourceValidationError(ValueError):
    """Deterministic validation error raised for any untrusted or invalid social URL."""

    def __init__(self, message: str, *, code: str = "invalid_social_source") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _normalize_platform(platform: str) -> SocialPlatform:
    if not isinstance(platform, str):
        raise SocialSourceValidationError("platform must be a string", code="invalid_platform_type")
    if (
        not platform
        or len(platform) > _MAX_PLATFORM_LENGTH
        or not platform.isascii()
        or any(ord(ch) <= 32 or ord(ch) == 127 for ch in platform)
    ):
        raise SocialSourceValidationError(
            f"invalid platform identifier: {platform!r}", code="invalid_platform"
        )
    lowered = platform.lower()
    if lowered not in SUPPORTED_PLATFORMS:
        raise SocialSourceValidationError(
            f"unsupported platform: {platform!r}", code="unsupported_platform"
        )
    return SocialPlatform(lowered)


def _is_valid_shortcode(token: str) -> bool:
    return bool(_SHORTCODE_RE.fullmatch(token)) and any(ch.isalnum() for ch in token)


def _extract_path_segments(path: str) -> list[str]:
    if not path or not path.startswith("/"):
        raise SocialSourceValidationError(
            "URL must include a direct post path", code="invalid_path"
        )
    if "//" in path:
        raise SocialSourceValidationError(
            "URL path must not contain double slashes", code="double_slash"
        )
    trimmed = path[:-1] if path.endswith("/") else path
    if not trimmed:
        raise SocialSourceValidationError(
            "URL path must point to a direct post, not homepage", code="invalid_path"
        )
    segments = trimmed[1:].split("/")
    if any(seg in {"", ".", ".."} for seg in segments):
        raise SocialSourceValidationError(
            "URL path must not contain dot or traversal segments", code="path_traversal"
        )
    return segments


def _canonicalize_instagram(segments: list[str]) -> str:
    if len(segments) != 2:
        raise SocialSourceValidationError(
            "Instagram URL must match /(p|reel|reels|tv)/<shortcode>/",
            code="invalid_instagram_path",
        )
    post_type, shortcode = segments
    if post_type not in _INSTAGRAM_POST_TYPES:
        raise SocialSourceValidationError(
            f"unsupported Instagram path segment: {post_type!r}",
            code="invalid_instagram_path",
        )
    if not _is_valid_shortcode(shortcode):
        raise SocialSourceValidationError(
            "invalid Instagram post shortcode", code="invalid_instagram_shortcode"
        )
    canonical_type = "reel" if post_type == "reels" else post_type
    return f"https://www.instagram.com/{canonical_type}/{shortcode}/"


def _canonicalize_xiaohongshu(segments: list[str]) -> str:
    if len(segments) == 2 and segments[0] == "explore":
        note_id = segments[1]
    elif len(segments) == 3 and segments[0] == "discovery" and segments[1] == "item":
        note_id = segments[2]
    else:
        raise SocialSourceValidationError(
            "Xiaohongshu URL must match /explore/<24-hex-id> or /discovery/item/<24-hex-id>",
            code="invalid_xiaohongshu_path",
        )
    if not _XHS_NOTE_ID_RE.fullmatch(note_id):
        raise SocialSourceValidationError(
            "Xiaohongshu note ID must be 24 lowercase hex characters",
            code="invalid_xiaohongshu_note_id",
        )
    return f"https://www.xiaohongshu.com/explore/{note_id}"


def _canonicalize_douyin(segments: list[str]) -> str:
    if len(segments) != 2 or segments[0] not in _DOUYIN_POST_TYPES:
        raise SocialSourceValidationError(
            "Douyin URL must match /video/<numeric-id> or /note/<numeric-id>",
            code="invalid_douyin_path",
        )
    post_type, item_id = segments
    if not _DOUYIN_ITEM_ID_RE.fullmatch(item_id):
        raise SocialSourceValidationError(
            "Douyin item ID must be a 16-to-20-digit positive integer",
            code="invalid_douyin_item_id",
        )
    return f"https://www.douyin.com/{post_type}/{item_id}"


def _canonicalize_threads(segments: list[str]) -> str:
    if len(segments) != 3 or not segments[0].startswith("@") or segments[1] != "post":
        raise SocialSourceValidationError(
            "Threads URL must match /@<handle>/post/<shortcode>",
            code="invalid_threads_path",
        )
    handle = segments[0][1:]
    shortcode = segments[2]
    if (
        ".." in handle
        or not _THREADS_HANDLE_RE.fullmatch(handle)
        or not any(ch.isalnum() for ch in handle)
    ):
        raise SocialSourceValidationError(
            "invalid Threads account handle", code="invalid_threads_handle"
        )
    if not _is_valid_shortcode(shortcode):
        raise SocialSourceValidationError(
            "invalid Threads post shortcode", code="invalid_threads_shortcode"
        )
    return f"https://www.threads.com/@{handle.lower()}/post/{shortcode}"


def validate_source(platform: str, url: str) -> str:
    """Validate ``url`` against ``platform`` and return a trusted canonical direct post URL.

    Raises ``SocialSourceValidationError`` (a ``ValueError`` subclass) on any
    unsupported platform, platform/host mismatch, non-HTTPS scheme, short link,
    redirect/jump URL, query/tracking parameter, fragment, embedded credentials,
    explicit port, path traversal, or non-post path shape.
    """
    norm_platform = _normalize_platform(platform)

    if not isinstance(url, str):
        raise SocialSourceValidationError("url must be a string", code="invalid_url_type")
    if not url or len(url) > MAX_URL_LENGTH:
        raise SocialSourceValidationError(
            f"url must be 1..{MAX_URL_LENGTH} characters", code="invalid_url_length"
        )
    if any(not (0x21 <= ord(ch) <= 0x7E) for ch in url):
        raise SocialSourceValidationError(
            "url must contain only printable ASCII without whitespace or control characters",
            code="invalid_url_characters",
        )
    if "\\" in url:
        raise SocialSourceValidationError(
            "url must not contain backslashes", code="backslash_disallowed"
        )
    if "%" in url:
        raise SocialSourceValidationError(
            "url must not contain percent-encoded sequences", code="percent_encoding_disallowed"
        )
    if "?" in url:
        raise SocialSourceValidationError(
            "url must not contain query or tracking parameters", code="query_disallowed"
        )
    if "#" in url:
        raise SocialSourceValidationError(
            "url must not contain URL fragments", code="fragment_disallowed"
        )
    if url[:8].lower() != "https://" or len(url) <= 8 or url[8] == "/":
        raise SocialSourceValidationError(
            "url must start with https://<host>/...", code="https_required"
        )

    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise SocialSourceValidationError(
            "url must use https:// with a host", code="https_required"
        )
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise SocialSourceValidationError(
            "url must not contain userinfo credentials", code="userinfo_disallowed"
        )
    if ":" in parsed.netloc or "[" in parsed.netloc or "]" in parsed.netloc:
        raise SocialSourceValidationError(
            "url must not specify explicit ports or bracketed IP literals",
            code="port_or_ip_disallowed",
        )

    host = parsed.netloc.lower()
    if parsed.hostname != host:
        raise SocialSourceValidationError("ambiguous URL host", code="ambiguous_host")

    if host not in _PLATFORM_HOSTS[norm_platform]:
        actual_platform = _HOST_TO_PLATFORM.get(host)
        if actual_platform is not None:
            raise SocialSourceValidationError(
                f"platform mismatch: declared {norm_platform.value!r} but URL belongs to "
                f"{actual_platform.value!r}",
                code="platform_mismatch",
            )
        raise SocialSourceValidationError(
            f"host {host!r} is not allowed for platform {norm_platform.value!r}",
            code="disallowed_host",
        )

    segments = _extract_path_segments(parsed.path)

    if norm_platform is SocialPlatform.INSTAGRAM:
        return _canonicalize_instagram(segments)
    if norm_platform is SocialPlatform.XIAOHONGSHU:
        return _canonicalize_xiaohongshu(segments)
    if norm_platform is SocialPlatform.DOUYIN:
        return _canonicalize_douyin(segments)
    return _canonicalize_threads(segments)


__all__ = [
    "MAX_URL_LENGTH",
    "SUPPORTED_PLATFORMS",
    "SocialPlatform",
    "SocialSourceValidationError",
    "validate_source",
]
