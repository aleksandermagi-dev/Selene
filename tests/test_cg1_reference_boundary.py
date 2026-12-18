"""Available-set reference boundaries and actual clarification consumption."""
import pytest

from selene.chat_intent import classify_chat_intent
from selene.dialogue_workspace import prepare_dialogue_turn
from selene.pragmatic_planner import build_pragmatic_plan
from selene.module_router import route_request
from tests.test_dialogue_workspace import _conn
from tests.test_conversational_teaching import _active_conn
from tests.test_classroom import _aleks_speaker
from tests.test_selene_chat_shell import _seed_transfer_complete


@pytest.mark.parametrize("previous,prompt,target,ambiguous", [
    ("The options are glass and thin card.", "Explain the second one.", "thin card", False),
    ("The options are glass and thin card.", "Explain the third one.", "", True),
    ("The options are glass and thin card.", "Explain the latter.", "thin card", False),
    ("Option 1: glass; option 2: thin card; option 3: felt.", "Explain the third one.", "felt", False),
    ("Option 1: glass; option 2: thin card; option 3: felt.", "Explain the latter.", "", True),
    ("Option 1: glass; option 2: thin card; option 3: felt.", "Explain the former.", "", True),
    ("Option 1: felt.", "Explain the first one.", "felt", False),
    ("Option 1: felt.", "Explain the second one.", "", True),
    ("Felt retains moisture.", "Explain the first one.", "", True),
    ("Felt retains moisture.", "Explain that.", "Felt retains moisture.", False),
])
def test_ordinal_requires_an_available_ordered_member(tmp_path, previous, prompt, target, ambiguous):
    conn, sid = _conn(tmp_path)
    try:
        dialogue = prepare_dialogue_turn(conn, {"session_id": sid, "text": prompt,
            "intent_decision": classify_chat_intent(prompt),
            "conversation_events": [{"role": "selene", "preview": previous}]})
        reference = dialogue["pragmatics"]["resolved_reference"]
        assert reference["resolved_to"] == target
        assert reference["ask_if_materially_ambiguous"] is ambiguous
        plan = build_pragmatic_plan({"prompt": prompt, "dialogue_workspace": dialogue})
        if ambiguous:
            assert reference["resolution_status"] == "materially_ambiguous"
            assert plan["ambiguity"]["level"] == "material"
        assert dialogue["memory_write_active"] is False
    finally:
        conn.close()


def _seed_reference(conn):
    sid = conn.execute("INSERT INTO selene_chat_sessions(title,status,source_mode) VALUES (?,?,?)",
        ("Synthetic available-set reference", "selene_chat_active_supervised", "selene_supervised_speech")).lastrowid
    conn.execute("INSERT INTO selene_chat_messages(session_id,role,content) VALUES (?,?,?)",
                 (sid, "selene", "The options are glass and thin card."))
    conn.commit()
    return sid


@pytest.mark.parametrize("prompt", ["Explain the third one.", "Remember this: the third one."])
def test_ordinary_chat_asks_for_missing_member_without_executing_dependent_memory(tmp_path, prompt):
    conn = _active_conn(tmp_path)
    try:
        _seed_transfer_complete(conn)
        result = route_request(conn, "selene_chat.send", {"session_id": _seed_reference(conn),
            "text": prompt, "speaker_envelope": _aleks_speaker()})["result"]
        clarification = result["input_clarification"]
        assert clarification["required"]
        assert clarification["clarification_basis"] == "session_reference"
        assert clarification["alternatives"] == ["glass", "thin card"]
        text = result["candidate_text"]
        assert all(word in text for word in ["third one", "glass", "thin card"])
        assert text.count("?") == 1
        assert "controlling observation" not in text
        assert result["assistant_question_handoff"]["status"] == "awaiting_input_clarification"
        assert result["memory_action"]["reason"] == "hard_boundary"
        assert not result["memory_action"]["reviewed_memory_write_occurred"]
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
    finally:
        conn.close()


def test_mixed_requests_are_not_globally_captured_by_single_reference_clarification(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        result = route_request(conn, "selene_chat.send", {"session_id": _seed_reference(conn),
            "text": "Explain the third one. What is 2 plus 3?", "speaker_envelope": _aleks_speaker()})["result"]
        assert not result["input_clarification"]["required"]
        assert result["dialogue_workspace"]["pragmatics"]["resolved_reference"]["ask_if_materially_ambiguous"]
        # Per-obligation question composition for the held part remains CG5.
    finally:
        conn.close()
