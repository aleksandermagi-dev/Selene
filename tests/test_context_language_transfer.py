"""Bounded input constructions transfer meaning, not a prescribed whole reply."""
import pytest

from selene.meaning_router import (
    classify_conversational_purpose, interpret_evidence_context, interpret_teaching_situation,
)
from selene.interaction_handoff import resolve_focused_task_reply
from selene.comprehension_integration import apply_conversational_principle
from selene.module_router import route_request
from tests.test_cg2_goal_relations import _lesson as goal_lesson
from tests.test_cg2_material_questions import _approved, SCENARIO, _lesson as material_lesson
from tests.test_classroom import _payload
from tests.test_conversational_teaching import _active_conn, _aleks_speaker
from selene.classroom import reopen_classroom


@pytest.mark.parametrize("text,head", [
    ("Help me play with this possibility.", "possibility"),
    ("Would you help us sketch those tentative hypotheses?", "hypotheses"),
    ("Please help me to play with a few alternatives.", None),
    ("Please help me to play with a few possibilities.", "possibilities"),
    ("I am playing with an initial proposal.", "proposal"),
    ("I want to develop our working hypotheses.", "hypotheses"),
    ("Sketch ideas.", "ideas"),
    ("Could we please develop these new plans?", "plans"),
])
def test_current_request_has_activity_and_conceptual_object_roles(text, head):
    result = classify_conversational_purpose(text)
    if head is None:
        assert result["purpose"] == "unspecified"
    else:
        assert result["purpose"] == "exploration"
        assert result["activity_interpretation"]["object_head"] == head
        assert result["inference_is_fact"] is False


@pytest.mark.parametrize("text", [
    "Please play with those blocks.", "Sketch the circuit.",
    "Do not play with this possibility.", "Help me not play with this possibility.",
    "If we play with these possibilities, what then?", "I might sketch these proposals.",
    "She asked me to help us develop this hypothesis.",
    "I said help me play with this idea.", 'The note says "help me play with this possibility".',
    "```text\nHelp me sketch these ideas.\n```", "Explain the phrase play with this possibility.",
])
def test_literal_noncurrent_and_protected_activities_do_not_gain_request_authority(text):
    assert classify_conversational_purpose(text)["purpose"] == "unspecified"


def test_existing_explicit_purpose_precedence_and_source_goal_remain():
    assert classify_conversational_purpose("Help me sketch this hypothesis, but please critique its assumptions.")["purpose"] == "evaluation"
    assert classify_conversational_purpose("Help me sketch this hypothesis; help me understand the distinction.")["purpose"] == "clarification"
    assert classify_conversational_purpose("Help me develop this.")["purpose"] == "exploration"
    prompt = "Help me play with this possibility: pooled ink spreads when the board tilts."
    results = [apply_conversational_principle(goal_lesson(goal), prompt) for goal in ["develop", "assess"]]
    assert [r["chosen_action"] for r in results] == ["explore", "evaluate"]
    assert results[0]["operation"]["basis"] == results[1]["operation"]["basis"]
    assert results[0]["choice"]["goal"] != results[1]["choice"]["goal"]


@pytest.mark.parametrize("text,value", [
    ("The measurements disagree.", "conflicting"),
    ("Our recorded observations conflict with each other.", "conflicting"),
    ("These results are contradictory.", "conflicting"),
    ("The reports contradict one another.", "conflicting"),
    ("Our measurements don't agree.", "conflicting"),
    ("The evidence is conflicting.", "conflicting"),
    ("conflicting", "conflicting"), ("It is supported.", "supported"),
    ("The evidence is unexamined.", "unexamined"), ("Not yet tested.", "unexamined"),
])
def test_evidence_assertion_and_direct_field_answer_share_one_meaning_owner(text, value):
    result = interpret_evidence_context(text)
    assert result["value"] == value and result["complete_answer"]
    assert not result["verified_external_fact"] and not result["teaching_or_memory_authority"]
    assert interpret_teaching_situation(text)["context"]["evidence"] == value


@pytest.mark.parametrize("text", [
    "The measurements agree.", "The measurements do not disagree.", "The evidence is not conflicting.",
    "If the measurements disagree.", "The measurements might disagree.", "The measurements disagree?",
    'The note says "The measurements disagree."', "The teacher said reports disagree.",
    "Explain why observations conflict.", "```text\nThe measurements disagree.\n```",
    "The people disagree.", "The measurements disagree with me.", '"conflicting"',
    "No conflicting evidence.", "Is there conflicting evidence?", "The measurements disagreed yesterday.",
])
def test_unsupported_or_nonasserted_evidence_does_not_become_a_complete_answer(text):
    result = interpret_evidence_context(text)
    assert not result["complete_answer"]
    assert result["value"] == ""


def test_competing_local_evidence_cannot_borrow_a_resolved_value_or_swallow_extra_work():
    text = "The reports disagree. The controlled comparison supports the proposal."
    result = interpret_evidence_context(text)
    assert set(result["competing_values"]) == {"conflicting", "supported"}
    assert not result["value"] and not result["complete_answer"]
    inherited = {"conversational_situation": {"context": {"evidence": "supported"}}}
    assert not interpret_teaching_situation(text, meaning_frame=inherited)["context"]["evidence"]
    assert not interpret_evidence_context("The measurements disagree. Calculate 2 + 2.")["complete_answer"]


def _task(state="open"):
    return {"state": state, "missing_field": "evidence", "scenario": SCENARIO,
            "remaining_turns": 8, "known_context": {"purpose": "exploration"}}


def test_natural_answers_keep_the_existing_task_lifecycle_and_question_scope():
    result = resolve_focused_task_reply("The measurements disagree.", _task())
    assert result["action"] == "resume" and result["clarified_context"]["evidence"] == "conflicting"
    assert result["answer_interpretation"]["owner"] == "meaning_router"
    assert resolve_focused_task_reply("The measurements disagree.", _task("suspended"))["action"] == "none"
    assert resolve_focused_task_reply("Back to the heat question: The measurements disagree.", _task("suspended"))["action"] == "resume"
    assert resolve_focused_task_reply("Back to the heat question: The measurements disagree?", _task("suspended"))["action"] == "none"
    assert resolve_focused_task_reply("Back to the ink question: The measurements disagree.", _task("suspended"))["action"] == "none"
    assert resolve_focused_task_reply("The measurements disagree. Calculate 2 + 2.", _task())["action"] == "none"
    assert resolve_focused_task_reply("The measurements disagree.", {**_task(), "remaining_turns": 0})["state"] == "expired"


@pytest.mark.parametrize("reply", ["The measurements disagree.", "These results are contradictory.", "Our reports don't agree."])
def test_actual_chat_returns_natural_answer_to_source_and_preserves_raw_message(tmp_path, reply):
    conn = _active_conn(tmp_path)
    try:
        _approved(conn)
        before = conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id IN (SELECT chat_session_id FROM selene_classroom_sessions)").fetchone()[0]
        first = route_request(conn, "selene_chat.send", {"text": SCENARIO, "speaker_envelope": _aleks_speaker()})["result"]
        result = route_request(conn, "selene_chat.send", {"text": reply, "session_id": first["session_id"], "speaker_envelope": _aleks_speaker()})["result"]
        assert result["focused_task_state"]["question_message_id"] == first["assistant_message_id"]
        assert result["focused_task_state"]["answer_interpretation"]["complete_answer"]
        assert result["classroom_practice"]["decision"]["chosen_action"] == "evaluate"
        assert result["answer_operations"]["results"][0]["source_result"] == "visible_conversation_owner:reviewed_taught_inquiry"
        assert "curtain" in result["candidate_text"]
        raw = conn.execute("SELECT content FROM selene_chat_messages WHERE session_id=? AND role='user' ORDER BY id DESC LIMIT 1", (first["session_id"],)).fetchone()[0]
        assert raw == reply
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id IN (SELECT chat_session_id FROM selene_classroom_sessions)").fetchone()[0] == before
    finally:
        conn.close()


def test_reopened_source_still_expires_natural_answer(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn)
        first = route_request(conn, "selene_chat.send", {"text": SCENARIO, "speaker_envelope": _aleks_speaker()})["result"]
        reopen_classroom(conn, _payload(cid, lesson=material_lesson(), reason="Review the distinction again."))
        result = route_request(conn, "selene_chat.send", {"text": "The measurements disagree.", "session_id": first["session_id"], "speaker_envelope": _aleks_speaker()})["result"]
        assert result["focused_task_state"]["state"] == "expired"
        assert not result["classroom_practice"]
    finally:
        conn.close()
