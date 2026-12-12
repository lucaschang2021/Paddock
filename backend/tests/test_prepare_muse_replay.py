"""Privacy-safe contract cases for the producer's standalone event snapshot."""

from typing import Any

import pytest
from pydantic import ValidationError

from scripts.prepare_muse_replay import Review, Snapshot, prepare
from tests.test_muse_readback import RedactedCandidate


def pair() -> tuple[Snapshot, Review]:
    source: dict[str, Any] = {
        "event_id": "evt-stable",
        "source_account": "example",
        "post_url": "https://www.instagram.com/p/first_post/",
        "post_published_at": "2026-11-11T14:00:00Z",
        "first_seen_at": "2026-11-11T14:05:00Z",
        "last_checked_at": "2026-11-11T14:10:00Z",
        "event_name": "Public fixture",
        "event_type": "fan event",
        "organizer": "Organizer",
        "country": "Malaysia", "city": "Kuala Lumpur", "venue": "Test plaza",
        "start_datetime": "2026-12-10T17:00:00Z",
        "end_datetime": None,
        "timezone": "Asia/Kuala_Lumpur",
        "drivers": [],
        "booking_url": None, "booking_status": "open",
        "confidence": "medium", "verification_status": "verified",
        "change_summary": "Private editorial notes",
    }
    return Snapshot.model_validate(source), Review.model_validate({
        "event_id": "evt-stable", "post_url": source["post_url"],
        "announcement": "https://example.invalid/official",
        "first_day": "2026-12-11", "last_day": "2026-12-13",
        "time_scope": "session_only",
    })


def test_clinics_and_ticket_rounds_are_not_the_whole_weekend() -> None:
    event, review = pair()
    result = prepare(event, review)
    assert result is not None
    facts = result["facts"]
    assert facts["start_date"] == "2026-12-11" and facts["end_date"] == "2026-12-13"
    assert "starts_at" not in facts and "ends_at" not in facts
    assert facts["booking_status"] == "unknown" and "booking_url" not in facts
    assert "Private editorial notes" not in str(result)
    assert "confidence" not in facts and "quality_score" not in result
    candidate = RedactedCandidate.model_validate(result).event()
    assert candidate.post_id == "evt-stable"
    assert candidate.permalink == event.post_url


def test_post_revision_does_not_create_a_second_external_key() -> None:
    event, review = pair()
    first = RedactedCandidate.model_validate(prepare(event, review)).event()
    event.post_url = "https://www.instagram.com/p/second_post/"
    with pytest.raises(ValueError):
        prepare(event, review)
    review.post_url = event.post_url
    review.time_scope = "whole_event"
    second = RedactedCandidate.model_validate(prepare(event, review)).event()
    assert second.starts_at == "2026-12-11T01:00:00+08:00"
    assert first.external_key() == second.external_key()
    assert first.body_sha256() != second.body_sha256()


def test_unverified_social_candidate_stays_local_and_unpublished() -> None:
    event, review = pair()
    assert prepare(event, None) is None
    event.confidence = "low"
    assert prepare(event, review) is None
    event.confidence = "medium"
    event.verification_status = "unverified"
    event.event_type = "pop-up"
    event.booking_status = "not_applicable"
    event.post_url = "https://www.instagram.com/stories/example/123"
    assert prepare(event, review) is None


def test_missing_identity_invalid_dates_and_extras_are_rejected() -> None:
    event, review = pair()
    data = event.model_dump()
    with pytest.raises(ValidationError):
        Snapshot.model_validate({**data, "raw_payload": {"unknown": 1}})
    del data["event_id"]
    with pytest.raises(ValidationError):
        Snapshot.model_validate(data)
    review.first_day = review.last_day
    with pytest.raises(ValueError):
        prepare(event, review)
