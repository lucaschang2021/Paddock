"""Run with the FlowTracer product backend on PYTHONPATH. Offline, no network/DB."""

import argparse
import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.domains.paddock_event_radar import (  # type: ignore[import-not-found]
    ActivityCategory,
    EventFacts,
    EventKind,
    FlowTracerObservationInput,
    build_paddock_observation_payload,
)


def map_review(data: dict[str, Any]) -> list[dict[str, Any]]:
    if data["method"] != "manual_public_source_review":
        raise ValueError("require reviewed input")
    rows = []
    for item in data["activities"]:
        url = data["pages"][item["page"]]
        facts = EventFacts(
            kind=EventKind(item["kind"]),
            activity_category=ActivityCategory(item["category"]),
            title=item["title"],
            edition=item["title"],
            location=", ".join([item["venue"], item["city"], item["country"]]),
            time_zone=item["time_zone"],
            start_date=date.fromisoformat(item["start_date"]),
            end_date=date.fromisoformat(item["end_date"]),
        )
        evidence = json.dumps({"item": item, "page": url}, sort_keys=True, ensure_ascii=False)
        envelope = build_paddock_observation_payload(
            FlowTracerObservationInput(
                source_id=data["source_id"],
                external_key=item["key"],
                source_url=url,
                observed_at=datetime.fromisoformat(data["captured_at"]),
                body_sha256=hashlib.sha256(evidence.encode()).hexdigest(),
                facts=facts,
                extractor_version="reviewed-public-v1",
                allowed_hosts=("www.formula1.com",),
            )
        )
        # The old FlowTracer mapper only emits v1.1. Enrich before calculating the
        # final request digest, never present the old envelope hash as v1.2's.
        payload = dict(envelope.payload)
        payload["facts"].update(
            venue=item["venue"],
            region=item["country"],
            official_announcement_url=url,
            booking_status=item["booking_status"],
        )
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        rows.append(
            {"payload": payload, "key": "ft-v2-" + hashlib.sha256(canonical.encode()).hexdigest()}
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    mapped = map_review(json.loads(args.input.read_bytes()))
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(mapped, out, indent=2, ensure_ascii=False)
    print(f"Mapped {len(mapped)} reviewed records. Nothing submitted.")
