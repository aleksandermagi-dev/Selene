from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from selene import knowledge_reliability_demo as demo
from selene.module_router import route_request
from scripts.run_knowledge_reliability_demo import build_server, render_page


@pytest.fixture(scope="module")
def report():
    return demo.run_knowledge_reliability_demo()


def frames(report):
    return {frame["key"]: frame for frame in report["frames"]}


def test_all_database_access_is_disposable_and_no_private_state_created(monkeypatch, tmp_path):
    sentinel = tmp_path / "resident.sqlite3"
    sentinel.write_bytes(b"resident must not be opened or modified")
    monkeypatch.setenv("SELENE_DB_PATH", str(sentinel))
    monkeypatch.setenv("SELENE_DATA_DIR", str(tmp_path))
    original = sqlite3.connect
    opened = []

    def checked_connect(database, *args, **kwargs):
        path = Path(database)
        assert path.name == "synthetic.sqlite3"
        assert path.parent.name.startswith("selene-knowledge-demo-")
        assert not path.exists()  # No previously populated state can be supplied.
        opened.append(path)
        return original(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", checked_connect)
    result = demo.run_knowledge_reliability_demo()
    assert len(opened) == 1
    assert all(not path.parent.exists() for path in opened)
    assert sentinel.read_bytes() == b"resident must not be opened or modified"
    assert result["state_boundary"]["temporary_database_deleted"] is True
    assert not any(result["state_boundary"]["personal_memory_counts"].values())


def test_failed_run_closes_and_deletes_its_disposable_database(monkeypatch):
    opened = []
    original = demo.connect

    def track_connect(path):
        opened.append(path)
        return original(path)

    def fail(conn):
        raise RuntimeError("synthetic interruption")

    monkeypatch.setattr(demo, "connect", track_connect)
    monkeypatch.setattr(demo, "_run", fail)
    with pytest.raises(RuntimeError, match="synthetic interruption"):
        demo.run_knowledge_reliability_demo()
    assert len(opened) == 1
    assert not opened[0].parent.exists()


def test_v1_cannot_answer_until_real_approval_and_evidence_is_required(report, monkeypatch):
    f = frames(report)
    for key in ("source_v1", "review_v1"):
        assert f[key]["answer"]["text"] == ""
        assert f[key]["answer"]["active_concept_ids"] == []
    assert "30-day" in f["approved_v1"]["answer"]["text"]
    assert f["approved_v1"]["answer"]["active_concept_ids"] == [1]
    assert f["approved_v1"]["approval"]["approval_actor"] == "Aleks"
    original = demo._call
    checked = []

    def with_negative_gate_check(conn, route, payload):
        result = original(conn, route, payload)
        if route == "teaching.lifecycle.acquire":
            with pytest.raises(ValueError, match="complete Acquire"):
                route_request(conn, "teaching.lifecycle.approve", {
                    "concept_id": payload["concept_id"],
                    "aleks_approved": True, "approval_actor": "Aleks",
                })
            checked.append(True)
        return result

    monkeypatch.setattr(demo, "_call", with_negative_gate_check)
    demo.run_knowledge_reliability_demo()
    assert checked == [True, True]


def test_unresolved_correction_preserves_parent_but_suppresses_ordinary_use(report):
    f = frames(report)
    original = f["approved_v1"]["history"][0]
    for key in ("correction_open", "review_v2"):
        frame = f[key]
        assert frame["answer"]["text"] == ""
        assert frame["answer"]["active_concept_ids"] == []
        parent, child = frame["history"]
        assert parent["central_claim"] == original["central_claim"]
        assert parent["state"] == "reopened_for_revision"
        assert parent["chat_use_permission"] == "not_active_until_revision_approved"
        assert child["parent_concept_id"] == parent["id"]
        assert child["chat_use_permission"] == "not_active_until_approved"
    assert report["receipts"]["correction"]["unresolved_correction"] is True


def test_approved_v2_is_sole_winner_and_answer_uses_real_v2_basis(report):
    frame = frames(report)["approved_v2"]
    parent, child = frame["history"]
    assert parent["state"] == "superseded"
    assert parent["superseded_by_concept_id"] == child["id"]
    assert frame["answer"]["active_concept_ids"] == [child["id"]]
    assert "60 days" in frame["answer"]["text"]
    assert "30" not in frame["answer"]["text"]
    assert frame["answer"]["basis"]["concept_id"] == child["id"]
    receipt = report["receipts"]["final_lineage"]
    assert receipt["active_winner_count"] == 1
    assert receipt["active_winner_concept_id"] == child["id"]
    assert receipt["unresolved_correction"] is False


def test_provenance_learning_evidence_and_correction_ancestry_remain_visible(report):
    refs = [document["source_ref"] for document in report["documents"]]
    f = frames(report)
    assert f["approved_v1"]["answer"]["source_refs"] == refs[:1]
    assert f["approved_v2"]["answer"]["source_refs"] == refs
    assert report["receipts"]["final_lineage"]["lineage_concept_ids"] == [1, 2]
    for key in ("review_v1", "review_v2"):
        t = f[key]["teaching"]
        assert t["express"]["understanding_evaluation"]["sufficient"] is True
        assert t["express"]["source_alignment_confirmed"] is True
        assert t["express"]["source_parroting_check"]["passed"] is True
        assert t["express"]["limits"] and t["express"]["counterexamples"]
        assert t["acquire"]["source_role_receipt"]["inference_remains_distinct_from_source_statement"]
        assert t["integrate"]["instructional_why_receipt"]["unresolved_uncertainty"]


def test_reruns_are_deterministic_and_portable_page_is_replay_only(report):
    assert demo.run_knowledge_reliability_demo() == report
    page = render_page(report).decode("utf-8")
    assert "let report = {" in page
    assert 'const token = "";' in page
    assert "__DEMO_REPORT__" not in page
    assert "textContent" in page
    unsafe = dict(report, scenario="</script><script>alert(1)</script>")
    assert "</script><script>alert(1)</script>" not in render_page(unsafe).decode()


def test_loopback_runner_only_allows_empty_same_origin_authenticated_fresh_runs(report):
    server = build_server(0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(url, timeout=5) as response:
            page = response.read().decode()
            assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        token = json.loads(re.search(r"const token = (.*);", page)[1])
        with pytest.raises(HTTPError) as error:
            urlopen(Request(url + "/run", method="POST"), timeout=5)
        assert error.value.code == 403
        with pytest.raises(HTTPError) as error:
            urlopen(Request(url, headers={"Host": "evil.example"}), timeout=5)
        assert error.value.code == 403
        for origin, body in (("https://evil.example", None), (url, b"arbitrary teaching")):
            with pytest.raises(HTTPError) as error:
                urlopen(Request(url + "/run", data=body, method="POST",
                                headers={"Origin": origin, "X-Demo-Token": token}), timeout=5)
            assert error.value.code == 403
        with urlopen(Request(url + "/run", method="POST", headers={"Origin": url, "X-Demo-Token": token}), timeout=5) as response:
            assert json.loads(response.read()) == report
        with pytest.raises(HTTPError) as error:
            urlopen(url + "/api/status", timeout=5)
        assert error.value.code == 404
    finally:
        server.shutdown()
        worker.join(timeout=5)
        server.server_close()
