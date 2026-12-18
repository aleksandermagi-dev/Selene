"""Context reaches the existing obligation owner; completed work reaches speech."""
from copy import deepcopy

import pytest

from selene.chat_intent import classify_chat_intent
from selene.conversation_spine import build_conversation_spine
from selene.conversational_teaching import build_learning_gap_owner_eligibility
from selene.meaning_router import interpret_teaching_situation
from selene.classroom import (prepare_classroom_review, approve_classroom,
                             reviewed_classroom_practice, reopen_classroom)
from selene.module_router import route_request
from tests.test_classroom import _prepare, _payload, _aleks_speaker, LESSON
from tests.test_conversational_teaching import _active_conn


def _spine(text, sources):
    return build_conversation_spine({"session_id": 83, "prompt": text,
        "intent_decision": classify_chat_intent(text),
        "pragmatic_plan": {"response_obligations": [
            {"id": f"request-{i}", "kind": "direct_request", "required": True, "source_text": source}
            for i, source in enumerate(sources)]}})


def test_existing_contextual_situation_is_shared_with_sole_request_and_local_meaning_wins():
    request = "Give it room to develop: stored heat rises when the curtain closes."
    text = "This is an unfinished possibility with no evidence yet. " + request
    spine = _spine(text, [request])
    frame = spine["open_obligations"][0]["meaning_context"]
    assert frame["conversational_situation"] == spine["canonical_meaning_frame"]["conversational_situation"]
    meaning = interpret_teaching_situation(request, meaning_frame=frame)
    assert meaning["context"] == {"purpose": "exploration", "stage": "unfinished",
                                  "evidence": "unexamined", "correction_scope": ""}
    assert meaning["context_inheritance"]["fields"] == ["purpose", "stage", "evidence"]
    assert meaning["purpose_interpretation"]["inference_is_fact"] is False
    overridden = interpret_teaching_situation(
        "Please evaluate the final design; repeated observations support it.", meaning_frame=frame)
    assert overridden["context"]["purpose"] == "evaluation"
    assert overridden["context"]["stage"] == "ready"
    assert overridden["context"]["evidence"] == "supported"
    assert overridden["context_inheritance"]["fields"] == []


def test_whole_turn_context_is_not_broadcast_to_several_requests_or_used_to_invent_one():
    request = "Give it room to develop: stored heat rises when the curtain closes."
    other = "Please evaluate: collected mist increases when the shield closes."
    text = "This is an unfinished possibility. " + request + " " + other
    mixed = _spine(text, [request, other])
    assert not any(item.get("meaning_context") for item in mixed["open_obligations"])
    statement = _spine("This is an unfinished possibility with room to develop.", [])
    assert not statement["open_obligations"]


@pytest.mark.parametrize("text", [
    'The note says "This is an unfinished possibility; give it room to develop."',
    "```text\nThis is an unfinished possibility; give it room to develop.\n```",
    "~~~text\nThis is an unfinished possibility; give it room to develop.\n~~~",
])
def test_protected_material_cannot_supply_contextual_purpose(text):
    assert interpret_teaching_situation(text)["context"]["purpose"] == "unspecified"


def _completed_packet():
    return {"canonical_ledger_used": True, "required_obligation_ids": ["request-1"],
        "results": [{"obligation_id": "request-1", "status": "completed", "operation_supported": True,
            "fields": {"answer": "A comparison can distinguish the proposed explanation."},
            "source_result": "visible_conversation_owner:reviewed_taught_inquiry",
            "expression_seed": "A comparison can distinguish the proposed explanation."}]}


def test_completed_canonical_operations_are_an_existing_answer_path():
    receipt = build_learning_gap_owner_eligibility(answer_operations=_completed_packet())
    assert receipt["available_owners"] == ["completed_operations"]
    assert receipt["all_answer_paths_exhausted"] is False
    assert receipt["writes_state"] is False


@pytest.mark.parametrize("mutation", ["empty", "partial", "mismatched", "pending", "unsupported", "fields", "source", "expression", "noncanonical", "flag_only"])
def test_incomplete_or_unproven_operation_receipts_do_not_suppress_genuine_gaps(mutation):
    packet = deepcopy(_completed_packet())
    result = packet["results"][0]
    if mutation == "empty": packet["required_obligation_ids"] = []
    elif mutation == "partial": packet["required_obligation_ids"].append("request-2")
    elif mutation == "mismatched": result["obligation_id"] = "different-request"
    elif mutation == "pending": result["status"] = "pending_realization"
    elif mutation == "unsupported": result["operation_supported"] = False
    elif mutation == "fields": result["fields"] = {}
    elif mutation == "source": result["source_result"] = ""
    elif mutation == "expression": result["expression_seed"] = ""
    elif mutation == "noncanonical": packet["canonical_ledger_used"] = False
    elif mutation == "flag_only": packet.update(results=[], all_supported_operations_complete=True)
    receipt = build_learning_gap_owner_eligibility(answer_operations=packet)
    assert receipt["all_answer_paths_exhausted"] is True


@pytest.mark.parametrize("prompt,action,outcome,condition", [
    ("This is an unfinished possibility; give it room to develop: collected mist increases when the shield closes.", "explore", "collected mist increases", "the shield closes"),
    ("This is a rough hypothesis. Give it room to develop: stored heat rises when the curtain closes.", "explore", "stored heat rises", "the curtain closes"),
    ("This is a tentative sketch; please give it room to develop: the lamp dims after the screen closes.", "explore", "the lamp dims", "the screen closes"),
    ("This is an unfinished possibility. Please evaluate: stored heat rises when the curtain closes.", "evaluate", "stored heat rises", "the curtain closes"),
    ("What evidence would disprove this relationship: collected mist increases when the shield closes?", "evaluate", "collected mist increases", "the shield closes"),
    ("Which observation could refute this relationship: the lamp dims after the screen closes?", "evaluate", "the lamp dims", "the screen closes"),
])
def test_actual_contextual_request_performs_primary_work_without_competing_unknown(tmp_path, prompt, action, outcome, condition):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        learner_count = conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id=(SELECT chat_session_id FROM selene_classroom_sessions WHERE id=?)", (cid,)).fetchone()[0]
        result = route_request(conn, "selene_chat.send", {"text": prompt, "speaker_envelope": _aleks_speaker()})["result"]
        operation = result["answer_operations"]["results"][0]
        assert operation["source_result"] == "visible_conversation_owner:reviewed_taught_inquiry"
        assert operation["fields"]["basis"]["outcome"] == outcome
        assert operation["fields"]["basis"]["condition"] == condition
        assert operation["obligation_id"] in result["answer_operations"]["required_obligation_ids"]
        assert result["classroom_practice"]["decision"]["chosen_action"] == action
        assert not result["learning_gap_invitation"]["offered"]
        text = result["candidate_text"].lower()
        assert ("provisional possibility" if action == "explore" else "assumption to examine") in text
        assert outcome in text and condition in text
        assert "grounded factual answer" not in text and "not enough grounded" not in text and "teach me" not in text
        assert result["visible_speech_seed"]["selected_source_id"] == operation["expression_source_id"]
        assert result["response_coverage"]["all_required_addressed"]
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id=(SELECT chat_session_id FROM selene_classroom_sessions WHERE id=?)", (cid,)).fetchone()[0] == learner_count
    finally:
        conn.close()


def test_context_does_not_enable_proposed_reopened_guest_or_diagnostic_lessons(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        prompt = "This is an unfinished possibility; give it room to develop: stored heat rises when the curtain closes."
        source = prompt.split(";", 1)[1].strip()
        frame = _spine(prompt, [source])["open_obligations"][0]["meaning_context"]
        assert not reviewed_classroom_practice(conn, source, _aleks_speaker(), meaning_frame=frame)
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        assert reviewed_classroom_practice(conn, source, _aleks_speaker(), meaning_frame=frame)
        for speaker in [{"claimed_speaker": "guest", "channel": "browser", "authentication_strength": "unverified"},
                        {**_aleks_speaker(), "diagnostic": True}]:
            assert not reviewed_classroom_practice(conn, source, speaker, meaning_frame=frame)
        reopen_classroom(conn, _payload(cid, lesson=deepcopy(LESSON), reason="Clarify this lesson's review scope."))
        assert not reviewed_classroom_practice(conn, source, _aleks_speaker(), meaning_frame=frame)
    finally:
        conn.close()


def test_real_missing_knowledge_can_still_offer_deliberate_teaching(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        result = route_request(conn, "selene_chat.send", {"text": "What is a quorlin?", "speaker_envelope": _aleks_speaker()})["result"]
        assert result["learning_gap_invitation"]["offered"]
        assert result["conversational_teaching"]["knowledge_write_occurred"] is False
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
    finally:
        conn.close()
