"""Deterministic 4-stage entity resolution, 5-tier authority, and lifecycle intelligence."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import IntEnum, StrEnum
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from paddock_service.social_sources import (
    SocialPlatform,
    SocialSourceValidationError,
    validate_source,
)

SOURCE_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
HEX_COLOR_RE = re.compile(r"^[0-9A-Fa-f]{6}$")
ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
IANA_TZ_RE = re.compile(r"^[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+)*$")
SLUG_CLEAN_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")
ASCII_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")

REVIEWED_FEEDS = frozenset({
    "muse-instagram-cloud", "muse-official-cloud", "muse-xiaohongshu-cloud",
    "muse-douyin-cloud", "muse-threads-cloud",
})

DISCOVERY_GATED_FEEDS = frozenset({
    "paddock-news-rss-radar",
})

SOCIAL_FEED_PLATFORMS: dict[str, SocialPlatform] = {
    "muse-instagram-cloud": SocialPlatform.INSTAGRAM,
    "muse-xiaohongshu-cloud": SocialPlatform.XIAOHONGSHU,
    "muse-douyin-cloud": SocialPlatform.DOUYIN,
    "muse-threads-cloud": SocialPlatform.THREADS,
}

# Hosts always forbidden on wildcard open-web discovery feeds
DISALLOWED_OPEN_WEB_HOSTS: frozenset[str] = frozenset(
    {
        "mp.weixin.qq.com",
        "weixin.qq.com",
        "wechat.com",
        "www.wechat.com",
        "xhslink.com",
        "v.douyin.com",
        "instagr.am",
        "l.instagram.com",
    }
)

_WILDCARD_BLOCKED_SOCIAL_HOSTS: frozenset[str] = frozenset(
    {
        "instagram.com",
        "www.instagram.com",
        "xiaohongshu.com",
        "www.xiaohongshu.com",
        "douyin.com",
        "www.douyin.com",
        "threads.com",
        "www.threads.com",
        "threads.net",
        "www.threads.net",
    }
)

# Allowlisted official F1 / FIA / team / circuit / partner / ticketing domains for
# the Automated Trust Gate (exact host or subdomain match).
ALLOWLISTED_OFFICIAL_HOSTS: frozenset[str] = frozenset(
    {
        # Governing body & championship & official F1 experiences
        "fia.com",
        "formula1.com",
        "f1.com",
        "f1exhibition.com",
        "f1arcade.com",
        "f1experiences.com",
        "f1authentics.com",
        "f1academy.com",
        "f1lasvegasgp.com",
        "grandprixplaza.com",
        "f1miamigp.com",
        "kimifromhere.com",
        # F1 Constructors (11 teams)
        "mercedesamgf1.com",
        "ferrari.com",
        "mclaren.com",
        "redbullracing.com",
        "redbull.com",
        "astonmartinf1.com",
        "alpinecars.com",
        "alpinef1team.com",
        "williamsf1.com",
        "visacashapprb.com",
        "racingbulls.com",
        "haasf1team.com",
        "sauber-group.com",
        "audi.com",
        "audif1.com",
        "cadillac.com",
        "cadillacf1.com",
        "cadillacf1team.com",
        # Circuits, museums & Grand Prix promoters
        "silverstone.co.uk",
        "silverstonemuseum.co.uk",
        "petersen.org",
        "goodwood.com",
        "monzanet.it",
        "suzukacircuit.jp",
        "singaporegp.sg",
        "grandprix.com.au",
        "yasmarinacircuit.com",
        "bahraingp.com",
        "saudiarabiangp.com",
        "acm.mc",
        "circuitcat.com",
        "redbullring.com",
        "spa-francorchamps.be",
        "dutchgp.com",
        "hungaroring.hu",
        "bakucitycircuit.com",
        "circuitoftheamericas.com",
        "gpcanada.ca",
        "mexicogp.mx",
        "f1saopaulo.com.br",
        "lusailcircuit.com",
        "imola.it",
        "autodromoimola.it",
        "jussports.com",
        "f1china.com",
        "sepangcircuit.com",
        "madring.com",
        # Major F1 sponsors & apparel / activation brands
        "tagheuer.com",
        "puma.com",
        "adidas.com",
        "tommy.com",
        "lego.com",
        "castore.com",
        "newera.com",
        "neweracap.com",
        "kitheurope.com",
        "kith.com",
        "ray-ban.com",
        "pirelli.com",
        "heineken.com",
        "peroni.com",
        "lenovo.com",
        "hp.com",
        "shell.com",
        "petronas.com",
        "aramco.com",
        "hilton.com",
        "marriott.com",
        "louisvuitton.com",
        "lvmh.com",
        # Official ticketing platforms
        "feverup.com",
        "universe.com",
        "ticketmaster.com",
        "ticketmaster.co.uk",
        "ticketmaster.de",
        "ticketmaster.fr",
        "ticketmaster.it",
        "ticketmaster.com.au",
        "ticketmaster.sg",
        "eventbrite.com",
        "eventbrite.co.uk",
        "livenation.com",
        "seetickets.com",
        "axs.com",
        "dice.fm",
        "damai.cn",
        "maoyan.com",
        "pia.jp",
        "eplus.jp",
    }
)

# CJK <-> English city alias canonicalization map (21+ core F1 cities & common variants)
CITY_ALIAS_MAP: dict[str, str] = {
    "上海": "shanghai",
    "蒙扎": "monza",
    "银石": "silverstone",
    "銀石": "silverstone",
    "铃鹿": "suzuka",
    "鈴鹿": "suzuka",
    "新加坡": "singapore",
    "摩纳哥": "monaco",
    "摩納哥": "monaco",
    "蒙特卡洛": "monaco",
    "蒙地卡羅": "monaco",
    "迈阿密": "miami",
    "邁阿密": "miami",
    "拉斯维加斯": "las-vegas",
    "拉斯維加斯": "las-vegas",
    "墨尔本": "melbourne",
    "墨爾本": "melbourne",
    "阿布扎比": "abu-dhabi",
    "阿布達比": "abu-dhabi",
    "东京": "tokyo",
    "東京": "tokyo",
    "米兰": "milan",
    "米蘭": "milan",
    "慕尼黑": "munich",
    "伦敦": "london",
    "倫敦": "london",
    "巴林": "bahrain",
    "吉达": "jeddah",
    "吉達": "jeddah",
    "巴塞罗那": "barcelona",
    "巴塞隆納": "barcelona",
    "奥斯汀": "austin",
    "奧斯汀": "austin",
    "墨西哥城": "mexico-city",
    "圣保罗": "sao-paulo",
    "聖保羅": "sao-paulo",
    "吉隆坡": "kuala-lumpur",
    "北京": "beijing",
    "深圳": "shenzhen",
    "广州": "guangzhou",
    "廣州": "guangzhou",
    "成都": "chengdu",
    "香港": "hong-kong",
    "马德里": "madrid",
    "馬德里": "madrid",
    "蒙特利尔": "montreal",
    "蒙特利爾": "montreal",
    "多伦多": "toronto",
    "多倫多": "toronto",
    "维也纳": "vienna",
    "維也納": "vienna",
    "阿姆斯特丹": "amsterdam",
    "迪拜": "dubai",
    "杜拜": "dubai",
    "多哈": "doha",
    "巴库": "baku",
    "巴庫": "baku",
    "布达佩斯": "budapest",
    "布達佩斯": "budapest",
    "伊莫拉": "imola",
    "圣马力诺": "san-marino",
    "马拉内罗": "maranello",
    "馬拉內羅": "maranello",
    # English spelling variants
    "münchen": "munich",
    "munchen": "munich",
    "milano": "milan",
    "são paulo": "sao-paulo",
    "sao paulo": "sao-paulo",
    "las vegas": "las-vegas",
    "abu dhabi": "abu-dhabi",
    "mexico city": "mexico-city",
    "kuala lumpur": "kuala-lumpur",
    "klcc": "kuala-lumpur",
    "monte carlo": "monaco",
    "monte-carlo": "monaco",
}

# Common CJK -> English F1 entity token normalization for cross-language subject matching
_CROSS_LANG_SUBJECT_MAP: dict[str, str] = {
    "法拉利": "ferrari",
    "梅赛德斯": "mercedes",
    "奔驰": "mercedes",
    "迈凯伦": "mclaren",
    "麥拉倫": "mclaren",
    "红牛": "redbull",
    "紅牛": "redbull",
    "阿斯顿马丁": "aston-martin",
    "威廉姆斯": "williams",
    "阿尔派": "alpine",
    "哈斯": "haas",
    "奥迪": "audi",
    "凯迪拉克": "cadillac",
    "泰格豪雅": "tagheuer",
    "豪雅": "tagheuer",
    "彪马": "puma",
    "阿迪达斯": "adidas",
    "乐高": "lego",
    "快闪": "popup",
    "快闪店": "popup",
    "主题展": "exhibition",
    "展览": "exhibition",
    "车迷": "fan",
    "观赛": "watch",
    "派对": "party",
    "见面会": "appearance",
}

STOP_SUBJECT_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "official",
        "event",
        "events",
        "activity",
        "f1",
        "formula",
        "one",
        "1",
        "2025",
        "2026",
        "2027",
        "in",
        "at",
        "of",
    }
)

KNOWN_LOCALITIES = frozenset(
    {
        "london",
        "birmingham",
        "madrid",
        "silverstone",
        "maranello",
        "modena",
        "monza",
        "milan",
        "shanghai",
        "beijing",
        "shenzhen",
        "chengdu",
        "guangzhou",
        "tokyo",
        "suzuka",
        "singapore",
        "melbourne",
        "sydney",
        "abu-dhabi",
        "yas-marina",
        "dubai",
        "bahrain",
        "sakhir",
        "jeddah",
        "doha",
        "lusail",
        "monaco",
        "barcelona",
        "spielberg",
        "spa",
        "zandvoort",
        "budapest",
        "baku",
        "austin",
        "miami",
        "las-vegas",
        "boston",
        "washington",
        "denver",
        "philadelphia",
        "montreal",
        "toronto",
        "mexico-city",
        "sao-paulo",
        "interlagos",
        "amsterdam",
        "oberhausen",
        "vienna",
        "buenos-aires",
        "munich",
        "kuala-lumpur",
        "imola",
        "san-marino",
        "hong-kong",
    }
)

UPSTREAM_FAILURE_SIGNALS = frozenset(
    (
        "http_403",
        "http_404",
        "http_429",
        "http_5xx",
        "timeout",
        "tls_error",
        "robots_disallowed",
        "anti_bot_challenge",
        "js_shell_empty",
        "acquisition_browser_not_admitted",
        "acquisition_mode_unsupported",
        "acquisition_no_backend",
        "listing_absent",
    )
)


class PaddockDomainError(ValueError):
    """Deterministic validation or policy violation in Paddock Event Radar."""

    def __init__(self, message: str, *, code: str = "invalid_observation") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class EventKind(StrEnum):
    RACE_WEEKEND = "race_weekend"
    POPUP = "popup"
    MERCH_DROP = "merch_drop"
    WATCH_PARTY = "watch_party"
    OTHER = "other"


class ActivityCategory(StrEnum):
    DRIVER_APPEARANCE = "driver_appearance"
    TEAM_FAN_EVENT = "team_fan_event"
    SPONSOR_ACTIVATION = "sponsor_activation"
    POPUP_STORE = "popup_store"
    F1_EXHIBITION = "f1_exhibition"
    F1_ARCADE_EVENT = "f1_arcade_event"
    THEMED_EXHIBITION_COLLAB = "themed_exhibition_collab"
    RACE_WEEKEND = "race_weekend"
    OTHER = "other"


class EventLifecycle(StrEnum):
    SCHEDULED = "scheduled"
    POSTPONED = "postponed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class ResolutionState(StrEnum):
    PENDING = "pending"
    NEEDS_REVIEW = "needs_review"
    APPLIED = "applied"
    REJECTED = "rejected"


class TeamLivery(StrEnum):
    MERCEDES = "mercedes"
    FERRARI = "ferrari"
    MCLAREN = "mclaren"
    REDBULL = "redbull"
    ASTON_MARTIN = "aston_martin"
    ALPINE = "alpine"
    WILLIAMS = "williams"
    RB = "rb"
    HAAS = "haas"
    AUDI = "audi"
    CADILLAC = "cadillac"
    F1_OFFICIAL = "f1_official"


class AuthorityTier(IntEnum):
    """1 = Governing body (FIA) through 5 = Fan Venue / Exhibition / Retailer."""

    GOVERNING_BODY = 1
    CHAMPIONSHIP_PROMOTER = 2
    CIRCUIT_PROMOTER = 3
    CONSTRUCTOR_TEAM = 4
    FAN_VENUE_RETAILER = 5


def infer_activity_category(
    kind: EventKind, explicit: ActivityCategory | None = None
) -> ActivityCategory:
    """Resolve explicit WP-5 activity_category or infer backward-compatibly from kind."""
    if explicit is not None:
        return explicit
    if kind is EventKind.RACE_WEEKEND:
        return ActivityCategory.RACE_WEEKEND
    if kind is EventKind.POPUP:
        return ActivityCategory.POPUP_STORE
    if kind is EventKind.MERCH_DROP:
        return ActivityCategory.THEMED_EXHIBITION_COLLAB
    if kind is EventKind.WATCH_PARTY:
        return ActivityCategory.F1_ARCADE_EVENT
    return ActivityCategory.OTHER


@dataclass(frozen=True, slots=True)
class Coordinates:
    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        if not -90.0 <= self.latitude <= 90.0:
            raise PaddockDomainError("latitude must be between -90 and 90", code="bad_coordinates")
        if not -180.0 <= self.longitude <= 180.0:
            raise PaddockDomainError(
                "longitude must be between -180 and 180", code="bad_coordinates"
            )


@dataclass(frozen=True, slots=True)
class Pricing:
    amount_min: Decimal | None = None
    amount_max: Decimal | None = None
    currency: str | None = None
    display_label: str | None = None

    def __post_init__(self) -> None:
        if self.amount_min is not None and self.amount_min < Decimal("0"):
            raise PaddockDomainError("amount_min must be non-negative", code="bad_pricing")
        if self.amount_max is not None and self.amount_max < Decimal("0"):
            raise PaddockDomainError("amount_max must be non-negative", code="bad_pricing")
        if (
            self.amount_min is not None
            and self.amount_max is not None
            and self.amount_min > self.amount_max
        ):
            raise PaddockDomainError("amount_min cannot exceed amount_max", code="bad_pricing")
        if (self.amount_min is not None or self.amount_max is not None) and self.currency is None:
            raise PaddockDomainError(
                "currency is required when price amounts are present", code="bad_pricing"
            )
        if self.currency is not None and not ISO_CURRENCY_RE.fullmatch(self.currency):
            raise PaddockDomainError(
                "currency must be an uppercase ISO-4217 code", code="bad_pricing"
            )
        if self.display_label is not None and not (1 <= len(self.display_label.strip()) <= 160):
            raise PaddockDomainError(
                "display_label must be 1..160 non-blank characters", code="bad_pricing"
            )


@dataclass(frozen=True, slots=True)
class EventFacts:
    kind: EventKind
    title: str
    activity_category: ActivityCategory = ActivityCategory.OTHER
    lifecycle: EventLifecycle = EventLifecycle.SCHEDULED
    organizer: str | None = None
    team: TeamLivery | None = None
    location: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    time_zone: str | None = None
    booking_at: datetime | None = None
    booking_channel: str | None = None
    booking_url: str | None = None
    announced_at: datetime | None = None
    summary: str | None = None
    cover_title: str | None = None
    edition: str | None = None
    accent_hex: str | None = None
    poster_url: str | None = None
    coordinates: Coordinates | None = None
    pricing: Pricing | None = None
    parent_event_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        _validate_event_facts(self)


@dataclass(frozen=True, slots=True)
class CandidateEventRecord:
    event_id: uuid.UUID
    revision: int
    facts: EventFacts
    primary_source_id: str
    primary_tier: AuthorityTier
    primary_observed_at: datetime
    aliases: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class LifecycleDecision:
    allowed: bool
    next_lifecycle: EventLifecycle
    requires_review: bool
    clear_occurrence_times: bool
    conflict_code: str | None
    reason: str


@dataclass(frozen=True, slots=True)
class ResolutionDecision:
    state: ResolutionState
    action: str
    matched_event_id: uuid.UUID | None
    next_revision: int | None
    merged_facts: EventFacts | None
    link_new_alias: bool
    candidate_event_ids: tuple[uuid.UUID, ...]
    conflict_code: str | None
    reason: str


def is_social_feed(source_id: str) -> bool:
    """Return True if `source_id` is one of the 4 social-media Muse feeds."""
    return source_id in SOCIAL_FEED_PLATFORMS


def is_discovery_gated_feed(source_id: str) -> bool:
    """Return True if `source_id` is an open-web discovery feed requiring corroboration or verification."""
    return source_id in DISCOVERY_GATED_FEEDS


def validate_social_source_url(source_id: str, url: str) -> str:
    """Fail-closed social URL validation & canonicalization for social feeds.

    For non-social sources returns ``url`` unchanged. For social feeds
    (instagram/xiaohongshu/douyin/threads), enforces ``social_sources.validate_source``
    and raises ``PaddockDomainError`` on any malformed/untrusted/shortlink URL.
    """
    platform = SOCIAL_FEED_PLATFORMS.get(source_id)
    if platform is None:
        return url
    try:
        return validate_source(platform.value, url)
    except SocialSourceValidationError as exc:
        raise PaddockDomainError(exc.message, code=exc.code) from exc


def is_allowlisted_official_host(
    url: str | None,
    *,
    extra_allowed_hosts: Sequence[str] | None = None,
) -> bool:
    """Return True iff `url` is a valid https:// URL on an allowlisted official/partner host."""
    if not url or not url.strip():
        return False
    try:
        validate_https_url(url.strip(), field_name="official_url")
    except PaddockDomainError:
        return False
    host = (urlsplit(url.strip()).hostname or "").lower()
    if not host:
        return False
    allowed = set(ALLOWLISTED_OFFICIAL_HOSTS)
    if extra_allowed_hosts:
        for raw_host in extra_allowed_hosts:
            cleaned = raw_host.strip().lower()
            if cleaned:
                allowed.add(cleaned)
    return any(host == dom or host.endswith(f".{dom}") for dom in allowed)


@dataclass(frozen=True, slots=True)
class TrustGateDecision:
    """Automated Trust Gate evaluation for an incoming observation."""

    trusted: bool
    reason: str


def evaluate_automated_trust_gate(
    *,
    source_id: str,
    source_url: str,
    official_announcement_url: str | None = None,
    official_url_verified: bool = False,
    editorial_approval: bool = False,
    corroborating_source_count: int = 0,
    corroborated_by_official: bool = False,
    corroborated_by_existing: bool = False,
) -> TrustGateDecision:
    """Evaluate zero-rumor Automated Trust Gate without blocking on human laptop HMAC.

    Rules:
    - Official Tier 1-4 feeds (not in ``REVIEWED_FEEDS`` and not in ``DISCOVERY_GATED_FEEDS``):
      auto-trusted.
    - ``muse-official-cloud``: auto-trusted when ``editorial_approval=True`` OR
      ``source_url`` / ``official_announcement_url`` is on an allowlisted official host.
    - Social feeds (``muse-{instagram,xiaohongshu,douyin,threads}-cloud``) AND discovery-gated
      open-web news feeds (``paddock-news-rss-radar``):
      Single uncorroborated claim stays untrusted (``needs_review``).
      Auto-promotes when ANY of:
      (a) valid ``X-Paddock-Review`` HMAC (``editorial_approval=True``),
      (b) server-verified ``official_url_verified=True`` AND ``official_announcement_url``
          is on an allowlisted official/team/circuit/brand/ticketing host,
      (c) corroborated by ``>= 2`` distinct independent trusted sources
          (``corroborating_source_count >= 1`` besides this source), or by 1 official source,
          or matching an already-published corroborated event without schedule conflict.
    """
    if source_id not in REVIEWED_FEEDS and source_id not in DISCOVERY_GATED_FEEDS:
        return TrustGateDecision(True, "official_first_party_feed")
    if editorial_approval:
        return TrustGateDecision(True, "editorial_hmac_approved")
    if source_id == "muse-official-cloud":
        if is_allowlisted_official_host(source_url) or is_allowlisted_official_host(
            official_announcement_url
        ):
            return TrustGateDecision(True, "muse_official_allowlisted_host")
        return TrustGateDecision(False, "muse_official_host_not_allowlisted")
    # Social & discovery-gated feeds: zero-rumor default deny
    prefix = "discovery" if source_id in DISCOVERY_GATED_FEEDS else "social"
    if official_url_verified and is_allowlisted_official_host(official_announcement_url):
        return TrustGateDecision(True, f"{prefix}_verified_official_url")
    if corroborated_by_official:
        return TrustGateDecision(True, f"{prefix}_corroborated_by_official")
    if corroborated_by_existing:
        return TrustGateDecision(True, f"{prefix}_corroborated_by_existing_event")
    if corroborating_source_count >= 1:
        return TrustGateDecision(True, f"{prefix}_multi_source_corroborated")
    reason = "unverified_discovery_source" if prefix == "discovery" else "unverified_secondary_source"
    return TrustGateDecision(False, reason)


def _is_disallowed_wildcard_host(host: str) -> bool:
    if host in {"localhost"} or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    if any(host == d or host.endswith(f".{d}") for d in DISALLOWED_OPEN_WEB_HOSTS):
        return True
    return any(host == s or host.endswith(f".{s}") for s in _WILDCARD_BLOCKED_SOCIAL_HOSTS)


def validate_https_url(
    url: str,
    *,
    allowed_hosts: Sequence[str] | None = None,
    field_name: str = "url",
) -> None:
    """Validate strict https:// URL and optional host allowlist (supports safe '*' wildcard)."""
    if not url or len(url) > 2048 or any(ord(ch) <= 32 for ch in url):
        raise PaddockDomainError(f"{field_name} must be a valid https:// URL", code="invalid_url")
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise PaddockDomainError(f"{field_name} must use https:// scheme", code="invalid_url")
    if parsed.username is not None or parsed.password is not None:
        raise PaddockDomainError(
            f"{field_name} must not embed user credentials", code="invalid_url"
        )
    if allowed_hosts is not None:
        host = parsed.hostname.lower()
        permitted = {h.strip().lower() for h in allowed_hosts if h and h.strip()}
        if "*" in permitted:
            if "." not in host or _is_disallowed_wildcard_host(host):
                raise PaddockDomainError(
                    f"source_url host '{host}' is blocked on open-web wildcard feed",
                    code="disallowed_source_host",
                )
            return
        if host not in permitted:
            raise PaddockDomainError(
                f"source_url host '{host}' is outside source allowed_hosts",
                code="disallowed_source_host",
            )


def validate_iana_timezone(tz_name: str) -> None:
    """Validate that time_zone is a real IANA TZDB identifier."""
    if not tz_name.strip() or len(tz_name) > 128 or not IANA_TZ_RE.fullmatch(tz_name):
        raise PaddockDomainError(
            f"time_zone '{tz_name}' is not a valid IANA TZDB identifier", code="bad_timezone"
        )
    try:
        ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
        raise PaddockDomainError(
            f"time_zone '{tz_name}' was not found in IANA TZDB", code="bad_timezone"
        ) from exc


def require_aware_datetime(value: datetime | None, field_name: str) -> None:
    if value is not None and (value.tzinfo is None or value.utcoffset() is None):
        raise PaddockDomainError(
            f"{field_name} must include an explicit UTC offset", code="bad_datetime"
        )


def _validate_event_facts(facts: EventFacts) -> None:
    if not facts.title.strip() or len(facts.title) > 300:
        raise PaddockDomainError("title must be 1..300 non-blank characters", code="bad_title")
    if facts.organizer is not None and (not facts.organizer.strip() or len(facts.organizer) > 300):
        raise PaddockDomainError(
            "organizer must be 1..300 non-blank characters when provided", code="bad_organizer"
        )
    if facts.end_date is not None and (
        facts.start_date is None or facts.end_date < facts.start_date
    ):
        raise PaddockDomainError(
            "end_date requires start_date and end_date >= start_date", code="bad_dates"
        )
    for name, ts in (
        ("starts_at", facts.starts_at),
        ("ends_at", facts.ends_at),
        ("booking_at", facts.booking_at),
        ("announced_at", facts.announced_at),
    ):
        require_aware_datetime(ts, name)
    if facts.ends_at is not None and (facts.starts_at is None or facts.ends_at < facts.starts_at):
        raise PaddockDomainError(
            "ends_at requires starts_at and ends_at >= starts_at", code="bad_dates"
        )
    if facts.time_zone is not None:
        validate_iana_timezone(facts.time_zone)
    if facts.accent_hex is not None and not HEX_COLOR_RE.fullmatch(facts.accent_hex):
        raise PaddockDomainError(
            "accent_hex must be a 6-digit hex color without '#'", code="bad_accent_hex"
        )
    if facts.poster_url is not None:
        validate_https_url(facts.poster_url, field_name="poster_url")
    if facts.booking_url is not None:
        validate_https_url(facts.booking_url, field_name="booking_url")
    if facts.parent_event_id is not None and facts.kind is EventKind.RACE_WEEKEND:
        raise PaddockDomainError(
            "race_weekend cannot specify a parent_event_id", code="bad_parent_event"
        )


def slugify_token(raw: str) -> str:
    """Normalize publisher/city/title text into a deterministic slug."""
    cleaned = SLUG_CLEAN_RE.sub("-", raw.strip().casefold()).strip("-")
    if not cleaned:
        raise PaddockDomainError("cannot derive canonical key segment from empty token")
    return cleaned


def build_canonical_external_key(
    *,
    kind: EventKind,
    season: int,
    locality_or_meeting: str,
    organizer_or_team: str | None = None,
    occurrence_tag: str | None = None,
) -> str:
    """Build deterministic per-source external_key preserving event distinctness."""
    if not 1950 <= season <= 2100:
        raise PaddockDomainError("season must be between 1950 and 2100")
    place = slugify_token(locality_or_meeting)
    if kind is EventKind.RACE_WEEKEND:
        base = f"f1-{season}-{place}"
        return (f"{base}-{slugify_token(occurrence_tag)}" if occurrence_tag else base)[:256]
    prefix = slugify_token(organizer_or_team) if organizer_or_team else "paddock"
    parts = [prefix, str(season), place, slugify_token(kind.value)]
    if occurrence_tag:
        parts.append(slugify_token(occurrence_tag))
    return "-".join(parts)[:256]


def canonicalize_city(raw: str | None) -> str | None:
    """Canonicalize CJK or English city text into a canonical lowercase slug if known."""
    if not raw or not raw.strip():
        return None
    text_lower = raw.strip().casefold()
    # Direct alias lookup first (covers exact CJK and multi-word English aliases)
    if text_lower in CITY_ALIAS_MAP:
        return CITY_ALIAS_MAP[text_lower]
    # Substring match for CJK aliases (CJK scripts do not use ASCII word boundaries)
    for alias, canonical in CITY_ALIAS_MAP.items():
        if any("\u4e00" <= ch <= "\u9fff" for ch in alias):
            if alias in raw:
                return canonical
        else:
            if re.search(rf"(?:^|[^a-z0-9]){re.escape(alias)}(?:$|[^a-z0-9])", text_lower):
                return canonical
    norm = ASCII_SLUG_CLEAN_RE.sub("-", text_lower).strip("-")
    for known in KNOWN_LOCALITIES:
        if re.search(rf"(?:^|-){re.escape(known)}(?:$|-)", norm):
            return known
    return None


def normalize_place_token(location: str | None, edition: str | None = None) -> str | None:
    """Extract primary normalized locality token with CJK <-> EN city canonicalization."""
    if edition and edition.strip():
        canonical_ed = canonicalize_city(edition)
        if canonical_ed:
            return canonical_ed
        ed = SLUG_CLEAN_RE.sub("-", edition.strip().casefold()).strip("-")
        if ed:
            return ed
    if not location or not location.strip():
        return None
    canonical_loc = canonicalize_city(location)
    if canonical_loc:
        return canonical_loc
    segments = [
        SLUG_CLEAN_RE.sub("-", seg.strip().casefold()).strip("-")
        for seg in re.split(r"[,/|\u00b7\u3001\uff0c]", location)
        if seg.strip()
    ]
    segments = [seg for seg in segments if seg]
    if not segments:
        return None
    for seg in segments:
        if seg in KNOWN_LOCALITIES:
            return seg
        for known in KNOWN_LOCALITIES:
            if re.search(rf"(?:^|-){re.escape(known)}(?:$|-)", seg):
                return known
    return segments[0]


def _extract_location_cities(location: str | None, edition: str | None) -> set[str]:
    found: set[str] = set()
    for raw in (edition, location):
        if not raw or not raw.strip():
            continue
        text_lower = raw.casefold()
        for alias, canonical in CITY_ALIAS_MAP.items():
            if any("\u4e00" <= ch <= "\u9fff" for ch in alias):
                if alias in raw:
                    found.add(canonical)
            elif re.search(rf"(?:^|[^a-z0-9]){re.escape(alias)}(?:$|[^a-z0-9])", text_lower):
                found.add(canonical)
        norm = ASCII_SLUG_CLEAN_RE.sub("-", text_lower).strip("-")
        for known in KNOWN_LOCALITIES:
            if re.search(rf"(?:^|-){re.escape(known)}(?:$|-)", norm):
                found.add(known)
    return found


def localities_compatible(left: EventFacts, right: EventFacts) -> bool:
    """Return True only when two events refer to the same city/locality (Stage 3 guard)."""
    left_cities = _extract_location_cities(left.location, left.edition)
    right_cities = _extract_location_cities(right.location, right.edition)
    if left_cities and right_cities:
        if left_cities.isdisjoint(right_cities):
            return False
        # Guard distinct sub-editions in the same metro area (e.g. THE BUND vs JINGAN)
        if left.edition and right.edition:
            le = canonicalize_city(left.edition) or SLUG_CLEAN_RE.sub(
                "-", left.edition.casefold()
            ).strip("-")
            re_ed = canonicalize_city(right.edition) or SLUG_CLEAN_RE.sub(
                "-", right.edition.casefold()
            ).strip("-")
            if le and re_ed and le != re_ed and le not in left_cities and re_ed not in right_cities:
                return False
        return True

    lp = normalize_place_token(left.location, left.edition)
    rp = normalize_place_token(right.location, right.edition)
    if lp and rp:
        return lp == rp
    return lp is None and rp is None


def _subject_tokens(facts: EventFacts) -> set[str]:
    chunks = [facts.title, facts.organizer or "", facts.location or ""]
    combined = " ".join(chunks)
    # Extract cross-language CJK F1 brand/activity tokens before stripping city names
    mapped_tokens: set[str] = set()
    for cjk_term, en_tok in _CROSS_LANG_SUBJECT_MAP.items():
        if cjk_term in combined:
            mapped_tokens.add(en_tok)
    if facts.team is not None and facts.team is not TeamLivery.F1_OFFICIAL:
        mapped_tokens.add(facts.team.value)
    # Strip CJK city aliases from raw text so city substrings don't leak into subject tokens
    cleaned_text = combined
    for alias in CITY_ALIAS_MAP:
        if any("\u4e00" <= ch <= "\u9fff" for ch in alias):
            cleaned_text = cleaned_text.replace(alias, " ")
    words = [w for w in SLUG_CLEAN_RE.sub(" ", cleaned_text.casefold()).split() if len(w) >= 2]
    cities = _extract_location_cities(facts.location, facts.edition)
    city_words = {part for c in cities for part in c.split("-")}
    base = {w for w in words if w not in STOP_SUBJECT_WORDS and w not in city_words}
    return base | mapped_tokens


def effective_authority_rank(
    tier: AuthorityTier,
    kind: EventKind,
    activity_category: ActivityCategory = ActivityCategory.OTHER,
    *,
    source_id: str | None = None,
) -> int:
    """Return domain-specific precedence rank (1 = highest authority, 6 = social/discovery)."""
    if source_id is not None and (is_social_feed(source_id) or is_discovery_gated_feed(source_id)):
        return 6
    if kind is EventKind.RACE_WEEKEND or activity_category is ActivityCategory.RACE_WEEKEND:
        return int(tier)
    if activity_category in (
        ActivityCategory.DRIVER_APPEARANCE,
        ActivityCategory.TEAM_FAN_EVENT,
        ActivityCategory.POPUP_STORE,
    ) or kind in (EventKind.POPUP, EventKind.MERCH_DROP):
        order_team = (
            AuthorityTier.CONSTRUCTOR_TEAM,
            AuthorityTier.CHAMPIONSHIP_PROMOTER,
            AuthorityTier.CIRCUIT_PROMOTER,
            AuthorityTier.FAN_VENUE_RETAILER,
            AuthorityTier.GOVERNING_BODY,
        )
        return order_team.index(tier) + 1
    if activity_category is ActivityCategory.F1_EXHIBITION:
        order_exhibition = (
            AuthorityTier.CHAMPIONSHIP_PROMOTER,
            AuthorityTier.FAN_VENUE_RETAILER,
            AuthorityTier.CIRCUIT_PROMOTER,
            AuthorityTier.CONSTRUCTOR_TEAM,
            AuthorityTier.GOVERNING_BODY,
        )
        return order_exhibition.index(tier) + 1
    order_venue = (
        AuthorityTier.FAN_VENUE_RETAILER,
        AuthorityTier.CIRCUIT_PROMOTER,
        AuthorityTier.CONSTRUCTOR_TEAM,
        AuthorityTier.CHAMPIONSHIP_PROMOTER,
        AuthorityTier.GOVERNING_BODY,
    )
    return order_venue.index(tier) + 1


def effective_start_date(facts: EventFacts) -> date | None:
    """Return canonical UTC start date (`starts_at` in UTC takes precedence for instant equivalence)."""
    if facts.starts_at is not None:
        return facts.starts_at.astimezone(UTC).date()
    return facts.start_date


def effective_end_date(facts: EventFacts) -> date | None:
    """Return canonical UTC end date, falling back to effective start date."""
    if facts.ends_at is not None:
        return facts.ends_at.astimezone(UTC).date()
    if facts.end_date is not None:
        return facts.end_date
    return effective_start_date(facts)


def utc_instants_equivalent(left: EventFacts, right: EventFacts) -> bool:
    """Return True when both records carry the exact same UTC `starts_at` instant."""
    if left.starts_at is None or right.starts_at is None:
        return False
    return left.starts_at.astimezone(UTC) == right.starts_at.astimezone(UTC)


def _dates_overlap(left: EventFacts, right: EventFacts) -> bool:
    if utc_instants_equivalent(left, right):
        return True
    ls = effective_start_date(left)
    rs = effective_start_date(right)
    if ls is None or rs is None:
        return left.edition is not None and left.edition == right.edition
    left_end = effective_end_date(left) or ls
    right_end = effective_end_date(right) or rs
    return ls <= right_end and rs <= left_end


def _dates_compatible(left: EventFacts, right: EventFacts, *, max_date_gap_days: int) -> bool:
    if _dates_overlap(left, right):
        return True
    ls = effective_start_date(left)
    rs = effective_start_date(right)
    if ls is None or rs is None:
        return False
    left_end = effective_end_date(left) or ls
    right_end = effective_end_date(right) or rs
    gap = min(abs((ls - right_end).days), abs((rs - left_end).days))
    return gap <= max_date_gap_days


def _kinds_compatible(left: EventFacts, right: EventFacts) -> bool:
    if left.kind is right.kind:
        return True
    # Allow cross-platform non-race merge when both declare the same non-race category
    # (e.g. kind='popup' vs kind='other', both f1_exhibition).
    if EventKind.RACE_WEEKEND in (left.kind, right.kind):
        return False
    return (
        left.activity_category is not ActivityCategory.OTHER
        and left.activity_category is right.activity_category
    )


def select_candidate_shortlist(
    incoming: EventFacts,
    candidates: Sequence[CandidateEventRecord],
    *,
    max_date_gap_days: int = 3,
) -> tuple[CandidateEventRecord, ...]:
    """Build deterministic shortlist for an unseen alias while separating distinct locations."""
    matches: list[CandidateEventRecord] = []
    for candidate in candidates:
        ex = candidate.facts
        if not _kinds_compatible(incoming, ex):
            continue
        if (
            incoming.activity_category is not ActivityCategory.OTHER
            and ex.activity_category is not ActivityCategory.OTHER
            and incoming.activity_category is not ex.activity_category
        ):
            continue
        same_parent = (
            not incoming.parent_event_id
            or not ex.parent_event_id
            or incoming.parent_event_id == ex.parent_event_id
        )
        if not same_parent:
            continue
        if (
            incoming.team
            and ex.team
            and incoming.team is not ex.team
            and TeamLivery.F1_OFFICIAL not in (incoming.team, ex.team)
        ):
            continue
        if not localities_compatible(incoming, ex):
            continue
        if _dates_compatible(incoming, ex, max_date_gap_days=max_date_gap_days):
            matches.append(candidate)
    return tuple(sorted(matches, key=lambda item: str(item.event_id)))


def evaluate_lifecycle_transition(
    current: EventLifecycle | None,
    proposed: EventLifecycle,
    *,
    has_replacement_schedule: bool = False,
    reviewer_override: bool = False,
) -> LifecycleDecision:
    """Deterministic Stage 4 lifecycle state machine."""
    if current is None:
        return LifecycleDecision(
            True,
            proposed,
            False,
            proposed is EventLifecycle.POSTPONED and not has_replacement_schedule,
            None,
            "initial_publication",
        )
    if current in (EventLifecycle.CANCELLED, EventLifecycle.COMPLETED) and proposed is not current:
        if not reviewer_override:
            msg = f"cannot reverse terminal state {current.value} without review"
            return LifecycleDecision(
                False, current, True, False, "terminal_lifecycle_reversal", msg
            )
        return LifecycleDecision(
            True,
            proposed,
            False,
            proposed is EventLifecycle.POSTPONED and not has_replacement_schedule,
            None,
            "reviewed_reversal",
        )
    if proposed is EventLifecycle.POSTPONED:
        return LifecycleDecision(
            True,
            EventLifecycle.POSTPONED,
            False,
            not has_replacement_schedule,
            None,
            "postponed",
        )
    if (
        current is EventLifecycle.POSTPONED
        and proposed is EventLifecycle.SCHEDULED
        and not has_replacement_schedule
    ):
        return LifecycleDecision(
            False,
            EventLifecycle.POSTPONED,
            True,
            False,
            "reschedule_missing_dates",
            "resuming scheduled from postponed requires confirmed dates",
        )
    return LifecycleDecision(True, proposed, False, False, None, "confirmed_lifecycle_update")


def evaluate_upstream_failure(signal_code: str, current: EventLifecycle) -> LifecycleDecision:
    """Fetch failures, blocks, or missing listings never cancel or mutate an event."""
    norm = signal_code.strip().casefold()
    code = norm if norm in UPSTREAM_FAILURE_SIGNALS else "upstream_fetch_failure"
    return LifecycleDecision(
        False, current, False, False, code, "upstream failure retains published revision unchanged"
    )


def merge_event_facts(
    *,
    existing: EventFacts,
    existing_tier: AuthorityTier,
    incoming: EventFacts,
    incoming_tier: AuthorityTier,
    same_alias: bool,
    clear_occurrence_times: bool = False,
    existing_source_id: str | None = None,
    incoming_source_id: str | None = None,
) -> EventFacts:
    """Arbitrate canonical fields between existing revision and incoming observation."""
    if same_alias:
        # Same publisher updating its own alias: incoming non-null values win, lifecycle updates,
        # explicit postponement without replacement dates clears stale occurrence instants,
        # and partial dateless follow-ups NEVER wipe a confirmed start_date / starts_at.
        if clear_occurrence_times:
            next_starts_at = None
            next_ends_at = None
            next_booking_at = None
        else:
            if incoming.starts_at is not None:
                next_starts_at = incoming.starts_at
                next_ends_at = incoming.ends_at
            elif incoming.start_date is None:
                next_starts_at = existing.starts_at
                next_ends_at = existing.ends_at
            else:
                next_starts_at = None
                next_ends_at = None
            next_booking_at = (
                incoming.booking_at if incoming.booking_at is not None else existing.booking_at
            )
        return EventFacts(
            kind=incoming.kind,
            activity_category=(
                incoming.activity_category
                if incoming.activity_category is not ActivityCategory.OTHER
                else existing.activity_category
            ),
            lifecycle=incoming.lifecycle,
            title=incoming.title,
            organizer=incoming.organizer if incoming.organizer is not None else existing.organizer,
            team=incoming.team if incoming.team is not None else existing.team,
            location=incoming.location if incoming.location is not None else existing.location,
            start_date=(
                incoming.start_date if incoming.start_date is not None else existing.start_date
            ),
            end_date=(incoming.end_date if incoming.start_date is not None else existing.end_date),
            starts_at=next_starts_at,
            ends_at=next_ends_at,
            time_zone=incoming.time_zone if incoming.time_zone is not None else existing.time_zone,
            booking_at=next_booking_at,
            booking_channel=(
                incoming.booking_channel
                if incoming.booking_channel is not None
                else existing.booking_channel
            ),
            booking_url=(
                incoming.booking_url if incoming.booking_url is not None else existing.booking_url
            ),
            announced_at=(
                incoming.announced_at
                if incoming.announced_at is not None
                else existing.announced_at
            ),
            summary=incoming.summary if incoming.summary is not None else existing.summary,
            cover_title=(
                incoming.cover_title if incoming.cover_title is not None else existing.cover_title
            ),
            edition=incoming.edition if incoming.edition is not None else existing.edition,
            accent_hex=(
                incoming.accent_hex if incoming.accent_hex is not None else existing.accent_hex
            ),
            poster_url=(
                incoming.poster_url if incoming.poster_url is not None else existing.poster_url
            ),
            coordinates=(
                incoming.coordinates if incoming.coordinates is not None else existing.coordinates
            ),
            pricing=incoming.pricing if incoming.pricing is not None else existing.pricing,
            parent_event_id=(
                incoming.parent_event_id
                if incoming.parent_event_id is not None
                else existing.parent_event_id
            ),
        )

    # Cross-platform arbitration by kind/category authority rank (smaller rank = higher authority).
    in_rank = effective_authority_rank(
        incoming_tier, existing.kind, existing.activity_category, source_id=incoming_source_id
    )
    ex_rank = effective_authority_rank(
        existing_tier, existing.kind, existing.activity_category, source_id=existing_source_id
    )
    winner, fallback = (incoming, existing) if in_rank < ex_rank else (existing, incoming)

    chosen_start = winner.start_date if winner.start_date is not None else fallback.start_date
    chosen_end = winner.end_date if winner.start_date is not None else fallback.end_date
    chosen_starts_at = winner.starts_at if winner.starts_at is not None else fallback.starts_at
    chosen_ends_at = winner.ends_at if winner.starts_at is not None else fallback.ends_at
    if clear_occurrence_times:
        chosen_starts_at = None
        chosen_ends_at = None

    chosen_team = winner.team if winner.team is not None else fallback.team
    if chosen_team is TeamLivery.F1_OFFICIAL and fallback.team not in (
        None,
        TeamLivery.F1_OFFICIAL,
    ):
        chosen_team = fallback.team

    return EventFacts(
        kind=winner.kind if winner.kind is not EventKind.OTHER else fallback.kind,
        activity_category=(
            winner.activity_category
            if winner.activity_category is not ActivityCategory.OTHER
            else fallback.activity_category
        ),
        lifecycle=winner.lifecycle,
        title=winner.title,
        organizer=winner.organizer if winner.organizer is not None else fallback.organizer,
        team=chosen_team,
        location=winner.location if winner.location is not None else fallback.location,
        start_date=chosen_start,
        end_date=chosen_end,
        starts_at=chosen_starts_at,
        ends_at=chosen_ends_at,
        time_zone=winner.time_zone if winner.time_zone is not None else fallback.time_zone,
        booking_at=(
            None
            if clear_occurrence_times
            else (winner.booking_at if winner.booking_at is not None else fallback.booking_at)
        ),
        booking_channel=(
            winner.booking_channel
            if winner.booking_channel is not None
            else fallback.booking_channel
        ),
        booking_url=(
            winner.booking_url if winner.booking_url is not None else fallback.booking_url
        ),
        announced_at=(
            winner.announced_at if winner.announced_at is not None else fallback.announced_at
        ),
        summary=winner.summary if winner.summary is not None else fallback.summary,
        cover_title=(
            winner.cover_title if winner.cover_title is not None else fallback.cover_title
        ),
        edition=winner.edition if winner.edition is not None else fallback.edition,
        accent_hex=winner.accent_hex if winner.accent_hex is not None else fallback.accent_hex,
        poster_url=winner.poster_url if winner.poster_url is not None else fallback.poster_url,
        coordinates=(
            winner.coordinates if winner.coordinates is not None else fallback.coordinates
        ),
        pricing=winner.pricing if winner.pricing is not None else fallback.pricing,
        parent_event_id=(
            winner.parent_event_id
            if winner.parent_event_id is not None
            else fallback.parent_event_id
        ),
    )


def _core_schedule_contradicts(incoming: EventFacts, existing: EventFacts) -> bool:
    if incoming.lifecycle is not existing.lifecycle:
        return True
    # UTC-instant equivalence: identical starts_at instants across different local timezones
    # (e.g., 2026-03-14T23:30-05:00 vs 2026-03-15T04:30Z) NEVER constitute a schedule conflict.
    if utc_instants_equivalent(incoming, existing):
        if incoming.ends_at and existing.ends_at:
            return incoming.ends_at.astimezone(UTC) != existing.ends_at.astimezone(UTC)
        return False
    in_start = effective_start_date(incoming)
    ex_start = effective_start_date(existing)
    if in_start and ex_start and in_start != ex_start:
        return True
    in_end = effective_end_date(incoming) if (incoming.end_date or incoming.ends_at) else None
    ex_end = effective_end_date(existing) if (existing.end_date or existing.ends_at) else None
    return bool(in_end and ex_end and in_end != ex_end)


def check_corroboration_match(left: EventFacts, right: EventFacts) -> bool:
    """Return True iff two independent observations corroborate the same non-conflicting event."""
    if not _kinds_compatible(left, right):
        return False
    if (
        left.activity_category is not ActivityCategory.OTHER
        and right.activity_category is not ActivityCategory.OTHER
        and left.activity_category is not right.activity_category
    ):
        return False
    if (
        left.team
        and right.team
        and left.team is not right.team
        and TeamLivery.F1_OFFICIAL not in (left.team, right.team)
    ):
        return False
    if not localities_compatible(left, right):
        return False
    if _core_schedule_contradicts(left, right):
        return False
    ls = effective_start_date(left)
    rs = effective_start_date(right)
    if ls is not None and rs is not None:
        if not _dates_compatible(left, right, max_date_gap_days=1):
            return False
    elif ls is None and rs is None:
        # Two dateless observations require explicit canonical locality to corroborate
        if normalize_place_token(left.location, left.edition) is None:
            return False
    else:
        # One dated, one dateless: require shared subject tokens or same edition
        if not (_subject_tokens(left) & _subject_tokens(right)) and not (
            left.edition and left.edition == right.edition
        ):
            return False
    subject_overlap = _subject_tokens(left) & _subject_tokens(right)
    same_specific_category = (
        left.activity_category is not ActivityCategory.OTHER
        and left.activity_category is right.activity_category
    )
    same_team = (
        left.team is not None
        and left.team is right.team
        and left.team is not TeamLivery.F1_OFFICIAL
    )
    return bool(subject_overlap or same_specific_category or same_team)


def _review(
    candidates: tuple[uuid.UUID, ...],
    code: str | None,
    reason: str,
    matched: uuid.UUID | None = None,
) -> ResolutionDecision:
    return ResolutionDecision(
        state=ResolutionState.NEEDS_REVIEW,
        action="enqueue_review",
        matched_event_id=matched,
        next_revision=None,
        merged_facts=None,
        link_new_alias=False,
        candidate_event_ids=candidates,
        conflict_code=code,
        reason=reason,
    )


def resolve_observation(
    *,
    source_id: str,
    source_tier: AuthorityTier,
    external_key: str,
    observed_at: datetime,
    facts: EventFacts,
    existing_events: Sequence[CandidateEventRecord],
    authoritative_first_party: bool = True,
    same_time_conflict: bool = False,
) -> ResolutionDecision:
    """Execute 4-stage deterministic entity resolution & 5-tier authority arbitration."""
    require_aware_datetime(observed_at, "observed_at")

    # Stage 1: Exact (source_id, external_key) alias lookup
    hit = next((r for r in existing_events if (source_id, external_key) in r.aliases), None)
    # Trust must precede exact aliases too. An alias is not authority to cancel.
    if not authoritative_first_party:
        matches = [hit] if hit else select_candidate_shortlist(facts, existing_events)
        return _review(
            tuple(r.event_id for r in matches), "unverified_secondary_source",
            "secondary source requires independent review",
        )
    if same_time_conflict:
        return _review(
            (hit.event_id,) if hit else (),
            "observation_time_conflict",
            "different payloads for the same alias and observation time",
        )
    if hit is not None:
        return _resolve_known_alias(
            source_id,
            source_tier,
            observed_at,
            facts,
            hit,
            complete_admission=source_id == hit.primary_source_id and source_id in REVIEWED_FEEDS,
        )

    # Stage 2 & Stage 3: Candidate blocking (separating distinct cities/venues)
    shortlist = select_candidate_shortlist(facts, existing_events)
    if shortlist:
        if len(shortlist) > 1:
            return _review(
                tuple(i.event_id for i in shortlist),
                "ambiguous_multiple_candidates",
                "unseen alias matched multiple candidate events",
            )
        candidate = shortlist[0]
        # Same source submitting a brand-new external_key for a matching event -> review
        if candidate.primary_source_id == source_id or any(
            alias_src == source_id for alias_src, _ in candidate.aliases
        ):
            # Unless subject tokens are disjoint (two separate events in same city/weekend
            # from the same publisher, e.g. Driver Appearance + Popup Store).
            overlap = _subject_tokens(facts) & _subject_tokens(candidate.facts)
            if not overlap:
                return ResolutionDecision(
                    state=ResolutionState.APPLIED,
                    action="create_event",
                    matched_event_id=None,
                    next_revision=1,
                    merged_facts=facts,
                    link_new_alias=True,
                    candidate_event_ids=(),
                    conflict_code=None,
                    reason="distinct same-source activity in city",
                )
            return _review(
                (candidate.event_id,),
                "date_shift_without_alias",
                "same source submitted unseen external_key matching existing event window",
            )

        return _resolve_cross_platform_candidate(source_id, source_tier, facts, candidate)

    return ResolutionDecision(
        state=ResolutionState.APPLIED,
        action="create_event",
        matched_event_id=None,
        next_revision=1,
        merged_facts=facts,
        link_new_alias=True,
        candidate_event_ids=(),
        conflict_code=None,
        reason="authoritative first-party key with zero candidates",
    )


def _resolve_known_alias(
    source_id: str,
    source_tier: AuthorityTier,
    observed_at: datetime,
    incoming: EventFacts,
    existing: CandidateEventRecord,
    *,
    complete_admission: bool,
) -> ResolutionDecision:
    # Detect whether replacement schedule dates are actually supplied (changed or newly set)
    has_replacement = incoming.start_date is not None or incoming.starts_at is not None
    if (
        incoming.lifecycle is EventLifecycle.POSTPONED
        and incoming.start_date == existing.facts.start_date
        and incoming.starts_at == existing.facts.starts_at
    ):
        has_replacement = False

    lc = evaluate_lifecycle_transition(
        existing.facts.lifecycle,
        incoming.lifecycle,
        has_replacement_schedule=has_replacement,
    )
    if lc.requires_review:
        return _review((existing.event_id,), lc.conflict_code, lc.reason, existing.event_id)

    in_rank = effective_authority_rank(
        source_tier, existing.facts.kind, existing.facts.activity_category, source_id=source_id
    )
    ex_rank = effective_authority_rank(
        existing.primary_tier,
        existing.facts.kind,
        existing.facts.activity_category,
        source_id=existing.primary_source_id,
    )
    if in_rank > ex_rank and (
        _core_schedule_contradicts(incoming, existing.facts)
        or (
            incoming.lifecycle is EventLifecycle.CANCELLED
            and existing.facts.lifecycle is not EventLifecycle.CANCELLED
        )
    ):
        return _review(
            (existing.event_id,),
            "authority_contradiction",
            "lower-authority source contradicts higher-authority schedule",
            existing.event_id,
        )

    if observed_at < existing.primary_observed_at and incoming != existing.facts:
        return ResolutionDecision(
            state=ResolutionState.APPLIED,
            action="attach_supporting_only",
            matched_event_id=existing.event_id,
            next_revision=existing.revision,
            merged_facts=existing.facts,
            link_new_alias=False,
            candidate_event_ids=(existing.event_id,),
            conflict_code=None,
            reason="older retrieval attached as supporting evidence without revision bump",
        )

    merged = merge_event_facts(
        existing=existing.facts,
        existing_tier=existing.primary_tier,
        incoming=replace(incoming, lifecycle=lc.next_lifecycle),
        incoming_tier=source_tier,
        same_alias=True,
        clear_occurrence_times=lc.clear_occurrence_times,
        existing_source_id=existing.primary_source_id,
        incoming_source_id=source_id,
    )
    if complete_admission:
        # A reviewed Muse snapshot replaces the entire admission record. Carrying
        # old links forward after withdrawal can send readers to an expired sale.
        merged = replace(
            merged, booking_url=incoming.booking_url, booking_channel=incoming.booking_channel
        )
    if merged == existing.facts:
        return ResolutionDecision(
            state=ResolutionState.APPLIED,
            action="noop_unchanged",
            matched_event_id=existing.event_id,
            next_revision=existing.revision,
            merged_facts=existing.facts,
            link_new_alias=False,
            candidate_event_ids=(existing.event_id,),
            conflict_code=None,
            reason="unchanged canonical facts; updated last_verified_at",
        )
    return ResolutionDecision(
        state=ResolutionState.APPLIED,
        action="publish_revision",
        matched_event_id=existing.event_id,
        next_revision=existing.revision + 1,
        merged_facts=merged,
        link_new_alias=False,
        candidate_event_ids=(existing.event_id,),
        conflict_code=None,
        reason=f"published revision {existing.revision + 1} ({lc.reason})",
    )


def _resolve_cross_platform_candidate(
    source_id: str,
    source_tier: AuthorityTier,
    incoming: EventFacts,
    candidate: CandidateEventRecord,
) -> ResolutionDecision:
    """Stage 2 cross-platform merge or ambiguous conflict routing."""
    ex = candidate.facts
    subject_overlap = _subject_tokens(incoming) & _subject_tokens(ex)
    same_specific_category = (
        incoming.activity_category is not ActivityCategory.OTHER
        and incoming.activity_category is ex.activity_category
    )
    same_race_weekend = (
        incoming.kind is EventKind.RACE_WEEKEND and ex.kind is EventKind.RACE_WEEKEND
    )
    same_team = (
        incoming.team is not None
        and incoming.team is ex.team
        and incoming.team is not TeamLivery.F1_OFFICIAL
    )

    if not subject_overlap and not same_specific_category and not same_race_weekend and not same_team:
        # Unrelated non-race events in the same city on overlapping dates -> review if ambiguous
        return _review(
            (candidate.event_id,),
            "cross_publisher_match",
            "unseen cross-publisher candidate lacks shared activity subject tokens",
        )

    has_replacement = incoming.start_date is not None or incoming.starts_at is not None
    lc = evaluate_lifecycle_transition(
        ex.lifecycle, incoming.lifecycle, has_replacement_schedule=has_replacement
    )
    if lc.requires_review:
        return _review((candidate.event_id,), lc.conflict_code, lc.reason, candidate.event_id)

    in_rank = effective_authority_rank(
        source_tier, ex.kind, ex.activity_category, source_id=source_id
    )
    ex_rank = effective_authority_rank(
        candidate.primary_tier, ex.kind, ex.activity_category, source_id=candidate.primary_source_id
    )

    # Lower-authority (including social feeds vs official) or equal-authority schedule contradiction -> needs_review
    if _core_schedule_contradicts(incoming, ex):
        if in_rank > ex_rank:
            return _review(
                (candidate.event_id,),
                "authority_contradiction",
                "lower-authority cross-platform source contradicts confirmed schedule",
                candidate.event_id,
            )
        if in_rank == ex_rank and not _dates_overlap(incoming, ex):
            return _review(
                (candidate.event_id,),
                "cross_publisher_conflict",
                "equal-authority sources report non-overlapping date windows",
                candidate.event_id,
            )

    merged = merge_event_facts(
        existing=ex,
        existing_tier=candidate.primary_tier,
        incoming=incoming,
        incoming_tier=source_tier,
        same_alias=False,
        clear_occurrence_times=lc.clear_occurrence_times and in_rank <= ex_rank,
        existing_source_id=candidate.primary_source_id,
        incoming_source_id=source_id,
    )
    if merged == ex:
        return ResolutionDecision(
            state=ResolutionState.APPLIED,
            action="merge_alias_attach_only",
            matched_event_id=candidate.event_id,
            next_revision=candidate.revision,
            merged_facts=ex,
            link_new_alias=True,
            candidate_event_ids=(candidate.event_id,),
            conflict_code=None,
            reason="cross-platform alias linked with corroborating facts",
        )
    return ResolutionDecision(
        state=ResolutionState.APPLIED,
        action="merge_alias_publish_revision",
        matched_event_id=candidate.event_id,
        next_revision=candidate.revision + 1,
        merged_facts=merged,
        link_new_alias=True,
        candidate_event_ids=(candidate.event_id,),
        conflict_code=None,
        reason="cross-platform alias linked and arbitrated by authority tier",
    )


def compute_advisory_lock_key(namespace: str) -> int:
    """Compute deterministic signed 64-bit integer for `pg_advisory_xact_lock`."""
    digest = hashlib.sha256(namespace.encode("utf-8")).digest()[:8]
    return int.from_bytes(digest, byteorder="big", signed=True)


def compute_blocking_lock_namespace(facts: EventFacts) -> str:
    """Compute coarse blocking bucket so concurrent cross-source submissions serialize cleanly."""
    cities = sorted(_extract_location_cities(facts.location, facts.edition))
    locality = (
        cities[0] if cities else (normalize_place_token(facts.location, facts.edition) or "*")
    )
    eff_start = effective_start_date(facts)
    year = str(eff_start.year) if eff_start else "nodate"
    return f"paddock:resolve:{locality}:{year}"


def compute_request_sha256(payload: Mapping[str, Any]) -> str:
    """Compute canonical UTF-8 JSON SHA-256 digest of a submitted observation body."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def hash_producer_token(raw_token: str) -> str:
    """Compute lowercase SHA-256 hex digest of a producer bearer token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def format_rfc3339(dt: datetime) -> str:
    """Format aware datetime as RFC 3339 UTC string."""
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
