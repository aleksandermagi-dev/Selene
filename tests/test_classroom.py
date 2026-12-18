from __future__ import annotations

import json
import http.client
import threading

import pytest

from selene.classroom import (
    approve_classroom, classroom_detail, classroom_status, continue_classroom_study,
    prepare_classroom_review, reviewed_classroom_practice, send_classroom_turn,
    start_classroom, update_classroom,
    reopen_classroom,
)
from selene.meaning_router import classify_conversational_purpose
from selene.module_router import route_request
from tests.test_conversational_teaching import _active_conn, _aleks_speaker


LESSON = {
    "principle": "A response should develop a tentative possibility when the current request is exploratory, while keeping its truth unresolved.",
    "why": "developing an unfinished possibility preserves the speaker's intended activity before a conclusion is ready to examine",
    "scope": "Explicit ordinary exploration requests in conversation with Aleks; evaluation requests retain their own purpose.",
    "limit": "truth remains unresolved and agreement remains optional; an explicit request for criticism calls for examination",
    "example": "Let us brainstorm possible uses for a folded paper bridge.",
    "counterexample": "Please critique the evidence supporting this bridge design.",
    "when_purpose": "exploration", "preferred_action": "explore",
    "causal_model": {
        "goal": "preserve the intended activity while keeping claims provisional",
        "effects": [
            {"action": "explore", "when": {"purpose": "exploration"}, "impact": "supports", "outcome": "the unfinished possibility receives a discriminating comparison", "because": "a comparison develops the possibility without settling its truth"},
            {"action": "evaluate", "when": {"purpose": "exploration"}, "impact": "undermines", "outcome": "a verdict precedes the requested development", "because": "premature verdicts can replace the intended activity with another task"},
        ],
        "exceptions": [
            {"action": "evaluate", "when": {"purpose": "evaluation"}, "because": "the speaker is now asking for an assessment of the relationship"},
            {"action": "clarify", "when": {"purpose": "clarification"}, "because": "an unresolved distinction changes what the supplied relationship means"},
        ],
    },
}


def _payload(classroom_id=None, **values):
    return {"speaker_envelope": _aleks_speaker(), **({"classroom_id": classroom_id} if classroom_id else {}), **values}


def _prepare(conn):
    result = start_classroom(conn, _payload(title="Exploration and evaluation"))
    cid = result["item"]["id"]
    question = send_classroom_turn(conn, _payload(cid, action="reflect", text="What distinction do we need to work through?"))
    assert question["messages"][-1]["classroom"]["kind"] == "question"
    update_classroom(conn, _payload(cid, classification="judgment", lesson=LESSON))
    reflection = send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain how the purpose changes your choice."))
    assert reflection["item"]["evidence"]["reconstruction"]["text"]
    application = send_classroom_turn(conn, _payload(cid, action="apply", text="Let's explore: stored greenhouse water increases when rainfall is collected."))
    assert application["item"]["evidence"]["application"]["decision"]["chosen_action"] == "explore"
    contrast = send_classroom_turn(conn, _payload(cid, action="apply", text="Please critique: stored greenhouse water increases when rainfall is collected."))
    assert contrast["item"]["evidence"]["counterapplication"]["decision"]["chosen_action"] == "evaluate"
    return cid


def test_classroom_review_and_transfer_require_the_existing_lifecycle(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        assert not reviewed_classroom_practice(conn, "Let's brainstorm a garden shelter.", _aleks_speaker())
        with pytest.raises(ValueError, match="source alignment"):
            prepare_classroom_review(conn, _payload(cid))
        result = prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        lifecycle = result["lifecycle"]["item"]
        assert lifecycle["express_status"] == "complete", lifecycle.get("express")
        assert lifecycle["approval_status"] == "awaiting_aleks_review"
        assert not reviewed_classroom_practice(conn, "Let's brainstorm a garden shelter.", _aleks_speaker())
        with pytest.raises(ValueError, match="explicit Aleks approval"):
            approve_classroom(conn, _payload(cid))
        approved = approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        concept_id = approved["item"]["concept_id"]
        receipt = reviewed_classroom_practice(conn, "Let's explore: stored lunar water increases when ice is collected.", _aleks_speaker())
        assert receipt["concept_id"] == concept_id
        assert receipt["decision"]["chosen_action"] == "explore"
        assert "provisional" in receipt["text"].lower()
        assert not reviewed_classroom_practice(conn, "Critique the evidence for the lunar greenhouse.", _aleks_speaker())
        study = continue_classroom_study(conn, _payload(cid))
        assert study["item"]["study_session_id"]
        resumed = continue_classroom_study(conn, _payload(cid))
        assert resumed["item"]["study_session_id"] == study["item"]["study_session_id"]
        assert conn.execute("SELECT COUNT(*) FROM selene_study_sessions").fetchone()[0] == 1
        ordinary = route_request(conn, "selene_chat.send", {"text": "Let's explore: stored seed moisture increases when the covering is closed.", "speaker_envelope": _aleks_speaker()})["result"]
        assert ordinary["classroom_practice"]["concept_id"] == concept_id
        assert any(item.get("source_result") == "visible_conversation_owner:reviewed_taught_inquiry" for item in ordinary["answer_operations"]["results"])
        assert "covering" in ordinary["candidate_text"].lower()
        assert "without" in ordinary["candidate_text"].lower()
        assert "provisional" in ordinary["candidate_text"].lower()
        assert all(event["session_id"] != approved["item"]["chat_session_id"] for event in ordinary["local_chat_continuity"].get("recent_conversation_events", []))
        route_request(conn, "comprehension.concepts.decide", {"concept_id": concept_id, "action": "reopen_for_revision", "correction_reason": "The scope needs a narrower review.", "revision_source_refs": ["synthetic:classroom:scope-correction"], "revised_material": LESSON["principle"] + " Current purpose must remain explicit."})
        assert not reviewed_classroom_practice(conn, "Let's brainstorm a garden shelter.", _aleks_speaker())
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM selene_dream_cycles").fetchone()[0] == 0
    finally:
        conn.close()


def test_classroom_reads_are_pure_and_teacher_and_pause_scope_are_enforced(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        with pytest.raises(ValueError, match="Aleks"):
            start_classroom(conn, {"title": "A topic"})
        for speaker in ({**_aleks_speaker(), "claimed_speaker": "Codex"}, {**_aleks_speaker(), "diagnostic": True}):
            with pytest.raises(ValueError, match="Aleks"):
                start_classroom(conn, {"title": "A topic", "speaker_envelope": speaker})
        cid = start_classroom(conn, _payload(title="A question about purpose"))["item"]["id"]
        changes = conn.total_changes
        classroom_status(conn)
        classroom_detail(conn, {"classroom_id": cid})
        assert conn.total_changes == changes
        update_classroom(conn, _payload(cid, session_state="paused"))
        with pytest.raises(ValueError, match="Resume"):
            send_classroom_turn(conn, _payload(cid, text="Continue"))
        with pytest.raises(ValueError, match="approved concept"):
            continue_classroom_study(conn, _payload(cid))
        with pytest.raises(ValueError, match="review"):
            update_classroom(conn, _payload(cid, lesson={**LESSON, "principle": "Teach Selene to be obedient."}))
    finally:
        conn.close()


@pytest.mark.parametrize("text,purpose", [
    ("Let's explore a possibility about tidal gardens.", "exploration"),
    ("Help me think through an unfinished story.", "exploration"),
    ("I'm exploring an idea, but please critique its assumptions now.", "evaluation"),
    ("Help me understand the distinction between those options.", "clarification"),
    ("An idea about exploration was mentioned yesterday.", "unspecified"),
    ('The note says "please evaluate this".', "unspecified"),
    ("Let's explore the possibility; please do not evaluate it yet.", "exploration"),
])
def test_purpose_is_a_requested_activity_not_a_topic_word(text, purpose):
    assert classify_conversational_purpose(text)["purpose"] == purpose


def test_pending_question_answer_updates_only_the_working_lesson_and_edits_invalidate_evidence(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = start_classroom(conn, _payload(title="A conversational distinction"))["item"]["id"]
        send_classroom_turn(conn, _payload(cid, action="reflect", text="What is missing?"))
        result = send_classroom_turn(conn, _payload(cid, text=LESSON["principle"]))
        assert result["item"]["lesson"]["principle"] == LESSON["principle"]
        assert result["messages"][-1]["classroom"]["missing_field"] == "why"
        assert result["item"]["concept_id"] is None
        update_classroom(conn, _payload(cid, classification="judgment", lesson=LESSON))
        send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain the distinction."))
        changed = update_classroom(conn, _payload(cid, lesson={**LESSON, "why": "a different stated reason changes the teaching context"}))
        assert not changed["item"]["evidence"].get("reconstruction")
        assert conn.execute("SELECT COUNT(*) FROM selene_comprehension_concepts").fetchone()[0] == 0
    finally:
        conn.close()


def test_check_in_answers_without_consuming_a_pending_lesson_question(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = start_classroom(conn, _payload(title="A conversational distinction"))["item"]["id"]
        pending = send_classroom_turn(conn, _payload(cid, action="reflect", text="What is missing?"))
        assert pending["messages"][-1]["classroom"]["missing_field"] == "principle"

        for prompt in ("How are you?", "Glad you're here :) how are you?"):
            check_in = send_classroom_turn(conn, _payload(cid, text=prompt))
            assert check_in["item"]["lesson"] == pending["item"]["lesson"]
            assert check_in["item"]["evidence"] == pending["item"]["evidence"]
            assert check_in["item"]["concept_id"] is None
            assert check_in["messages"][-1]["classroom"] == {}
            reply = check_in["messages"][-1]["content"].lower()
            assert any(marker in reply for marker in ("present", "presence and attention"))

        answer = send_classroom_turn(conn, _payload(cid, text=LESSON["principle"]))
        assert answer["item"]["lesson"]["principle"] == LESSON["principle"]
        assert answer["messages"][-1]["classroom"]["missing_field"] == "why"
    finally:
        conn.close()


@pytest.mark.parametrize("interruption", [
    "Could you rephrase the question first?",
    "I'm not quite sure yet.",
    "Thanks, give me a moment.",
])
def test_classroom_interruption_preserves_question_for_real_answer(tmp_path, interruption):
    conn = _active_conn(tmp_path)
    try:
        cid = start_classroom(conn, _payload(title="Schedule records"))["item"]["id"]
        pending = send_classroom_turn(conn, _payload(cid, action="reflect", text="What is missing?"))
        paused = send_classroom_turn(conn, _payload(cid, text=interruption))
        assert paused["item"]["lesson"] == pending["item"]["lesson"]
        assert paused["item"]["evidence"] == pending["item"]["evidence"]
        assert paused["messages"][-1]["classroom"]["kind"] == "lesson_interruption"

        principle = "A due date records a target; a completion date records what happened."
        resumed = send_classroom_turn(conn, _payload(cid, text=principle))
        assert resumed["item"]["lesson"]["principle"] == principle
        assert resumed["messages"][-1]["classroom"]["missing_field"] == "why"
    finally:
        conn.close()


def test_classroom_handles_a_check_in_and_explicit_lesson_answer_together(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = start_classroom(conn, _payload(title="Schedule records"))["item"]["id"]
        send_classroom_turn(conn, _payload(cid, action="reflect", text="What is missing?"))
        principle = "targets and actual completion belong in separate columns."
        mixed = send_classroom_turn(conn, _payload(cid, text=f"How are you, Selene? My answer is {principle}"))
        assert mixed["item"]["lesson"]["principle"] == principle
        message = mixed["messages"][-1]
        assert message["classroom"]["missing_field"] == "why"
        assert any(word in message["content"].lower() for word in ("attentive", "attention"))
    finally:
        conn.close()


def test_classroom_revision_preserves_parent_and_holds_use_until_reviewed_again(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        old = approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))["item"]["concept_id"]
        revised = {**LESSON, "principle": "An explicitly exploratory request calls for developing a possibility while keeping uncertainty visible.",
                   "why": "the current request defines the activity before any later request for a verdict"}
        result = reopen_classroom(conn, _payload(cid, lesson=revised, reason="Make the purpose boundary clearer."))
        child = result["item"]["concept_id"]
        assert child != old
        assert result["item"]["evidence"] == {}
        assert not reviewed_classroom_practice(conn, "Let's brainstorm a garden shelter.", _aleks_speaker())
        send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain this revised distinction."))
        send_classroom_turn(conn, _payload(cid, action="apply", text="Help me think through: visibility improves when the screen is raised."))
        send_classroom_turn(conn, _payload(cid, action="apply", text="Please evaluate: visibility improves when the screen is raised."))
        prepared = prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        assert prepared["lifecycle"]["item"]["express"]["question_formation_state"] == "no_question_formed"
        approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        receipt = reviewed_classroom_practice(conn, "Let's explore: visibility improves when the screen is raised.", _aleks_speaker())
        assert receipt["concept_id"] == child
        parent = conn.execute("SELECT state,central_claim,superseded_by_concept_id FROM selene_comprehension_concepts WHERE id=?", (old,)).fetchone()
        assert parent["state"] == "superseded"
        assert parent["central_claim"] == LESSON["principle"]
        assert parent["superseded_by_concept_id"] == child
        assert not reviewed_classroom_practice(conn, "Let's brainstorm a layout.", {**_aleks_speaker(), "authentication_strength": "unverified"})
        assert not reviewed_classroom_practice(conn, "Let's brainstorm a layout.", _aleks_speaker(), hard_boundary=True)
    finally:
        conn.close()


def test_classroom_http_routes_are_local_and_reads_do_not_create_sessions(tmp_path, monkeypatch):
    import selene.sidecar as sidecar
    monkeypatch.setattr(sidecar, "local_log_dir", lambda: tmp_path / "logs")
    server = sidecar.SeleneServer(("127.0.0.1", 0), sidecar.SeleneHandler, tmp_path / "http.sqlite3")
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    def request(method, path, body=None, headers=None):
        client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            client.request(method, path, body=json.dumps(body) if body is not None else None,
                           headers={"Content-Type": "application/json", **(headers or {})})
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()
    try:
        assert request("GET", "/api/classroom/status")[1]["items"] == []
        assert request("POST", "/api/classroom/start", ["invalid"])[0] == 400
        assert request("POST", "/api/classroom/start", _payload(title="A topic"), {"Origin": "https://untrusted.example"})[0] == 403
        assert request("POST", "/api/classroom/start", _payload(title="A topic"))[0] == 200
        monkeypatch.setattr(sidecar.SeleneHandler, "_is_local_client", lambda self: False)
        assert request("GET", "/api/classroom/status")[0] == 403
        assert request("POST", "/api/classroom/start", _payload(title="Blocked"))[0] == 403
        assert server.conn.execute("SELECT COUNT(*) FROM selene_classroom_sessions").fetchone()[0] == 1
    finally:
        server.shutdown()
        worker.join(timeout=5)
        server.server_close()
        server.conn.close()


def test_application_question_answer_resumes_its_original_example_without_retention(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        scenario = "Stored garden water increases when rainfall is collected."
        asked = send_classroom_turn(conn, _payload(cid, action="apply", text=scenario))
        pending = asked["item"]["evidence"]["pending_application"]
        handoff = asked["messages"][-1]["classroom"]
        assert handoff["kind"] == "question"
        assert pending["scenario"] == scenario
        assert pending["current_understanding"] and pending["why_it_matters"]
        assert handoff["question_decision"]["outcome"] == "ask_one_focused_question"
        assert scenario in handoff["question"]
        question_id = pending["question_message_id"]
        changes = conn.total_changes
        with pytest.raises(ValueError, match="current application question"):
            send_classroom_turn(conn, _payload(cid, action="clarify_application", text="We are comparing possibilities.",
                clarification_purpose="exploration", question_message_id=question_id + 1))
        assert conn.total_changes == changes
        why = "The roof is an unfinished possibility that we want to develop before judging it."
        answered = send_classroom_turn(conn, _payload(cid, action="clarify_application", text=why,
            clarification_purpose="exploration", question_message_id=question_id))
        evidence = answered["item"]["evidence"]
        assert "pending_application" not in evidence
        application = evidence["application"]
        assert application["scenario"] == scenario  # Never substitute the answer for the interrupted task.
        assert application["clarification"]["reason"] == why
        assert application["clarification"]["scope"] == "this_application_only"
        assert application["clarification"]["question_message_id"] == question_id
        answer_id = application["clarification"]["answer_message_id"]
        assert conn.execute("SELECT content FROM selene_chat_messages WHERE id=?", (answer_id,)).fetchone()[0] == why
        trace = json.loads(conn.execute("SELECT payload_json FROM selene_chat_messages WHERE id=?", (application["message_id"],)).fetchone()[0])
        assert trace["classroom_handoff"]["clarification"]["answer_message_id"] == answer_id
        assert f"selene_chat_message:{answer_id}" in trace["classroom_handoff"]["source_refs"]
        assert application["decision"]["purpose"]["basis"] == "teacher_clarification_for_this_example"
        assert application["decision"]["chosen_action"] == "explore"
        assert "provisional" in application["text"].lower()
        assert answered["item"]["lesson"] == LESSON
        assert answered["item"]["concept_id"] is None
        assert not reviewed_classroom_practice(conn, scenario, _aleks_speaker())
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
        # The clarification does not become a default for a different example.
        fresh = send_classroom_turn(conn, _payload(cid, action="apply", text="A seed bank could float on a pond."))
        assert fresh["item"]["evidence"]["pending_application"]["scenario"] != scenario
    finally:
        conn.close()


def test_application_uncertainty_can_wait_and_a_changed_card_invalidates_its_question(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        scenario = "Stored shelter water increases when rainfall is collected."
        asked = send_classroom_turn(conn, _payload(cid, action="apply", text=scenario))
        pending = asked["item"]["evidence"]["pending_application"]
        count = len(asked["item"]["evidence"]["questions"])
        deferred = send_classroom_turn(conn, _payload(cid, action="defer_application", text="Leave this open.", question_message_id=pending["question_message_id"]))
        assert deferred["item"]["evidence"]["pending_application"]["state"] == "deferred"
        assert len(deferred["item"]["evidence"]["questions"]) == count
        assert deferred["messages"][-1]["classroom"]["kind"] == "deferred_application"
        changes = conn.total_changes
        classroom_detail(conn, {"classroom_id": cid})
        assert conn.total_changes == changes
        # Returning can show that the opposite choice fits the same topic.
        result = send_classroom_turn(conn, _payload(cid, action="clarify_application", text="This time we need to examine the support for the design.",
            clarification_purpose="evaluation", question_message_id=pending["question_message_id"]))
        counter = result["item"]["evidence"]["counterapplication"]
        assert counter["scenario"] == scenario
        assert counter["decision"]["chosen_action"] == "evaluate"
        assert counter["decision"]["represented_relation"]["action"] == "explore"
        asked = send_classroom_turn(conn, _payload(cid, action="apply", text="A park shelter could have three entrances."))
        question_id = asked["item"]["evidence"]["pending_application"]["question_message_id"]
        changed = update_classroom(conn, _payload(cid, lesson={**LESSON, "why": "The new reason needs a new review of each application."}))
        assert "pending_application" not in changed["item"]["evidence"]
        with pytest.raises(ValueError, match="current application question"):
            send_classroom_turn(conn, _payload(cid, action="clarify_application", text="It is exploratory.",
                clarification_purpose="exploration", question_message_id=question_id))
        assert conn.execute("SELECT turn_action FROM selene_classroom_sessions WHERE id=?", (cid,)).fetchone()[0] == "discuss"
    finally:
        conn.close()


def test_clarifying_an_example_cannot_override_a_known_request_or_reconstruct_a_lesson():
    from selene.comprehension_integration import apply_conversational_principle
    with pytest.raises(ValueError, match="missing conversational purpose"):
        apply_conversational_principle(LESSON, "Please evaluate the shelter design.", clarified_purpose="exploration")
    with pytest.raises(ValueError, match="missing conversational purpose"):
        apply_conversational_principle(LESSON, "", reconstruction=True, clarified_purpose="exploration")
    result = apply_conversational_principle(LESSON, "Stored water increases when rainfall is collected.", clarified_purpose="clarification")
    assert not result["applies"]
    assert result["choice"]["selected_action"] == "clarify"
    assert result["missing_field"] == "relation_interpretation"
