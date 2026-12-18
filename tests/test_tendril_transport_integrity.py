"""Existing Tendril scope must survive real HTTP transport and untrusted replies."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import BadStatusLine
import io
import json
import threading
import traceback
from urllib.error import HTTPError, URLError

import pytest

from selene.library_tendril import LibraryTendrilClient, LibraryTendrilConfig, MAX_REFERENCE_BYTES
from selene.source_backed_research import research_from_sources


def _client(opener=None, url="http://127.0.0.1:47832", timeout=5):
    return LibraryTendrilClient(LibraryTendrilConfig(True, url, "synthetic-fixture-secret", timeout_seconds=timeout), opener=opener)


class _Response:
    def __init__(self, raw):
        self.raw = raw
        self.read_sizes = []

    def __enter__(self): return self
    def __exit__(self, *_): pass
    def read(self, size=-1):
        self.read_sizes.append(size)
        return self.raw[:size if size >= 0 else None]


@contextmanager
def _server(*, redirect=None):
    calls = []
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            calls.append((self.command, self.path, self.headers.get("Authorization")))
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if redirect:
                self.send_response(redirect)
                self.send_header("Location", f"http://localhost:{self.server.server_port}/redirect-target")
                self.end_headers()
            else:
                body = json.dumps({"protocolVersion":"gloa-tendril/1", "status":"ok", "records":[]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        def do_GET(self):
            calls.append((self.command, self.path, self.headers.get("Authorization")))
            self.send_response(500)
            self.end_headers()
        def log_message(self, *_): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", calls
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        assert not thread.is_alive()


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_real_loopback_redirect_never_receives_a_followup_or_credential(code):
    with _server(redirect=code) as (url, calls):
        with pytest.raises(RuntimeError, match="redirect was blocked"):
            _client(url=url).query("synthetic reference")
        assert len(calls) == 1
        assert calls[0][:2] == ("POST", "/v1/tendril/requests")
        assert calls[0][2] == "Bearer synthetic-fixture-secret"


def test_environment_proxy_cannot_route_the_loopback_credential_elsewhere(monkeypatch):
    with _server() as (library, direct), _server() as (proxy, proxy_calls):
        monkeypatch.setenv("http_proxy", proxy)
        monkeypatch.setenv("HTTP_PROXY", proxy)
        monkeypatch.setenv("no_proxy", "")
        monkeypatch.setenv("NO_PROXY", "")
        assert _client(url=library).query("synthetic reference")["status"] == "ok"
        assert len(direct) == 1 and not proxy_calls


@pytest.mark.parametrize("url", [
    "http://user:password@127.0.0.1:47832", "http://127.0.0.1:47832?next=elsewhere",
    "http://127.0.0.1:47832#private", "http://127.0.0.1:0", "http://127.0.0.1:99999",
    "http://127.0.0.1:bad", "http://[::1", "http://127.0.0.1\n:47832", "http://127.0.0.1.example.invalid",
])
def test_invalid_base_url_is_not_ready_and_never_opens_transport(url):
    def never(*_, **__): raise AssertionError("transport must not run")
    client = _client(opener=never, url=url)
    assert not client.available()
    with pytest.raises(RuntimeError, match="loopback-only"):
        client.query("synthetic reference")


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan"), 61, "invalid"])
def test_invalid_timeout_is_not_ready_and_never_opens_transport(timeout):
    def never(*_, **__): raise AssertionError("transport must not run")
    client = _client(opener=never, timeout=timeout)
    assert not client.available()
    with pytest.raises(RuntimeError, match="timeout must be finite"):
        client.query("synthetic reference")


def test_bounded_read_rejects_oversized_reference_without_returning_partial_material():
    response = _Response(b"x" * (MAX_REFERENCE_BYTES + 2))
    with pytest.raises(RuntimeError, match="response exceeds"):
        _client(opener=lambda *_, **__: response).query("synthetic reference")
    assert response.read_sizes == [MAX_REFERENCE_BYTES + 1]


def test_oversized_request_never_opens_transport():
    def never(*_, **__): raise AssertionError("transport must not run")
    with pytest.raises(RuntimeError, match="request exceeds"):
        _client(opener=never).query("x" * MAX_REFERENCE_BYTES)


@pytest.mark.parametrize("body", [b"not JSON with synthetic-fixture-secret", b"\xffprivate-record"])
def test_bad_json_or_encoding_has_sanitized_status_and_traceback(body):
    try:
        _client(opener=lambda *_, **__: _Response(body)).query("synthetic reference")
    except RuntimeError as exc:
        assert "valid UTF-8 JSON" in str(exc)
        formatted = "".join(traceback.format_exception(exc))
        assert "synthetic-fixture-secret" not in formatted and "private-record" not in formatted
    else:
        pytest.fail("invalid response was accepted")


@pytest.mark.parametrize("value", [[], {"protocolVersion":"other"}, {"status":"ok"}])
def test_schema_and_protocol_mismatch_are_explicit(value):
    with pytest.raises(RuntimeError, match="unexpected protocol"):
        _client(opener=lambda *_, **__: _Response(json.dumps(value).encode())).query("synthetic reference")


@pytest.mark.parametrize("error", [URLError("synthetic-fixture-secret"), TimeoutError("synthetic-fixture-secret"), BadStatusLine("synthetic-fixture-secret")])
def test_transport_failure_does_not_leak_into_source_research_status(error):
    def fail(*_, **__): raise error
    result = research_from_sources({"prompt":"Find a synthetic reference", "consult_great_library":True}, library_client=_client(opener=fail))
    encoded = json.dumps(result)
    assert "consult_failed" in encoded and "Library Tendril service is unavailable" in encoded
    assert "synthetic-fixture-secret" not in encoded


def test_http_error_body_is_closed_without_reading_or_echoing():
    class NeverRead(io.BytesIO):
        def read(self, *_): raise AssertionError("raw error body must not be read")
    body = NeverRead(b"synthetic-fixture-secret and private reference")
    def fail(*_, **__):
        raise HTTPError("http://127.0.0.1", 403, "synthetic-fixture-secret", {}, body)
    with pytest.raises(RuntimeError, match=r"rejected \(HTTP 403\)") as caught:
        _client(opener=fail).query("synthetic reference")
    assert body.closed and "synthetic-fixture-secret" not in str(caught.value)
    assert caught.value.__suppress_context__


def test_proposal_still_uses_existing_review_only_envelope():
    captured = {}
    def send(request, **kwargs):
        captured.update(json.loads(request.data))
        return _Response(b'{"protocolVersion":"gloa-tendril/1","status":"proposal_received"}')
    result = _client(opener=send).create_proposal(title="Synthetic note", summary="For review", source_ids=["fixture:1"])
    assert result["status"] == "proposal_received"
    assert captured["mode"] == "propose" and captured["action"] == "create_proposal"
    assert captured["approval"] is None and captured["fallbackBehavior"] == "pause_and_report"
