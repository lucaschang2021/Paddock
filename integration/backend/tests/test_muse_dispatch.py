"""Exercise the standalone sender on loopback and inject transient faults."""

import hashlib
import ssl
import threading
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import httpx
import pytest

from scripts.muse_dispatch import DropFailed, NoRedirect, Receipt, dispatch, post, probe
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
                    assert response.headers["X-Paddock-Inbox"] == "v1"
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


def test_gateway_keeps_bytes_and_never_follows_redirects(tmp_path: Path) -> None:
    packet = tmp_path / "packet"
    packet.write_bytes(DATA)
    response = MagicMock()
    response.__enter__.return_value = response
    response.status = 202
    response.headers = {"X-Paddock-Received-SHA256": SHA}
    with patch("urllib.request.build_opener") as make_opener:
        gateway = make_opener.return_value
        def routed(request: urllib.request.Request, timeout: float) -> MagicMock:
            if request.get_method() == "POST":
                return response
            assert request.get_method() == "HEAD" and request.data is None and timeout <= 10
            echo = MagicMock()
            echo.__enter__.return_value = echo
            echo.status = 204
            echo.headers = {
                "X-Paddock-Probe": request.get_header("X-paddock-probe"), "X-Paddock-Inbox": "v1"
            }
            return echo

        gateway.open.side_effect = routed
        ack = dispatch(URL, packet, SHA, int(time.time()) + 300, timeout_seconds=120)
        assert ack["http_status"] == 202
        request = gateway.open.call_args.args[0]
        assert 0 < gateway.open.call_args.kwargs["timeout"] <= 120
        assert request.data == DATA and request.full_url == URL
        assert request.header_items() == [("Content-type", "application/json")]
        handler = make_opener.call_args.args[0]
        assert isinstance(handler, NoRedirect)
        assert handler.redirect_request(
            request, None, 307, "redirect", Message(), "https://example.invalid"
        ) is None
        gateway.open.side_effect = urllib.error.HTTPError(URL, 307, "", Message(), None)
        with pytest.raises(DropFailed, match="rejected_307"):
            dispatch(URL, packet, SHA, int(time.time()) + 90)
        gateway.open.side_effect = urllib.error.URLError(ssl.SSLError())
        with pytest.raises(DropFailed, match="tls_error"):
            dispatch(URL, packet, SHA, int(time.time()) + 90)
        gateway.open.side_effect = urllib.error.URLError("access denied")
        with pytest.raises(DropFailed, match="gateway_error"):
            post("test-only.trycloudflare.com", DATA, 15)
        assert gateway.open.call_count == 5


def test_timeout_is_bounded_by_deadline(tmp_path: Path) -> None:
    packet = tmp_path / "packet"
    packet.write_bytes(DATA)
    send = Mock(return_value=(202, SHA))
    until = int(time.time()) + 30
    dispatch(URL, packet, SHA, until, send=send, timeout_seconds=120)
    assert 0 < send.call_args.args[2] <= 30
    for value in (0, -1, 181, float("inf"), float("nan")):
        with pytest.raises(DropFailed, match="invalid_timeout"):
            dispatch(URL, packet, SHA, until, send=send, timeout_seconds=value)
    send.assert_called_once()


@pytest.mark.parametrize("marked", [True, False])
def test_forbidden_is_terminal_with_only_a_diagnostic_hint(tmp_path: Path, marked: bool) -> None:
    packet = tmp_path / "packet"
    packet.write_bytes(DATA)
    headers = Message()
    if marked:
        headers.add_header("X-Paddock-Inbox", "v1")
    expected = "inbox_marker" if marked else "origin_unknown"
    with patch("urllib.request.build_opener") as opener:
        gateway = opener.return_value
        gateway.open.side_effect = urllib.error.HTTPError(URL, 403, "private", headers, None)
        with pytest.raises(DropFailed, match=f"^probe_rejected_403_{expected}$"):
            dispatch(URL, packet, SHA, int(time.time()) + 300)
        assert gateway.open.call_count == 1


def test_head_only_never_acknowledges_or_touches_packet(tmp_path: Path) -> None:
    inbox = tmp_path / "inbox"
    with listener(inbox, SHA) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as c:
                assert c.head("/v1/drop").status_code == 400
                nonce = "ab" * 16
                headers = {"X-Paddock-Probe": nonce}
                assert c.head("/v1/drop?extra", headers=headers).status_code == 400
                ack = c.head("/v1/drop", headers=headers)
                assert ack.status_code == 204 and ack.headers["X-Paddock-Inbox"] == "v1"
                assert ack.headers["X-Paddock-Probe"] == nonce
                assert ack.headers["Cache-Control"] == "no-store"
                assert SHA not in str(ack.headers) and not ack.content and not inbox.exists()
        finally:
            server.shutdown()
            thread.join()


def test_cached_probe_or_html_blocks_post_and_never_discloses_digest() -> None:
    for status in (200, 204, 403):
        with patch("scripts.muse_dispatch._exchange", return_value=(status, Message())) as send:
            with pytest.raises(DropFailed, match="probe_"):
                post("test-only.trycloudflare.com", DATA, 15)
            send.assert_called_once()
            req = send.call_args.args[0]
            assert req.get_method() == "HEAD" and not req.data
            assert req.full_url == URL and SHA not in str(req.header_items())
    with pytest.raises(DropFailed, match="invalid_target"):
        probe(URL + "?override", 1)


def test_successful_probe_does_not_imply_post_permission(tmp_path: Path) -> None:
    packet = tmp_path / "packet"
    packet.write_bytes(DATA)
    seen = []

    def exchange(req: urllib.request.Request, timeout: float) -> tuple[int, Message]:
        seen.append(req.get_method())
        headers = Message()
        if req.get_method() == "HEAD":
            headers["X-Paddock-Inbox"] = "v1"
            headers["X-Paddock-Probe"] = req.get_header("X-paddock-probe") or ""
            return 204, headers
        raise DropFailed("rejected_403_origin_unknown")

    with patch("scripts.muse_dispatch._exchange", side_effect=exchange):
        with pytest.raises(DropFailed, match="^rejected_403_origin_unknown$"):
            dispatch(URL, packet, SHA, int(time.time()) + 120)
        assert seen == ["HEAD", "POST"]


def test_no_identifying_fields_in_edge_diagnostics(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with listener(tmp_path / "inbox", SHA) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", trust_env=False) as c:
                assert c.head("/v1/drop", headers={"X-Paddock-Probe": "12"*16}).status_code == 204
                assert c.post("/v1/drop", content=b"private", headers={"Content-Type":"application/json"}).status_code == 403
                assert c.head("/v1/drop?private").status_code == 400
        finally:
            server.shutdown()
            thread.join()
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    for line, method, status in zip(lines, ["HEAD", "POST"], ["204", "403"], strict=True):
        prefix, kind, code, stamp = line.split()
        assert (prefix, kind, code) == ("DROP_HTTP", method, status)
        assert stamp.isdigit() and len(stamp) == 13


def test_dns_can_settle_but_gateway_denial_is_terminal() -> None:
    import socket

    with patch("urllib.request.build_opener") as opener:
        gateway = opener.return_value
        gateway.open.side_effect = urllib.error.URLError(socket.gaierror(-2, "private"))
        with pytest.raises(DropFailed, match="^probe_dns_unavailable$"):
            post("test-only.trycloudflare.com", DATA, 15)
        gateway.open.side_effect = urllib.error.URLError("private 403")
        with pytest.raises(DropFailed, match="^probe_gateway_error$"):
            post("test-only.trycloudflare.com", DATA, 15)
        assert [call.args[0].get_method() for call in gateway.open.call_args_list] == ["HEAD", "HEAD"]


def test_probe_retries_service_outage_without_sending_body(tmp_path: Path) -> None:
    packet = tmp_path / "packet"
    packet.write_bytes(DATA)
    waits: list[float] = []
    with patch("scripts.muse_dispatch._exchange", return_value=(503, Message())) as send:
        with pytest.raises(DropFailed, match="retry_limit"):
            dispatch(URL, packet, SHA, int(time.time()) + 90, pause=waits.append)
        assert waits == [5, 5]
        assert all(call.args[0].get_method() == "HEAD" for call in send.call_args_list)
        assert send.call_count == 3
