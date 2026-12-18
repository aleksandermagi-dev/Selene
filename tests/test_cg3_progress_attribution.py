import pytest

from selene.meaning_router import interpret_current_progress
from selene.conversational_micro_moves import build_conversational_micro_move_plan
from selene.relational_expression_range import build_relational_expression_range
from selene.classroom import send_classroom_turn
from tests.test_cg2_goal_relations import _approved
from tests.test_cg2_working_interpretation import _statement
from tests.test_classroom import _payload
from tests.test_conversational_teaching import _active_conn


@pytest.mark.parametrize("text", [
    "This is an unfinished possibility.", "The task is uncompleted.",
    'The label says "finished".', 'Discuss "we did it" as a phrase.',
    "```\nwe did it\n```", "We have not finished.", "If we finished, we could test it.",
    "We might have finished.", "We will have finished tomorrow.",
    "Have we finished?", "Explain what completed means.", "She said we finished.",
])
def test_noncurrent_or_protected_material_does_not_supply_progress_to_either_consumer(text):
    meaning = interpret_current_progress(text)
    assert not meaning["success"]
    moves = build_conversational_micro_move_plan({"prompt": text})
    assert "celebrate_visible_milestone" not in {item["move"] for item in moves["moves"]}
    channels = build_relational_expression_range({"prompt": text})
    assert "enthusiasm" not in channels["selected_channel_names"]


@pytest.mark.parametrize("text", ["The focused tests passed—we did it.", "We finished!", "Completed.",
    "The setup is unfinished, but the tests passed!", "The note says 'unfinished'. We finished our check."])
def test_real_positive_success_remains_available(text):
    assert interpret_current_progress(text)["success"]
    assert "celebrate_visible_milestone" in {item["move"] for item in build_conversational_micro_move_plan({"prompt": text})["moves"]}


def test_effort_appreciation_and_duplicate_clause_question_scopes_remain_distinct():
    assert interpret_current_progress("I'm trying and working on it.")["effort"]
    assert interpret_current_progress("Fantastic work!")["appreciation"]
    assert interpret_current_progress("Finished? Finished!")["success"]
    assert not interpret_current_progress("Finished? Finished?")["success"]


def test_actual_classroom_proposal_preserves_content_without_false_success_wrappers(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _approved(conn)
        result = send_classroom_turn(conn, _payload(cid, text=_statement(), action="discuss"))
        message = result["messages"][-1]
        assert message["classroom"]["kind"] == "working_interpretation"
        assert "proposed relationship" in message["content"].lower()
        assert "undermines" in message["content"]
        # Both expression owners must lack a false success warrant; checking
        # only one visible phrase would miss the second independent wrapper.
        trace = conn.execute("SELECT payload_json FROM selene_chat_messages WHERE id=?", (message["id"],)).fetchone()[0]
        import json
        trace = json.loads(trace)
        micro = trace.get("conversational_micro_moves") or trace.get("conversational_micro_move_plan") or {}
        assert not any(item.get("move") == "celebrate_visible_milestone" for item in micro.get("moves", []))
        assert "milestone" not in message["content"].lower()
        assert "seeing that come together" not in message["content"].lower()
    finally:
        conn.close()
