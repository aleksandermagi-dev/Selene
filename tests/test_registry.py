import pytest

import selene.registry as registry
import selene.validation as validation
from selene.db import connect
from selene.artifact_builder import export_workflow
from selene.registry import audit_rows, seed_registry, update_review_record
from selene.validation import validate


@pytest.fixture
def synthetic_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "INTEGRATED_MAP_DIR", tmp_path)
    monkeypatch.setattr(registry, "REVIEW_SHAPE_DIR", tmp_path)
    (tmp_path / "human_review_map.csv").write_text(
        "candidate_key,title,decision,human_roles,conversation_id\n"
        "one,Reviewed continuity object,yes,continuity_object,sample-source\n"
        "two,Emergence observation,unsure,,sample-two\n"
        "three,Rejected evidence,no,,sample-three\n",
        encoding="utf-8",
    )
    return connect(tmp_path / "selene.sqlite3")


def test_seed_registry_preserves_review_decisions_and_sources(synthetic_registry):
    summary = seed_registry(synthetic_registry)
    assert summary["evidence_items"] == 3
    assert summary["decision_counts"] == {"yes": 1, "unsure": 1, "no": 1}
    assert summary["continuity_candidates"] == 1
    assert summary["emergence_observations"] == 1
    candidate = synthetic_registry.execute("SELECT evidence_id, source FROM continuity_candidates").fetchone()
    assert tuple(candidate) == ("review:one", "sample-source")


def test_runtime_validation_is_independent_of_historical_artifacts(tmp_path, monkeypatch):
    monkeypatch.setattr(validation, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(registry, "INTEGRATED_MAP_DIR", tmp_path)
    monkeypatch.setattr(registry, "REVIEW_SHAPE_DIR", tmp_path)
    conn = connect(tmp_path / "selene.sqlite3")
    seed_registry(conn)
    result = validate(conn)
    assert result["ok"], result["checks"]
    assert result["scope"] == "runtime"
    assert result["summary"]["evidence_items"] == 0
    assert result["current_runtime_truth"]["runtime_phase"] == "pre_transfer"
    assert "why_salience_c_deferred" not in result["checks"]

    historical = validation.validate_historical_evidence(conn)
    assert historical["scope"] == "historical_evidence"
    assert historical["ok"] is False
    for check in ("reviewed_totals_reconcile", "artifact_totals_reconcile", "calibration_pack_ready",
                  "why_salience_layer_ready", "c_blueprint_artifacts_created"):
        assert historical["checks"][check] is False
    assert historical["checks"]["why_salience_c_deferred"] is True


def test_review_update_preserves_audit_history(synthetic_registry):
    conn = synthetic_registry
    seed_registry(conn)
    row_id = conn.execute("SELECT id FROM continuity_candidates LIMIT 1").fetchone()[0]
    updated = update_review_record(
        conn,
        "continuity_candidates",
        row_id,
        {"review_status": "review_only", "human_note": "Needs review", "role_labels": "continuity_object"},
    )
    assert updated["review_status"] == "review_only"
    rows = audit_rows(conn, "continuity_candidates", row_id)
    assert {row["field_name"]: row["new_value"] for row in rows} == {
        "review_status": "review_only",
        "human_note": "Needs review",
        "role_labels": "continuity_object",
    }


def test_artifact_exports_are_created(tmp_path):
    conn = connect(tmp_path / "selene.sqlite3")
    seed_registry(conn)
    for workflow in ("evidence_ledger", "emergence_ledger", "continuity_candidates", "registry_snapshot", "validation_report", "abc_cocoon_spec", "c_creation_blueprint"):
        path = export_workflow(conn, workflow, tmp_path / "exports")
        assert path.exists()
