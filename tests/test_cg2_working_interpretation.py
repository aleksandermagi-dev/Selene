from copy import deepcopy
import json

import pytest

from selene.classroom import (update_classroom, send_classroom_turn, classroom_detail,
    reviewed_classroom_practice, reopen_classroom, prepare_classroom_review, approve_classroom)
from selene.comprehension_integration import interpret_working_teaching_statement
from selene.module_router import route_request
from tests.test_classroom import _prepare, _payload
from tests.test_cg2_goal_relations import _lesson, _approved, _teach
from tests.test_conversational_teaching import _active_conn, _aleks_speaker


def _statement(outcome="possibility", impact="undermines", goal="develop", *, verb=None):
    net = _lesson()["causal_model"]["goal_relations"]
    outcome = next(row["description"] for row in net["outcomes"] if row["id"] == outcome)
    goal = next(row["description"] for row in net["goals"] if row["id"] == goal)
    return f'The outcome "{outcome}" {verb or impact} the goal "{goal}" because this particular development would replace the needed examination.'


def _discuss(conn, cid, text=None):
    detail = send_classroom_turn(conn, _payload(cid, text=text or _statement(), action="discuss"))
    return detail, detail["messages"][-1]["id"]


@pytest.mark.parametrize("verb,impact", [("supports", "supports"), ("helps", "supports"),
    ("undermines", "undermines"), ("hinders", "undermines"), ("works against", "undermines")])
def test_explicit_named_relationship_is_a_proposal_with_roles_and_no_selected_goal_change(verb, impact):
    model = _lesson()["causal_model"]
    result = interpret_working_teaching_statement(_statement(verb=verb, goal="assess"), causal_model=model)
    proposal = result["relationship_proposal"]
    assert proposal["goal_id"] == "assess" and proposal["outcome_id"] == "possibility"
    assert proposal["proposed_link"]["impact"] == impact
    assert proposal["previous_link"] == model["goal_relations"]["goals"][1]["links"][0]
    assert model["goal_relations"]["selected_goal"] == "develop"
    assert not result["retention_allowed"] and not result["independent_learning_evidence"]


@pytest.mark.parametrize("change", ["missing_name", "duplicate_name", "duplicate_link", "short_reason", "conditional", "modal", "negated", "reported", "question", "incomplete", "multiple"])
def test_uncertain_relationships_are_not_executable_proposals(change):
    model = deepcopy(_lesson()["causal_model"])
    text = _statement()
    if change == "missing_name": text = text.replace("an unfinished possibility receives room for a discriminating comparison", "an unnamed outcome")
    elif change == "duplicate_name": model["goal_relations"]["outcomes"].append({**model["goal_relations"]["outcomes"][0], "id": "duplicate"})
    elif change == "duplicate_link": model["goal_relations"]["goals"][0]["links"].append(deepcopy(model["goal_relations"]["goals"][0]["links"][0]))
    elif change == "short_reason": text = text.split("because")[0] + "because yes."
    elif change == "conditional": text += " Only if the assumption is settled."
    elif change == "modal": text = text.replace(" undermines ", " might undermine ")
    elif change == "negated": text = text.replace(" undermines ", " does not undermine ")
    elif change == "reported": text = "The note says " + text
    elif change == "question": text = text.rstrip(".") + "?"
    elif change == "incomplete": model["goal_relations"]["selected_goal"] = ""
    elif change == "multiple": text += " " + _statement("scrutiny", "supports")
    result = interpret_working_teaching_statement(text, causal_model=model)
    assert not result.get("relationship_proposal")
    assert result.get("question")
    assert not result["retention_allowed"]


def test_missing_link_can_be_proposed_without_changing_goal_or_other_relations(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        lesson = _lesson()
        lesson["causal_model"]["goal_relations"]["goals"][0]["links"].pop(0)
        cid = _prepare(conn)
        update_classroom(conn, _payload(cid, lesson=lesson))
        detail, mid = _discuss(conn, cid, _statement(impact="supports").replace(" because ", " since "))
        assert detail["messages"][-1]["classroom"]["decision"]["relationship_proposal"]["previous_link"] is None
        adopted = update_classroom(conn, _payload(cid, interpretation_message_id=mid))["item"]["lesson"]
        assert adopted["causal_model"]["goal_relations"]["selected_goal"] == "develop"
        assert len(adopted["causal_model"]["goal_relations"]["goals"][0]["links"]) == 2
        assert adopted["causal_model"]["goal_relations"]["goals"][1] == lesson["causal_model"]["goal_relations"]["goals"][1]
    finally:
        conn.close()


def test_discussion_does_not_change_source_or_fabricate_application_evidence(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        update_classroom(conn, _payload(cid, lesson=_lesson()))
        before = classroom_detail(conn, _payload(cid))
        discussed, mid = _discuss(conn, cid)
        assert discussed["messages"][-1]["classroom"]["kind"] == "working_interpretation"
        assert "proposed relationship" in discussed["messages"][-1]["content"].lower()
        assert discussed["item"]["lesson"] == before["item"]["lesson"]
        assert discussed["item"]["evidence"] == before["item"]["evidence"]
        assert not reviewed_classroom_practice(conn, "Let's explore: stored heat rises when the curtain closes.", _aleks_speaker())
        adopted = update_classroom(conn, _payload(cid, interpretation_message_id=mid))
        assert adopted["item"]["lesson"]["causal_model"]["goal_relations"]["goals"][0]["links"][0]["impact"] == "undermines"
        assert adopted["item"]["lesson"]["causal_model"]["effects"] == before["item"]["lesson"]["causal_model"]["effects"]
        assert not adopted["item"]["evidence"].get("application")
        with pytest.raises(ValueError, match="stale"):
            update_classroom(conn, _payload(cid, interpretation_message_id=mid))
    finally:
        conn.close()


def test_actual_source_reopening_and_pending_revision_reach_ordinary_chat_only_after_new_review(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn)
        prompt = "Let's explore: stored heat rises when the curtain closes."
        assert reviewed_classroom_practice(conn, prompt, _aleks_speaker())["decision"]["chosen_action"] == "explore"
        discussed, first = _discuss(conn, cid)
        with pytest.raises(ValueError, match="unretained"):
            update_classroom(conn, _payload(cid, interpretation_message_id=first, revision_reason="This source relationship needs revisiting."))
        reopened = reopen_classroom(conn, _payload(cid, interpretation_message_id=first, reason="This outcome now works against the reviewed goal."))
        assert reopened["item"]["concept_id"] != discussed["item"]["concept_id"]
        assert not reviewed_classroom_practice(conn, prompt, _aleks_speaker())
        second_detail, second = _discuss(conn, cid, _statement("scrutiny", "supports"))
        revised = update_classroom(conn, _payload(cid, interpretation_message_id=second, revision_reason="Examination now protects the stated goal before extension."))
        with pytest.raises(ValueError): approve_classroom(conn, _payload(cid, aleks_approved=True))
        _teach(conn, cid, revised["item"]["lesson"], reopened=True)
        result = route_request(conn, "selene_chat.send", {"text": prompt, "speaker_envelope": _aleks_speaker()})["result"]
        assert result["classroom_practice"]["decision"]["chosen_action"] == "evaluate"
        assert result["answer_operations"]["results"][0]["source_result"] == "visible_conversation_owner:reviewed_taught_inquiry"
        assert "curtain" in result["candidate_text"] and "assumption to examine" in result["candidate_text"]
        refs = json.loads(conn.execute("SELECT source_refs FROM selene_comprehension_concepts WHERE id=?", (revised["item"]["concept_id"],)).fetchone()[0])
        assert {f"selene_chat_message:{first}", f"selene_chat_message:{second}"} <= set(refs)
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
    finally:
        conn.close()


@pytest.mark.parametrize("change", ["foreign", "teacher", "stale", "source_edit", "trace_edit", "simultaneous", "guest", "paused"])
def test_adoption_rechecks_actual_source_fingerprint_and_authority(tmp_path, change):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        update_classroom(conn, _payload(cid, lesson=_lesson()))
        detail, mid = _discuss(conn, cid)
        payload = _payload(cid, interpretation_message_id=mid)
        if change == "foreign": payload["classroom_id"] = _prepare(conn)
        elif change == "teacher": payload["interpretation_message_id"] = detail["messages"][-2]["id"]
        elif change == "stale":
            lesson = deepcopy(detail["item"]["lesson"]); lesson["why"] += " A revised boundary remains open."
            update_classroom(conn, _payload(cid, lesson=lesson))
        elif change == "source_edit": conn.execute("UPDATE selene_chat_messages SET content='A different explanation.' WHERE id=?", (detail["messages"][-2]["id"],))
        elif change == "trace_edit":
            raw = json.loads(conn.execute("SELECT payload_json FROM selene_chat_messages WHERE id=?", (mid,)).fetchone()[0])
            raw["classroom_handoff"]["decision"]["relationship_proposal"]["proposed_link"]["because"] = "A forged interpretation reason."
            conn.execute("UPDATE selene_chat_messages SET payload_json=? WHERE id=?", (json.dumps(raw), mid))
        elif change == "simultaneous": payload["lesson"] = _lesson()
        elif change == "guest": payload["speaker_envelope"] = {"claimed_speaker": "Guest", "channel": "browser"}
        elif change == "paused": update_classroom(conn, _payload(cid, session_state="paused"))
        before = classroom_detail(conn, _payload(cid))["item"]["lesson"]
        with pytest.raises(ValueError): update_classroom(conn, payload)
        assert classroom_detail(conn, _payload(cid))["item"]["lesson"] == before
    finally:
        conn.close()


def test_two_adopted_relationship_sources_survive_first_review(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        update_classroom(conn, _payload(cid, lesson=_lesson()))
        _, first = _discuss(conn, cid)
        update_classroom(conn, _payload(cid, interpretation_message_id=first))
        _, second = _discuss(conn, cid, _statement("scrutiny", "supports"))
        revised = update_classroom(conn, _payload(cid, interpretation_message_id=second))
        _teach(conn, cid, revised["item"]["lesson"], reopened=True)
        refs = json.loads(conn.execute("SELECT source_refs FROM selene_comprehension_concepts WHERE id=(SELECT concept_id FROM selene_classroom_sessions WHERE id=?)", (cid,)).fetchone()[0])
        assert {f"selene_chat_message:{first}", f"selene_chat_message:{second}"} <= set(refs)
    finally:
        conn.close()
