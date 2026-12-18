"""Replay the Sprint 001 FIA observation. The verifier runs entirely offline."""

import argparse
from datetime import date
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re


EVIDENCE = Path(__file__).with_name("fia-2026-abu-dhabi.json")
MONTHS = ("January February March April May June July August September October "
          "November December").split()


def plain_text(fragment):
    text = re.sub(r"<[^>]+>", " ", fragment.decode("utf-8"))
    return " ".join(unescape(text).split())


def cells(row):
    return [plain_text(cell) for cell in re.findall(rb"<td\b[^>]*>(.*?)</td>", row, re.S)]


def extract(body):
    # This probe follows the table explicitly labelled with the championship season.
    tables = list(re.finditer(
        rb"(<p><b>2026 calendar:[^<]*</b></p>)\s*<table\b[^>]*>(.*?)</table>", body, re.S
    ))
    if len(tables) != 1:
        raise ValueError("Expected one 2026 calendar table")
    table = tables[0]
    rows = list(re.finditer(rb"<tr\b[^>]*>.*?</tr>", table[2], re.S))
    if not rows or cells(rows[0][0]) != ["Date", "Country", "Grand Prix venue"]:
        raise ValueError("FIA calendar header changed")
    matches = [row for row in rows[1:] if cells(row[0])[1:2] == ["Abu Dhabi"]]
    if len(matches) != 1:
        raise ValueError("Expected one Abu Dhabi row")
    row = matches[0]
    return {
        "season_heading": (table.start(1), table[1]),
        "table_header": (table.start(2) + rows[0].start(), rows[0][0]),
        "meeting_row": (table.start(2) + row.start(), row[0]),
    }


def facts(fragments):
    season = int(plain_text(fragments["season_heading"]).split()[0])
    if cells(fragments["table_header"]) != ["Date", "Country", "Grand Prix venue"]:
        raise ValueError("Unexpected columns")
    dates, meeting, venue = cells(fragments["meeting_row"])
    match = re.fullmatch(r"(\d{1,2})\s*[-–]\s*(\d{1,2}) (\w+)", dates)
    if not match or match[3] not in MONTHS:
        raise ValueError(f"Unsupported FIA date range: {dates}")
    month = MONTHS.index(match[3]) + 1
    start, end = (date(season, month, int(day)) for day in match.group(1, 2))
    if start > end:
        raise ValueError("Reversed date range")
    return {
        "external_key": f"f1-{season}-{meeting.lower().replace(' ', '-')}",
        "kind": "race_weekend", "season": season, "meeting": meeting, "venue": venue,
        "start_date": start.isoformat(), "end_date": end.isoformat(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--response", type=Path, help="Verify the full captured response, if available")
    parser.add_argument("--extract", type=Path, help="Extract the row from a fresh copy of the FIA page")
    args = parser.parse_args()
    if args.response and args.extract:
        parser.error("Choose a single response file")
    if args.extract:
        fragments = extract(args.extract.read_bytes())
        print(json.dumps(facts({k: v[1] for k, v in fragments.items()}), indent=2))
        return

    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    retained = {}
    for name, fragment in evidence["fragments"].items():
        encoded = fragment["utf8"].encode("utf-8")
        if sha256(encoded).hexdigest() != fragment["sha256"]:
            raise ValueError(f"Damaged retained fragment: {name}")
        retained[name] = encoded
    if facts(retained) != evidence["observation"]:
        raise ValueError("Observation disagrees with retained source fields")
    if args.response:
        body = args.response.read_bytes()
        if len(body) != evidence["response_bytes"] or sha256(body).hexdigest() != evidence["response_sha256"]:
            raise ValueError("Response differs from the captured body")
        for name, (offset, value) in extract(body).items():
            if offset != evidence["fragments"][name]["byte_offset"] or value != retained[name]:
                raise ValueError(f"Extract differs from the recorded evidence: {name}")
    print("PASS:", evidence["source_id"], evidence["observation"]["external_key"],
          "(full body and extracts)" if args.response else "(retained extracts)")


if __name__ == "__main__":
    main()
