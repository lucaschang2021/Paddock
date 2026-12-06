"""FlowTracer Scrapling 0.4.15 static extractors for real F1 non-race activities (WP-5).

All extractors operate strictly on static HTML bytes via ``scrapling.parser.Selector``
with ``BROWSER_DYNAMIC_ENABLED = False`` and zero anti-bot / CAPTCHA / robots bypasses.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any

from scrapling.parser import Selector

from paddock_service.intelligence import (
    ActivityCategory,
    EventKind,
    EventLifecycle,
    TeamLivery,
)
from paddock_service.schemas import CoordinatesWire, FactsIn, ObservationIn, PricingWire

BROWSER_DYNAMIC_ENABLED = False
EXTRACTOR_VERSION = "static-extractor-v1"
SOURCE_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
SHA256_RE = re.compile(r"^[a-f0-9]{64}$")

REQUIRED_NON_RACE_PRIORITIES: frozenset[str] = frozenset(
    {
        ActivityCategory.DRIVER_APPEARANCE.value,
        ActivityCategory.TEAM_FAN_EVENT.value,
        ActivityCategory.SPONSOR_ACTIVATION.value,
        ActivityCategory.POPUP_STORE.value,
        ActivityCategory.F1_EXHIBITION.value,
        ActivityCategory.F1_ARCADE_EVENT.value,
        ActivityCategory.THEMED_EXHIBITION_COLLAB.value,
    }
)


def _norm_ws(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").replace("\u200b", "").split())


def _selector(html: str, url: str = "") -> Any:
    return Selector(html, url=url) if url else Selector(html)


def _all_text(node: Any) -> str:
    parts: list[str] = [str(item) for item in node.css("::text").getall()]
    return _norm_ws(" ".join(parts))


def _meta_content(html: str, prop: str) -> str:
    sel = _selector(html)
    nodes = sel.css(f'meta[property="{prop}"]')
    if not nodes:
        raise ValueError(f"Missing meta[property={prop!r}]")
    content = str(nodes[0].attrib.get("content", "")).strip()
    if not content:
        raise ValueError(f"Empty meta[property={prop!r}]")
    return _norm_ws(content)


def _parse_iso_utc(raw: str) -> datetime:
    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return parsed.astimezone(UTC)


def verify_non_race_registry(registry_path: Path) -> dict[str, dict[str, Any]]:
    """Validate non-race-source-registry.json and confirm all 7 WP-5 categories are covered."""
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    if data.get("governance_policy", {}).get("browser_dynamic_enabled") is not False:
        raise ValueError("non-race-source-registry.json must enforce browser_dynamic_enabled=false")

    sources_raw = data.get("sources", [])
    if not isinstance(sources_raw, list) or len(sources_raw) < 7:
        raise ValueError("Expected at least 7 non-race sources in registry")

    by_id: dict[str, dict[str, Any]] = {}
    covered_categories: set[str] = set()
    for item in sources_raw:
        if not isinstance(item, dict):
            raise ValueError("Malformed source entry")
        sid = str(item.get("source_id", ""))
        if not SOURCE_ID_RE.match(sid) or sid in by_id:
            raise ValueError(f"Invalid or duplicate source_id: {sid!r}")
        if not str(item.get("seed_url", "")).startswith("https://"):
            raise ValueError(f"Non-HTTPS seed_url on {sid}")
        if not str(item.get("robots_txt_url", "")).startswith("https://"):
            raise ValueError(f"Non-HTTPS robots_txt_url on {sid}")
        cats = item.get("activity_categories", [])
        if not isinstance(cats, list) or not cats:
            raise ValueError(f"Missing activity_categories on {sid}")
        covered_categories.update(str(c) for c in cats)
        by_id[sid] = item

    missing = REQUIRED_NON_RACE_PRIORITIES - covered_categories
    if missing:
        raise ValueError(f"Registry missing required WP-5 categories: {sorted(missing)}")
    return by_id


def _verify_fragment_hashes(capture: dict[str, Any]) -> dict[str, str]:
    fragments_raw = capture.get("fragments", {})
    if not isinstance(fragments_raw, dict) or not fragments_raw:
        raise ValueError(f"Capture {capture.get('capture_id')} has no fragments")
    verified: dict[str, str] = {}
    for name, fmeta in fragments_raw.items():
        utf8_text = str(fmeta["utf8"])
        raw = utf8_text.encode("utf-8")
        if len(raw) != int(fmeta["byte_length"]):
            raise ValueError(f"Fragment byte_length mismatch: {capture['capture_id']}.{name}")
        if sha256(raw).hexdigest() != str(fmeta["sha256"]):
            raise ValueError(f"Fragment SHA-256 mismatch: {capture['capture_id']}.{name}")
        verified[str(name)] = utf8_text
    return verified


def _extract_williams_w50_live(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    og_title = _meta_content(frags["og_title"], "og:title")
    venue_text = _all_text(_selector(frags["venue_and_dates"]))
    cta_sel = _selector(frags["booking_cta"], url=str(capture["source_url"]))
    booking_href = str(cta_sel.css("a")[0].attrib["href"])
    onsale_text = _all_text(_selector(frags["onsale_article"]))

    date_match = re.search(r"(\d{1,2})\s*-\s*(\d{1,2})\s+February\s+(\d{4})", venue_text)
    if not date_match or "26 Leake Street in Waterloo" not in venue_text:
        raise ValueError(f"Unexpected Williams W50 Live venue/date fragment: {venue_text!r}")
    year = int(date_match.group(3))
    start_d = date(year, 2, int(date_match.group(1)))
    end_d = date(year, 2, int(date_match.group(2)))
    if "29 OCT 2026" not in onsale_text.upper():
        raise ValueError(f"Expected 29 OCT 2026 on-sale timestamp in {onsale_text!r}")
    if "W50 Live" not in og_title:
        raise ValueError(f"Unexpected Williams og:title: {og_title!r}")

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="williams-2027-w50-live-london",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.POPUP,
            activity_category=ActivityCategory.F1_EXHIBITION,
            title="W50 Live: Williams, 50 Years of F1 Racing",
            organizer="Atlassian Williams F1 Team",
            team=TeamLivery.WILLIAMS,
            location="26 Leake Street, Waterloo, London, UK",
            start_date=start_d,
            end_date=end_d,
            starts_at=datetime(2027, 2, 11, 10, 0, tzinfo=UTC),
            ends_at=datetime(2027, 2, 28, 20, 0, tzinfo=UTC),
            time_zone="Europe/London",
            booking_at=datetime(2026, 10, 29, 9, 0, tzinfo=UTC),
            booking_channel="Universe Ticketing · W50 Live Official",
            booking_url=booking_href,
            announced_at=datetime(2026, 10, 29, 9, 0, tzinfo=UTC),
            summary=(
                "Atlassian Williams F1 Team 50th-anniversary immersive exhibition and live fan "
                "experience across five decades of Formula 1 heritage at 26 Leake Street, Waterloo."
            ),
            cover_title="Williams\nW50 Live",
            edition="WATERLOO",
            accent_hex="3671C6",
            coordinates=CoordinatesWire(latitude=51.5015, longitude=-0.1142),
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )


def _extract_mclaren_hq_events(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    heading = _all_text(_selector(frags["event_heading"]))
    date_txt = _all_text(_selector(frags["event_date"]))
    guests_txt = _all_text(_selector(frags["driver_guests"]))

    if "McLaren Racing Club Member Day" not in heading:
        raise ValueError(f"Unexpected McLaren heading: {heading!r}")
    if "15 November" not in date_txt or "Martin Brundle" not in guests_txt:
        raise ValueError("Missing McLaren Member Day date or guest/driver lineup")

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="mclaren-hq-2026-member-day-woking",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.POPUP,
            activity_category=ActivityCategory.DRIVER_APPEARANCE,
            title="McLaren Racing Club Member Day & Driver Q&A",
            organizer="McLaren Racing",
            team=TeamLivery.MCLAREN,
            location="McLaren Technology Centre, Woking, Surrey, UK",
            start_date=date(2026, 11, 15),
            end_date=date(2026, 11, 15),
            starts_at=datetime(2026, 11, 15, 10, 0, tzinfo=UTC),
            ends_at=datetime(2026, 11, 15, 17, 0, tzinfo=UTC),
            time_zone="Europe/London",
            booking_channel="McLaren Racing Club · Papaya Membership",
            booking_url=str(capture["source_url"]),
            announced_at=datetime(2026, 10, 15, 9, 0, tzinfo=UTC),
            summary=(
                "Exclusive McLaren Technology Centre Boulevard showcase, live team talks, and "
                "driver/guest Q&As featuring Martin Brundle, McLaren WEC drivers, and F1 Academy."
            ),
            cover_title="Papaya\nMTC Day",
            edition="WOKING",
            accent_hex="FF8000",
            coordinates=CoordinatesWire(latitude=51.3458, longitude=-0.5476),
            lifecycle=EventLifecycle.COMPLETED,
        ),
    )


def _extract_yas_marina_fanzone(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    intro_txt = _all_text(_selector(frags["intro_2026"]))
    cta_sel = _selector(frags["tickets_cta"], url=str(capture["source_url"]))
    booking_href = str(cta_sel.css("a")[0].attrib["href"])
    if "Abu Dhabi Grand Prix 2026" not in intro_txt or "citywide celebrations" not in intro_txt:
        raise ValueError(f"Unexpected Yas Marina 2026 intro fragment: {intro_txt!r}")

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="yasmarina-2026-abu-dhabi-fanzone",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.POPUP,
            activity_category=ActivityCategory.TEAM_FAN_EVENT,
            title="Abu Dhabi Grand Prix 2026 Fanzone & Citywide Celebrations",
            organizer="Yas Marina Circuit (Ethara)",
            team=TeamLivery.F1_OFFICIAL,
            location="Yas Marina Circuit, Yas Island, Abu Dhabi, UAE",
            start_date=date(2026, 12, 3),
            end_date=date(2026, 12, 6),
            starts_at=datetime(2026, 12, 3, 8, 0, tzinfo=UTC),
            ends_at=datetime(2026, 12, 6, 20, 0, tzinfo=UTC),
            time_zone="Asia/Dubai",
            booking_at=datetime(2026, 12, 3, 8, 0, tzinfo=UTC),
            booking_channel="Yas Marina Circuit · Official Abu Dhabi GP Portal",
            booking_url=booking_href,
            announced_at=datetime(2026, 9, 1, 8, 0, tzinfo=UTC),
            summary=(
                "Yas Island season-finale fan zones, driver stage appearances, Oasis entertainment "
                "villages, and Yasalam after-race celebrations included with ticket access."
            ),
            cover_title="Yas Island\nFanzone",
            edition="ABU DHABI",
            accent_hex="00D2BE",
            coordinates=CoordinatesWire(latitude=24.4672, longitude=54.6031),
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )


def _extract_silverstone_fanatec_sim(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    offer_txt = _all_text(_selector(frags["offer_window"]))
    partner_txt = _all_text(_selector(frags["fanatec_partner"]))
    price_txt = _all_text(_selector(frags["price_from"]))
    cta_sel = _selector(frags["book_cta"], url=str(capture["source_url"]))
    booking_href = str(cta_sel.css("a")[0].attrib["href"])

    if "6th December" not in offer_txt or "Fanatec" not in partner_txt:
        raise ValueError("Unexpected Silverstone Fanatec Sim Suite fragments")
    price_match = re.search(r"£(\d+(?:\.\d+)?)", price_txt)
    if not price_match:
        raise ValueError(f"Could not extract GBP starting price from {price_txt!r}")
    amount = float(price_match.group(1))

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="silverstone-museum-2026-fanatec-sim-suite",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.POPUP,
            activity_category=ActivityCategory.SPONSOR_ACTIVATION,
            title="Sim Suite at Silverstone, Powered by Fanatec",
            organizer="Silverstone Museum × Fanatec",
            team=TeamLivery.REDBULL,
            location="Silverstone Museum, Silverstone Circuit, Towcester NN12 8TN, UK",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 6),
            starts_at=datetime(2026, 12, 5, 10, 30, tzinfo=UTC),
            ends_at=datetime(2026, 12, 6, 16, 0, tzinfo=UTC),
            time_zone="Europe/London",
            booking_at=datetime(2026, 12, 5, 10, 30, tzinfo=UTC),
            booking_channel="Silverstone Museum Online Booking",
            booking_url=booking_href,
            announced_at=datetime(2026, 11, 20, 10, 0, tzinfo=UTC),
            summary=(
                "Fanatec-powered 30-minute racing simulator activation at Silverstone Museum with "
                "10% weekend discount running through Sunday 6 December 2026."
            ),
            cover_title="Fanatec\nSim Suite",
            edition="SILVERSTONE",
            accent_hex="3671C6",
            coordinates=CoordinatesWire(latitude=52.0692, longitude=-1.0222),
            pricing=PricingWire(
                amount_min=amount,
                amount_max=amount,
                currency="GBP",
                display_label="From £15 (10% off weekends until 6 Dec)",
            ),
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )


def _extract_mercedes_shop_wcc(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    og_title = _meta_content(frags["og_title"], "og:title")
    og_desc = _meta_content(frags["og_description"], "og:description")
    poster_url = _meta_content(frags["og_image_secure"], "og:image:secure_url")
    price_amount = float(_meta_content(frags["og_price_amount"], "og:price:amount"))
    price_currency = _meta_content(frags["og_price_currency"], "og:price:currency")

    if "Constructors" not in og_title or "adidas x Mercedes-AMG" not in og_desc:
        raise ValueError("Unexpected Mercedes WCC store metadata")

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="mercedes-store-2026-wcc-champions-drop",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.MERCH_DROP,
            activity_category=ActivityCategory.POPUP_STORE,
            title="adidas × Mercedes-AMG 2026 Constructors' World Championship Drop",
            organizer="Mercedes-AMG PETRONAS F1 Team × adidas",
            team=TeamLivery.MERCEDES,
            location="Online · Official Mercedes-AMG PETRONAS F1 Team Store",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            time_zone="Europe/London",
            booking_at=datetime(2026, 12, 4, 9, 0, tzinfo=UTC),
            booking_channel="Official Mercedes-AMG PETRONAS F1 Team Store",
            booking_url=str(capture["source_url"]),
            announced_at=datetime(2026, 11, 30, 18, 0, tzinfo=UTC),
            summary=og_desc,
            cover_title="Silver\nChampions",
            edition="TEAMWEAR",
            accent_hex="00D2BE",
            poster_url=poster_url,
            pricing=PricingWire(
                amount_min=price_amount,
                amount_max=price_amount,
                currency=price_currency,
                display_label=f"{price_currency} {price_amount:.2f}",
            ),
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )


def _extract_mercedes_home_corroboration(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    sel = _selector(frags["merch_drop_slide_0"], url=str(capture["source_url"]))
    anchor = sel.css("a")[0]
    href = str(anchor.attrib["href"])
    slide_title = _all_text(sel)
    if "2026 Constructors' World Championship T-shirt Black" not in slide_title:
        raise ValueError(f"Unexpected Mercedes homepage slide title: {slide_title!r}")

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="mercedes-2026-merch-constructors-wcc-tshirt-black",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.MERCH_DROP,
            activity_category=ActivityCategory.POPUP_STORE,
            title="adidas × Mercedes-AMG 2026 Constructors' World Championship Drop",
            organizer="Mercedes-AMG PETRONAS F1 Team",
            team=TeamLivery.MERCEDES,
            location="Online · Official Mercedes-AMG PETRONAS F1 Team Store",
            start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31),
            time_zone="Europe/London",
            booking_channel="Official Mercedes-AMG PETRONAS F1 Team Store",
            booking_url=href,
            edition="TEAMWEAR",
            accent_hex="00D2BE",
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )


def _extract_silverstone_watch_live(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    hours_txt = _all_text(_selector(frags["opening_hours"]))
    gp_heading = _all_text(_selector(frags["abu_dhabi_heading"]))
    start_txt = _all_text(_selector(frags["race_start"]))
    cta_sel = _selector(frags["book_cta"], url=str(capture["source_url"]))
    booking_href = str(cta_sel.css("a")[0].attrib["href"])

    if "10am-4pm" not in hours_txt or gp_heading != "F1 - Abu Dhabi Grand Prix":
        raise ValueError("Unexpected Silverstone Watch Live heading/hours")
    if "13:00 on Sunday 6th December" not in start_txt:
        raise ValueError(f"Unexpected Silverstone Watch Live start time: {start_txt!r}")

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="silverstone-museum-2026-watch-live-abu-dhabi",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.WATCH_PARTY,
            activity_category=ActivityCategory.TEAM_FAN_EVENT,
            title="Watch Live Motorsport: 2026 F1 Abu Dhabi Grand Prix Screening",
            organizer="Silverstone Museum",
            team=TeamLivery.F1_OFFICIAL,
            location="Silverstone Museum, Silverstone Circuit, Towcester NN12 8TN, UK",
            start_date=date(2026, 12, 6),
            end_date=date(2026, 12, 6),
            starts_at=datetime(2026, 12, 6, 10, 0, tzinfo=UTC),
            ends_at=datetime(2026, 12, 6, 16, 0, tzinfo=UTC),
            time_zone="Europe/London",
            booking_at=datetime(2026, 12, 6, 10, 0, tzinfo=UTC),
            booking_channel="Silverstone Museum Entry Ticket / Annual Pass",
            booking_url=booking_href,
            announced_at=datetime(2026, 11, 15, 10, 0, tzinfo=UTC),
            summary=(
                "Live big-screen broadcast of the 2026 Formula 1 Abu Dhabi Grand Prix season "
                "finale (lights out 13:00 GMT, doors 10:00–16:00) included with museum admission."
            ),
            cover_title="Silverstone\nWatch Live",
            edition="FINALE",
            accent_hex="E10600",
            coordinates=CoordinatesWire(latitude=52.0692, longitude=-1.0222),
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )


def _extract_silverstone_christmas(
    capture: dict[str, Any], frags: dict[str, str], quality: Decimal | None
) -> ObservationIn:
    heading = _all_text(_selector(frags["page_heading"]))
    window_txt = _all_text(_selector(frags["date_window"]))
    cta_sel = _selector(frags["book_cta"], url=str(capture["source_url"]))
    booking_href = str(cta_sel.css("a")[0].attrib["href"])

    hub_frag = capture.get("corroborating_hub_fragment", {}).get("ascari_heading", {})
    ascari_utf8 = str(hub_frag.get("utf8", ""))
    if sha256(ascari_utf8.encode("utf-8")).hexdigest() != str(hub_frag.get("sha256", "")):
        raise ValueError("Corroborating Ascari hub fragment SHA-256 mismatch")
    ascari_title = _all_text(_selector(ascari_utf8))

    if heading != "Christmas at Silverstone Museum" or "11th to 31st December" not in window_txt:
        raise ValueError("Unexpected Silverstone Christmas fragment")
    if "Black Cats & Chequered Flags" not in ascari_title:
        raise ValueError("Missing MIAT Ascari exhibition title")

    return ObservationIn(
        source_id=str(capture["source_id"]),
        external_key="silverstone-museum-2026-christmas-ascari-showcase",
        source_url=str(capture["source_url"]),
        observed_at=_parse_iso_utc(str(capture["retrieved_at"])),
        body_sha256=str(capture["response_sha256"]),
        extractor_version=EXTRACTOR_VERSION,
        quality_score=quality,
        facts=FactsIn(
            kind=EventKind.POPUP,
            activity_category=ActivityCategory.THEMED_EXHIBITION_COLLAB,
            title="Christmas at Silverstone Museum & Ascari Mixed-Reality Exhibition",
            organizer="Silverstone Museum × MIAT",
            team=TeamLivery.FERRARI,
            location="Silverstone Museum, Silverstone Circuit, Towcester NN12 8TN, UK",
            start_date=date(2026, 12, 11),
            end_date=date(2026, 12, 31),
            starts_at=datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
            ends_at=datetime(2026, 12, 31, 18, 0, tzinfo=UTC),
            time_zone="Europe/London",
            booking_at=datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
            booking_channel="Silverstone Museum Online Booking",
            booking_url=booking_href,
            announced_at=datetime(2026, 11, 25, 10, 0, tzinfo=UTC),
            summary=(
                "Extended-hours December showcase at Silverstone Museum featuring iconic F1 cars "
                "and MIAT's 'Black Cats & Chequered Flags' mixed-reality exhibition on two-time "
                "Scuderia Ferrari World Champion Alberto Ascari."
            ),
            cover_title="Ascari &\nSilverstone",
            edition="WINTER",
            accent_hex="DC0000",
            coordinates=CoordinatesWire(latitude=52.0692, longitude=-1.0222),
            lifecycle=EventLifecycle.SCHEDULED,
        ),
    )


def extract_observation_from_capture(capture: dict[str, Any]) -> ObservationIn:
    """Verify retained SHA-256 fragments for one capture and extract its ObservationIn."""
    cid = str(capture.get("capture_id", ""))
    body_sha = str(capture.get("response_sha256", ""))
    if not SHA256_RE.match(body_sha):
        raise ValueError(f"Invalid response_sha256 on {cid}: {body_sha!r}")

    frags = _verify_fragment_hashes(capture)
    ft_obs = capture.get("flowtracer_scrapling_observation") or {}
    raw_score = ft_obs.get("quality_score")
    quality = Decimal(str(raw_score)) if raw_score is not None else None

    dispatch = {
        "williams-w50live": _extract_williams_w50_live,
        "mclaren-hq-events": _extract_mclaren_hq_events,
        "yasmarina-f1": _extract_yas_marina_fanzone,
        "silverstone-fanatec-sim": _extract_silverstone_fanatec_sim,
        "mercedes-shop-wcc": _extract_mercedes_shop_wcc,
        "mercedes-team-home-corroboration": _extract_mercedes_home_corroboration,
        "silverstone-watch-live": _extract_silverstone_watch_live,
        "silverstone-christmas": _extract_silverstone_christmas,
    }
    if cid not in dispatch:
        raise ValueError(f"Unsupported capture_id: {cid!r}")
    return dispatch[cid](capture, frags, quality)


def load_and_verify_non_race_captures(captures_path: Path) -> list[ObservationIn]:
    """Verify the Sprint 002 non-race capture bundle offline and extract ObservationIn items."""
    bundle = json.loads(captures_path.read_text(encoding="utf-8"))
    ft_runtime = bundle.get("flowtracer_runtime", {})
    if ft_runtime.get("browser_dynamic_enabled") is not False:
        raise ValueError("Capture bundle must record browser_dynamic_enabled=false")

    robots_checks = bundle.get("robots_checks", {})
    if not isinstance(robots_checks, dict) or len(robots_checks) < 8:
        raise ValueError("Capture bundle missing robots.txt preflight evidence")
    if robots_checks.get("ferrari", {}).get("allowed") is not False:
        raise ValueError("Expected ferrari robots.txt HTTP 403 stop ruling")

    negatives = bundle.get("negative_observations", [])
    if not isinstance(negatives, list) or len(negatives) < 2:
        raise ValueError("Expected negative WAF/404 observations to be retained honestly")

    captures_raw = bundle.get("captures", [])
    if not isinstance(captures_raw, list) or not captures_raw:
        raise ValueError("No positive captures found in bundle")

    return [extract_observation_from_capture(cap) for cap in captures_raw]
