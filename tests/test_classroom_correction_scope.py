from copy import deepcopy

import pytest

from selene.proposition_normalization import extract_correction_focus
from selene.semantic_arbitration import build_canonical_meaning_frame
from selene.comprehension_integration import apply_conversational_principle
from selene.classroom import update_classroom, send_classroom_turn, prepare_classroom_review, approve_classroom, reviewed_classroom_practice
from selene.module_router import route_request
from tests.test_classroom import LESSON, _prepare, _payload, _aleks_speaker
from tests.test_conversational_teaching import _active_conn


def _lesson():
    lesson = deepcopy(LESSON)
    lesson["causal_model"]["exceptions"] += [
        {"action": "evaluate", "when": {"purpose": "exploration", "correction_scope": "premise"}, "because": "a correction to the premise changes the basis that exploration would otherwise preserve"},
        {"action": "clarify", "when": {"purpose": "exploration", "correction_scope": "scope"}, "because": "a changed boundary must be distinguished before carrying the idea into another context"},
    ]
    return lesson


@pytest.mark.parametrize("text,target", [
    ("I'm correcting only the timing, not the premise.", "timing"),
    ("The correction concerns the underlying claim rather than the timing.", "premise"),
    ("Revise only the applicability.", "scope"),
    ('The note says "correct the premise".', ""),
    ("The note says 'correct the premise'.", ""),
    ("The note says ‘correct the premise’.", ""),
    ("Do not correct the premise.", ""),
    ("I'm not correcting the timing.", ""),
    ("The correction concerns the timing and the premise.", ""),
])
def test_shared_correction_target_preserves_scope_quotes_negation_and_conflict(text, target):
    result = extract_correction_focus(text)
    assert result["target"] == target
    assert build_canonical_meaning_frame(text)["correction_focus"] == result
    assert result["other_premises_rejected"] is False


def test_changed_correction_scope_changes_the_operation_with_same_exploratory_purpose():
    lesson = _lesson()
    for focus, action in [("timing", "explore"), ("premise", "evaluate"), ("scope", "clarify")]:
        result = apply_conversational_principle(lesson, f"Let's explore. I am correcting the {focus}: collected mist increases when the shield closes.")
        assert result["choice"]["selected_action"] == action
        if action == "clarify":
            assert result["missing_field"] == "relation_interpretation"
        else:
            assert result["operation"]["substantive_application"] is True
        assert result["meaning"]["context"]["correction_scope"] == focus
        assert result["choice"]["goal"] == lesson["causal_model"]["goal"]
    unknown = apply_conversational_principle(lesson, "Let's explore: collected mist increases when the shield closes.")
    assert unknown["missing_field"] == "correction_scope"


def test_reviewed_scope_distinction_reaches_actual_ordinary_chat(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        update_classroom(conn, _payload(cid, lesson=_lesson()))
        send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain this scoped distinction."))
        send_classroom_turn(conn, _payload(cid, action="apply", text="Let's explore. Correct only the timing: collected water rises when the cover opens."))
        send_classroom_turn(conn, _payload(cid, action="apply", text="Please evaluate: collected water rises when the cover opens."))
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        for target in ["timing", "premise"]:
            text = f"Let's explore. The correction concerns the {target}: stored heat rises when the curtain closes."
            result = route_request(conn, "selene_chat.send", {"text": text, "speaker_envelope": _aleks_speaker()})["result"]
            assert result["classroom_practice"]["decision"]["chosen_action"] == ("explore" if target == "timing" else "evaluate")
            assert "curtain" in result["candidate_text"].lower()
            assert result["classroom_practice"]["decision"]["meaning"]["correction_focus"]["target"] == target
        assert not reviewed_classroom_practice(conn, text, {"claimed_speaker": "guest", "channel": "browser", "authentication_strength": "unverified"})
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
    finally:
        conn.close()
