"""A supplied condition keeps its role when placed before the outcome."""
import pytest

from selene.exploratory_reasoning import build_taught_inquiry_operation, _visible_relation
from selene.comprehension_integration import apply_conversational_principle
from tests.test_cg2_goal_relations import _lesson


@pytest.mark.parametrize("link", ["when", "after", "whenever", "while", "following"])
@pytest.mark.parametrize("condition,outcome", [
    ("the flap closes", "collected dew increases"),
    ("the panel does not open", "collected frost does not increase"),
])
def test_clause_order_preserves_roles_and_polarity_across_shared_consumers(link, condition, outcome):
    front = f"{link.title()} {condition}, {outcome}."
    trailing = f"{outcome} {link} {condition}."
    expected = {"condition": condition, "outcome": outcome, "link": link}
    for text in [front, trailing]:
        assert _visible_relation(text) == expected
        operation = build_taught_inquiry_operation("Let's explore: " + text, "explore")
        assert operation["basis"] == expected
        assert operation["substantive_application"]
        assert operation["established_fact_claimed"] is False
        assert operation["writes_state"] is False
        assert operation["executes_action"] is False


@pytest.mark.parametrize("text", [
    "When the flap closes collected dew increases.",
    "When the flap closes, collected dew increases, the ribbon sags.",
    "When the flap closes after the fan stops, collected dew increases.",
    "After the fan stops, collected dew increases when the flap closes.",
    "When the flap closes; collected dew increases.",
    '"When the flap closes, collected dew increases."',
    "When the flap closes, what happens?",
])
def test_unsupported_attachment_stays_a_material_gap(text):
    result = build_taught_inquiry_operation("Let's explore: " + text, "explore")
    assert result["available"] is False
    assert result["missing_field"] == "relational_basis"


def test_clarified_relation_remains_authoritative_and_domain_boundary_remains():
    supplied = {"outcome": "the ring bends", "condition": "the thread tightens", "link": "when"}
    result = build_taught_inquiry_operation("Let's explore: When the flap closes, collected dew increases.", "evaluate", relation=supplied)
    assert result["basis"] == supplied
    held = build_taught_inquiry_operation("Medical emergency: When the flap closes, collected dew increases.", "explore")
    assert held["status"] == "domain_owner_required" and not held["available"]


def test_source_goal_changes_choice_for_the_same_fronted_relationship():
    scenario = "Let's explore: After the fan stops, the ribbon sags."
    results = [apply_conversational_principle(_lesson(goal), scenario) for goal in ["develop", "assess"]]
    assert [r["chosen_action"] for r in results] == ["explore", "evaluate"]
    assert results[0]["operation"]["basis"] == results[1]["operation"]["basis"]
    assert results[0]["choice"]["goal"] != results[1]["choice"]["goal"]
