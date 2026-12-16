"""Standalone stdlib-only tests for `scripts/muse_cloud_direct_bundle.py`."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
BUNDLE_PATH = SCRIPTS_DIR / "muse_cloud_direct_bundle.py"

from scripts import muse_cloud_direct_bundle as bundle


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
