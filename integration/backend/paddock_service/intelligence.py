"""Deterministic 4-stage entity resolution, 5-tier authority, and lifecycle intelligence."""

from __future__ import annotations

import hashlib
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

SOURCE_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
HEX_COLOR_RE = re.compile(r"^[0-9A-Fa-f]{6}$")
ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
IANA_TZ_RE = re.compile(r"^[A-Za-z0-9_+.-]+(?:/[A-Za-z0-9_+.-]+)*$")
SLUG_CLEAN_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")
ASCII_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")

REVIEWED_FEEDS = frozenset({"muse-instagram-cloud", "muse-official-cloud"})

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


def validate_https_url(
    url: str,
    *,
    allowed_hosts: Sequence[str] | None = None,
    field_name: str = "url",
) -> None:
    """Validate strict https:// URL and optional host allowlist."""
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
        if host not in permitted:
            raise PaddockDomainError(
                f"source_url host '{host}' is outside source allowed_hosts",
                code="disallowed_source_host",
            )


def booking_entry(
    lifecycle: str, status: str, url: str | None, announcement: str | None
) -> str | None:
    """Only an independent public ticket destination can authorize an action."""
    if lifecycle != "scheduled" or status not in {"open", "reopened", "waitlist"} or not url:
        return None
    try:
        validate_https_url(url)
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.port not in (None, 443) or len(host) > 253:
            return None
        if announcement:
            source = urlsplit(announcement)
            if (
                source.scheme == parts.scheme
                and source.hostname == host
                and source.port in (None, 443)
                and (source.path or "/") == (parts.path or "/")
                and source.query == parts.query
            ):
                return None
    except ValueError:
        return None
    labels = host.split(".")
    if len(labels) < 2 or not re.fullmatch(r"[a-z]{2,}|xn--[a-z0-9-]+", labels[-1]):
        return None
    if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x) for x in labels):
        return None
    blocked = (
        "local", "localhost", "internal", "instagram.com", "xiaohongshu.com",
        "xhslink.com", "douyin.com", "threads.net", "threads.com",
    )
    if any(host == suffix or host.endswith("." + suffix) for suffix in blocked):
        return None
    return url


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


def normalize_place_token(location: str | None, edition: str | None = None) -> str | None:
    """Extract primary normalized locality token."""
    if edition and edition.strip():
        ed = SLUG_CLEAN_RE.sub("-", edition.strip().casefold()).strip("-")
        if ed:
            return ed
    if not location or not location.strip():
        return None
    segments = [
        SLUG_CLEAN_RE.sub("-", seg.strip().casefold()).strip("-")
        for seg in re.split(r"[,/|\u00b7]", location)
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
        norm = ASCII_SLUG_CLEAN_RE.sub("-", raw.casefold()).strip("-")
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
            le = SLUG_CLEAN_RE.sub("-", left.edition.casefold()).strip("-")
            re_ed = SLUG_CLEAN_RE.sub("-", right.edition.casefold()).strip("-")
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
    combined = " ".join(chunks).casefold()
    words = [w for w in SLUG_CLEAN_RE.sub(" ", combined).split() if len(w) >= 2]
    cities = _extract_location_cities(facts.location, facts.edition)
    city_words = {part for c in cities for part in c.split("-")}
    return {w for w in words if w not in STOP_SUBJECT_WORDS and w not in city_words}


def effective_authority_rank(
    tier: AuthorityTier,
    kind: EventKind,
    activity_category: ActivityCategory = ActivityCategory.OTHER,
) -> int:
    """Return domain-specific precedence rank (1 = highest authority, 5 = lowest)."""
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


def _dates_overlap(left: EventFacts, right: EventFacts) -> bool:
    if left.start_date is None or right.start_date is None:
        return left.edition is not None and left.edition == right.edition
    left_end = left.end_date or left.start_date
    right_end = right.end_date or right.start_date
    return left.start_date <= right_end and right.start_date <= left_end


def _dates_compatible(left: EventFacts, right: EventFacts, *, max_date_gap_days: int) -> bool:
    if _dates_overlap(left, right):
        return True
    if left.start_date is None or right.start_date is None:
        return False
    left_end = left.end_date or left.start_date
    right_end = right.end_date or right.start_date
    gap = min(abs((left.start_date - right_end).days), abs((right.start_date - left_end).days))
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
) -> EventFacts:
    """Arbitrate canonical fields between existing revision and incoming observation."""
    if same_alias:
        # Same publisher updating its own alias: incoming non-null values win, lifecycle updates,
        # and explicit postponement without replacement dates clears stale occurrence instants.
        next_starts_at = None if clear_occurrence_times else incoming.starts_at
        next_ends_at = None if clear_occurrence_times else incoming.ends_at
        next_booking_at = None if clear_occurrence_times else incoming.booking_at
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
    in_rank = effective_authority_rank(incoming_tier, existing.kind, existing.activity_category)
    ex_rank = effective_authority_rank(existing_tier, existing.kind, existing.activity_category)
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
    if incoming.start_date and existing.start_date and incoming.start_date != existing.start_date:
        return True
    return bool(incoming.end_date and existing.end_date and incoming.end_date != existing.end_date)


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
            source_tier, observed_at, facts, hit,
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

        return _resolve_cross_platform_candidate(source_tier, facts, candidate)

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
        source_tier, existing.facts.kind, existing.facts.activity_category
    )
    ex_rank = effective_authority_rank(
        existing.primary_tier, existing.facts.kind, existing.facts.activity_category
    )
    if in_rank > ex_rank and _core_schedule_contradicts(incoming, existing.facts):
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

    if not subject_overlap and not same_specific_category and not same_race_weekend:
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

    in_rank = effective_authority_rank(source_tier, ex.kind, ex.activity_category)
    ex_rank = effective_authority_rank(candidate.primary_tier, ex.kind, ex.activity_category)

    # Lower-authority or equal-authority schedule contradiction -> needs_review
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
    year = str(facts.start_date.year) if facts.start_date else "nodate"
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
