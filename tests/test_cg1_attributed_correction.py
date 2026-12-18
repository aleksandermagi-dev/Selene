"""Attribution/attachment regressions, using disposable teaching state only."""
import pytest

from selene.proposition_normalization import extract_correction_focus
from selene.semantic_arbitration import build_canonical_meaning_frame
from selene.conversation_spine import build_conversation_spine
from selene.pragmatic_planner import build_pragmatic_plan
from selene.classroom import (update_classroom, send_classroom_turn,
                             prepare_classroom_review, approve_classroom)
from selene.module_router import route_request
from tests.test_classroom_correction_scope import _lesson
from tests.test_classroom import _prepare, _payload, _aleks_speaker
from tests.test_conversational_teaching import _active_conn


@pytest.mark.parametrize("text,target", [
    ("Only the timing, not the premise, is what I am correcting.", "timing"),
    ("It is the underlying claim that I am correcting.", "premise"),
    ("What I am correcting is the applicability, not the sequence.", "scope"),
    ("I am correcting not the premise but the timing.", "timing"),
    ("We are revising only the boundary.", "scope"),
    ("Please correct the timing instead of the evidence.", "timing"),
    ("My objection concerns the factual basis.", "premise"),
    ("I object to the sequence because the premise is uncertain.", "timing"),
    ("I am correcting the timing and Mira is correcting the premise.", "timing"),
    ("I am correcting the timing and Mira is not correcting the timing.", "timing"),
    ("I am correcting the timing and I am not correcting the timing.", ""),
    ("I am correcting the timing and I am correcting the premise.", ""),
    ("I am correcting not only the timing but also the premise.", ""),
])
def test_target_scope_survives_focus_order_actor_and_contrast(text, target):
    focus = extract_correction_focus(text)
    assert focus["target"] == target
    assert build_canonical_meaning_frame(text)["correction_focus"] == focus
    assert focus["target_establishes_truth"] is False
    assert focus["other_premises_rejected"] is False


@pytest.mark.parametrize("text,actor,modality", [
    ("Mira is correcting the premise.", "third_party", "reported_or_embedded"),
    ("You are correcting the premise.", "addressee", "reported_or_embedded"),
    ("Her correction concerns the premise.", "third_party", "reported_or_embedded"),
    ("I corrected the premise.", "current_speaker", "past_or_completed"),
    ("I was correcting the premise.", "current_speaker", "past_or_completed"),
    ("My correction concerned the premise.", "current_speaker", "past_or_completed"),
    ("My correction was about the premise.", "current_speaker", "past_or_completed"),
    ("I would correct the premise.", "current_speaker", "hypothetical"),
    ("I might be correcting the premise.", "current_speaker", "hypothetical"),
    ("If I were correcting the premise, I would ask for assessment.", "current_speaker", "hypothetical"),
    ("I am correcting the premise if the evidence changes.", "current_speaker", "hypothetical"),
    ("Mira says I am correcting the premise.", "current_speaker", "reported_or_embedded"),
    ("Perhaps I am correcting the premise.", "current_speaker", "uncertain"),
    ("Am I correcting the premise?", "current_speaker", "questioned"),
])
def test_noncurrent_events_remain_attributed_without_becoming_active(text, actor, modality):
    focus = extract_correction_focus(text)
    assert focus["target"] == ""
    assert focus["events"][0]["actor"] == actor
    assert focus["events"][0]["modality"] == modality
    assert not focus["events"][0]["eligible_current_scope"]


@pytest.mark.parametrize("text", [
    "Mira says I am correcting the premise and I am correcting the timing.",
    "If I am correcting the premise and I am correcting the timing, ask first.",
    'The note says "I am correcting\nthe premise."',
    "The example is:\n```text\nI am correcting the premise.\n```",
    "The example is:\n~~~text\nI am correcting the premise.\n~~~",
    "I am correcting the spelling because the premise is uncertain.",
    "I am not correcting the premise.",
    "My correction is not about the premise.",
    "I " + "only " * 80 + "42 correcting the premise.",
])
def test_reports_conditions_quotes_and_unrelated_target_mentions_cannot_activate(text):
    assert extract_correction_focus(text)["target"] == ""


def _spine(text):
    return build_conversation_spine({"session_id": 101, "prompt": text,
                                    "pragmatic_plan": build_pragmatic_plan({"prompt": text})})


def test_adjacent_current_context_attaches_only_to_the_sole_required_request():
    text = "Let's explore: stored heat rises when the curtain closes. I am correcting the timing."
    spine = _spine(text)
    owners = [o for o in spine["open_obligations"] if o.get("meaning_context")]
    assert len(owners) == 1
    context = owners[0]["meaning_context"]
    assert context["correction_focus"] == spine["canonical_meaning_frame"]["correction_focus"]
    assert context["attachment"]["obligation_id"] == owners[0]["id"]
    mixed = _spine(text + " Please evaluate: collected mist rises when the shield closes.")
    assert len(mixed["open_obligations"]) >= 2
    assert not any(o.get("meaning_context") for o in mixed["open_obligations"])


def test_actual_chat_consumes_attributed_context_as_primary_obligation_work(tmp_path):
    conn = _active_conn(tmp_path)
    try:
        cid = _prepare(conn)
        update_classroom(conn, _payload(cid, lesson=_lesson()))
        send_classroom_turn(conn, _payload(cid, action="reflect", text="Explain this scoped distinction."))
        for text in ["Let's explore. Correct only the timing: collected water rises when the cover opens.",
                     "Please evaluate: collected water rises when the cover opens."]:
            send_classroom_turn(conn, _payload(cid, action="apply", text=text))
        prepare_classroom_review(conn, _payload(cid, source_alignment=True))
        approve_classroom(conn, _payload(cid, aleks_approved=True, use_in_chat=True))
        for correction, action in [
            ("I am correcting only the timing, not the premise. Mira is correcting the premise.", "explore"),
            ("Only the timing, not the premise, is what I am correcting. Mira is correcting the premise.", "explore"),
            ("I am correcting the timing. If I were correcting the premise, I would ask for assessment.", "explore"),
            ("I am correcting the premise.", "evaluate"),
        ]:
            text = "Let's explore: stored heat rises when the curtain closes. " + correction
            result = route_request(conn, "selene_chat.send", {"text": text, "speaker_envelope": _aleks_speaker()})["result"]
            assert result["classroom_practice"]["decision"]["chosen_action"] == action
            operations = result["answer_operations"]
            assert operations["all_supported_operations_complete"]
            assert len(operations["results"]) == 1
            answer = operations["results"][0]
            assert answer["source_result"] == "visible_conversation_owner:reviewed_taught_inquiry"
            assert answer["fields"]["basis"] == {"outcome": "stored heat rises", "condition": "the curtain closes", "link": "when"}
            assert answer["obligation_id"] in operations["required_obligation_ids"]
            assert "curtain" in result["candidate_text"]
            expected = "provisional possibility" if action == "explore" else "assumption to examine"
            assert expected in result["candidate_text"]
        assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 0
    finally:
        conn.close()
