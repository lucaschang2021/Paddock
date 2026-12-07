"""Structured Instagram social post parser for Paddock WP-4 (9+ fields + booking_status)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from acquirers.instagram.account_registry import InstagramAccountRegistry
from acquirers.instagram.base import InstagramPost, assert_allowed_platform_url
from paddock_service.intelligence import ActivityCategory, EventKind, EventLifecycle, TeamLivery

MONTH_MAP: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

TZ_ABBREV_TO_IANA: dict[str, str] = {
    "UTC": "UTC",
    "GMT": "Europe/London",
    "BST": "Europe/London",
    "CET": "Europe/Paris",
    "CEST": "Europe/Paris",
    "EST": "America/New_York",
    "EDT": "America/New_York",
    "PST": "America/Los_Angeles",
    "PDT": "America/Los_Angeles",
    "CST": "America/Chicago",
    "JST": "Asia/Tokyo",
    "SGT": "Asia/Singapore",
    "GST": "Asia/Dubai",
    "AEDT": "Australia/Melbourne",
    "AEST": "Australia/Melbourne",
}

KNOWN_REGIONS: tuple[tuple[str, str, str], ...] = (
    ("london", "London, UK", "Europe/London"),
    ("waterloo", "London, UK", "Europe/London"),
    ("silverstone", "Silverstone, UK", "Europe/London"),
    ("birmingham", "Birmingham, UK", "Europe/London"),
    ("woking", "Woking, UK", "Europe/London"),
    ("goodwood", "West Sussex, UK", "Europe/London"),
    ("las vegas", "Las Vegas, NV, USA", "America/Los_Angeles"),
    ("miami", "Miami, FL, USA", "America/New_York"),
    ("austin", "Austin, TX, USA", "America/Chicago"),
    ("new york", "New York, NY, USA", "America/New_York"),
    ("boston", "Boston, MA, USA", "America/New_York"),
    ("washington", "Washington, DC, USA", "America/New_York"),
    ("denver", "Denver, CO, USA", "America/Denver"),
    ("philadelphia", "Philadelphia, PA, USA", "America/New_York"),
    ("los angeles", "Los Angeles, CA, USA", "America/Los_Angeles"),
    ("tokyo", "Tokyo, Japan", "Asia/Tokyo"),
    ("suzuka", "Suzuka, Japan", "Asia/Tokyo"),
    ("shanghai", "Shanghai, China", "Asia/Shanghai"),
    ("singapore", "Singapore", "Asia/Singapore"),
    ("marina bay", "Marina Bay, Singapore", "Asia/Singapore"),
    ("abu dhabi", "Abu Dhabi, UAE", "Asia/Dubai"),
    ("yas island", "Abu Dhabi, UAE", "Asia/Dubai"),
    ("yas marina", "Abu Dhabi, UAE", "Asia/Dubai"),
    ("dubai", "Dubai, UAE", "Asia/Dubai"),
    ("melbourne", "Melbourne, Australia", "Australia/Melbourne"),
    ("monaco", "Monte Carlo, Monaco", "Europe/Monaco"),
    ("milan", "Milan, Italy", "Europe/Rome"),
    ("monza", "Monza, Italy", "Europe/Rome"),
    ("maranello", "Maranello, Italy", "Europe/Rome"),
    ("madrid", "Madrid, Spain", "Europe/Madrid"),
    ("barcelona", "Barcelona, Spain", "Europe/Madrid"),
    ("amsterdam", "Amsterdam, Netherlands", "Europe/Amsterdam"),
    ("oberhausen", "Oberhausen, Germany", "Europe/Berlin"),
    ("buenos aires", "Buenos Aires, Argentina", "America/Argentina/Buenos_Aires"),
    ("montreal", "Montreal, Canada", "America/Toronto"),
    ("mexico city", "Mexico City, Mexico", "America/Mexico_City"),
    ("sao paulo", "São Paulo, Brazil", "America/Sao_Paulo"),
)

# 2025/2026 F1 Grid Roster NER (Canonical name -> search aliases)
F1_DRIVER_ROSTER_2025_2026: dict[str, tuple[str, ...]] = {
    "Max Verstappen": ("max verstappen", "verstappen"),
    "Liam Lawson": ("liam lawson",),
    "Yuki Tsunoda": ("yuki tsunoda", "tsunoda"),
    "Isack Hadjar": ("isack hadjar", "hadjar"),
    "Charles Leclerc": ("charles leclerc", "leclerc"),
    "Lewis Hamilton": ("lewis hamilton", "hamilton"),
    "Lando Norris": ("lando norris", "norris"),
    "Oscar Piastri": ("oscar piastri", "piastri"),
    "George Russell": ("george russell",),
    "Kimi Antonelli": ("kimi antonelli", "andrea kimi antonelli", "antonelli"),
    "Fernando Alonso": ("fernando alonso", "alonso"),
    "Lance Stroll": ("lance stroll", "stroll"),
    "Pierre Gasly": ("pierre gasly", "gasly"),
    "Jack Doohan": ("jack doohan", "doohan"),
    "Franco Colapinto": ("franco colapinto", "colapinto"),
    "Alexander Albon": ("alexander albon", "alex albon", "albon"),
    "Carlos Sainz": ("carlos sainz", "sainz"),
    "Nico Hulkenberg": ("nico hulkenberg", "nico hülkenberg", "hulkenberg", "hülkenberg"),
    "Gabriel Bortoleto": ("gabriel bortoleto", "bortoleto"),
    "Esteban Ocon": ("esteban ocon", "ocon"),
    "Oliver Bearman": ("oliver bearman", "ollie bearman", "bearman"),
    "Valtteri Bottas": ("valtteri bottas", "bottas"),
    "Sergio Perez": ("sergio perez", "sergio pérez", "checo perez"),
    "Arvid Lindblad": ("arvid lindblad", "lindblad"),
}

URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")

BOOKING_DOMAIN_MARKERS: tuple[str, ...] = (
    "eventbrite.",
    "feverup.",
    "universe.com",
    "ticketmaster.",
    "dice.fm",
    "seetickets.",
    "f1arcade.com",
    "f1exhibition.com",
    "f1experiences.com",
    "visit.",
    "tickets.",
    "book.",
    "shop.",
)

VENUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|\n|\|)\s*(?:Venue|Location|Where)\s*:\s*([^\n|]+)", re.IGNORECASE),
    re.compile(
        r"\bat\s+([A-Z][A-Za-z0-9&'’.\- ]{2,60}"
        r"(?:Street|Road|Ave|Avenue|Plaza|Museum|Circuit|Store|Flagship|"
        r"Boutique|Arcade|Centre|Center|Park|Hall|House|Square))"
    ),
)

ORGANIZER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:^|\n|\|)\s*(?:Organizer|Organiser|Hosted by|Presented by)\s*:\s*([^\n|]+)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:presented|hosted)\s+by\s+([A-Z][A-Za-z0-9&×'’.\- ]{2,60}?)(?:[.,;\n]|$)",
        re.IGNORECASE,
    ),
)

DAY_MONTH_RANGE_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(?:-|–|to)\s*(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{4})\b",
    re.IGNORECASE,
)

MONTH_DAY_RANGE_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?\s*(?:-|–|to)\s*(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)

SINGLE_DAY_MONTH_YEAR_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{4})\b",
    re.IGNORECASE,
)

SINGLE_MONTH_DAY_YEAR_RE = re.compile(
    r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)

ISO_DATE_RE = re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b")

TIME_WINDOW_RE = re.compile(
    r"\b(\d{1,2}):(\d{2})\s*(?:(?:-|–|to)\s*(\d{1,2}):(\d{2}))?\s*"
    r"(UTC|GMT|BST|CET|CEST|EST|EDT|PST|PDT|CST|JST|SGT|GST|AEDT|AEST)?\b",
    re.IGNORECASE,
)


class BookingStatus(StrEnum):
    UNKNOWN = "unknown"
    ANNOUNCED = "announced"
    OPEN = "open"
    WAITLIST = "waitlist"
    SOLD_OUT = "sold_out"
    REOPENED = "reopened"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class DateWindowResult:
    start_date: date | None = None
    end_date: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    time_zone: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedSocialEvent:
    """Structured fields extracted from an Instagram post."""

    post_id: str
    account_handle: str
    title: str | None
    activity_category: ActivityCategory
    kind: EventKind
    organizer: str | None
    team: TeamLivery | None
    region: str | None
    venue: str | None
    location: str | None
    start_date: date | None
    end_date: date | None
    starts_at: datetime | None
    ends_at: datetime | None
    time_zone: str | None
    drivers: tuple[str, ...]
    official_announcement_url: str
    booking_url: str | None
    booking_channel: str | None
    booking_status: BookingStatus
    lifecycle: EventLifecycle
    poster_url: str | None
    summary: str | None


def norm_ws(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").replace("\u200b", "").split())


def extract_drivers(text: str) -> tuple[str, ...]:
    """Extract canonical 2025/2026 F1 grid drivers mentioned in text."""
    lowered = f" {text.lower()} "
    found: list[str] = []
    for canonical, aliases in F1_DRIVER_ROSTER_2025_2026.items():
        for alias in aliases:
            if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", lowered):
                found.append(canonical)
                break
    return tuple(found)


def detect_booking_status(text: str) -> BookingStatus:
    """Classify booking availability separately from event lifecycle."""
    lowered = text.lower()
    if any(
        phrase in lowered
        for phrase in (
            "reopened",
            "re-opened",
            "back in stock",
            "extra tickets released",
            "more slots released",
            "additional tickets available",
        )
    ):
        return BookingStatus.REOPENED
    if any(
        phrase in lowered
        for phrase in ("sold out", "sold-out", "fully booked", "at capacity", "all tickets claimed")
    ):
        return BookingStatus.SOLD_OUT
    if any(
        phrase in lowered
        for phrase in ("waitlist", "wait-list", "waiting list", "register interest")
    ):
        return BookingStatus.WAITLIST
    if any(
        phrase in lowered
        for phrase in ("booking closed", "registration closed", "sales ended", "entries closed")
    ):
        return BookingStatus.CLOSED
    if any(
        phrase in lowered
        for phrase in (
            "tickets on sale now",
            "on sale now",
            "book now",
            "rsvp now",
            "rsvp open",
            "get tickets",
            "available now",
            "tickets available",
            "register now",
            "link in bio to book",
        )
    ):
        return BookingStatus.OPEN
    if any(
        phrase in lowered
        for phrase in (
            "tickets go on sale",
            "on sale from",
            "coming soon",
            "presale",
            "pre-sale",
            "drops on",
            "announced",
        )
    ):
        return BookingStatus.ANNOUNCED
    return BookingStatus.UNKNOWN


def detect_event_lifecycle(text: str) -> EventLifecycle:
    """Classify event occurrence lifecycle (never inferred from booking_status)."""
    lowered = text.lower()
    if any(w in lowered for w in ("cancelled", "canceled", "called off")):
        return EventLifecycle.CANCELLED
    if any(w in lowered for w in ("postponed", "rescheduled to")):
        return EventLifecycle.POSTPONED
    if any(w in lowered for w in ("thank you for joining", "wrapped up", "recap from")):
        return EventLifecycle.COMPLETED
    return EventLifecycle.SCHEDULED


def classify_activity(
    text: str, *, handle: str | None = None
) -> tuple[EventKind, ActivityCategory]:
    """Classify non-race F1 activity into (EventKind, ActivityCategory)."""
    lowered = f"{text} {handle or ''}".lower()
    if "f1 arcade" in lowered or "f1arcade" in lowered:
        if "watch party" in lowered or "screening" in lowered or "grand prix" in lowered:
            return EventKind.WATCH_PARTY, ActivityCategory.F1_ARCADE_EVENT
        return EventKind.POPUP, ActivityCategory.F1_ARCADE_EVENT
    if "f1 exhibition" in lowered or "f1exhibition" in lowered or "w50 live" in lowered:
        return EventKind.POPUP, ActivityCategory.F1_EXHIBITION
    if any(
        w in lowered
        for w in ("driver appearance", "meet and greet", "meet & greet", "q&a", "signing session")
    ):
        return EventKind.POPUP, ActivityCategory.DRIVER_APPEARANCE
    if any(w in lowered for w in ("watch party", "screening", "live broadcast")):
        return EventKind.WATCH_PARTY, ActivityCategory.TEAM_FAN_EVENT
    if any(
        w in lowered
        for w in (
            "capsule",
            "collection drop",
            "merch drop",
            "limited edition",
            "pop-up store",
            "popup store",
            "pop up store",
        )
    ):
        return EventKind.MERCH_DROP, ActivityCategory.POPUP_STORE
    if any(
        w in lowered
        for w in ("museum", "exhibition", "heritage", "showcase", "collab", "collaboration")
    ):
        return EventKind.POPUP, ActivityCategory.THEMED_EXHIBITION_COLLAB
    if any(w in lowered for w in ("fanzone", "fan zone", "fan festival", "fan event")):
        return EventKind.POPUP, ActivityCategory.TEAM_FAN_EVENT
    if any(
        w in lowered
        for w in (
            "pop-up",
            "popup",
            "pop up",
            "activation",
            "sim suite",
            "experience",
            "lounge",
        )
    ):
        return EventKind.POPUP, ActivityCategory.SPONSOR_ACTIVATION
    return EventKind.OTHER, ActivityCategory.OTHER


def extract_location_and_region(
    text: str, explicit_location: str | None
) -> tuple[str | None, str | None]:
    """Extract (venue, region) strictly from text/location metadata without fabricating."""
    venue: str | None = None
    region: str | None = None

    if explicit_location and explicit_location.strip():
        venue = norm_ws(explicit_location)

    if venue is None:
        for pat in VENUE_PATTERNS:
            m = pat.search(text)
            if m:
                candidate = norm_ws(m.group(1)).strip(".,;:-")
                if candidate:
                    venue = candidate
                    break

    search_blob = f"{explicit_location or ''} {text}".lower()
    for marker, canonical_region, _ in KNOWN_REGIONS:
        if marker in search_blob:
            region = canonical_region
            break

    return venue, region


def infer_timezone_from_text(text: str) -> str | None:
    search_blob = text.lower()
    for marker, _, tz_name in KNOWN_REGIONS:
        if marker in search_blob:
            return tz_name
    return None


def extract_date_window(text: str) -> DateWindowResult:
    """Parse explicit date/time ranges without inventing missing dates."""
    start_d: date | None = None
    end_d: date | None = None

    m1 = DAY_MONTH_RANGE_RE.search(text)
    if m1:
        d1, d2, mon_s, yr_s = m1.groups()
        mon = MONTH_MAP[mon_s.lower()]
        yr = int(yr_s)
        try:
            start_d = date(yr, mon, int(d1))
            end_d = date(yr, mon, int(d2))
        except ValueError:
            start_d = end_d = None
    else:
        m2 = MONTH_DAY_RANGE_RE.search(text)
        if m2:
            mon_s, d1, d2, yr_s = m2.groups()
            mon = MONTH_MAP[mon_s.lower()]
            yr = int(yr_s)
            try:
                start_d = date(yr, mon, int(d1))
                end_d = date(yr, mon, int(d2))
            except ValueError:
                start_d = end_d = None
        else:
            m3 = SINGLE_DAY_MONTH_YEAR_RE.search(text)
            if m3:
                d1, mon_s, yr_s = m3.groups()
                try:
                    start_d = date(int(yr_s), MONTH_MAP[mon_s.lower()], int(d1))
                    end_d = start_d
                except ValueError:
                    start_d = end_d = None
            else:
                m4 = SINGLE_MONTH_DAY_YEAR_RE.search(text)
                if m4:
                    mon_s, d1, yr_s = m4.groups()
                    try:
                        start_d = date(int(yr_s), MONTH_MAP[mon_s.lower()], int(d1))
                        end_d = start_d
                    except ValueError:
                        start_d = end_d = None
                else:
                    iso_matches = ISO_DATE_RE.findall(text)
                    if iso_matches:
                        parsed_dates = []
                        for y_s, m_s, d_s in iso_matches:
                            try:
                                parsed_dates.append(date(int(y_s), int(m_s), int(d_s)))
                            except ValueError:
                                continue
                        if parsed_dates:
                            start_d = parsed_dates[0]
                            end_d = parsed_dates[-1] if parsed_dates[-1] >= start_d else start_d

    if start_d is None:
        return DateWindowResult()

    tz_name = infer_timezone_from_text(text)
    starts_at: datetime | None = None
    ends_at: datetime | None = None

    tm = TIME_WINDOW_RE.search(text)
    if tm:
        sh, sm, eh, em, tz_abbr = tm.groups()
        if tz_abbr and tz_abbr.upper() in TZ_ABBREV_TO_IANA:
            tz_name = TZ_ABBREV_TO_IANA[tz_abbr.upper()]
        zone = ZoneInfo(tz_name) if tz_name else UTC
        try:
            starts_at = datetime(
                start_d.year, start_d.month, start_d.day, int(sh), int(sm), tzinfo=zone
            ).astimezone(UTC)
            if eh is not None and em is not None and end_d is not None:
                ends_at = datetime(
                    end_d.year, end_d.month, end_d.day, int(eh), int(em), tzinfo=zone
                ).astimezone(UTC)
        except ValueError:
            starts_at = ends_at = None

    return DateWindowResult(
        start_date=start_d,
        end_date=end_d or start_d,
        starts_at=starts_at,
        ends_at=ends_at,
        time_zone=tz_name,
    )


def extract_booking_link(text: str) -> tuple[str | None, str | None]:
    """Find booking URL & booking channel from caption text (returns (None, None) if absent)."""
    for raw_url in URL_RE.findall(text):
        cleaned = raw_url.rstrip(".,;:!?")
        assert_allowed_platform_url(cleaned)
        lowered = cleaned.lower()
        host = (urlsplit(cleaned).hostname or "").lower()
        is_booking = any(m in lowered for m in BOOKING_DOMAIN_MARKERS) or any(
            kw in text.lower() for kw in ("book", "ticket", "rsvp", "register", "shop")
        )
        if is_booking:
            return cleaned, host or None
    return None, None


def infer_team_livery(text: str, handle: str | None = None) -> TeamLivery | None:
    """Infer TeamLivery only when explicitly supported; independent organizers return None."""
    blob = f"{text} {handle or ''}".lower()
    mapping: tuple[tuple[TeamLivery, tuple[str, ...]], ...] = (
        (TeamLivery.MERCEDES, ("mercedes-amg", "mercedesamgf1", "petronas f1")),
        (TeamLivery.FERRARI, ("scuderia ferrari", "ferrari")),
        (TeamLivery.MCLAREN, ("mclaren", "papaya")),
        (TeamLivery.REDBULL, ("red bull racing", "redbullracing", "oracle red bull")),
        (TeamLivery.ASTON_MARTIN, ("aston martin aramco", "astonmartinf1")),
        (TeamLivery.ALPINE, ("bwt alpine", "alpinef1")),
        (TeamLivery.WILLIAMS, ("williams racing", "williamsf1", "w50 live")),
        (TeamLivery.RB, ("visa cash app rb", "racing bulls")),
        (TeamLivery.HAAS, ("haas f1", "haasf1team")),
        (TeamLivery.AUDI, ("audi f1", "audif1")),
        (TeamLivery.CADILLAC, ("cadillac f1", "cadillacf1")),
    )
    for team, markers in mapping:
        if any(m in blob for m in markers):
            return team
    return None


class SocialPostParser:
    """Extracts 9+ WP-4 structured event fields from InstagramPost caption + metadata."""

    def __init__(self, registry: InstagramAccountRegistry | None = None) -> None:
        self._registry = registry if registry is not None else InstagramAccountRegistry()

    def _extract_title(self, caption: str) -> str | None:
        for line in caption.splitlines():
            cleaned = norm_ws(line)
            if not cleaned:
                continue
            # Strip leading/trailing hashtags for headline clarity
            without_tags = norm_ws(re.sub(r"(?:^|\s)#[A-Za-z0-9_]+", "", cleaned))
            if len(without_tags) >= 4:
                return without_tags[:160]
        return None

    def _extract_organizer(self, caption: str, handle: str) -> str | None:
        for pat in ORGANIZER_PATTERNS:
            m = pat.search(caption)
            if m:
                org = norm_ws(m.group(1)).strip(".,;:-")
                if org:
                    return org
        reg_entry = self._registry.get(handle)
        if reg_entry is not None:
            return reg_entry.display_name
        return None

    def parse(self, post: InstagramPost) -> ParsedSocialEvent:
        """Parse an InstagramPost into structured WP-4 fields without fabricating unknowns."""
        caption = post.caption or ""
        title = self._extract_title(caption)
        kind, category = classify_activity(caption, handle=post.account_handle)
        organizer = self._extract_organizer(caption, post.account_handle)
        venue, region = extract_location_and_region(caption, post.location_name)
        location = (
            f"{venue}, {region}"
            if venue and region and region.lower() not in venue.lower()
            else (venue or region)
        )
        dw = extract_date_window(caption)
        drivers = extract_drivers(caption)
        booking_url, booking_channel = extract_booking_link(caption)
        booking_status = detect_booking_status(caption)
        lifecycle = detect_event_lifecycle(caption)
        team = infer_team_livery(caption, post.account_handle)
        poster_url = post.media_urls[0] if post.media_urls else None

        return ParsedSocialEvent(
            post_id=post.post_id,
            account_handle=post.account_handle,
            title=title,
            activity_category=category,
            kind=kind,
            organizer=organizer,
            team=team,
            region=region,
            venue=venue,
            location=location,
            start_date=dw.start_date,
            end_date=dw.end_date,
            starts_at=dw.starts_at,
            ends_at=dw.ends_at,
            time_zone=dw.time_zone,
            drivers=drivers,
            official_announcement_url=post.permalink,
            booking_url=booking_url,
            booking_channel=booking_channel,
            booking_status=booking_status,
            lifecycle=lifecycle,
            poster_url=poster_url,
            summary=norm_ws(caption)[:500] if caption.strip() else None,
        )
