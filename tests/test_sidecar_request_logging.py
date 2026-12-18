from __future__ import annotations

import json

import pytest

import selene.sidecar as sidecar_module
from selene.sidecar import SeleneHandler


@pytest.mark.parametrize("verbose", [False, True])
@pytest.mark.parametrize("response_kind", ["request", "error"])
def test_request_logging_removes_credentials_from_files_and_stderr(
    tmp_path, monkeypatch, capsys, verbose, response_kind
):
    monkeypatch.setattr(sidecar_module, "local_log_dir", lambda: tmp_path)
    if verbose:
        monkeypatch.setenv("SELENE_VERBOSE", "1")
    else:
        monkeypatch.delenv("SELENE_VERBOSE", raising=False)

    pairing = "synthetic-pairing-secret"
    legacy_pairing = "synthetic-legacy-pairing-secret"
    handler = object.__new__(SeleneHandler)
    handler.command = "GET"
    handler.path = f"/mobile?pairing={pairing}&pairing_code={legacy_pairing}"
    handler.requestline = f"GET {handler.path} HTTP/1.1"
    handler.client_address = ("127.0.0.1", 4242)

    if response_kind == "error":
        handler.log_error("Invalid request %s", handler.requestline)
    else:
        handler.log_request(200)

    log_path = tmp_path / "system-stabilization-debug.log"
    assert log_path.exists(), "Redaction must preserve useful request telemetry"
    log_text = log_path.read_text(encoding="utf-8")
    entries = [json.loads(line) for line in log_text.splitlines()]
    assert len(entries) == 1
    assert entries[0]["source"] == "sidecar_http"
    assert entries[0]["event"] == "request"
    assert entries[0]["method"] == "GET"
    assert entries[0]["path"] == "/mobile"
    assert entries[0]["client_scope"] == "local"

    captured = capsys.readouterr()
    for output in (log_text, captured.out, captured.err):
        assert pairing not in output
        assert legacy_pairing not in output
        assert "?" not in output
    if verbose:
        assert "GET /mobile" in captured.err
    else:
        assert captured.err == ""
