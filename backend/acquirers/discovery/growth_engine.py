"""Source Self-Growth Engine, Hard Denylist (Xiaohongshu/WeChat), and SSRF Guard.

Implements the closed loop:
  Event Discovered
  -> Organizer/Sponsor Extraction
  -> Candidate Domain/Handle Discovery
  -> Hard Denylist (Xiaohongshu / WeChat) + SSRF Validation
  -> Async Live Verification (2-pass stability + robots.txt + Scrapling 0.4.15)
  -> Auto-Registration
  -> Scheduler Promotion (fail-closed: unverified sources NEVER promoted)
"""

from __future__ import annotations

import ipaddress
import re
import socket
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit, urlunsplit

from scrapling.parser import Selector

from acquirers.discovery.rss_ical_discovery import detect_feed_links

try:
    from paddock_service.social_sources import SocialSourceValidationError  # type: ignore[import-not-found]
    from paddock_service.social_sources import validate_source as validate_social_source
except ImportError:
    from scripts.social_sources import SocialSourceValidationError
    from scripts.social_sources import validate_source as validate_social_source

BROWSER_DYNAMIC_ENABLED = False

SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
SOURCE_ID_SLUG_RE = re.compile(r"[^a-z0-9]+")
MENTION_RE = re.compile(r"(?<![\w.])@([A-Za-z0-9._]{2,30})")
URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+", re.IGNORECASE)

PROHIBITED_DOMAINS: frozenset[str] = frozenset(
    {
        "mp.weixin.qq.com",
        "weixin.qq.com",
        "wechat.com",
        "wx.qq.com",
        "weixin.sogou.com",
    }
)

PROHIBITED_KEYWORDS: tuple[str, ...] = (
    "mp.weixin.qq.com",
    "weixin.qq.com",
    "微信公众号",
    "微信公众平台",
)

SOCIAL_SHORTLINK_HOSTS: frozenset[str] = frozenset(
    {
        "xhslink.com",
        "xhscdn.com",
        "xiaohongshu.cn",
        "v.douyin.com",
        "iesdouyin.com",
        "instagr.am",
        "l.instagram.com",
        "link.xiaohongshu.com",
        "open.douyin.com",
        "l.threads.net",
    }
)

_SOCIAL_HOST_PLATFORM: dict[str, str] = {
    "xiaohongshu.com": "xiaohongshu",
    "www.xiaohongshu.com": "xiaohongshu",
    "douyin.com": "douyin",
    "www.douyin.com": "douyin",
    "threads.com": "threads",
    "www.threads.com": "threads",
    "threads.net": "threads",
    "www.threads.net": "threads",
}

_METADATA_HOSTS: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata.google",
        "instance-data",
        "instance-data.ec2.internal",
        "metadata.azure.internal",
    }
)

_NOISE_OUTBOUND_HOSTS: frozenset[str] = frozenset(
    {
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "cdn.jsdelivr.net",
        "cdnjs.cloudflare.com",
        "www.w3.org",
        "schema.org",
        "www.googletagmanager.com",
        "www.google-analytics.com",
        "cookiepedia.co.uk",
        "onetrust.com",
        "www.onetrust.com",
        "privacyportal.onetrust.com",
        "policies.google.com",
        "support.google.com",
        "x.com",
        "twitter.com",
        "www.facebook.com",
        "facebook.com",
        "www.youtube.com",
        "youtube.com",
        "www.tiktok.com",
        "tiktok.com",
        "www.linkedin.com",
        "linkedin.com",
        "apps.apple.com",
        "play.google.com",
    }
)

_FAKE_IP_TUN_NET = ipaddress.ip_network("198.18.0.0/15")


class SourcePolicyError(ValueError):
    """Raised when a source violates denylist, SSRF, or promotion verification gates."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def is_prohibited_source(
    *,
    url: str | None = None,
    handle: str | None = None,
    label: str | None = None,
) -> tuple[bool, str | None]:
    """Check strict hard denylist excluding Xiaohongshu and WeChat Official Accounts."""
    if url:
        try:
            parsed = urlsplit(url.strip())
            host = (parsed.hostname or "").rstrip(".").lower()
        except ValueError:
            host = ""
        for domain in PROHIBITED_DOMAINS:
            if host == domain or host.endswith(f".{domain}"):
                return True, f"denylist_prohibited_domain:{domain}"
        lowered_url = url.lower()
        for kw in PROHIBITED_KEYWORDS:
            if kw in lowered_url:
                return True, f"denylist_prohibited_keyword:{kw}"

    for text in (handle, label):
        if not text:
            continue
        lowered = text.lower()
        for kw in PROHIBITED_KEYWORDS:
            if kw in lowered:
                return True, f"denylist_prohibited_keyword:{kw}"
        for domain in PROHIBITED_DOMAINS:
            if domain in lowered:
                return True, f"denylist_prohibited_domain:{domain}"

    return False, None


def validate_ssrf_url(url: str, *, require_https: bool = False) -> str:
    """Validate URL against SSRF rules (scheme, credentials, ports, private/metadata hosts)."""
    raw = url.strip()
    if not raw or len(raw) > 2048:
        raise SourcePolicyError("URL empty or exceeds 2048 bytes", code="ssrf_invalid_url")
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise SourcePolicyError("Malformed URL", code="ssrf_invalid_url") from exc

    scheme = parsed.scheme.lower()
    allowed_schemes = {"https"} if require_https else {"http", "https"}
    if (
        scheme not in allowed_schemes
        or parsed.hostname is None
        or parsed.username is not None
        or parsed.password is not None
        or "@" in parsed.netloc
    ):
        raise SourcePolicyError(
            f"Disallowed URL scheme, credentials, or missing host: {raw!r}",
            code="ssrf_network_policy_denied",
        )

    host = parsed.hostname.rstrip(".").lower()
    effective_port = port if port is not None else (443 if scheme == "https" else 80)
    if effective_port not in {80, 443}:
        raise SourcePolicyError(
            f"Disallowed non-standard port {effective_port}",
            code="ssrf_port_denied",
        )

    if host in _METADATA_HOSTS or host.endswith((".internal", ".local", ".localhost", ".arpa")):
        raise SourcePolicyError(
            f"Blocked internal/metadata hostname: {host!r}",
            code="ssrf_internal_host_denied",
        )

    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None

    if addr is not None and not addr.is_global:
        raise SourcePolicyError(
            f"Blocked non-global IP literal: {host!r}",
            code="ssrf_non_global_ip_denied",
        )

    prohibited, reason = is_prohibited_source(url=raw)
    if prohibited:
        raise SourcePolicyError(
            reason or "Prohibited platform", code="denylist_prohibited_platform"
        )

    # Strict fail-closed validation for social platform URLs & shortlinks
    if host in SOCIAL_SHORTLINK_HOSTS or any(
        host.endswith(f".{sh}") for sh in SOCIAL_SHORTLINK_HOSTS
    ):
        raise SourcePolicyError(
            f"Social shortlink/redirect host disallowed: {host!r}",
            code="social_shortlink_disallowed",
        )
    social_platform = _SOCIAL_HOST_PLATFORM.get(host)
    if social_platform is not None:
        try:
            return validate_social_source(social_platform, raw)
        except SocialSourceValidationError as exc:
            raise SourcePolicyError(
                f"Invalid {social_platform} URL: {exc.message}",
                code=f"invalid_social_url:{exc.code}",
            ) from exc
    if host in {"instagram.com", "www.instagram.com"}:
        segs = [p for p in parsed.path.split("/") if p]
        if segs and segs[0] in {"p", "reel", "reels", "tv"}:
            try:
                return validate_social_source("instagram", raw)
            except SocialSourceValidationError as exc:
                raise SourcePolicyError(
                    f"Invalid instagram URL: {exc.message}",
                    code=f"invalid_social_url:{exc.code}",
                ) from exc

    return urlunsplit((scheme, parsed.netloc.lower(), parsed.path or "/", parsed.query, ""))


def check_dns_ssrf(hostname: str, *, allow_fake_ip_tun: bool = False) -> tuple[bool, str | None]:
    """Resolve hostname via OS DNS and ensure resolved IPs are globally routable."""
    clean_host = hostname.rstrip(".").lower()
    if clean_host in _METADATA_HOSTS or clean_host.endswith((".internal", ".local", ".localhost")):
        return False, "ssrf_internal_host_denied"
    try:
        infos = socket.getaddrinfo(clean_host, None, type=socket.SOCK_STREAM)
    except OSError:
        # Let live HTTP client handle genuine DNS NXDOMAIN / timeout failures cleanly.
        return True, None

    saw_fake_ip_tun = False
    for info in infos:
        ip_str = str(info[4][0]).split("%", 1)[0]
        try:
            addr = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if isinstance(addr, ipaddress.IPv4Address) and addr in _FAKE_IP_TUN_NET:
            saw_fake_ip_tun = True
            if allow_fake_ip_tun:
                continue
            return False, "ssrf_fake_ip_tun_198_18"
        if not addr.is_global:
            return False, f"ssrf_resolved_non_global_ip:{ip_str}"

    if saw_fake_ip_tun:
        return True, "dns_fake_ip_tun_198_18"
    return True, None


def make_source_id(label: str, *, prefix: str = "disc") -> str:
    """Create a deterministic Paddock-compliant source_id (`^[a-z][a-z0-9-]{0,63}$`)."""
    slug = SOURCE_ID_SLUG_RE.sub("-", label.lower()).strip("-")
    if not slug:
        slug = "source"
    candidate = f"{prefix}-{slug}" if not slug.startswith(prefix) else slug
    candidate = candidate[:64].rstrip("-")
    if not candidate or not candidate[0].isalpha():
        candidate = f"s-{candidate}"[:64].rstrip("-")
    return candidate


@dataclass(frozen=True, slots=True)
class DiscoveredActivityItem:
    """A newly discovered candidate F1 non-race activity extracted during verification."""

    title: str
    source_id: str
    source_url: str
    activity_category: str
    organizer: str
    discovered_at: str
    evidence_type: str  # "html_meta" | "json_ld" | "rss_item" | "ical_vevent"
    summary: str | None = None
    start_date: str | None = None
    location: str | None = None


@dataclass(slots=True)
class CandidateSourceRecord:
    """Candidate source tracked through discovery, verification, and optional promotion."""

    candidate_id: str
    url: str
    platform: str  # "web" | "rss" | "ical" | "sitemap" | "instagram"
    discovery_line: (
        str  # "line_a_instagram" | "line_b_official_ecosystem" | "line_c_open_discovery"
    )
    publisher: str
    tier: int
    activity_categories: list[str]
    handle: str | None = None
    discovered_from_event_id: str | None = None
    discovered_organizer: str | None = None
    verification_status: str = "pending"
    http_status: int | None = None
    robots_allowed: bool | None = None
    robots_http_status: int | None = None
    crawl_delay_seconds: float = 0.0
    quality_score: float = 0.0
    meaningful_chars: int = 0
    stability_checks_passed: bool = False
    pass1_sha256: str | None = None
    pass2_sha256: str | None = None
    response_sha256: str | None = None
    latency_ms: float | None = None
    final_url: str | None = None
    content_type: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    promoted_source_id: str | None = None
    rejection_reason: str | None = None
    verified_at: str | None = None
    feed_urls: list[str] = field(default_factory=list)
    ical_urls: list[str] = field(default_factory=list)
    sitemap_urls: list[str] = field(default_factory=list)
    discovered_activities: list[DiscoveredActivityItem] = field(default_factory=list)
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize candidate record to JSON-compatible dictionary."""
        return {
            "candidate_id": self.candidate_id,
            "url": self.url,
            "handle": self.handle,
            "platform": self.platform,
            "discovery_line": self.discovery_line,
            "publisher": self.publisher,
            "tier": self.tier,
            "activity_categories": list(self.activity_categories),
            "discovered_from_event_id": self.discovered_from_event_id,
            "discovered_organizer": self.discovered_organizer,
            "verification_status": self.verification_status,
            "http_status": self.http_status,
            "robots_allowed": self.robots_allowed,
            "robots_http_status": self.robots_http_status,
            "crawl_delay_seconds": self.crawl_delay_seconds,
            "quality_score": self.quality_score,
            "meaningful_chars": self.meaningful_chars,
            "stability_checks_passed": self.stability_checks_passed,
            "pass1_sha256": self.pass1_sha256,
            "pass2_sha256": self.pass2_sha256,
            "response_sha256": self.response_sha256,
            "latency_ms": self.latency_ms,
            "final_url": self.final_url,
            "content_type": self.content_type,
            "etag": self.etag,
            "last_modified": self.last_modified,
            "promoted_source_id": self.promoted_source_id,
            "rejection_reason": self.rejection_reason,
            "verified_at": self.verified_at,
            "feed_urls": list(self.feed_urls),
            "ical_urls": list(self.ical_urls),
            "sitemap_urls": list(self.sitemap_urls),
            "discovered_activities": [
                {
                    "title": act.title,
                    "source_id": act.source_id,
                    "source_url": act.source_url,
                    "activity_category": act.activity_category,
                    "organizer": act.organizer,
                    "discovered_at": act.discovered_at,
                    "evidence_type": act.evidence_type,
                    "summary": act.summary,
                    "start_date": act.start_date,
                    "location": act.location,
                }
                for act in self.discovered_activities
            ],
            "notes": self.notes,
        }


@dataclass(frozen=True, slots=True)
class PromotedSourceRecord:
    """Verified, policy-approved source promoted to active scheduler ingestion."""

    source_id: str
    candidate_id: str
    publisher: str
    tier: int
    seed_url: str
    final_url: str
    robots_txt_url: str
    platform: str
    discovery_line: str
    recommended_mode: str
    poll_interval_seconds: int
    priority: int
    activity_categories: tuple[str, ...]
    http_status: int
    robots_allowed: bool
    stability_checks_passed: bool
    quality_score: float
    response_sha256: str
    pass1_sha256: str
    pass2_sha256: str
    latency_ms: float
    verified_at: str
    feed_urls: tuple[str, ...] = ()
    ical_urls: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize promoted source for verified-active-sources.json."""
        return {
            "source_id": self.source_id,
            "candidate_id": self.candidate_id,
            "publisher": self.publisher,
            "tier": self.tier,
            "seed_url": self.seed_url,
            "final_url": self.final_url,
            "robots_txt_url": self.robots_txt_url,
            "platform": self.platform,
            "discovery_line": self.discovery_line,
            "recommended_mode": self.recommended_mode,
            "poll_interval_seconds": self.poll_interval_seconds,
            "priority": self.priority,
            "activity_categories": list(self.activity_categories),
            "http_status": self.http_status,
            "robots_allowed": self.robots_allowed,
            "stability_checks_passed": self.stability_checks_passed,
            "quality_score": self.quality_score,
            "response_sha256": self.response_sha256,
            "pass1_sha256": self.pass1_sha256,
            "pass2_sha256": self.pass2_sha256,
            "latency_ms": self.latency_ms,
            "verified_at": self.verified_at,
            "feed_urls": list(self.feed_urls),
            "ical_urls": list(self.ical_urls),
        }


@dataclass(frozen=True, slots=True)
class DiscoveredEventSignal:
    """Input event payload feeding the source self-growth closed loop."""

    title: str
    organizer: str
    source_url: str
    event_id: str | None = None
    html_snippet: str = ""
    caption_text: str = ""
    outbound_urls: tuple[str, ...] = ()
    mentions: tuple[str, ...] = ()
    activity_categories: tuple[str, ...] = ("team_fan_event",)


@dataclass(frozen=True, slots=True)
class GrowthCycleResult:
    """Summary of one closed-loop source self-growth execution."""

    events_processed: int
    candidates_extracted: int
    candidates_deduplicated: int
    candidates_rejected_policy: int
    candidates_verified: int
    sources_promoted: tuple[PromotedSourceRecord, ...]
    rejected_records: tuple[CandidateSourceRecord, ...]


class VerifierProtocol(Protocol):
    """Protocol implemented by AsyncSourceVerifier for decoupled verification."""

    async def verify_candidates(
        self, candidates: Sequence[CandidateSourceRecord]
    ) -> list[CandidateSourceRecord]: ...


def promote_verified_candidate(
    candidate: CandidateSourceRecord,
    *,
    min_quality_score: float = 0.25,
) -> PromotedSourceRecord:
    """Promote a candidate ONLY if all live verification, robots, stability & policy gates pass.

    Fail-closed guarantee: unverified, WAF-blocked, robots-disallowed, denylisted, or
    non-200 candidates ALWAYS raise SourcePolicyError and are NEVER promoted.
    """
    prohibited, reason = is_prohibited_source(
        url=candidate.url,
        handle=candidate.handle,
        label=candidate.publisher,
    )
    if prohibited:
        raise SourcePolicyError(
            f"Cannot promote prohibited candidate {candidate.candidate_id}: {reason}",
            code="denylist_prohibited_platform",
        )

    validate_ssrf_url(candidate.url, require_https=True)

    if candidate.verification_status != "verified":
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} is not verified "
            f"(status={candidate.verification_status!r})",
            code="unverified_candidate_blocked",
        )
    if candidate.http_status != 200:
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} returned HTTP "
            f"{candidate.http_status}, expected 200",
            code="http_status_not_200",
        )
    if candidate.robots_allowed is not True:
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} does not have robots_allowed=True",
            code="robots_not_allowed",
        )
    if not candidate.stability_checks_passed:
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} failed 2-pass stability check",
            code="stability_check_failed",
        )
    if not candidate.response_sha256 or not SHA256_RE.fullmatch(candidate.response_sha256):
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} missing valid 64-hex SHA-256 digest",
            code="missing_response_sha256",
        )
    if not candidate.pass1_sha256 or not candidate.pass2_sha256:
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} missing 2-pass SHA-256 evidence",
            code="missing_two_pass_sha256",
        )
    if candidate.quality_score < min_quality_score:
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} quality_score {candidate.quality_score:.3f} "
            f"< {min_quality_score:.3f}",
            code="quality_score_too_low",
        )
    if not candidate.verified_at:
        raise SourcePolicyError(
            f"Candidate {candidate.candidate_id} missing verified_at timestamp",
            code="missing_verified_at",
        )

    final_url = candidate.final_url or candidate.url
    parsed = urlsplit(final_url)
    robots_url = urlunsplit(("https", parsed.netloc.lower(), "/robots.txt", "", ""))
    source_id = candidate.promoted_source_id or make_source_id(
        candidate.candidate_id or candidate.publisher
    )

    poll_seconds = 1800 if candidate.platform in {"rss", "ical"} else 14400
    priority = 80 if candidate.tier <= 3 else (70 if candidate.platform in {"rss", "ical"} else 60)

    return PromotedSourceRecord(
        source_id=source_id,
        candidate_id=candidate.candidate_id,
        publisher=candidate.publisher,
        tier=candidate.tier,
        seed_url=candidate.url,
        final_url=final_url,
        robots_txt_url=robots_url,
        platform=candidate.platform,
        discovery_line=candidate.discovery_line,
        recommended_mode="native_static",
        poll_interval_seconds=poll_seconds,
        priority=priority,
        activity_categories=tuple(candidate.activity_categories),
        http_status=candidate.http_status,
        robots_allowed=True,
        stability_checks_passed=True,
        quality_score=round(candidate.quality_score, 4),
        response_sha256=candidate.response_sha256,
        pass1_sha256=candidate.pass1_sha256,
        pass2_sha256=candidate.pass2_sha256,
        latency_ms=round(candidate.latency_ms or 0.0, 2),
        verified_at=candidate.verified_at,
        feed_urls=tuple(candidate.feed_urls),
        ical_urls=tuple(candidate.ical_urls),
    )


class SourceGrowthEngine:
    """Closed-loop discovery engine turning discovered events into verified scheduler sources."""

    def __init__(self) -> None:
        self._candidates_by_key: dict[str, CandidateSourceRecord] = {}
        self._promoted_by_source_id: dict[str, PromotedSourceRecord] = {}
        self._rejected_by_key: dict[str, CandidateSourceRecord] = {}

    @property
    def candidates(self) -> list[CandidateSourceRecord]:
        return list(self._candidates_by_key.values())

    @property
    def promoted_sources(self) -> list[PromotedSourceRecord]:
        return list(self._promoted_by_source_id.values())

    @property
    def rejected_candidates(self) -> list[CandidateSourceRecord]:
        return list(self._rejected_by_key.values())

    @staticmethod
    def _dedup_key(url: str, platform: str, handle: str | None) -> str:
        if platform == "instagram" and handle:
            return f"instagram:{handle.lstrip('@').lower()}"
        parsed = urlsplit(url.strip())
        path = parsed.path.rstrip("/") or "/"
        return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}"

    def _record_rejected(
        self,
        *,
        url: str,
        platform: str,
        discovery_line: str,
        publisher: str,
        reason: str,
        event: DiscoveredEventSignal,
        handle: str | None = None,
    ) -> CandidateSourceRecord:
        handle_part = handle or ""
        cid = f"rej-{uuid.uuid5(uuid.NAMESPACE_URL, f'{platform}:{url}:{handle_part}').hex[:12]}"
        rec = CandidateSourceRecord(
            candidate_id=cid,
            url=url,
            handle=handle,
            platform=platform,
            discovery_line=discovery_line,
            publisher=publisher,
            tier=5,
            activity_categories=list(event.activity_categories),
            discovered_from_event_id=event.event_id,
            discovered_organizer=event.organizer,
            verification_status="rejected",
            robots_allowed=False,
            stability_checks_passed=False,
            rejection_reason=reason,
            verified_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        )
        self._rejected_by_key[self._dedup_key(url, platform, handle)] = rec
        return rec

    def extract_candidates_from_event(
        self, event: DiscoveredEventSignal
    ) -> tuple[list[CandidateSourceRecord], list[CandidateSourceRecord]]:
        """Extract new candidate domains, feeds, and IG handles from a discovered event."""
        accepted: list[CandidateSourceRecord] = []
        rejected: list[CandidateSourceRecord] = []

        raw_urls: list[str] = list(event.outbound_urls)
        raw_urls.extend(URL_RE.findall(event.caption_text))

        # Extract links and RSS/iCal feeds from HTML snippet using Scrapling 0.4.15
        feed_urls: set[str] = set()
        ical_urls: set[str] = set()
        if event.html_snippet.strip():
            bundle = detect_feed_links(event.html_snippet, event.source_url)
            feed_urls.update(bundle.rss_atom_feeds)
            ical_urls.update(bundle.ical_urls)
            raw_urls.extend(bundle.rss_atom_feeds)
            raw_urls.extend(bundle.ical_urls)
            sel = Selector(event.html_snippet, url=event.source_url)
            for anchor in sel.css("a[href]"):
                href = str(anchor.attrib.get("href", "")).strip()
                if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                    raw_urls.append(urljoin(event.source_url, href))

        source_host = (urlsplit(event.source_url).hostname or "").lower()
        seen_local: set[str] = set()

        for raw in raw_urls:
            cleaned_raw = raw.rstrip(".,;:)")
            prohibited, reason = is_prohibited_source(url=cleaned_raw)
            if prohibited:
                rejected.append(
                    self._record_rejected(
                        url=cleaned_raw,
                        platform="web",
                        discovery_line="line_c_open_discovery",
                        publisher=event.organizer,
                        reason=reason or "denylist_prohibited_platform",
                        event=event,
                    )
                )
                continue

            try:
                norm_url = validate_ssrf_url(cleaned_raw, require_https=False)
            except SourcePolicyError as exc:
                rejected.append(
                    self._record_rejected(
                        url=cleaned_raw,
                        platform="web",
                        discovery_line="line_c_open_discovery",
                        publisher=event.organizer,
                        reason=exc.code,
                        event=event,
                    )
                )
                continue

            parsed = urlsplit(norm_url)
            host = (parsed.hostname or "").lower()
            if host in _NOISE_OUTBOUND_HOSTS:
                continue

            if host in _SOCIAL_HOST_PLATFORM:
                social_plat = _SOCIAL_HOST_PLATFORM[host]
                dkey = self._dedup_key(norm_url, social_plat, None)
                if dkey not in self._candidates_by_key and dkey not in seen_local:
                    seen_local.add(dkey)
                    cand = CandidateSourceRecord(
                        candidate_id=make_source_id(f"{social_plat}-{host}", prefix="soc"),
                        url=norm_url,
                        platform=social_plat,
                        discovery_line="line_a_instagram",
                        publisher=f"{event.organizer} ({social_plat})",
                        tier=5,
                        activity_categories=list(event.activity_categories),
                        discovered_from_event_id=event.event_id,
                        discovered_organizer=event.organizer,
                    )
                    self._candidates_by_key[dkey] = cand
                    accepted.append(cand)
                continue

            if host in {"instagram.com", "www.instagram.com"}:
                parts = [p for p in parsed.path.split("/") if p]
                if parts and parts[0] not in {"p", "reel", "stories", "explore", "accounts"}:
                    handle = parts[0].lower()
                    dkey = self._dedup_key(norm_url, "instagram", handle)
                    if dkey not in self._candidates_by_key and dkey not in seen_local:
                        seen_local.add(dkey)
                        cand = CandidateSourceRecord(
                            candidate_id=make_source_id(f"ig-{handle}", prefix="ig"),
                            url=f"https://www.instagram.com/{handle}/",
                            handle=f"@{handle}",
                            platform="instagram",
                            discovery_line="line_a_instagram",
                            publisher=f"{event.organizer} (@{handle})",
                            tier=5,
                            activity_categories=list(event.activity_categories),
                            discovered_from_event_id=event.event_id,
                            discovered_organizer=event.organizer,
                        )
                        self._candidates_by_key[dkey] = cand
                        accepted.append(cand)
                continue

            # Determine platform type
            platform = "web"
            if norm_url in ical_urls or parsed.path.lower().endswith(".ics"):
                platform = "ical"
            elif norm_url in feed_urls or any(
                tok in parsed.path.lower() for tok in ("/feed", "/rss", "rss.xml", "atom.xml")
            ):
                platform = "rss"
            elif parsed.path.lower().endswith("sitemap.xml"):
                platform = "sitemap"

            # Only register outbound or newly discovered feed/ical/external organizer URLs
            if host == source_host and platform == "web":
                continue

            dkey = self._dedup_key(norm_url, platform, None)
            if dkey in self._candidates_by_key or dkey in seen_local:
                continue
            seen_local.add(dkey)

            cid = make_source_id(f"{host}-{platform}", prefix="cand")
            cand = CandidateSourceRecord(
                candidate_id=cid,
                url=norm_url,
                platform=platform,
                discovery_line="line_c_open_discovery",
                publisher=event.organizer or host,
                tier=4 if platform in {"rss", "ical"} else 5,
                activity_categories=list(event.activity_categories),
                discovered_from_event_id=event.event_id,
                discovered_organizer=event.organizer,
            )
            self._candidates_by_key[dkey] = cand
            accepted.append(cand)

        # Extract @mentions from captions as Line A Instagram organizer candidates
        raw_mentions = list(event.mentions) + MENTION_RE.findall(event.caption_text)
        for m in raw_mentions:
            handle = m.lstrip("@").strip().lower()
            if not handle:
                continue
            prohibited, reason = is_prohibited_source(handle=handle)
            if prohibited:
                rejected.append(
                    self._record_rejected(
                        url=f"https://www.instagram.com/{handle}/",
                        handle=f"@{handle}",
                        platform="instagram",
                        discovery_line="line_a_instagram",
                        publisher=event.organizer,
                        reason=reason or "denylist_prohibited_platform",
                        event=event,
                    )
                )
                continue
            dkey = self._dedup_key("", "instagram", handle)
            if dkey in self._candidates_by_key or dkey in seen_local:
                continue
            seen_local.add(dkey)
            cand = CandidateSourceRecord(
                candidate_id=make_source_id(f"ig-{handle}", prefix="ig"),
                url=f"https://www.instagram.com/{handle}/",
                handle=f"@{handle}",
                platform="instagram",
                discovery_line="line_a_instagram",
                publisher=f"{event.organizer} (@{handle})",
                tier=5,
                activity_categories=list(event.activity_categories),
                discovered_from_event_id=event.event_id,
                discovered_organizer=event.organizer,
            )
            self._candidates_by_key[dkey] = cand
            accepted.append(cand)

        return accepted, rejected

    async def run_growth_cycle(
        self,
        events: Sequence[DiscoveredEventSignal],
        verifier: VerifierProtocol,
        *,
        min_quality_score: float = 0.25,
    ) -> GrowthCycleResult:
        """Execute full closed loop: extract -> policy guard -> verify -> promote."""
        extracted_candidates: list[CandidateSourceRecord] = []
        rejected_policy: list[CandidateSourceRecord] = []
        pre_count = len(self._candidates_by_key)

        for ev in events:
            acc, rej = self.extract_candidates_from_event(ev)
            extracted_candidates.extend(acc)
            rejected_policy.extend(rej)

        verifiable = [c for c in extracted_candidates if c.platform != "instagram"]
        verified_results = await verifier.verify_candidates(verifiable) if verifiable else []

        promoted_now: list[PromotedSourceRecord] = []
        verified_count = 0
        for cand in verified_results:
            if cand.verification_status != "verified":
                continue
            verified_count += 1
            try:
                promoted = promote_verified_candidate(cand, min_quality_score=min_quality_score)
            except SourcePolicyError as exc:
                cand.verification_status = "rejected"
                cand.rejection_reason = exc.code
                continue
            cand.promoted_source_id = promoted.source_id
            self._promoted_by_source_id[promoted.source_id] = promoted
            promoted_now.append(promoted)

        return GrowthCycleResult(
            events_processed=len(events),
            candidates_extracted=len(extracted_candidates),
            candidates_deduplicated=len(self._candidates_by_key) - pre_count,
            candidates_rejected_policy=len(rejected_policy),
            candidates_verified=verified_count,
            sources_promoted=tuple(promoted_now),
            rejected_records=tuple(rejected_policy),
        )
