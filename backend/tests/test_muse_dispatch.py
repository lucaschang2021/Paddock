"""Exercise the standalone sender on loopback and inject transient faults."""

import hashlib
import ssl
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from scripts.muse_dispatch import DropFailed, Receipt, dispatch
from scripts.muse_drop import listener

URL = "https://test-only.trycloudflare.com/v1/drop"
DATA = b'{"test":1}'
SHA = hashlib.sha256(DATA).hexdigest()


def test_retry_after_lost_receipt_preserves_single_file(tmp_path: Path) -> None:
    packet, inbox = tmp_path / "input", tmp_path / "inbox"
    packet.write_bytes(DATA)
    waits: list[float] = []
    times: list[int] = []
    with listener(inbox, SHA) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False
            ) as client:

                def relay(host: str, data: bytes, timeout: float) -> Receipt:
                    assert host == "test-only.trycloudflare.com" and 0 < timeout <= 10
                    response = client.post(
                        "/v1/drop", content=data, headers={"Content-Type": "application/json"}
                    )
                    times.append(inbox.stat().st_mtime_ns)
                    if len(times) == 1:
                        assert response.status_code == 202
                        raise TimeoutError
                    received = response.headers.get("X-Paddock-Received-SHA256", "")
                    return response.status_code, received

                until = int(time.time()) + 90
                ack = dispatch(URL, packet, SHA, until, send=relay, pause=waits.append)
                assert ack["attempts"] == 2 and ack["http_status"] == 200
                assert ack["state"] == "received_only"
                assert len(set(times)) == 1 and waits == [5] and inbox.read_bytes() == DATA
                inbox.write_bytes(b"corrupted")
                with pytest.raises(DropFailed, match="rejected_409"):
                    dispatch(URL, packet, SHA, until, send=relay, pause=waits.append)
                assert inbox.read_bytes() == b"corrupted" and waits == [5]
        finally:
            server.shutdown()
            thread.join()


def test_denied_before_send_and_never_follows_redirects(tmp_path: Path) -> None:
    send, pause = Mock(), Mock()
    packet = tmp_path / "test"
    packet.write_bytes(DATA)
    until = int(time.time()) + 90
    for target, fingerprint, expiry in [
        (URL.replace("https", "http"), SHA, until),
        (URL.replace(".com/", ".com.invalid/"), SHA, until),
        (URL + "?anything", SHA, until),
        (URL, "0" * 64, until),
        (URL, SHA, until - 120),
        (URL, SHA, until + 900),
    ]:
        with pytest.raises(DropFailed):
            dispatch(target, packet, fingerprint, expiry, send=send, pause=pause)
    send.assert_not_called()
    for failure in [(302, SHA), (401, SHA), (403, SHA), (200, ""), (202, "a" * 64), ssl.SSLError()]:
        send.side_effect = [failure]
        with pytest.raises(DropFailed):
            dispatch(URL, packet, SHA, until, send=send, pause=pause)
        send.assert_called_once()
        send.reset_mock()
    pause.assert_not_called()
    send.side_effect = [(502, ""), TimeoutError(), (503, "")]
    with pytest.raises(DropFailed, match="retry_limit"):
        dispatch(URL, packet, SHA, until, send=send, pause=pause)
    assert send.call_count == 3 and pause.call_count == 2
    assert all(call.args[1] == DATA for call in send.call_args_list)
