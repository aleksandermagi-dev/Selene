"""Goal-relative reasons change real inquiry work through existing owners."""
from copy import deepcopy

import pytest

from selene.intelligence_os import validate_taught_choice_model, reason_from_taught_consequences
from selene.comprehension_integration import apply_conversational_principle
from selene.classroom import (update_classroom, send_classroom_turn, prepare_classroom_review,
    approve_classroom, reviewed_classroom_practice, reopen_classroom, continue_classroom_study)
from selene.module_router import route_request
from tests.test_classroom import LESSON, _prepare, _payload, _aleks_speaker
from tests.test_conversational_teaching import _active_conn


def _lesson(goal="develop"):
    lesson = deepcopy(LESSON)
    lesson["principle"] = "Choose the inquiry whose expected outcome serves the reviewed goal, while keeping the relationship provisional."
    lesson["why"] = "The same expected outcome can help one inquiry goal and hinder another, so the outcome-to-goal relationship matters."
    lesson["scope"] = "Ordinary inquiry with Aleks using the explicitly represented goals and consequences; domain boundaries remain with their existing owners."
    lesson["preferred_action"] = "explore" if goal == "develop" else "evaluate"
    model = lesson["causal_model"]
    model["goal_relations"] = {
        "selected_goal": goal,
        "outcomes": [
            {"id": "possibility", "description": "an unfinished possibility receives room for a discriminating comparison"},
            {"id": "scrutiny", "description": "the critical assumption receives examination before extension"},
        ],
        "goals": [
            {"id": "develop", "description": "develop the possibility while leaving its truth open", "links": [
                {"outcome_id": "possibility", "impact": "supports", "because": "developing the relationship preserves the current generative task"},
                {"outcome_id": "scrutiny", "impact": "undermines", "because": "an early assessment would replace the intended development"},
            ]},
            {"id": "assess", "description": "identify the critical assumption before extending the proposal", "links": [
                {"outcome_id": "possibility", "impact": "undermines", "because": "further extension would carry the unchecked assumption forward"},
                {"outcome_id": "scrutiny", "impact": "supports", "because": "examining the assumption serves the current checking goal"},
            ]},
        ],
    }
    for effect, outcome in zip(model["effects"], ["possibility", "scrutiny"]):
        effect.pop("impact")
        effect.pop("outcome")
        effect["outcome_id"] = outcome
        effect["because"] = ("a discriminating comparison develops the stated possibility without requiring a verdict"
            if effect["action"] == "explore" else "examining the stated relationship brings its critical assumption into the comparison")
    return lesson


def _approved(conn, goal="develop"):
    cid = _prepare(conn)
    _teach(conn, cid, _lesson(goal))
    return cid


def _teach(conn, cid, lesson, *, reopened=False):
    if not reopened:
        update_classroom(conn, _payload(cid, lesson=lesson))
    send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain the outcome and its relationship to this goal."))
    send_classroom_turn(conn, _payload(cid, action="apply", text="Let's explore: collected water rises when the cover opens."))
    send_classroom_turn(conn, _payload(cid, action="apply", text="Please evaluate: collected water rises when the cover opens."))
    prepare_classroom_review(conn, _payload(cid, source_alignment=True))
    return approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))


def test_same_action_outcomes_support_different_choices_when_goal_relationships_change():
    lesson = _lesson()
    first = reason_from_taught_consequences(lesson["causal_model"], {"purpose": "exploration"})
    lesson["causal_model"]["goal_relations"]["selected_goal"] = "assess"
    second = reason_from_taught_consequences(lesson["causal_model"], {"purpose": "exploration"})
    assert first["selected_action"] == "explore" and second["selected_action"] == "evaluate"
    assert first["goal"] != second["goal"]
    for decision in [first, second]:
        row = next(r for r in decision["matched_effects"] if r["action"] == decision["selected_action"])
        assert row["impact"] == "supports"
        assert row["because"] and row["goal_reason"]
        assert row["reason_path"]["outcome_id"] == row["outcome_id"]
    # Neither changing root prose nor effect order changes represented links.
    lesson["causal_model"]["goal"] = "An unrelated description is not executable instruction."
    lesson["causal_model"]["effects"].reverse()
    assert reason_from_taught_consequences(lesson["causal_model"], {"purpose": "exploration"})["selected_action"] == "evaluate"


def test_reconstruction_and_application_explain_both_relationships_without_establishing_truth():
    lesson = _lesson()
    reflection = apply_conversational_principle(lesson, "", reconstruction=True)
    ids = {p["id"] for p in reflection["semantic_propositions"]}
    assert "action_outcome_0" in ids and "outcome_goal_0" in ids
    subjects = [p["subject"] for p in reflection["semantic_propositions"] if p["id"].startswith("action_outcome_")]
    assert subjects == ["developing this possibility", "examining this evidence"]
    application = apply_conversational_principle(lesson, "Let's explore: the lamp dims after the screen closes.")
    assert application["chosen_action"] == "explore"
    assert any(p["id"] == "goal_relationship_reason" for p in application["semantic_propositions"])
    assert application["operation"]["basis"] == {"outcome": "the lamp dims", "condition": "the screen closes", "link": "after"}
    assert not application["choice"]["source_claims_are_automatic_truth"]


def test_duplicate_links_cannot_outvote_conflict_and_unlinked_outcome_is_not_inferred_irrelevant():
    model = _lesson()["causal_model"]
    links = model["goal_relations"]["goals"][0]["links"]
    links += [deepcopy(links[0]), {**links[0], "impact": "undermines"}]
    conflict = reason_from_taught_consequences(model, {"purpose": "exploration"})
    assert conflict["status"] == "conflicting_consequences" and not conflict["selected_action"]
    model = _lesson()["causal_model"]
    model["goal_relations"]["goals"][0]["links"].pop()
    missing = reason_from_taught_consequences(model, {"purpose": "exploration"})
    assert missing["missing_fields"] == ["goal_relationship"]
    assert not missing["selected_action"]
    assert missing["unlinked_outcomes"] == ["scrutiny"]


def test_material_link_changes_the_choice_but_irrelevant_wording_does_not():
    model = _lesson()["causal_model"]
    for link in model["goal_relations"]["goals"][0]["links"]:
        link["impact"] = "undermines" if link["impact"] == "supports" else "supports"
    result = reason_from_taught_consequences(model, {"purpose": "exploration"})
    assert result["selected_action"] == "evaluate"
    model["goal_relations"]["outcomes"][0]["description"] = "A differently worded expected outcome, with its references preserved."
    assert reason_from_taught_consequences(model, {"purpose": "exploration"})["selected_action"] == "evaluate"


def test_changed_condition_changes_the_supported_chain_and_material_unknown_stays_open():
    model = _lesson()["causal_model"]
    for effect in model["effects"]:
        effect["when"]["stage"] = "unfinished"
    model["effects"] += [{**effect, "when": {"purpose": "exploration", "stage": "ready"},
        "outcome_id": "scrutiny" if effect["outcome_id"] == "possibility" else "possibility"}
        for effect in list(model["effects"])]
    assert reason_from_taught_consequences(model, {"purpose": "exploration", "stage": "unfinished"})["selected_action"] == "explore"
    assert reason_from_taught_consequences(model, {"purpose": "exploration", "stage": "ready"})["selected_action"] == "evaluate"
    unknown = reason_from_taught_consequences(model, {"purpose": "exploration"})
    assert unknown["status"] == "context_needed" and unknown["missing_fields"] == ["stage"]


@pytest.mark.parametrize("mutation", ["selected", "effect_ref", "goal_ref", "duplicate", "oversized_id", "reason", "description", "bad_list", "bad_links", "null_network"])
def test_invalid_network_cannot_silently_fall_back_to_flat_impacts(mutation):
    model = _lesson()["causal_model"]
    net = model["goal_relations"]
    if mutation == "selected": net["selected_goal"] = "unrepresented"
    elif mutation == "effect_ref": model["effects"][0]["outcome_id"] = "unrepresented"
    elif mutation == "goal_ref": net["goals"][0]["links"][0]["outcome_id"] = "unrepresented"
    elif mutation == "duplicate": net["outcomes"].append(deepcopy(net["outcomes"][0]))
    elif mutation == "oversized_id": net["outcomes"][0]["id"] = "x" * 65
    elif mutation == "reason": net["goals"][0]["links"][0]["because"] = ""
    elif mutation == "description": net["outcomes"][0]["description"] = ""
    elif mutation == "bad_list": net["outcomes"] = {}
    elif mutation == "bad_links": net["goals"][0]["links"] = {}
    elif mutation == "null_network": model["goal_relations"] = None
    with pytest.raises(ValueError): validate_taught_choice_model(model)


def test_incomplete_draft_is_preserved_but_cannot_be_used_as_reviewed_understanding():
    model = _lesson()["causal_model"]
    model["goal_relations"]["selected_goal"] = ""
    draft = validate_taught_choice_model(model, allow_incomplete=True)
    assert draft["goal_relations"] == model["goal_relations"]
    with pytest.raises(ValueError): reason_from_taught_consequences(draft, {"purpose": "exploration"})


@pytest.mark.parametrize("goal,action", [("develop", "explore"), ("assess", "evaluate")])
def test_approved_goal_relationships_reach_primary_ordinary_chat_work(tmp_path, goal, action):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn, goal)
        before = conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id=(SELECT chat_session_id FROM selene_classroom_sessions WHERE id=?)", (cid,)).fetchone()[0]
        result = route_request(conn, "selene_chat.send", {"text": "Let's explore: stored heat rises when the curtain closes.", "speaker_envelope": _aleks_speaker()})["result"]
        assert result["classroom_practice"]["decision"]["chosen_action"] == action
        operation = result["answer_operations"]["results"][0]
        assert operation["source_result"] == "visible_conversation_owner:reviewed_taught_inquiry"
        assert "curtain" in operation["fields"]["basis"]["condition"]
        assert result["visible_speech_seed"]["selected_source_id"] == operation["expression_source_id"]
        assert ("provisional possibility" if action == "explore" else "assumption to examine") in result["candidate_text"].lower()
        assert "selected goal" in result["candidate_text"].lower()
        assert not result["learning_gap_invitation"]["offered"]
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id=(SELECT chat_session_id FROM selene_classroom_sessions WHERE id=?)", (cid,)).fetchone()[0] == before
    finally:
        conn.close()


def test_reopened_goal_change_needs_new_actual_evidence_before_ordinary_chat_changes(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn)
        source = "Let's explore: the lamp dims after the screen closes."
        parent = reviewed_classroom_practice(conn, source, _aleks_speaker())
        assert parent["decision"]["chosen_action"] == "explore"
        reopened = reopen_classroom(conn, _payload(cid, lesson=_lesson("assess"), reason="The protected goal changes to examining the assumption before extension."))
        assert not reviewed_classroom_practice(conn, source, _aleks_speaker())
        with pytest.raises(ValueError): approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        child = _teach(conn, cid, _lesson("assess"), reopened=True)
        assert child["item"]["concept_id"] != parent["concept_id"]
        assert reviewed_classroom_practice(conn, source, _aleks_speaker())["decision"]["chosen_action"] == "evaluate"
        study = continue_classroom_study(conn, _payload(cid))
        assert study["item"]["study_session_id"]
    finally:
        conn.close()
