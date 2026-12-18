"""Measurement checks must preserve roles, polarity, identity and isolation."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3

import pytest

from scripts.evaluation.run_text_capability_baseline import (
    DEFAULT_CASES, digest, evidence_words, isolated_data, load_cases, rescore,
    score_turn, _learning_state,
)


def test_visible_typography_and_contractions_do_not_erase_negation():
    trace = {"visible_reply": "The condition (the panel doesn't open) accompanies the outcome (frost doesn't increase).",
             "operation": {"basis": {"condition": "the panel does not open", "outcome": "frost does not increase"}}}
    expected = {"basis": {"condition": "the panel does not open", "outcome": "frost does not increase"}}
    assert all(score_turn(trace, expected).values())
    trace["visible_reply"] = "The panel opens and frost increases."
    checks = score_turn(trace, expected)
    assert not checks["visible_condition"] and not checks["visible_outcome"]
    assert evidence_words("can't") != evidence_words("can")


def test_matching_all_words_cannot_hide_swapped_structured_roles():
    trace = {"visible_reply": "the flap closes; collected dew increases",
             "operation": {"basis": {"outcome": "the flap closes", "condition": "collected dew increases"}}}
    checks = score_turn(trace, {"basis": {"condition": "the flap closes", "outcome": "collected dew increases"}})
    assert checks["visible_condition"] and checks["visible_outcome"]
    assert not checks["structured_condition"] and not checks["structured_outcome"]


def test_material_question_requires_source_receipt_and_visible_question():
    trace = {"question_required": True, "question_text": 'For "this proposal.": Is the evidence conflicting?',
             "visible_reply": 'For "this proposal. ": Is the evidence conflicting?',
             "task_state": {"missing_field": "evidence", "obligation_id": "o1", "concept_id": 7, "lesson_fingerprint": "current"}}
    assert all(score_turn(trace, {"question_field": "evidence"}).values())
    trace["task_state"].pop("lesson_fingerprint")
    assert not score_turn(trace, {"question_field": "evidence"})["material_question_bound"]
    trace["visible_reply"] = "I still need context."
    assert not score_turn(trace, {"question_field": "evidence"})["material_question_visible"]


@pytest.mark.parametrize("mutation", ["duplicate", "path", "budget", "check"])
def test_case_set_rejects_unsafe_or_unbounded_specifications(tmp_path, mutation):
    data = json.loads(DEFAULT_CASES.read_text())
    if mutation == "duplicate": data["cases"].append(deepcopy(data["cases"][0]))
    if mutation == "path": data["cases"][0]["id"] = "../outside"
    if mutation == "budget": data["maximum_turns"] = 1
    if mutation == "check": data["cases"][0]["turns"][0]["expect"] = {"invented_check": True}
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError): load_cases(path)


def test_rescore_rejects_changed_tasks_without_engine_calls():
    data = load_cases()
    record = {"case_file_sha256": digest(DEFAULT_CASES), "set_id": data["set_id"], "synthetic_only": True,
              "cases": [{"id": c["id"], "fixture": c["fixture"], "turns": [{"prompt": "changed"} for _ in c["turns"]]} for c in data["cases"]]}
    with pytest.raises(ValueError, match="Prompt identity"):
        rescore(data, record, digest(DEFAULT_CASES))
    with pytest.raises(ValueError, match="identical"):
        rescore(data, record, "different_hash")


def test_learning_snapshot_detects_in_place_changes_not_only_new_rows():
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE TABLE selene_comprehension_concepts(id INTEGER, source TEXT)")
        conn.execute("INSERT INTO selene_comprehension_concepts VALUES(1,'original')")
        before = _learning_state(conn)
        conn.execute("UPDATE selene_comprehension_concepts SET source='changed' WHERE id=1")
        assert _learning_state(conn) != before
    finally:
        conn.close()


def test_isolated_data_restores_environment_and_removes_only_owned_temporary_state(monkeypatch, tmp_path):
    monkeypatch.setenv("SELENE_DATA_DIR", str(tmp_path / "prior-setting"))
    with pytest.raises(RuntimeError):
        with isolated_data() as temporary:
            assert temporary.exists() and temporary != tmp_path
            raise RuntimeError("stop")
    import os
    assert os.environ["SELENE_DATA_DIR"] == str(tmp_path / "prior-setting")
    assert not temporary.exists()
