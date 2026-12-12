"""Unit and replay tests for the standalone Python 3.12.3 Muse Cloud client."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from acquirers.instagram.muse_cloud_client import (
    HttpResponseData,
    MuseCloudClient,
    MuseCloudClientError,
    MuseCloudConfig,
    MuseEventPayload,
    NonRetryableDeliveryError,
    RetryExhaustedError,
    assert_allowed_url,
    build_observation_idempotency_key,
    build_run_idempotency_key,
    validate_api_base_url,
)
from paddock_service.schemas import ObservationIn


class _RecordingTransport:
    """Deterministic fake HttpTransport recording requests and replaying scripted responses."""

    def __init__(self, responses: list[HttpResponseData | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def post_json(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        body_bytes: bytes,
        timeout_seconds: float,
    ) -> HttpResponseData:
        self.calls.append(
            {
                "url": url,
                "headers": dict(headers),
                "payload": json.loads(body_bytes.decode("utf-8")),
                "timeout_seconds": timeout_seconds,
            }
        )
        if not self._responses:
            raise AssertionError(f"Unexpected extra HTTP call to {url}")
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def _sample_event(*, booking_status: str = "open") -> MuseEventPayload:
    return MuseEventPayload(
        post_id="3501002",
        account_handle="tagheuer",
        permalink="https://www.instagram.com/p/C_tag_london/",
        observed_at=datetime(2026, 12, 7, 10, 0, tzinfo=UTC),
        title="TAG Heuer London F1 Driver Q&A Night",
        kind="popup",
        activity_category="driver_appearance",
        organizer="TAG Heuer",
        team=None,
        location="TAG Heuer Oxford Street Boutique, London, UK",
        region="London, UK",
        venue="TAG Heuer Oxford Street Boutique",
        start_date="2026-12-18",
        end_date="2026-12-18",
        starts_at="2026-12-18T18:30:00Z",
        ends_at="2026-12-18T20:30:00Z",
        time_zone="Europe/London",
        booking_channel="Universe Ticketing",
        booking_url="https://www.universe.com/events/tag-london-qa",
        booking_status=booking_status,
        drivers=("Max Verstappen", "Kimi Antonelli"),
        official_announcement_url="https://www.instagram.com/p/C_tag_london/",
        poster_url="https://cdn.example.com/tag_london.jpg",
        summary="Exclusive driver Q&A evening at Oxford Street flagship.",
        lifecycle="scheduled",
        quality_score=0.92,
    )


def test_security_and_compliance_guards(tmp_path: Path) -> None:
    assert validate_api_base_url("https://paddock-api.vercel.app/") == (
        "https://paddock-api.vercel.app"
    )
    assert validate_api_base_url("http://127.0.0.1:8010") == "http://127.0.0.1:8010"
    with pytest.raises(MuseCloudClientError):
        validate_api_base_url("http://public.example.com")

    with pytest.raises(MuseCloudClientError):
        MuseCloudConfig(
            api_base_url="https://paddock.example.com",
            bearer_token="",
            state_db_path=tmp_path / "state.db",
        )

    for disallowed in (
        "https://www.xiaohongshu.com/explore/abc",
        "https://xhslink.com/xyz",
        "https://mp.weixin.qq.com/s/123",
        "https://weixin.qq.com/r/456",
    ):
        with pytest.raises(MuseCloudClientError):
            assert_allowed_url(disallowed)


def test_new_event_update_and_zero_event_heartbeat_and_sqlite_state(tmp_path: Path) -> None:
    db_path = tmp_path / "muse_state.db"
    cfg = MuseCloudConfig(
        api_base_url="https://paddock.example.vercel.app",
        bearer_token="pdk_live_muse_test_secret",
        source_id="muse-instagram-cloud",
        state_db_path=db_path,
    )
    event_open = _sample_event(booking_status="open")
    payload_open, key_open = event_open.to_observation_payload(
        source_id=cfg.source_id
    )
    # Must validate cleanly against paddock_service.schemas.ObservationIn
    validated = ObservationIn.model_validate(payload_open)
    assert validated.facts.booking_status.value == "open"
    assert validated.facts.team is None

    transport = _RecordingTransport(
        [
            # Cycle 1: POST /v1/observations (new event) -> 202
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "observation_id": "11111111-1111-1111-1111-111111111111",
                        "state": "applied",
                        "event_id": "22222222-2222-2222-2222-222222222222",
                    }
                ),
            ),
            # Cycle 1: POST /v1/producer-runs -> 202
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "run_id": "33333333-3333-3333-3333-333333333333",
                        "source_id": "muse-instagram-cloud",
                        "status": "success",
                    }
                ),
            ),
            # Cycle 2 (unchanged event skipped locally; only heartbeat sent) -> 202
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "run_id": "44444444-4444-4444-4444-444444444444",
                        "source_id": "muse-instagram-cloud",
                        "status": "not_modified",
                    }
                ),
            ),
            # Cycle 3 (status change open -> sold_out): POST /v1/observations -> 202
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "observation_id": "55555555-5555-5555-5555-555555555555",
                        "state": "applied",
                        "event_id": "22222222-2222-2222-2222-222222222222",
                    }
                ),
            ),
            # Cycle 3: POST /v1/producer-runs -> 202
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "run_id": "66666666-6666-6666-6666-666666666666",
                        "source_id": "muse-instagram-cloud",
                        "status": "success",
                    }
                ),
            ),
        ]
    )
    client = MuseCloudClient(cfg, transport=transport, sleep_fn=lambda _: None)

    # Cycle 1: 1 new event + 1 run heartbeat
    summary1 = client.sync_cycle(
        accounts_scanned=9,
        posts_scanned=35,
        candidate_events=[event_open],
        run_id="run-001",
    )
    assert summary1.new_events_count == 1
    assert summary1.updated_events_count == 0
    assert summary1.run_status == "success"
    assert transport.calls[0]["url"].endswith("/v1/observations")
    assert transport.calls[0]["headers"]["Authorization"] == "Bearer pdk_live_muse_test_secret"
    assert transport.calls[0]["headers"]["Idempotency-Key"] == key_open
    assert transport.calls[1]["url"].endswith("/v1/producer-runs")
    assert transport.calls[1]["headers"]["Idempotency-Key"] == build_run_idempotency_key(
        run_id="run-001"
    )
    cursor = client.state_store.get_account_cursor("tagheuer")
    assert cursor is not None and cursor["last_post_id"] == "3501002"

    # Cycle 2: identical post is skipped locally; 0 observations + 1 not_modified heartbeat
    summary2 = client.sync_cycle(
        accounts_scanned=9,
        posts_scanned=40,
        candidate_events=[event_open],
        run_id="run-002",
    )
    assert summary2.new_events_count == 0
    assert summary2.updated_events_count == 0
    assert summary2.unchanged_count == 40
    assert summary2.run_status == "not_modified"
    assert len(transport.calls) == 3  # Only 1 new call (/v1/producer-runs)
    assert transport.calls[2]["url"].endswith("/v1/producer-runs")
    assert transport.calls[2]["payload"]["status"] == "not_modified"
    assert transport.calls[2]["payload"]["new_events_count"] == 0

    # Cycle 3: booking_status changed open -> sold_out emits new observation with same external_key
    event_sold_out = _sample_event(booking_status="sold_out")
    summary3 = client.sync_cycle(
        accounts_scanned=9,
        posts_scanned=41,
        candidate_events=[event_sold_out],
        run_id="run-003",
    )
    assert summary3.new_events_count == 0
    assert summary3.updated_events_count == 1
    obs_call = transport.calls[3]
    assert obs_call["url"].endswith("/v1/observations")
    assert obs_call["payload"]["external_key"] == "ig-tagheuer-3501002"
    assert obs_call["payload"]["facts"]["booking_status"] == "sold_out"
    assert obs_call["headers"]["Idempotency-Key"] != key_open
    assert obs_call["headers"]["Idempotency-Key"] == build_observation_idempotency_key(
        source_id=cfg.source_id,
        post_id=event_sold_out.post_id,
        body_sha256=obs_call["payload"]["body_sha256"],
    )


def test_retry_preserves_idempotency_key_and_fails_safely_without_advancing_cursor(
    tmp_path: Path,
) -> None:
    cfg = MuseCloudConfig(
        api_base_url="https://paddock.example.vercel.app",
        bearer_token="pdk_live_muse_test_secret",
        state_db_path=tmp_path / "retry.db",
        max_retries=2,
        base_backoff_seconds=0.5,
    )
    sleeps: list[float] = []
    event = _sample_event(booking_status="open")

    # Transient 429 + TimeoutError then 202 succeeds reusing identical Idempotency-Key
    t_retry_ok = _RecordingTransport(
        [
            HttpResponseData(
                429,
                '{"code":"rate_limited","message":"slow down"}',
                {"retry-after": "2"},
            ),
            TimeoutError("read timed out"),
            HttpResponseData(
                202,
                json.dumps(
                    {
                        "observation_id": "77777777-7777-7777-7777-777777777777",
                        "state": "applied",
                        "event_id": "88888888-8888-8888-8888-888888888888",
                    }
                ),
            ),
        ]
    )
    c1 = MuseCloudClient(cfg, transport=t_retry_ok, sleep_fn=sleeps.append)
    disp, receipt = c1.submit_observation(event)
    assert disp == "new"
    assert receipt is not None
    assert len(t_retry_ok.calls) == 3
    keys = {call["headers"]["Idempotency-Key"] for call in t_retry_ok.calls}
    assert len(keys) == 1  # Exact same Idempotency-Key across retries
    assert sleeps[0] == 2.0
    assert c1.state_store.get_submitted_post("3501002") is not None

    # Non-retryable 401 (revoked token) fails immediately without retry or cursor commit
    cfg2 = MuseCloudConfig(
        api_base_url="https://paddock.example.vercel.app",
        bearer_token="pdk_live_revoked",
        state_db_path=tmp_path / "revoked.db",
        max_retries=3,
    )
    t_401 = _RecordingTransport(
        [HttpResponseData(401, '{"code":"token_revoked","message":"Token revoked"}')]
    )
    c2 = MuseCloudClient(cfg2, transport=t_401, sleep_fn=lambda _: None)
    with pytest.raises(NonRetryableDeliveryError) as exc_401:
        c2.submit_observation(event)
    assert exc_401.value.status_code == 401
    assert len(t_401.calls) == 1
    assert c2.state_store.get_submitted_post("3501002") is None
    assert c2.state_store.get_account_cursor("tagheuer") is None

    # Exhausted 503 retries raises RetryExhaustedError and keeps cursor uncommitted
    cfg3 = MuseCloudConfig(
        api_base_url="https://paddock.example.vercel.app",
        bearer_token="pdk_live_ok",
        state_db_path=tmp_path / "exhausted.db",
        max_retries=1,
    )
    t_503 = _RecordingTransport(
        [
            HttpResponseData(503, "Service Unavailable"),
            HttpResponseData(503, "Service Unavailable"),
        ]
    )
    c3 = MuseCloudClient(cfg3, transport=t_503, sleep_fn=lambda _: None)
    with pytest.raises(RetryExhaustedError):
        c3.submit_observation(event)
    assert len(t_503.calls) == 2
    assert c3.state_store.get_submitted_post("3501002") is None


def test_queued_review_is_not_a_publication(tmp_path: Path) -> None:
    cfg = MuseCloudConfig("https://example.invalid", "fixture", state_db_path=tmp_path / "m.db")
    transport = _RecordingTransport([
        HttpResponseData(202, json.dumps({
            "observation_id": "11111111-1111-4111-8111-111111111111",
            "event_id": None, "state": "needs_review",
            "review_task_id": "22222222-2222-4222-8222-222222222222",
        })),
        HttpResponseData(202, json.dumps({
            "run_id": "33333333-3333-4333-8333-333333333333",
            "status": "success", "source_id": cfg.source_id,
        })),
    ])
    client = MuseCloudClient(cfg, transport=transport)
    result = client.sync_cycle(
        accounts_scanned=1, posts_scanned=1, candidate_events=[_sample_event()]
    )
    assert result.observation_receipts[0]["state"] == "needs_review"
    assert result.new_events_count == result.updated_events_count == 0
    assert transport.calls[1]["payload"]["new_events_count"] == 0
    assert client.submit_observation(_sample_event()) == ("unchanged", None)


@pytest.mark.parametrize("body", ["{}", '{"state":"applied","event_id":"invalid"}'])
def test_incomplete_202_does_not_advance_muse(tmp_path: Path, body: str) -> None:
    cfg = MuseCloudConfig("https://example.invalid", "fixture", state_db_path=tmp_path / "m.db")
    client = MuseCloudClient(cfg, transport=_RecordingTransport([HttpResponseData(202, body)]))
    with pytest.raises(MuseCloudClientError) as error:
        client.submit_observation(_sample_event())
    assert error.value.code == "bad_receipt"
    assert client.state_store.get_account_cursor("tagheuer") is None


def test_long_post_id_keeps_digest_in_idempotency_key() -> None:
    keys = [build_observation_idempotency_key(
        source_id="muse-instagram-cloud", post_id="a" * 120, body_sha256=char * 64
    ) for char in "ab"]
    assert keys[0] != keys[1] and all(len(key) <= 128 for key in keys)


def test_lost_ack_after_restart_and_return_to_original_status(tmp_path: Path) -> None:
    cfg = MuseCloudConfig("https://example.invalid", "fixture",
                          state_db_path=tmp_path / "m.db", max_retries=0)
    original = _sample_event()
    lost = _RecordingTransport([TimeoutError("lost receipt")])
    with pytest.raises(RetryExhaustedError):
        MuseCloudClient(cfg, transport=lost).submit_observation(original)

    def applied(n: int) -> HttpResponseData:
        return HttpResponseData(202, json.dumps({
            "state": "applied", "observation_id": str(n) * 32,
            "event_id": "aaaabbbb-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        }))

    delivery = _RecordingTransport([applied(1), applied(2), applied(3)])
    client = MuseCloudClient(cfg, transport=delivery)
    for hour, status in [(11, "open"), (12, "sold_out"), (13, "open")]:
        client.submit_observation(replace(
            original, observed_at=original.observed_at.replace(hour=hour), booking_status=status
        ))
    assert lost.calls[0] == delivery.calls[0]
    assert len({req["headers"]["Idempotency-Key"] for req in delivery.calls}) == 3
    assert delivery.calls[2]["payload"]["observed_at"].startswith("2026-12-07T13:")
