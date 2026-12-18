from copy import deepcopy
import json

import pytest

from selene.comprehension_integration import apply_conversational_principle
from selene.intelligence_os import reason_from_taught_consequences
from selene.meaning_router import interpret_teaching_situation
from selene.registry import truncate
from selene.classroom import prepare_classroom_review, approve_classroom, send_classroom_turn
from tests.test_classroom import LESSON, _prepare, _payload
from tests.test_conversational_teaching import _active_conn


def test_changed_consequences_change_the_actual_operation_under_the_same_purpose():
    text = "Let's explore: the recorded volume rises when the valve opens."
    first = apply_conversational_principle(LESSON, text)
    revised = deepcopy(LESSON)
    revised["causal_model"]["effects"][0].update(impact="undermines", because="this particular development would obscure the critical assumption")
    revised["causal_model"]["effects"][1].update(impact="supports", because="examining the stated assumption preserves the present inquiry")
    second = apply_conversational_principle(revised, text)
    assert first["chosen_action"] == "explore"
    assert second["chosen_action"] == "evaluate"
    assert first["purpose"] == second["purpose"]
    assert first["operation"]["basis"] == second["operation"]["basis"]
    assert first["operation"]["semantic_propositions"] != second["operation"]["semantic_propositions"]
    assert "valve" in json.dumps(second["operation"])
    assert not second["operation"]["established_fact_claimed"]


def test_a_taught_conversational_method_does_not_replace_existing_domain_boundaries():
    result = apply_conversational_principle(LESSON, "Let's explore: a diagnosis changes when a dosage changes.")
    assert result["status"] == "domain_owner_required"
    assert not result["semantic_propositions"]
    assert result["operation"]["existing_domain_boundary_preserved"]


def test_unknown_and_conflicting_consequences_form_a_material_gap_instead_of_recency_wins():
    model = deepcopy(LESSON["causal_model"])
    model["exceptions"].append({"when": {"purpose": "exploration", "evidence": "conflicting"}, "action": "evaluate", "because": "contradictory observations need examination before extending this relationship"})
    unknown = reason_from_taught_consequences(model, {"purpose": "exploration"})
    assert unknown["status"] == "context_needed" and unknown["missing_fields"] == ["evidence"]
    selected = reason_from_taught_consequences(model, {"purpose": "exploration", "evidence": "conflicting"})
    assert selected["selected_action"] == "evaluate"
    model["exceptions"].append({**model["exceptions"][-1], "action": "clarify"})
    held = reason_from_taught_consequences(model, {"purpose": "exploration", "evidence": "conflicting"})
    assert held["status"] == "conflicting_consequences" and not held["selected_action"]


def test_duplicate_effects_cannot_outvote_a_conflict_and_immaterial_unknowns_do_not_force_questions():
    model = deepcopy(LESSON["causal_model"])
    model["effects"].extend([deepcopy(model["effects"][0]), {**model["effects"][0], "impact": "undermines"}])
    held = reason_from_taught_consequences(model, {"purpose": "exploration"})
    assert held["status"] == "conflicting_consequences" and not held["selected_action"]
    model = deepcopy(LESSON["causal_model"])
    for effect in model["effects"]:
        effect["when"]["stage"] = "unfinished"
    model["effects"] += [{**row, "when": {"purpose": "exploration", "stage": "ready"}} for row in list(model["effects"])]
    result = reason_from_taught_consequences(model, {"purpose": "exploration"})
    assert result["selected_action"] == "explore"
    assert result["unresolved_but_immaterial_fields"] == ["stage"]


def test_changing_the_prepared_stage_or_retained_method_cannot_invent_learning(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        prepared = prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        concept_id = prepared["item"]["concept_id"]
        stage = deepcopy(prepared["lifecycle"]["item"]["express"])
        stage["analogies"] = ["An analogy inserted after the learner messages were recorded."]
        conn.execute("UPDATE selene_teaching_lifecycles SET express_json=? WHERE concept_id=?", (json.dumps(stage), concept_id))
        conn.commit()
        with pytest.raises(ValueError, match="invented learner evidence"):
            approve_classroom(conn, _payload(cid, aleks_approved=True))
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        concept = conn.execute("SELECT payload_json FROM selene_comprehension_concepts WHERE id=?", (concept_id,)).fetchone()
        source = json.loads(concept[0])
        source["source_metadata"]["classroom_practice"]["causal_model"]["goal"] = "An unrelated purpose substituted after review."
        conn.execute("UPDATE selene_comprehension_concepts SET payload_json=? WHERE id=?", (json.dumps(source), concept_id))
        conn.commit()
        with pytest.raises(ValueError, match="differs from the reviewed"):
            approve_classroom(conn, _payload(cid, aleks_approved=True))
    finally:
        conn.close()


@pytest.mark.parametrize("text,purpose", [
    ("This is a half-formed idea; give it room to develop.", "exploration"),
    ("What evidence would disprove this relationship?", "evaluation"),
    ("I cannot distinguish the observation from its interpretation.", "clarification"),
    ('The note says "what evidence would disprove this relationship?".', "unspecified"),
])
def test_contextual_purpose_uses_a_relationship_and_keeps_quoted_requests_as_material(text, purpose):
    assert interpret_teaching_situation(text)["context"]["purpose"] == purpose


def test_review_uses_actual_artifacts_and_honest_unobserved_forms(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        detail = prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        stage = detail["lifecycle"]["item"]["express"]
        assert stage["analogies"] == []
        assert stage["unobserved_forms"]["analogies"]["state"] == "not_observed"
        assert stage["learner_evidence_manifest"]["scaffolding_counted_as_learner_evidence"] is False
        assert stage["correction_response"] == truncate(detail["item"]["evidence"]["counterapplication"]["text"], 1800)
        # There is no generic, orchestration-authored unresolved learner question.
        assert detail["lifecycle"]["item"]["integrate"]["unresolved_questions"] == []
        evidence = detail["item"]["evidence"]
        evidence["application"]["text"] = "This is an invented learner response that was never recorded."
        conn.execute("UPDATE selene_classroom_sessions SET evidence_json=? WHERE id=?", (json.dumps(evidence), cid))
        conn.commit()
        with pytest.raises(ValueError, match="actual learner messages"):
            approve_classroom(conn, _payload(cid, aleks_approved=True))
    finally:
        conn.close()


def test_a_missing_basis_question_resumes_the_original_example_with_attributed_relationship(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        scenario = "Let's explore a collecting tray."
        detail = send_classroom_turn(conn, _payload(cid, action="apply", text=scenario))
        pending = detail["item"]["evidence"]["pending_application"]
        assert pending["missing_field"] == "relational_basis"
        resumed = send_classroom_turn(conn, _payload(cid, action="clarify_application", question_message_id=pending["question_message_id"], text="The tray fills when rain falls."))
        application = resumed["item"]["evidence"]["application"]
        assert application["scenario"] == scenario
        assert application["decision"]["operation"]["basis"]["condition"] == "rain falls"
        assert application["clarification"]["field"] == "relational_basis"
        assert "without" in application["text"].lower()
    finally:
        conn.close()
