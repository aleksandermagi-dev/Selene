from copy import deepcopy
import pytest

from selene.classroom import (update_classroom, send_classroom_turn, prepare_classroom_review,
    approve_classroom, reviewed_classroom_practice, reopen_classroom)
from selene.comprehension_integration import apply_conversational_principle
from selene.intelligence_os import reason_from_taught_consequences
from selene.module_router import route_request
from tests.test_cg2_goal_relations import _lesson as _goal_lesson
from tests.test_classroom import _prepare, _payload
from tests.test_conversational_teaching import _active_conn, _aleks_speaker


SCENARIO = "Let's explore: stored heat rises when the curtain closes."


def _lesson():
    lesson = _goal_lesson()
    model = lesson["causal_model"]
    # Stage is absent but immaterial; evidence changes an explicit exception.
    for effect in model["effects"]:
        effect["when"]["stage"] = "unfinished"
    model["effects"] += [{**effect, "when": {"purpose": "exploration", "stage": "ready"}}
        for effect in list(model["effects"])]
    model["exceptions"].append({"when": {"purpose": "exploration", "evidence": "conflicting"},
        "action": "evaluate", "because": "contradictory observations need examination before extending this relationship"})
    return lesson


def _approved(conn):
    cid = _prepare(conn)
    update_classroom(conn, _payload(cid, lesson=_lesson()))
    send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain both relationships and when the exception matters."))
    send_classroom_turn(conn, _payload(cid, action="apply", text="Let's explore this untested idea: collected water rises when the cover opens."))
    send_classroom_turn(conn, _payload(cid, action="apply", text="Please evaluate: collected water rises when the cover opens."))
    prepare_classroom_review(conn, _payload(cid, source_alignment=True))
    approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
    return cid


def test_materiality_witness_varies_one_field_and_preserves_reasons_and_conditional_assumptions():
    choice = reason_from_taught_consequences(_lesson()["causal_model"], {"purpose": "exploration"})
    assert choice["missing_fields"] == ["stage", "evidence"]
    proof = choice["materiality"]
    assert proof["material_fields"] == ["evidence"]
    witness = proof["witnesses"]["evidence"]
    assert witness["holding_context"] == {"stage": "ready"}
    assert {item["selected_action"] for item in witness["alternatives"]} == {"explore", "evaluate"}
    assert all(item["grounds"][0]["because"] for item in witness["alternatives"])
    supported = next(item for item in witness["alternatives"] if item["selected_action"] == "explore")
    assert supported["grounds"][0]["reason_path"]["goal_id"] == "develop"
    assert not proof["possible_contexts_are_facts"]
    result = apply_conversational_principle(_lesson(), SCENARIO)
    assert result["missing_field"] == "evidence"
    assert "the evidence conflicts" in result["why_it_matters"] and "ready for assessment" in result["why_it_matters"]


def test_changing_material_relationship_removes_question_and_irrelevant_wording_does_not():
    lesson = _lesson()
    lesson["causal_model"]["goal"] = "Unrelated prose cannot select an action."
    assert apply_conversational_principle(lesson, SCENARIO)["missing_field"] == "evidence"
    lesson["causal_model"]["exceptions"][-1]["action"] = "explore"
    result = apply_conversational_principle(lesson, SCENARIO)
    assert result["chosen_action"] == "explore"
    assert set(result["choice"]["unresolved_but_immaterial_fields"]) == {"stage", "evidence"}
    assert result["operation"]["substantive_application"]


def test_a_goal_link_change_can_make_the_same_missing_detail_immaterial():
    lesson = _lesson()
    lesson["causal_model"]["goal_relations"]["selected_goal"] = "assess"
    result = apply_conversational_principle(lesson, SCENARIO)
    assert result["chosen_action"] == "evaluate"  # Both ordinary and exceptional contexts.
    assert not result.get("question")


def test_known_material_detail_selects_work_without_asking_again():
    for phrase, action in [("untested", "explore"), ("with conflicting evidence", "evaluate")]:
        result = apply_conversational_principle(_lesson(), SCENARIO.replace("Let's explore", "Let's explore " + phrase))
        assert result["chosen_action"] == action
        assert not result.get("question")


def test_uniform_conflict_is_not_disguised_as_a_useful_context_question():
    lesson = _lesson()
    lesson["causal_model"]["exceptions"] = []
    effects = lesson["causal_model"]["effects"]
    effects += [{**deepcopy(row), "action": "clarify"} for row in list(effects) if row["action"] == "explore"]
    result = apply_conversational_principle(lesson, SCENARIO)
    assert not result["choice"]["materiality"]["material_fields"]
    assert not result.get("operation")


def test_different_relationship_structure_identifies_stage_instead_of_evidence():
    lesson = _lesson()
    model = lesson["causal_model"]
    model["exceptions"][-1]["when"] = {"purpose": "exploration", "stage": "ready"}
    for effect in model["effects"]:
        effect["when"].pop("stage")
        effect["when"]["evidence"] = "unexamined"
    originals = list(model["effects"])
    model["effects"] += [{**deepcopy(row), "when": {"purpose": "exploration", "evidence": value}}
        for value in ("supported", "conflicting") for row in originals]
    result = apply_conversational_principle(lesson, "Let's explore: the lamp dims after the screen closes.")
    assert result["missing_field"] == "stage"
    assert result["choice"]["materiality"]["material_fields"] == ["stage"]
    assert "still being developed, or ready for assessment" in result["question"]
    assert "screen" in result["scenario"]


def test_available_canonical_context_is_used_before_proposing_a_question():
    result = apply_conversational_principle(_lesson(), SCENARIO,
        meaning_frame={"conversational_situation": {"context": {"evidence": "conflicting"}}})
    assert result["chosen_action"] == "evaluate"
    assert "evidence" in result["meaning"]["context_inheritance"]["fields"]
    assert not result.get("question")


@pytest.mark.parametrize("scenario,entity", [(SCENARIO, "curtain"),
    ("Let's explore: the lamp dims after the screen closes.", "screen")])
def test_approved_material_question_is_primary_and_keeps_exact_resume_context_without_learning(tmp_path, scenario, entity):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn)
        before = conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id=(SELECT chat_session_id FROM selene_classroom_sessions WHERE id=?)", (cid,)).fetchone()[0]
        result = route_request(conn, "selene_chat.send", {"text": scenario, "speaker_envelope": _aleks_speaker()})["result"]
        question = result["classroom_practice"]
        assert question["kind"] == "material_question"
        assert result["visible_speech_seed"]["selected_source_id"] == "input_meaning_clarification"
        assert entity in result["candidate_text"] and "the evidence conflicts" in result["candidate_text"]
        assert "Is its evidence unexamined, supporting the proposal, or conflicting?" in result["candidate_text"]
        assert question["question_decision"]["maximum_questions"] == 1
        handoff = result["assistant_question_handoff"]
        assert handoff["clarification_basis"] == "reviewed_consequence_comparison"
        assert handoff["question"] == question["question_decision"]["question"]
        assert handoff["source_refs"] == question["source_refs"]
        resume = handoff["resume_context"]
        assert resume["scenario"] == scenario and resume["missing_field"] == "evidence"
        assert resume["obligation_id"]
        assert resume["automatic_resumption_implemented"]
        assert not result["learning_gap_invitation"]["offered"]
        # Supplying the distinction with the task reaches the existing operation.
        continued = route_request(conn, "selene_chat.send", {"session_id": result["session_id"],
            "text": scenario.replace("Let's explore", "Let's explore with conflicting evidence"),
            "speaker_envelope": _aleks_speaker()})["result"]
        assert continued["classroom_practice"]["decision"]["chosen_action"] == "evaluate"
        assert continued["answer_operations"]["results"][0]["source_result"] == "visible_conversation_owner:reviewed_taught_inquiry"
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id=(SELECT chat_session_id FROM selene_classroom_sessions WHERE id=?)", (cid,)).fetchone()[0] == before
    finally:
        conn.close()


@pytest.mark.parametrize("text", [
    "Good morning my friend!",
    "Let's explore: a diagnosis changes when a dosage changes.",
    "Let's explore an idea without a stated relationship.",
])
def test_missing_context_alone_cannot_capture_unrelated_or_domain_work(tmp_path, text):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        assert not reviewed_classroom_practice(conn, text, _aleks_speaker(), include_question=True)
    finally:
        conn.close()


def test_question_keeps_authority_and_review_guards(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn)
        assert not reviewed_classroom_practice(conn, SCENARIO, _aleks_speaker(), hard_boundary=True, include_question=True)
        speaker = {**_aleks_speaker(), "diagnostic": True}
        assert not reviewed_classroom_practice(conn, SCENARIO, speaker, include_question=True)
        guest = {**_aleks_speaker(), "claimed_speaker": "Guest", "authentication_strength": "self_asserted"}
        assert not reviewed_classroom_practice(conn, SCENARIO, guest, include_question=True)
        conn.execute("UPDATE selene_classroom_sessions SET practice_enabled=0 WHERE id=?", (cid,))
        assert not reviewed_classroom_practice(conn, SCENARIO, _aleks_speaker(), include_question=True)
        conn.execute("UPDATE selene_classroom_sessions SET practice_enabled=1 WHERE id=?", (cid,))
        reopen_classroom(conn, _payload(cid, lesson=_lesson(), reason="Review whether the evidence exception still serves this goal."))
        assert not reviewed_classroom_practice(conn, SCENARIO, _aleks_speaker(), include_question=True)
    finally:
        conn.close()


def test_multiple_reviewed_question_candidates_do_not_choose_by_recency(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        _approved(conn)
        assert not reviewed_classroom_practice(conn, SCENARIO, _aleks_speaker(), include_question=True)
    finally:
        conn.close()


def test_pending_lesson_question_cannot_guide_ordinary_chat(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        update_classroom(conn, _payload(cid, lesson=_lesson()))
        assert not reviewed_classroom_practice(conn, SCENARIO, _aleks_speaker(), include_question=True)
    finally:
        conn.close()


def test_material_question_does_not_take_over_a_mixed_request(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        result = route_request(conn, "selene_chat.send", {"text": SCENARIO + " Also calculate 2 + 2.",
            "speaker_envelope": _aleks_speaker()})["result"]
        assert not result["input_clarification"]["required"]
        assert result["classroom_practice"].get("kind") != "material_question"
    finally:
        conn.close()
