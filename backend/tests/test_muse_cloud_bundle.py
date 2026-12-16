"""Standalone stdlib-only tests for Muse v3 `scripts/muse_cloud_direct_bundle.py`."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from scripts import muse_cloud_direct_bundle as bundle

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"


class _FakeTransport:
    def __init__(self, responses: list[bundle.HttpResponseData | Exception]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, object]] = []

    def post_json(self, url, *, headers, body_bytes, timeout_seconds):
        self.calls.append({"url": url, "payload": json.loads(body_bytes.decode("utf-8"))})
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def test_bundle_imports_standalone_in_isolated_subprocess(tmp_path: Path) -> None:
    """Prove zero imports from `paddock_service`, `acquirers`, or third-party packages."""
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
                "import muse_cloud_direct_bundle as b; "
                "assert 'paddock_service' not in sys.modules; "
                "assert 'acquirers' not in sys.modules; "
                "out = b.translate_paddock_event_v1({'schema_version':'paddock-event/1',"
                "'revision':'fresh','event':{'event_name':'Test','platform':'instagram',"
                "'source_url':'https://instagram.com/p/C9xYzAb1234/'}}); "
                "assert out['source_id'] == 'muse-instagram-cloud'"
            ),
        ],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.returncode == 0


@pytest.mark.parametrize(
    ("platform", "url", "expected_source"),
    [
        ("official", "https://f1exhibition.com/munich/", "muse-official-cloud"),
        ("instagram", "https://instagram.com/reels/C9xYzAb1234", "muse-instagram-cloud"),
        (
            "xiaohongshu",
            "https://xiaohongshu.com/discovery/item/6758a1b2c3d4e5f601234567",
            "muse-xiaohongshu-cloud",
        ),
        ("douyin", "https://douyin.com/video/7445123456789012345", "muse-douyin-cloud"),
        ("threads", "https://threads.net/@F1_Official/post/C9xYzAb1234", "muse-threads-cloud"),
    ],
)
def test_bundle_translates_all_5_platforms_and_rejects_bad_urls(
    platform: str, url: str, expected_source: str
) -> None:
    res = bundle.translate_paddock_event_v1(
        {
            "schema_version": "paddock-event/1",
            "revision": "fresh",
            "confidence": "medium",
            "event_id": f"evt-{platform}-1",
            "published_at": "2026-12-16T08:00:00Z",
            "last_verified_at": "2026-12-16T09:00:00Z",
            "event": {
                "event_name": "Shanghai Pop-Up",
                "platform": platform,
                "source_url": url,
                "date_unknown": True,
            },
        }
    )
    assert res["source_id"] == expected_source
    assert "start_date" not in res["facts"]
    assert res["facts"]["announced_at"] == "2026-12-16T08:00:00Z"
    assert res["observed_at"] == "2026-12-16T09:00:00Z"
    assert res["quality_score"] == 0.65

    for bad in (
        "https://xhslink.com/a/short",
        "https://www.instagram.com/p/C9xYzAb1234/?igsh=123",
        "https://mp.weixin.qq.com/s/blocked",
    ):
        with pytest.raises(bundle.MuseCloudClientError):
            bundle.translate_paddock_event_v1(
                {
                    "schema_version": "paddock-event/1",
                    "event": {"event_name": "Bad", "platform": "instagram", "source_url": bad},
                }
            )


def test_bundle_outbox_retry_dlq_and_zero_event_heartbeat(tmp_path: Path) -> None:
    cfg = bundle.MuseCloudConfig(
        api_base_url="https://paddock-api.vercel.app",
        bearer_token="tok-bundle",
        source_id="muse-instagram-cloud",
        state_db_path=tmp_path / "bundle.db",
        max_retries=1,
        base_backoff_seconds=0.1,
    )
    pkt = {
        "schema_version": "paddock-event/1",
        "revision": "fresh",
        "event_id": "evt-dlq-1",
        "event": {
            "event_name": "Test Pop-Up",
            "platform": "instagram",
            "source_url": "https://www.instagram.com/p/C9xYzAb1234/",
        },
    }
    responses: list[bundle.HttpResponseData | Exception] = []
    for _ in range(5):
        responses.append(bundle.HttpResponseData(422, '{"code":"validation_error","message":"bad"}'))
        responses.append(
            bundle.HttpResponseData(
                202, json.dumps({"run_id": str(uuid.uuid4()), "status": "failed"})
            )
        )
    responses.append(
        bundle.HttpResponseData(
            202, json.dumps({"run_id": str(uuid.uuid4()), "status": "not_modified"})
        )
    )

    transport = _FakeTransport(responses)
    client = bundle.MuseCloudClient(cfg, transport=transport, sleep_fn=lambda _: None)
    client.enqueue_paddock_event_v1(pkt)
    for i in range(1, 6):
        r = client.drain_outbox(now_epoch=1_000_000.0 + i, run_id=f"r-{i}")
        assert r["dead_lettered"] == (1 if i == 5 else 0)
    assert len(client.state_store.list_dead_letters()) == 1
    r6 = client.drain_outbox(now_epoch=1_000_100.0, run_id="r-6")
    assert r6["processed"] == 0
    assert r6["heartbeat_receipt"]["status"] == "not_modified"


def test_v3_adaptive_scheduler_boost_slowdown_and_429_backoff(tmp_path: Path) -> None:
    cfg = bundle.MuseCloudConfig(
        api_base_url="https://paddock-api.vercel.app",
        bearer_token="tok-v3",
        state_db_path=tmp_path / "v3_sched.db",
    )
    store = bundle.MuseCloudClient(cfg, transport=_FakeTransport([])).state_store
    t0 = 1_000_000.0

    k_imm = store.register_account(
        platform="instagram", handle="f1arcade", imminent_booking=True, now_epoch=t0
    )
    k_rw = store.register_account(
        platform="xiaohongshu", handle="f1shanghai", race_weekend_boost=True, now_epoch=t0
    )
    k_quiet = store.register_account(
        platform="douyin", handle="quiet_sponsor", now_epoch=t0
    )

    due = store.list_due_accounts(now_epoch=t0)
    assert [d["account_key"] for d in due] == [k_imm, k_rw, k_quiet]
    assert due[0]["interval_seconds"] == 300
    assert due[1]["interval_seconds"] == 600

    # 3 consecutive empty runs slow quiet account down to >= 6h (21600s)
    for step in range(3):
        out = store.record_account_outcome(k_quiet, status="ok", new_events_count=0, now_epoch=t0 + step)
    assert out["tier"] == "slow"
    assert out["interval_seconds"] >= 21600

    # Immediate HTTP 429 halts account with Retry-After / exponential backoff
    blocked = store.record_account_outcome(
        k_imm,
        status="failed",
        error_code="rate_limited_429",
        retry_after_seconds=2400,
        now_epoch=t0 + 10,
    )
    assert blocked["tier"] == "backoff"
    assert blocked["backoff_until_epoch"] >= t0 + 2410
    assert all(d["account_key"] != k_imm for d in store.list_due_accounts(now_epoch=t0 + 1000))


def test_v3_change_tracker_emits_only_meaningful_revisions_and_skips_noops(tmp_path: Path) -> None:
    cfg = bundle.MuseCloudConfig(
        api_base_url="https://paddock-api.vercel.app",
        bearer_token="tok-v3",
        state_db_path=tmp_path / "v3_diff.db",
    )
    client = bundle.MuseCloudClient(cfg, transport=_FakeTransport([]))
    base_pkt = {
        "schema_version": "paddock-event/1",
        "revision": "fresh",
        "event_id": "evt-milan-2027",
        "observed_at": "2026-12-16T08:00:00Z",
        "event": {
            "event_name": "F1 Live Milan 2027",
            "platform": "instagram",
            "source_url": "https://www.instagram.com/p/C9xYzAb1234/",
            "city": "Milan",
            "venue": "Piazza del Duomo",
            "start_date": "2027-02-18",
            "booking_status": "announced",
            "drivers": ["Charles Leclerc"],
        },
    }

    r1 = client.track_and_enqueue(base_pkt)
    assert r1["action"] == "created"
    assert r1["outbox_id"] is not None

    # Re-scan with identical semantic fields & newer observed_at -> unchanged (no outbox bloat!)
    same_pkt = dict(base_pkt, observed_at="2026-12-16T09:00:00Z")
    r2 = client.track_and_enqueue(same_pkt)
    assert r2["action"] == "unchanged"
    assert r2["outbox_id"] is None
    assert client.state_store.status_counts() == {"pending": 1}

    # Meaningful revision: booking opens + new driver + venue update -> preserves external_key
    rev_pkt = dict(base_pkt, revision="revision", observed_at="2026-12-16T10:00:00Z")
    rev_pkt["event"] = dict(
        base_pkt["event"],
        booking_status="open",
        booking_url="https://www.ticketone.it/event/f1-milan-2027",
        drivers=["Charles Leclerc", "Lewis Hamilton"],
    )
    r3 = client.track_and_enqueue(rev_pkt)
    assert r3["action"] == "revised"
    assert set(r3["changed_fields"]) == {"booking_status", "booking_url", "drivers"}
    assert r3["outbox_id"] is not None
    assert client.state_store.get_known_event("evt-milan-2027")["revision_count"] == 2
    assert client.state_store.status_counts() == {"pending": 2}


def test_v3_acquisition_telemetry_distinguishes_zero_result_vs_failure(tmp_path: Path) -> None:
    transport = _FakeTransport(
        [
            bundle.HttpResponseData(
                202,
                json.dumps(
                    {
                        "run_id": str(uuid.uuid4()),
                        "source_id": "muse-xiaohongshu-cloud",
                        "status": "not_modified",
                    }
                ),
            ),
            bundle.HttpResponseData(
                202,
                json.dumps(
                    {
                        "run_id": str(uuid.uuid4()),
                        "source_id": "muse-douyin-cloud",
                        "status": "failed",
                    }
                ),
            ),
        ]
    )
    cfg = bundle.MuseCloudConfig(
        api_base_url="https://paddock-api.vercel.app",
        bearer_token="tok-v3",
        state_db_path=tmp_path / "v3_tel.db",
    )
    client = bundle.MuseCloudClient(cfg, transport=transport)

    # Healthy zero-result scan on Xiaohongshu
    hb_ok = client.emit_acquisition_result(
        platform="xiaohongshu",
        status="not_modified",
        posts_scanned=18,
        new_events_count=0,
    )
    assert hb_ok["status"] == "not_modified"
    assert transport.calls[0]["payload"]["source_id"] == "muse-xiaohongshu-cloud"
    assert "error_code" not in transport.calls[0]["payload"]

    # Explicit failure requires error_code
    with pytest.raises(bundle.MuseCloudClientError):
        client.emit_acquisition_result(platform="douyin", status="failed")

    hb_fail = client.emit_acquisition_result(
        platform="douyin",
        status="failed",
        error_code="platform_blocked",
        error_detail="Douyin anti-bot login gate",
    )
    assert hb_fail["status"] == "failed"
    assert transport.calls[1]["payload"]["source_id"] == "muse-douyin-cloud"
    assert transport.calls[1]["payload"]["error_code"] == "platform_blocked"
