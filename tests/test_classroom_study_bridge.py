import json

import pytest

from selene.classroom import (start_classroom_from_study, return_classroom_answer_to_study,
    send_classroom_turn, classroom_detail, prepare_classroom_review, approve_classroom, continue_classroom_study)
from selene.study_workspace import ask_study_question, get_study_session, update_study_session, answer_study_question
from tests.test_classroom import _prepare, _payload
from tests.test_conversational_teaching import _active_conn


def _question(conn):
    cid = _prepare(conn)
    prepare_classroom_review(conn, _payload(cid, source_alignment=True))
    approve_classroom(conn, _payload(cid, aleks_approved=True))
    study_id = continue_classroom_study(conn, _payload(cid))["item"]["study_session_id"]
    update_study_session(conn, {"session_id": study_id, "current_understanding": "A comparison develops an unfinished relationship without deciding its truth.",
        "uncertainties": ["When should conflicting observations change the conversational action?"]})
    detail = ask_study_question(conn, {"session_id": study_id, "question_text": "When should conflicting observations change this choice?",
        "uncertainty_context": "Exploration can develop a possibility, but observations may call for examination."})
    return study_id, detail["questions"][-1]["id"]


def test_study_question_classroom_answer_round_trip_preserves_sources_and_proposal_gate(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        sid, qid = _question(conn)
        classroom = start_classroom_from_study(conn, _payload(question_id=qid))
        cid = classroom["item"]["id"]
        origin = classroom["study_origin"]
        assert origin["question_id"] == qid
        assert origin["current_understanding"].startswith("A comparison develops")
        assert f"selene_study_question:{qid}" in origin["source_refs"]
        assert not classroom["messages"]  # Imported context never impersonates a fresh learner utterance.
        before = conn.total_changes
        assert start_classroom_from_study(conn, _payload(question_id=qid))["item"]["id"] == cid
        classroom_detail(conn, {"classroom_id": cid})
        assert conn.total_changes == before
        answer = "Conflicting observations are a reason to inspect the relationship before extending it, while keeping the original possibility revisable."
        discussion = send_classroom_turn(conn, _payload(cid, text=answer))
        trace = json.loads(conn.execute("SELECT payload_json FROM selene_chat_messages WHERE session_id=? AND role='selene' ORDER BY id DESC LIMIT 1", (discussion["item"]["chat_session_id"],)).fetchone()[0])
        selected_context = trace["dual_horizon_context"]["approved_long_range_horizon"]["selected_items"]
        assert any(f"selene_study_question:{qid}" in item["source_refs"] for item in selected_context)
        assert any(item["certainty"] == "working_context_not_established_fact" for item in selected_context)
        assert trace.get("answer_engine_support", {}).get("request", {}).get("source_packets", []) == []
        assert not discussion["messages"][-1]["content"].startswith("Attributed source statements:")
        assert discussion["messages"][-1]["classroom"]["kind"] == "study_discussion"
        assert "inspect the relationship" in discussion["messages"][-1]["content"].lower()
        assert not discussion["messages"][-1]["classroom"]["decision"]["independent_learning_evidence"]
        message_id = next(item["id"] for item in discussion["messages"] if item["role"] == "user")
        returned = return_classroom_answer_to_study(conn, _payload(cid, message_id=message_id))
        assert returned["study_origin"]["question_status"] == "answered_in_session"
        candidate_id = returned["study_origin"]["teaching_candidate_id"]
        candidate = conn.execute("SELECT state,chat_use_permission,payload_json,source_refs FROM selene_comprehension_concepts WHERE id=?", (candidate_id,)).fetchone()
        assert candidate["state"] == "proposed_understanding"
        assert candidate["chat_use_permission"] != "available_as_knowledge_resource"
        assert f"selene_chat_message:{message_id}" in json.loads(candidate["source_refs"])
        assert json.loads(candidate["payload_json"])["source_metadata"]["classroom_source"] == {"classroom_id": cid, "message_id": message_id}
        study = get_study_session(conn, {"session_id": sid})
        assert study["questions"][-1]["aleks_answer"] == answer
        before = conn.total_changes
        return_classroom_answer_to_study(conn, _payload(cid, message_id=message_id))
        assert conn.total_changes == before
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM selene_dream_cycles").fetchone()[0] == 0
    finally:
        conn.close()


def test_bridge_rejects_foreign_messages_and_newer_study_answers(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        _, qid = _question(conn)
        detail = start_classroom_from_study(conn, _payload(question_id=qid))
        cid = detail["item"]["id"]
        with pytest.raises(ValueError, match="actual Aleks answer"):
            return_classroom_answer_to_study(conn, _payload(cid, message_id=1))
        discussion = send_classroom_turn(conn, _payload(cid, text="The observations should be examined before this relationship is extended."))
        user_id = next(item["id"] for item in discussion["messages"] if item["role"] == "user")
        selene_id = next(item["id"] for item in discussion["messages"] if item["role"] == "selene")
        with pytest.raises(ValueError, match="actual Aleks answer"):
            return_classroom_answer_to_study(conn, _payload(cid, message_id=selene_id))
        answer_study_question(conn, {"question_id": qid, "answer": "A newer answer already supplied directly in Study."})
        with pytest.raises(ValueError, match="another answer"):
            return_classroom_answer_to_study(conn, _payload(cid, message_id=user_id))
        current = conn.execute("SELECT aleks_answer FROM selene_study_questions WHERE id=?", (qid,)).fetchone()[0]
        assert current == "A newer answer already supplied directly in Study."
    finally:
        conn.close()


def test_reviewed_dream_reopening_keeps_its_provisional_lineage_in_classroom(tmp_path):
    from selene.dream_state import run_dream_cycle, decide_dream_reflection
    from selene.study_workspace import create_pondering_thread
    conn = _active_conn(tmp_path)
    try:
        sid, qid = _question(conn)
        create_pondering_thread(conn, {"session_id": sid, "question_id": qid, "title": "A comparison still needs its boundary",
            "state": "active", "current_fit": "The relationship remains provisional while observations are compared.",
            "missing_bridge": "The case where observations conflict still needs a waking examination."})
        cycle = run_dream_cycle(conn, {"cycle_label": "Synthetic classroom source chain"})
        reflection = next(item for item in cycle["reflections"] if item["reflection_kind"] == "study_pondering")
        decide_dream_reflection(conn, {"reflection_id": reflection["id"], "actor": "Aleks", "action": "send_to_study_reopening",
            "study_session_id": sid, "study_question_id": qid})
        classroom = start_classroom_from_study(conn, _payload(question_id=qid))
        source = classroom["study_origin"]
        assert source["linked_ponderings"]
        assert any(f"selene_dream_reflection:{reflection['id']}" in item["source_refs"] for item in source["linked_ponderings"])
        assert any("provisional" in item["current_fit"].lower() and f"selene_dream_reflection:{reflection['id']}" in item["source_refs"] for item in source["linked_ponderings"])
        assert not classroom["messages"] and classroom["item"]["concept_id"] is None
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
    finally:
        conn.close()
