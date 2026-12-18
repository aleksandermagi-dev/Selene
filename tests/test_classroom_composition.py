from selene.classroom import approve_classroom, prepare_classroom_review
from selene.module_router import route_request
from tests.test_classroom import _prepare, _payload, _aleks_speaker
from tests.test_conversational_teaching import _active_conn
import pytest


@pytest.mark.parametrize("separator", [". ", "; "])
def test_each_requested_method_uses_its_own_relationship_and_visible_substance(tmp_path, separator):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        result = route_request(conn, "selene_chat.send", {"text": "Let's explore: collected water rises when the valve opens" + separator + "Please evaluate: seed moisture increases when the covering closes.", "speaker_envelope": _aleks_speaker()})["result"]
        operations = [x for x in result["answer_operations"]["results"] if x.get("source_result") == "visible_conversation_owner:reviewed_taught_inquiry"]
        assert len(operations) == 2
        assert operations[0]["obligation_id"] != operations[1]["obligation_id"]
        assert "valve" in operations[0]["expression_seed"] and "provisional" in operations[0]["expression_seed"].lower()
        assert "covering" not in operations[0]["expression_seed"]
        assert "covering" in operations[1]["expression_seed"] and "assumption" in operations[1]["expression_seed"].lower()
        assert "valve" not in operations[1]["expression_seed"]
        visible = result["candidate_text"].lower()
        assert "valve" in visible and "covering" in visible
        assert visible.index("valve") < visible.index("covering")
        assert "rises occurs" not in visible
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
    finally:
        conn.close()


def test_inflection_receives_a_lemma_and_clause_outcomes_are_nominalized():
    from tests.test_classroom import LESSON
    from selene.comprehension_integration import apply_conversational_principle
    from selene.exploratory_reasoning import build_taught_inquiry_operation
    explanation = apply_conversational_principle(LESSON, "", reconstruction=True)
    predicates = [x["predicate"] for x in explanation["semantic_propositions"]]
    assert "support" in predicates and "supports" not in predicates
    operation = build_taught_inquiry_operation("Let's explore: collected volume rises when the valve opens.", "explore")
    assert "whether the outcome (collected volume rises) changes" in operation["semantic_propositions"][1]["object"]
    assert "without the condition (the valve opens)" in operation["semantic_propositions"][1]["object"]
    clarification = build_taught_inquiry_operation("The supplied relationship", "clarify", relation={**operation["basis"], "interpretation": "association"})
    assert "between the outcome (collected volume rises) and the condition (the valve opens)" in clarification["semantic_propositions"][0]["object"]
    assert "distinguishing the condition (the valve opens)" in clarification["semantic_propositions"][1]["object"]
