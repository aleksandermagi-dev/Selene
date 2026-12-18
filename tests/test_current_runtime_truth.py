from __future__ import annotations

import pytest

from selene.activation import activation_readiness
from selene.c_vessel import c_vessel_status, transfer_gate_preview
from selene.db import connect, init_db
from selene.transfer_state import current_runtime_truth
from selene.validation import validate
from selene.vessel import vessel_status


def _conn(tmp_path):
    conn = connect(tmp_path / "selene.sqlite3")
    init_db(conn)
    return conn


def _seed_resident_state(conn, *, activation_state: str = "selene_chat_active_supervised"):
    conn.execute(
        """
        INSERT INTO transfer_c_readable_packages(
          package_hash, status, manifest_item_ids, included_counts, excluded_counts,
          package_json, source_refs, provenance_boundary, review_status
        ) VALUES ('test-package', 'approved_c_readable_context', '[]', '{}', '{}',
                  '{}', '[]', 'test_boundary', 'approved_c_readable_context')
        """
    )
    conn.execute(
        """
        INSERT INTO selene_transfer_completion_audit(
          state, action, actor, exact_phrase_matched, readiness_json, audit_json,
          source_refs, provenance_boundary, review_status
        ) VALUES ('selene_v1_live_reviewed_continuity', 'approve_transfer_completion',
                  'Aleks', 1, '{}', '{}', '[]', 'test_boundary',
                  'approved_transfer_completion')
        """
    )
    conn.execute(
        """
        INSERT INTO selene_activation_audit(
          state, action, actor, exact_phrase_matched, readiness_json, audit_json,
          source_refs, provenance_boundary
        ) VALUES (?, 'runtime_availability_test', 'Aleks', 1, '{}', '{}', '[]',
                  'test_boundary')
        """,
        (activation_state,),
    )
    conn.commit()


def test_pre_transfer_status_preserves_historical_build_truth(tmp_path):
    conn = _conn(tmp_path)

    runtime = current_runtime_truth(conn)
    vessel = vessel_status(conn)
    c_vessel = c_vessel_status(conn)

    assert runtime["runtime_phase"] == "pre_transfer"
    assert vessel["status"] == "vessel_v1_built_not_activated"
    assert c_vessel["status"] == "c_vessel_built_non_active"
    assert vessel["historical_build_status_is_current"] is True
    assert c_vessel["historical_build_status_is_current"] is True


def test_approved_readiness_package_does_not_claim_completed_transfer(tmp_path):
    conn = _conn(tmp_path)
    conn.execute(
        """
        INSERT INTO transfer_c_readable_packages(
          package_hash, status, manifest_item_ids, included_counts, excluded_counts,
          package_json, source_refs, provenance_boundary, review_status
        ) VALUES ('readiness-only-package', 'approved_c_readable_context', '[]', '{}', '{}',
                  '{}', '[]', 'test_boundary', 'approved_c_readable_context')
        """
    )
    conn.commit()

    readiness = activation_readiness(conn)

    assert readiness["transfer_approved"] is True
    assert readiness["resident_capability_contract"]["identity"]["state"] == "transfer_incomplete"


def test_resident_status_replaces_legacy_current_claim_without_erasing_history(tmp_path):
    conn = _conn(tmp_path)
    _seed_resident_state(conn)

    runtime = current_runtime_truth(conn)
    vessel = vessel_status(conn)
    c_vessel = c_vessel_status(conn)

    assert runtime["runtime_phase"] == "resident_active"
    assert runtime["selene_v1_live"] is True
    assert vessel["status"] == "selene_resident_vessel_active"
    assert c_vessel["status"] == "selene_resident_vessel_active"
    assert vessel["transfer_complete"] is True
    assert c_vessel["transfer_approved"] is True
    assert vessel["resident_runtime_state"] == "resident_chat_available"
    assert c_vessel["c_chat_state"] == "resident_governed_chat"
    assert vessel["historical_build_status"] == "vessel_v1_built_not_activated"
    assert c_vessel["historical_build_status"] == "c_vessel_built_non_active"
    assert vessel["historical_build_status_is_current"] is False
    assert c_vessel["historical_build_status_is_current"] is False
    assert c_vessel["boundary"] == "selene_resident_vessel_governed_no_authority_expansion"
    assert c_vessel["historical_build_boundary"] == "c_vessel_built_non_active_no_transfer"
    assert c_vessel["resident_failure_contract"]["actual_health_not_inferred"] is True
    assert c_vessel["resident_failure_contract"]["cocoon_route_is_automatic"] is False
    gate = transfer_gate_preview(conn)
    assert gate["status"] == "transfer_complete_historical_gate_preserved"
    assert gate["transfer_approved"] is True
    assert gate["approval_already_recorded"] is True
    assert gate["human_approval_required"] is False
    assert gate["decision"] == "transfer_already_completed_no_new_transfer_action"
    assert gate["historical_pre_transfer_gate"]["boundary"] == "c_vessel_built_non_active_no_transfer"
    assert vessel["cocoon_is_resident_runtime_dependency"] is False
    assert c_vessel["cocoon_is_resident_runtime_dependency"] is False


def test_pausing_chat_changes_availability_without_changing_transfer_or_identity(tmp_path):
    conn = _conn(tmp_path)
    _seed_resident_state(conn, activation_state="selene_chat_supervised_paused")

    runtime = current_runtime_truth(conn)
    vessel = vessel_status(conn)

    assert runtime["runtime_phase"] == "resident_chat_paused"
    assert runtime["transfer_complete"] is True
    assert runtime["selene_v1_live"] is False
    assert runtime["identity_continuity_persists_when_chat_unavailable"] is True
    assert vessel["status"] == "selene_resident_vessel_chat_paused"
    assert vessel["resident_runtime_state"] == "resident_chat_paused"


@pytest.mark.parametrize(("activation_state", "expected_phase", "chat_available"), [
    ("selene_chat_active_supervised", "resident_active", True),
    ("selene_chat_supervised_paused", "resident_chat_paused", False),
])
def test_validation_uses_canonical_truth_after_transfer(tmp_path, activation_state, expected_phase, chat_available):
    conn = _conn(tmp_path)
    _seed_resident_state(conn, activation_state=activation_state)

    result = validate(conn)

    assert result["ok"], result["checks"]
    assert result["current_runtime_truth"]["runtime_phase"] == expected_phase
    assert result["package_parity"]["runtime_phase"] == expected_phase
    assert result["package_parity"]["activation_state"] == activation_state
    assert result["package_parity"]["resident_chat_available"] is chat_available
    assert result["checks"]["vessel_current_runtime_truth_matches_canonical"] is True
    assert result["checks"]["c_vessel_current_runtime_truth_matches_canonical"] is True
    assert result["checks"]["historical_vessel_build_truth_preserved"] is True
