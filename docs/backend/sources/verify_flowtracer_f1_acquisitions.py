"""Offline deterministic replay verifier for Paddock Sprint 001 F1 source acquisitions.

Runs completely offline inside the sandbox with zero network I/O using:
  PYTHONPATH=D:\\FlowTracer\\backend D:\\FlowTracer-wt\\backend\\backend\\.venv\\Scripts\\python.exe \\
      D:\\Paddock\\docs\\backend\\sources\\verify_flowtracer_f1_acquisitions.py
"""
from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit

import scrapling
from scrapling.parser import Selector

from app.adapters.acquisition.static_scrapling import observe_html
from app.models.entities import AcquisitionMode, SourceFamily, SourceType
from app.services.acquisition_policy import DEFAULT_OPERATOR_SITE_POLICY
from app.services.acquisition_router import BROWSER_DYNAMIC_ENABLED, select_candidates
from app.services.acquisition_types import CollectionError, FetchResponse
from app.services.extraction_quality import quality_bucket, quality_score

HERE = Path(__file__).resolve().parent
REGISTRY_PATH = HERE / "source-registry.json"
CAPTURES_PATH = HERE / "antigravity-f1-captures.json"
BASELINE_FIA_PATH = HERE / "fia-2026-abu-dhabi.json"

SOURCE_ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,63}$")
HEX64_RE = re.compile(r"^[a-f0-9]{64}$")
VALID_KINDS = {"race_weekend", "popup", "merch_drop", "watch_party", "other"}
VALID_SOURCE_TYPES = {"url", "rss", "api"}
VALID_REC_MODES = {"native_static", "official_json_api", "wp3_dynamic_candidate"}
VALID_DISCOVERY_MODES = {"single_page", "same_path", "same_domain", "approved_domains"}

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

FIA_GRAND_PRIX_TITLES = {
    "China": "Chinese Grand Prix",
    "Italy": "Italian Grand Prix",
    "Abu Dhabi": "Abu Dhabi Grand Prix",
}

JOLPICA_TZ_BY_CIRCUIT = {
    "shanghai": ("f1-2026-china", "Asia/Shanghai", "completed", "Shanghai International Circuit, Shanghai, China"),
    "monza": ("f1-2026-italy", "Europe/Rome", "completed", "Autodromo Nazionale di Monza, Monza, Italy"),
    "yas_marina": ("f1-2026-abu-dhabi", "Asia/Dubai", "scheduled", "Yas Marina Circuit, Abu Dhabi, UAE"),
}


def norm_ws(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def selector_text(sel: Selector, css_query: str) -> list[str]:
    out: list[str] = []
    for node in sel.css(css_query):
        out.append(norm_ws(" ".join(node.css("::text").getall())))
    return out


def verify_registry(registry: dict) -> dict[str, dict]:
    sources = registry.get("sources", [])
    if not (10 <= len(sources) <= 12):
        raise AssertionError(f"Expected 10..12 curated sources, got {len(sources)}")
    if registry.get("collection_enabled_in_sprint_001") is not False:
        raise AssertionError("Sprint 001 registry must keep collection_enabled_in_sprint_001=false")

    by_id: dict[str, dict] = {}
    tiers_seen: set[int] = set()
    required_fields = {
        "source_id", "publisher", "tier", "event_kinds", "seed_url",
        "source_type", "flowtracer_source_family", "recommended_acquisition_mode",
        "discovery_mode", "robots_txt_url", "poll_interval_minutes",
        "authority_scope", "external_key_rule",
    }
    for entry in sources:
        missing = required_fields - set(entry.keys())
        if missing:
            raise AssertionError(f"Source {entry.get('source_id')} missing fields: {sorted(missing)}")
        sid = entry["source_id"]
        if not SOURCE_ID_RE.match(sid):
            raise AssertionError(f"Invalid source_id pattern: {sid}")
        if sid in by_id:
            raise AssertionError(f"Duplicate source_id: {sid}")
        if entry["tier"] not in {1, 2, 3, 4, 5}:
            raise AssertionError(f"Invalid tier on {sid}: {entry['tier']}")
        tiers_seen.add(entry["tier"])
        if not entry["event_kinds"] or not set(entry["event_kinds"]).issubset(VALID_KINDS):
            raise AssertionError(f"Invalid event_kinds on {sid}: {entry['event_kinds']}")
        if not str(entry["seed_url"]).startswith("https://"):
            raise AssertionError(f"Non-HTTPS seed_url on {sid}")
        if not str(entry["robots_txt_url"]).startswith("https://"):
            raise AssertionError(f"Non-HTTPS robots_txt_url on {sid}")
        if entry["source_type"] not in VALID_SOURCE_TYPES:
            raise AssertionError(f"Invalid source_type on {sid}: {entry['source_type']}")
        if entry["flowtracer_source_family"] != "event":
            raise AssertionError(f"Expected flowtracer_source_family='event' on {sid}")
        if entry["recommended_acquisition_mode"] not in VALID_REC_MODES:
            raise AssertionError(f"Invalid recommended_acquisition_mode on {sid}")
        if entry["discovery_mode"] not in VALID_DISCOVERY_MODES:
            raise AssertionError(f"Invalid discovery_mode on {sid}")
        if not isinstance(entry["poll_interval_minutes"], int) or entry["poll_interval_minutes"] <= 0:
            raise AssertionError(f"Invalid poll_interval_minutes on {sid}")
        if entry.get("enabled") is not False:
            raise AssertionError(f"Source {sid} must have enabled=false in Sprint 001")
        by_id[sid] = entry

    if tiers_seen != {1, 2, 3, 4, 5}:
        raise AssertionError(f"Registry must cover all 5 tiers, saw {sorted(tiers_seen)}")
    return by_id


def verify_flowtracer_router_and_runtime(ft_meta: dict) -> None:
    if scrapling.__version__ != "0.4.15":
        raise AssertionError(f"Expected scrapling 0.4.15, got {scrapling.__version__}")
    if ft_meta.get("scrapling_version") != scrapling.__version__:
        raise AssertionError("Recorded scrapling_version mismatch")
    if BROWSER_DYNAMIC_ENABLED is not False:
        raise AssertionError("Expected BROWSER_DYNAMIC_ENABLED to be False")

    # Verify API block
    try:
        select_candidates(source_type=SourceType.API, mode=AcquisitionMode.AUTO, allow_browser=False)
    except CollectionError as exc:
        if exc.code != "acquisition_no_backend":
            raise AssertionError(f"Unexpected API error code: {exc.code}") from exc
    else:
        raise AssertionError("Expected SourceType.API to fail closed with acquisition_no_backend")

    # Verify browser not admitted
    try:
        select_candidates(source_type=SourceType.URL, mode=AcquisitionMode.AUTO, allow_browser=True)
    except CollectionError as exc:
        if exc.code != "acquisition_browser_not_admitted":
            raise AssertionError(f"Unexpected allow_browser error code: {exc.code}") from exc
    else:
        raise AssertionError("Expected allow_browser=True to fail closed")

    # Verify dynamic mode unsupported
    try:
        select_candidates(source_type=SourceType.URL, mode=AcquisitionMode.DYNAMIC, allow_browser=False)
    except CollectionError as exc:
        if exc.code != "acquisition_mode_unsupported":
            raise AssertionError(f"Unexpected dynamic mode error code: {exc.code}") from exc
    else:
        raise AssertionError("Expected AcquisitionMode.DYNAMIC to fail closed")

    if "application/json" in DEFAULT_OPERATOR_SITE_POLICY.allowed_content_types:
        raise AssertionError("Expected DEFAULT_OPERATOR_SITE_POLICY to exclude application/json")


def parse_date_range(raw_range: str, season: int) -> tuple[str, str]:
    match = re.search(r"(\d{1,2})\s*[-–]\s*(\d{1,2})\s+([A-Za-z]+)", raw_range)
    if not match:
        raise ValueError(f"Cannot parse date range: {raw_range!r}")
    d1, d2, mon_name = int(match.group(1)), int(match.group(2)), match.group(3).lower()
    month = MONTHS[mon_name]
    start = date(season, month, d1)
    end = date(season, month, d2)
    if start > end:
        raise ValueError(f"Reversed date range: {start} > {end}")
    return start.isoformat(), end.isoformat()


def derive_fia_observations(capture: dict, frags: dict[str, bytes]) -> list[dict]:
    heading_sel = Selector(frags["season_heading"].decode("utf-8"))
    heading_txt = norm_ws(" ".join(heading_sel.css("p b::text").getall()))
    season = int(heading_txt.split()[0])

    header_sel = Selector(f"<table>{frags['table_header'].decode('utf-8')}</table>")
    headers = selector_text(header_sel, "tr td")
    if headers != ["Date", "Country", "Grand Prix venue"]:
        raise AssertionError(f"Unexpected FIA table headers: {headers}")

    derived = []
    for row_key in ("row_china", "row_italy", "row_abu_dhabi"):
        row_sel = Selector(f"<table>{frags[row_key].decode('utf-8')}</table>")
        dates_str, meeting, venue = selector_text(row_sel, "tr td")
        start_iso, end_iso = parse_date_range(dates_str, season)
        slug = meeting.lower().replace(" ", "-")
        gp_title = FIA_GRAND_PRIX_TITLES[meeting]
        derived.append(
            {
                "source_id": capture["source_id"],
                "external_key": f"f1-{season}-{slug}",
                "source_url": capture["source_url"],
                "observed_at": capture["retrieved_at"],
                "body_sha256": capture["response_sha256"],
                "facts": {
                    "kind": "race_weekend",
                    "title": f"{season} {gp_title}",
                    "location": f"{venue}, {meeting}",
                    "start_date": start_iso,
                    "end_date": end_iso,
                    "lifecycle": "scheduled",
                },
            }
        )
    return derived


def derive_f1_observations(capture: dict, frags: dict[str, bytes]) -> list[dict]:
    banner_sel = Selector(frags["next_race_banner_abu_dhabi"].decode("utf-8"), url=capture["source_url"])
    card_sel = Selector(frags["featured_next_race_card_abu_dhabi"].decode("utf-8"), url=capture["source_url"])
    href = card_sel.css("a")[0].attrib["href"]
    race_slug = href.rstrip("/").split("/")[-1]
    banner_text = norm_ws(" ".join(banner_sel.css("::text").getall()))
    card_text = norm_ws(" ".join(card_sel.css("::text").getall()))

    if "ROUND 23" not in banner_text or "NEXT RACE" not in card_text:
        raise AssertionError(f"Expected ROUND 23 NEXT RACE in F1 card: {card_text!r}")
    title_match = re.search(r"(FORMULA 1 .+ GRAND PRIX 2026)", card_text)
    if not title_match:
        raise AssertionError(f"Could not extract sponsored F1 title from {card_text!r}")
    title = title_match.group(1)
    start_iso, end_iso = parse_date_range(card_text, 2026)
    return [
        {
            "source_id": capture["source_id"],
            "external_key": f"f1-2026-{race_slug}",
            "canonical_alias_target": "f1-2026-abu-dhabi",
            "source_url": capture["source_url"],
            "observed_at": capture["retrieved_at"],
            "body_sha256": capture["response_sha256"],
            "facts": {
                "kind": "race_weekend",
                "title": title,
                "location": "Abu Dhabi",
                "start_date": start_iso,
                "end_date": end_iso,
                "lifecycle": "scheduled",
            },
        }
    ]


def derive_jolpica_observations(capture: dict, frags: dict[str, bytes]) -> list[dict]:
    # Note: Monza FP1 in Jolpica 2026 JSON is checked directly from the retained JSON object
    derived = []
    for frag_key in ("round_2_shanghai", "round_13_monza", "round_23_yas_marina"):
        race = json.loads(frags[frag_key].decode("utf-8"))
        season = int(race["season"])
        round_no = race["round"]
        cid = race["Circuit"]["circuitId"]
        alias_target, tz_name, lifecycle, formatted_loc = JOLPICA_TZ_BY_CIRCUIT[cid]
        fp1 = race["FirstPractice"]
        fp1_instant = f"{fp1['date']}T{fp1['time']}"
        loc = race["Circuit"]["Location"]
        derived.append(
            {
                "source_id": capture["source_id"],
                "external_key": f"jolpica-f1-{season}-r{round_no}-{cid}",
                "canonical_alias_target": alias_target,
                "source_url": capture["source_url"],
                "observed_at": capture["retrieved_at"],
                "body_sha256": capture["response_sha256"],
                "facts": {
                    "kind": "race_weekend",
                    "title": f"{season} {race['raceName']}",
                    "location": formatted_loc,
                    "start_date": fp1["date"],
                    "end_date": race["date"],
                    "starts_at": fp1_instant,
                    "time_zone": tz_name,
                    "coordinates": {
                        "latitude": float(loc["lat"]),
                        "longitude": float(loc["long"]),
                    },
                    "lifecycle": lifecycle,
                },
            }
        )
    return derived


def verify_monza_diagnostic(capture: dict, frags: dict[str, bytes]) -> dict:
    h2_sel = Selector(frags["hero_gp_2027_heading"].decode("utf-8"))
    loader_sel = Selector(frags["tribe_events_empty_loader"].decode("utf-8"))
    ical_sel = Selector(frags["tribe_events_ical_discovery"].decode("utf-8"))

    hero_title = norm_ws(" ".join(h2_sel.css("h2 span::text").getall()))
    loader_txt = norm_ws(" ".join(loader_sel.css("span::text").getall()))
    gcal_href = ical_sel.css("a")[0].attrib["href"]
    cid = parse_qs(urlsplit(gcal_href).query)["cid"][0]
    https_ical = unquote(cid).replace("webcal://", "https://", 1)

    q_bucket = capture["flowtracer_scrapling_observation"]["quality_bucket"]
    return {
        "hero_banner_title": hero_title,
        "tribe_events_loader_text": loader_txt,
        "discovered_ical_export_url": https_ical,
        "false_positive_quality_bucket": (q_bucket == "acceptable" and loader_txt == "0 events found."),
    }


def derive_mercedes_observations(capture: dict, frags: dict[str, bytes]) -> list[dict]:
    merch_sel = Selector(frags["merch_drop_slide_0"].decode("utf-8"), url=capture["source_url"])
    anchor = merch_sel.css("a")[0]
    href = anchor.attrib["href"]
    title = norm_ws(" ".join(merch_sel.css("::text").getall()))
    return [
        {
            "source_id": capture["source_id"],
            "external_key": "mercedes-2026-merch-constructors-wcc-tshirt-black",
            "source_url": capture["source_url"],
            "observed_at": capture["retrieved_at"],
            "body_sha256": capture["response_sha256"],
            "facts": {
                "kind": "merch_drop",
                "team": "mercedes",
                "title": title,
                "location": "Online · Official Mercedes-AMG PETRONAS F1 Team Store",
                "booking_channel": href,
                "lifecycle": "scheduled",
            },
        }
    ]


def verify_capture_quality_math(cap: dict, frags: dict[str, bytes]) -> None:
    obs_meta = cap["flowtracer_scrapling_observation"]
    if obs_meta is None:
        return
    metrics = obs_meta["metrics"]
    fields = obs_meta["fields"]
    expected_score = quality_score(
        meaningful_chars=metrics["meaningful_chars"],
        visible_chars=metrics["visible_chars"],
        navigation_chars=metrics["navigation_chars"],
        executable_script_count=metrics["executable_script_count"],
        has_title=fields["title"]["present"],
        has_publish_date=fields["published_at"]["present"],
        has_author=fields["author"]["present"],
        has_canonical=fields["canonical_url"]["evidence_path"] == "html.canonical",
    )
    expected_bucket = quality_bucket(expected_score)
    if str(expected_score) != obs_meta["quality_score"]:
        raise AssertionError(
            f"{cap['capture_id']}: quality_score mismatch {expected_score} != {obs_meta['quality_score']}"
        )
    if expected_bucket != obs_meta["quality_bucket"]:
        raise AssertionError(
            f"{cap['capture_id']}: quality_bucket mismatch {expected_bucket} != {obs_meta['quality_bucket']}"
        )

    # Also exercise real static_scrapling.observe_html offline on the retained fragments wrapped in <main>
    safe_title = (obs_meta["extracted"]["title"] or "Fixture").replace('"', "&quot;")
    inner_parts = [
        f"<table>{text}</table>" if text.lstrip().startswith("<tr") else text
        for text in (b.decode("utf-8") for b in frags.values())
    ]
    combined_html = (
        f'<!doctype html><html><head><meta property="og:title" content="{safe_title}"></head>'
        f"<body><main>{''.join(inner_parts)}</main></body></html>"
    ).encode("utf-8")
    live_obs = observe_html(
        FetchResponse(final_url=cap["source_url"], content_type="text/html; charset=utf-8", body=combined_html),
        SourceFamily.EVENT,
        "default",
    )
    if live_obs.evidence.metrics.meaningful_chars <= 0:
        raise AssertionError(f"{cap['capture_id']}: observe_html failed on retained HTML fragments")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scratch-dir",
        type=Path,
        help="Optional scratch f1_captures/pages directory to also verify full raw response files and byte offsets",
    )
    args = parser.parse_args()

    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    sources_by_id = verify_registry(registry)
    print(f"PASS [registry]: {len(sources_by_id)} curated sources validated across Tiers 1..5")

    bundle = json.loads(CAPTURES_PATH.read_text(encoding="utf-8"))
    verify_flowtracer_router_and_runtime(bundle["flowtracer_runtime"])
    print(
        f"PASS [flowtracer-runtime]: scrapling=={scrapling.__version__}, "
        "BROWSER_DYNAMIC_ENABLED=False, API->acquisition_no_backend, application/json policy gate verified"
    )

    robots_checks = bundle.get("robots_checks", {})
    if len(robots_checks) < 6:
        raise AssertionError("Expected 6 robots.txt preflight records")
    if robots_checks["fia"]["crawl_delay_seconds"] != 10 or not robots_checks["fia"]["allowed"]:
        raise AssertionError("FIA robots.txt Crawl-delay: 10 check missing or invalid")
    if robots_checks["f1arcade"]["allowed"] is not False or "UNEXPECTED_EOF_WHILE_READING" not in (
        robots_checks["f1arcade"]["error"] or ""
    ):
        raise AssertionError("Expected honest TLS EOF stop record on f1arcade robots.txt")
    print(f"PASS [robots-preflight]: {len(robots_checks)} hosts checked (Crawl-delay & TLS stop rules enforced)")

    baseline_fia = json.loads(BASELINE_FIA_PATH.read_text(encoding="utf-8"))
    total_derived = 0

    for cap in bundle["captures"]:
        cid = cap["capture_id"]
        sid = cap["source_id"]
        if sid not in sources_by_id:
            raise AssertionError(f"Capture {cid} references unknown source_id {sid}")

        if cap["http_status"] is None:
            if not cap.get("transport_error"):
                raise AssertionError(f"Blocked capture {cid} must record transport_error")
            print(f"PASS [capture:{cid}]: recorded negative transport observation ({cap['transport_error'][:64]}...)")
            continue

        if not HEX64_RE.match(cap["response_sha256"] or ""):
            raise AssertionError(f"Invalid response_sha256 on {cid}")

        frags_bytes: dict[str, bytes] = {}
        for fname, fmeta in cap["fragments"].items():
            encoded = fmeta["utf8"].encode("utf-8")
            if len(encoded) != fmeta["byte_length"]:
                raise AssertionError(f"{cid}.{fname}: byte_length mismatch")
            if sha256(encoded).hexdigest() != fmeta["sha256"]:
                raise AssertionError(f"{cid}.{fname}: sha256 mismatch")
            frags_bytes[fname] = encoded

        verify_capture_quality_math(cap, frags_bytes)

        if cid == "fia-2026-calendar":
            # Cross-check byte-identical Abu Dhabi table row against baseline fia-2026-abu-dhabi.json
            if cap["fragments"]["row_abu_dhabi"]["sha256"] != baseline_fia["fragments"]["meeting_row"]["sha256"]:
                raise AssertionError("FIA row_abu_dhabi hash diverged from fia-2026-abu-dhabi.json")
            replayed = derive_fia_observations(cap, frags_bytes)
        elif cid == "formula1-2026-schedule":
            replayed = derive_f1_observations(cap, frags_bytes)
        elif cid == "jolpica-2026-calendar":
            replayed = derive_jolpica_observations(cap, frags_bytes)
        elif cid == "monza-home-en":
            replayed = []
            diag = verify_monza_diagnostic(cap, frags_bytes)
            if diag != cap["widget_diagnostic"]:
                raise AssertionError(f"Monza widget_diagnostic mismatch:\n  got={diag}\n  exp={cap['widget_diagnostic']}")
        elif cid == "mercedes-home":
            replayed = derive_mercedes_observations(cap, frags_bytes)
        else:
            raise AssertionError(f"Unhandled capture_id: {cid}")

        if replayed != cap["derived_observations"]:
            raise AssertionError(
                f"{cid}: derived_observations mismatch:\n  replayed={json.dumps(replayed, indent=2)}\n"
                f"  stored={json.dumps(cap['derived_observations'], indent=2)}"
            )
        total_derived += len(replayed)

        if args.scratch_dir:
            ext = ".json" if "json" in cap["content_type"] else ".html"
            raw_file = args.scratch_dir / f"{cid}{ext}"
            raw_body = raw_file.read_bytes()
            if len(raw_body) != cap["response_bytes"] or sha256(raw_body).hexdigest() != cap["response_sha256"]:
                raise AssertionError(f"{cid}: full scratch file hash/length mismatch")
            for fname, fmeta in cap["fragments"].items():
                off = fmeta["byte_offset"]
                ln = fmeta["byte_length"]
                if raw_body[off : off + ln] != frags_bytes[fname]:
                    raise AssertionError(f"{cid}.{fname}: scratch byte slice mismatch at offset {off}")
            if cap["flowtracer_scrapling_observation"] is not None:
                full_obs = observe_html(
                    FetchResponse(
                        final_url=cap["source_url"],
                        content_type=cap["content_type"],
                        body=raw_body,
                        status_code=cap["http_status"],
                    ),
                    SourceFamily.EVENT,
                    "default",
                )
                if str(full_obs.evidence.quality_score) != cap["flowtracer_scrapling_observation"]["quality_score"]:
                    raise AssertionError(f"{cid}: full-body observe_html quality_score mismatch")

        score_label = (
            f"quality={cap['flowtracer_scrapling_observation']['quality_score']} "
            f"({cap['flowtracer_scrapling_observation']['quality_bucket']})"
            if cap["flowtracer_scrapling_observation"]
            else "JSON-API (router=acquisition_no_backend)"
        )
        print(
            f"PASS [capture:{cid}]: {len(frags_bytes)} fragments SHA-256 verified, "
            f"{score_label}, {len(replayed)} Paddock observation(s) replayed"
        )

    mode_note = "full raw bodies + retained fragments" if args.scratch_dir else "offline retained fragments"
    print(
        f"PASS ALL: {len(sources_by_id)} registry sources, {len(bundle['captures'])} live experiments, "
        f"{total_derived} normalized Paddock observations verified ({mode_note})"
    )


if __name__ == "__main__":
    main()
