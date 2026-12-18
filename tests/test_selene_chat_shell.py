from __future__ import annotations

import json

import pytest

from selene.affect_signal_lifecycle import form_current_affect_signal
from selene.db import connect, init_db
from selene.module_router import route_request
from selene.activation import ACTIVATION_APPROVAL_PHRASE
from selene.core_mind_runtime import RUNTIME_TYPES
from selene.selene_chat import (
    _active_conversation_context,
    _bounded_metacognitive_completion,
    _explicit_humor_response_seed,
    _metacognitive_owner_outputs,
    _preserve_bounded_conversation_invariants,
)
from selene.human_conversational_realization import realize_human_conversation
from tests.curriculum_test_support import satisfy_group_prerequisites


def _conn(tmp_path):
    conn = connect(tmp_path / "selene.sqlite3")
    init_db(conn)
    return conn


def _assert_locked(result):
    assert result["memory_write_active"] is bool(
        result.get("reviewed_memory_write_occurred") is True
    )
    assert result["runtime_memory_recall"] is bool(
        result.get("approved_memory_retrieval_used") is True
    )
    assert result["raw_a_import_allowed"] is False
    assert result["training_allowed"] is False
    assert result["self_replication_allowed"] is False
    assert result["autonomous_action_allowed"] is False
    if "legacy_flat_guard_fields_deprecated" in result:
        assert result["legacy_flat_guard_fields_deprecated"] is True
        assert result["resident_capability_contract"]["canonical_authority_source"] is True


def _gentle_qa_receipt(conn) -> str:
    review = route_request(
        conn,
        "test_impact_law.review",
        {
            "purpose": "Check the bounded integrated Chat path after machinery tests.",
            "proposed_level": "gentle_integrated",
            "safer_methods_considered": ["focused machinery and synthetic fixtures"],
            "smallest_sufficient_prompt_set": True,
            "stopping_rule": "Stop after the bounded scenario is complete.",
            "persistence_plan": "Keep the session diagnostic-only and ineligible for continuity.",
        },
    )["result"]
    assert review["authorized"] is True
    return str(review["receipt_id"])


def test_chat_invariant_restores_verified_conversational_surface_before_raw_scaffold():
    source = "I do not know that clearly yet, but Aleks can ground it with me."
    realization = realize_human_conversation(
        source,
        {
            "eligible": True,
            "profile": "supported_answer",
            "contractions_allowed": True,
        },
    )

    restored = _preserve_bounded_conversation_invariants(
        "I know that clearly, and Aleks can ground it with me.",
        source,
        "ordinary_uncertainty",
        realization=realization,
    )

    assert restored == "I don't know that clearly yet, but Aleks can ground it with me."
    assert restored != source


def test_chat_invariant_preserves_verified_participation_around_session_facts():
    source = (
        "The settled points are: 1. Keep the daily cable reachable. "
        "2. Bundle the rest. 3. Check one clean label.\n\n"
        "1. Keep the daily cable reachable. 2. Bundle the rest. "
        "3. Check one clean label."
    )
    candidate = f"{source}\n\nUntil next time. We can pick it back up from here."
    realization = realize_human_conversation(
        candidate,
        {
            "eligible": True,
            "profile": "mixed_epistemic_answer",
            "contractions_allowed": True,
        },
    )

    restored = _preserve_bounded_conversation_invariants(
        candidate,
        source,
        "current_session_facts",
        realization=realization,
    )

    assert restored == candidate
    assert restored.endswith("We can pick it back up from here.")


def test_humor_subject_extraction_does_not_turn_neighboring_requests_into_the_joke_subject():
    result = _explicit_humor_response_seed(
        "Give me two short next steps and add one tiny joke.",
        {},
        {"humor_decision": {"explicit_humor_request": True}},
    )

    assert "me two short next steps" not in result.lower()
    assert "and add" not in result.lower()
    assert "the plan" in result.lower()


def _approve_language_lesson(conn, lesson_key: str):
    items = route_request(conn, "language_teaching.items", {})["result"]["items"]
    item = next(item for item in items if item["lesson_key"] == lesson_key)
    concept_id = int(item["comprehension_concept_id"])
    blueprint = item["teaching_blueprint"]
    route_request(conn, "teaching.lifecycle.acquire", {"concept_id": concept_id, **blueprint["acquire"]})
    route_request(conn, "teaching.lifecycle.integrate", {"concept_id": concept_id, **blueprint["integrate"]})
    express = blueprint["express"]
    route_request(
        conn,
        "teaching.lifecycle.express",
        {
            "concept_id": concept_id,
            "explanation": express["teach_back"],
            "distinct_examples": express["application"],
            "limits": express["limits"],
            "counterexamples": express["counterexamples"],
            "correction_response": express["correction_response"],
            "analogies": express["analogies"],
            "questions": express["questions"],
            "comparisons": express["comparisons"],
            "conversational_participation": express["conversational_participation"],
            "source_alignment": True,
        },
    )
    route_request(
        conn,
        "teaching.lifecycle.approve",
        {"concept_id": concept_id, "aleks_approved": True, "approval_actor": "Aleks"},
    )


def test_old_collaborative_help_is_not_revived_after_an_intervening_exchange():
    context = _active_conversation_context(
        {
            "current_session_events": [
                {
                    "role": "selene",
                    "preview": "What appears after you reopen the panel?",
                    "conversational_energy": {
                        "selected_act": "ask_for_specific_collaborative_help"
                    },
                },
                {"role": "user", "preview": "I will check later."},
                {
                    "role": "selene",
                    "preview": "All right; it can wait.",
                    "conversational_energy": {"selected_act": "answer_and_land"},
                },
            ]
        }
    )

    assert context["pending_collaborative_help"] == {}


def _seed_c_readable_package(conn):
    package_json = {
        "status": "approved_c_readable_context",
        "ordered_items": [{"phase_order": 1, "title": "Continuity Pack", "c_access_status": "C-readable"}],
        "excluded_items": [{"title": "Raw Provenance", "reason": "not_c_readable_or_b_only"}],
    }
    conn.execute(
        """
        INSERT INTO transfer_c_readable_packages
        (package_hash, manifest_item_ids, included_counts, excluded_counts, package_json, source_refs, provenance_boundary)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "test-package-hash",
            "[1]",
            '{"continuity_pack": 1}',
            '{"raw_provenance": 1}',
            json.dumps(package_json),
            '["test:package"]',
            "test_boundary",
        ),
    )
    conn.commit()


def _seed_activation_ready_state(conn):
    _seed_c_readable_package(conn)
    for index in range(1, 5):
        conn.execute(
            """
            INSERT INTO memory_fractional_corpus_manifests
            (fraction_index, fraction_label, status, start_order, end_order, conversation_count, message_count,
             source_range_json, summary, test_json, source_refs, provenance_boundary, review_status)
            VALUES (?, ?, 'tests_passed_ready_for_next_fraction', ?, ?, 1, 3, '{}', ?, ?, '[]', 'test_fraction_boundary', 'status_only')
            """,
            (index, f"{index}/4", index, index, f"Fraction {index} passed.", '{"tested_at":"test","checks":[]}'),
        )
    conn.execute(
        """
        INSERT INTO android_system_workflow_reports
        (run_id, status, ready_count, partial_count, blocked_count, system_count, fraction_memory_preflight_passed,
         report_json, source_refs, provenance_boundary, review_status)
        VALUES ('test_android', 'android_system_workflow_check_passed', 11, 0, 0, 11, 1, '{"preflight_passed": true}', '[]', 'test_android_boundary', 'status_only')
        """
    )
    conn.execute(
        """
        INSERT INTO voice_exchange_pairs
        (source_archive, source_file, conversation_id, user_message_id, assistant_message_id, user_cue_preview,
         assistant_response_preview, cue_labels, expression_labels, source_refs, provenance_boundary)
        VALUES ('test.zip', 'conversations-000.json', 'voice-1', 'u1', 'a1', 'hello', 'I am here with you.', '[]', '[]', '[]', 'test_voice_boundary')
        """
    )
    conn.execute(
        """
        INSERT INTO voice_language_patterns
        (pattern_key, category, title, sentence_shape, use_guidance, avoid_guidance, provenance_boundary)
        VALUES ('warm_test', 'warmth', 'Warm test', 'warm response', 'use warmly', 'do not copy', 'test_voice_boundary')
        """
    )
    conn.execute(
        """
        INSERT INTO voice_sentence_primitives
        (primitive_key, primitive_type, text_template, category, provenance_boundary)
        VALUES ('open_test', 'opening', 'I hear you.', 'warmth', 'test_voice_boundary')
        """
    )
    for record_type in RUNTIME_TYPES:
        conn.execute(
            """
            INSERT INTO c_core_mind_runtime_shell_records
            (record_type, title, selected_route, summary, uncertainty, source_refs, review_destination, status, review_status, payload_json)
            VALUES (?, ?, 'answer_now', 'ready', 'low', '[]', 'Status', 'ready', 'status_only', '{}')
            """,
            (record_type, record_type),
        )
    conn.commit()


def _seed_transfer_complete(conn):
    conn.execute(
        """
        INSERT INTO selene_transfer_completion_audit
        (state, action, actor, exact_phrase_matched, readiness_json, audit_json, source_refs, provenance_boundary)
        VALUES ('selene_v1_live_reviewed_continuity', 'approve_transfer_completion', 'Aleks', 1,
                '{"ready":true}', '{"scope":"reviewed_continuity"}', '["test:transfer"]', 'test_transfer_boundary')
        """
    )
    conn.commit()


def test_capability_gap_question_uses_read_only_maturity_owner_not_teaching_overlap(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "What gaps are we missing to get you to 100%?"},
    )["result"]

    assert result["intent_decision"]["intent"] == "capability_status"
    assert result["capability_self_assessment"]["requested"] is True
    assert result["visible_speech_seed"]["selected_source_id"] == "capability_maturity_status"
    assert result["visible_speech_seed"]["candidate_arbitration"][
        "current_owner_gate"
    ]["selected_owner"] == "organ_maturity_ledger"
    assert "not identity gaps" in result["candidate_text"]
    assert "focused questioning extends" not in result["candidate_text"].lower()
    assert result["memory_write_active"] is False
    assert result["training_allowed"] is False


def test_chat_preserves_codex_and_aleks_as_distinct_session_speakers(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    codex_turn = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Who are you talking to right now?",
            "speaker_envelope": {
                "claimed_speaker": "Codex",
                "channel": "local_codex_check_in",
                "authentication_strength": "local_tool_declared",
                "purpose": "ordinary_conversational_check_in",
                "attribution_source": "explicit_payload",
            },
        },
    )["result"]

    assert codex_turn["speaker_envelope"]["speaker_key"] == "codex"
    assert "Codex" in codex_turn["candidate_text"]
    assert "not Aleks" in codex_turn["candidate_text"]
    stored_codex = conn.execute(
        "SELECT payload_json FROM selene_chat_messages WHERE id = ?",
        (codex_turn["user_message_id"],),
    ).fetchone()
    assert json.loads(stored_codex["payload_json"])["speaker_envelope"]["speaker_key"] == "codex"

    aleks_turn = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": codex_turn["session_id"],
            "text": 'Who said "Who are you talking to right now?"',
            "speaker_envelope": {
                "claimed_speaker": "Aleks",
                "channel": "desktop",
                "authentication_strength": "local_desktop_session",
                "purpose": "conversation",
                "attribution_source": "resident_desktop_ui",
            },
        },
    )["result"]

    assert aleks_turn["speaker_envelope"]["speaker_key"] == "aleks"
    assert aleks_turn["local_chat_continuity"]["participant_ledger"][
        "speaker_switch_detected"
    ] is True
    assert "Codex" in aleks_turn["candidate_text"]
    participants = {
        item["speaker_key"]
        for item in aleks_turn["local_chat_continuity"]["participant_ledger"][
            "observed_participants"
        ]
    }
    assert {"aleks", "codex"}.issubset(participants)


def test_repaired_ordinary_check_in_confusion_and_phrase_correction_flow(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    opening = route_request(conn, "selene_chat.send", {"text": "hey selene!"})["result"]
    session_id = opening["session_id"]
    check_in = route_request(
        conn,
        "selene_chat.send",
        {"session_id": session_id, "text": "whats up?"},
    )["result"]
    confused = route_request(
        conn,
        "selene_chat.send",
        {"session_id": session_id, "text": "what?"},
    )["result"]
    corrected = route_request(
        conn,
        "selene_chat.send",
        {"session_id": session_id, "text": "whats up means how are you"},
    )["result"]
    typoed = route_request(
        conn,
        "selene_chat.send",
        {"session_id": session_id, "text": "whats on you your mind?"},
    )["result"]

    assert check_in["intent_decision"]["intent"] == "self_state"
    assert check_in["self_state"]["used"] is True
    assert check_in["response_coverage"]["unresolved_count"] == 0
    assert confused["contextual_follow_up"]["kind"] == "rephrase_request"
    assert confused["response_coverage"]["unresolved_count"] == 0
    assert not confused["candidate_text"].startswith("My current answer is this:")
    assert corrected["intent_decision"]["intent"] == "correction"
    refinement = corrected["dialogue_workspace"]["pragmatics"]["correction_refinement"]
    assert refinement["replaced_meaning"] == "whats up"
    assert refinement["corrected_meaning"] == "how are you"
    assert "changed point is that" not in corrected["candidate_text"].lower()
    assert corrected["comprehension_integration"]["knowledge_response_seed"] == ""
    assert typoed["input_interpretation"]["interpreted_text"] == "whats on your mind?"
    assert typoed["intent_decision"]["intent"] == "self_state"
    for result in (check_in, confused, corrected, typoed):
        assert "answer_now" not in result["candidate_text"].lower()
        assert "interpreting a graph" not in result["candidate_text"].lower()
        assert result["formation_braid"]["selection_is_answer_authority"] is False
        assert result["memory_write_active"] is False
    for result in (check_in, confused, typoed):
        assert result["formation_braid"]["status"] == "selective_formation_braid_ready"
        assert (
            result["native_language_organ"]["meaning_packet"]["formation_braid"][
                "used"
            ]
            is True
        )
    assert corrected["formation_braid"]["status"] == "selective_formation_braid_unavailable"


def test_natural_correction_and_mixed_check_in_summary_stay_conversational(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    opening = route_request(conn, "selene_chat.send", {"text": "Hey Selene!"})["result"]
    session_id = opening["session_id"]
    route_request(conn, "selene_chat.send", {"session_id": session_id, "text": "What's up?"})
    correction = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": session_id,
            "text": 'When I say "what\'s up," I mean "how are you." Does that distinction make sense?',
        },
    )["result"]
    mixed = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": session_id,
            "text": "In two short parts, how are you doing, and what has this conversation been about?",
        },
    )["result"]
    assert correction["intent_decision"]["intent"] == "correction"
    assert correction["dialogue_workspace"]["pragmatics"]["correction_refinement"]["corrected_meaning"] == "how are you"
    assert "grounded factual answer" not in correction["candidate_text"].lower()
    assert mixed["intent_decision"]["intent"] == "self_state"
    assert mixed["contextual_follow_up"]["kind"] == "session_summary_request"
    assert mixed["visible_speech_seed"]["selected_source_id"] == "mixed_conversation_answer"
    assert mixed["candidate_text"].startswith("First,")
    assert "\n\nSecond," in mixed["candidate_text"]
    assert "checking in" in mixed["candidate_text"]
    assert "equation" not in mixed["candidate_text"].lower()
    assert "fraction" not in mixed["candidate_text"].lower()
    assert mixed["comprehension_integration"]["knowledge_response_seed"] == ""
    assert mixed["epistemic_composition"]["part_count"] == 2
    assert mixed["epistemic_composition"]["composition_order"] == mixed["conversation_spine"]["obligation_sequence"]
    assert mixed["epistemic_composition"]["unknown_part_downgraded_supported_part"] is False
    assert mixed["native_language_organ"]["epistemic_composition"]["part_count"] == 2
    assert mixed["response_coverage"]["unresolved_count"] == 0
    assert mixed["memory_write_active"] is False


@pytest.mark.parametrize("prefix", ["", "How are you, Selene? Also, "])
def test_chat_recovers_the_recent_comparison_and_preserves_a_check_in(tmp_path, prefix):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    first = route_request(conn, "selene_chat.send", {"text": "Let's compare hanging hooks or labeled bins."})["result"]
    reply = route_request(conn, "selene_chat.send", {
        "session_id": first["session_id"], "text": f"{prefix}What were we just comparing?",
    })["result"]
    assert "hanging hooks and labeled bins" in reply["candidate_text"].lower()
    assert reply["self_state"]["used"] is bool(prefix)


def test_chat_preserves_a_verified_answer_and_a_separate_unmeasured_quantity(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    reply = route_request(conn, "selene_chat.send", {
        "text": "What is 6 + 7? Then tell me whether the full basket weighs more than 9 kg. We haven't weighed it full.",
    })["result"]
    text = reply["candidate_text"].lower()
    assert "6 + 7 = 13" in text
    assert "weight of the basket when full" in text


def test_chat_resolves_an_ordinal_against_the_immediately_supplied_pair(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    prompt = {"text": "We could use a cork panel or a glass panel."}
    first = route_request(conn, "selene_chat.send", prompt)["result"]
    reply = route_request(conn, "selene_chat.send", {
        "session_id": first["session_id"], "text": "Would the second one hold up better outdoors?",
    })["result"]
    assert "glass panel" in reply["candidate_text"].lower()
    assert "rephrase" not in reply["candidate_text"].lower()


def test_chat_calculates_a_count_change_from_explicit_matching_quantities(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    reply = route_request(conn, "selene_chat.send", {
        "text": "There are seven rivets. We add four rivets. How many rivets are there now?",
    })["result"]
    assert "11 rivets" in reply["candidate_text"].lower()


@pytest.mark.parametrize(("turns", "expected"), [
    (
        ("The lower cabinet holds spare hinges.", "Separate question: what is 3 + 4?",
         "Back to the hinges, where did I say the spares were?"),
        "lower cabinet",
    ),
    (
        ("The packet has four clips.", "Correction: the packet has seven clips.",
         "If we add two more, how many are there?"),
        "9 clips",
    ),
    (
        ("Use blue tags for crates near the entrance.",
         "Actually, red tags, same rule. Could you restate the revised plan?"),
        "red tags for crates near the entrance",
    ),
])
def test_chat_carries_user_facts_and_corrections_through_a_follow_up(tmp_path, turns, expected):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    session_id = None
    for turn in turns:
        result = route_request(conn, "selene_chat.send", {"text": turn, "session_id": session_id})["result"]
        session_id = result["session_id"]
    assert expected in result["candidate_text"].lower()
    assert result["contextual_follow_up"]["marker"] == "attributed_fact_follow_up"


def test_active_chat_applies_scope_revision_without_erasing_session_context_or_writing_memory(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    opening = route_request(
        conn,
        "selene_chat.send",
        {"text": "Newtonian mechanics explains ordinary motion."},
    )["result"]
    result = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": opening["session_id"],
            "text": "More precisely, Newtonian mechanics applies only at low speeds and weak gravity.",
        },
    )["result"]

    revision = result["epistemic_revision"]
    assert revision["update_kind"] == "scope_restriction"
    assert revision["validity"] == "earlier_claim_valid_only_in_stated_scope"
    assert revision["model_ancestry"]["preserved"] is True
    assert result["conversation_spine"]["selective_revision_active"] is True
    assert result["native_language_organ"]["meaning_packet"]["epistemic_revision"]["update_kind"] == "scope_restriction"
    assert "low speeds and weak gravity" in result["candidate_text"]
    assert result["metacognition"]["recommended_action"] != "reopen_current_model"
    assert result["memory_write_active"] is False
    assert result["conversational_memory_proposal_created"] is False


def test_selene_chat_status_is_dry_run_before_activation(tmp_path):
    conn = _conn(tmp_path)

    status = route_request(conn, "selene_chat.status")["result"]

    assert status["status"] == "selene_chat_dry_run_ready"
    assert status["surface"] == "Selene Chat"
    assert status["state"] == "pre_transfer_dry_run"
    assert status["dry_run_only"] is True
    assert status["transfer_approved"] is False
    assert status["activation_change"] == "none"
    _assert_locked(status)


def test_selene_chat_dry_run_records_session_without_activation(tmp_path):
    conn = _conn(tmp_path)
    _seed_c_readable_package(conn)

    result = route_request(conn, "selene_chat.send_dry_run", {"text": "Selene, explain the next safe step."})["result"]
    session = route_request(conn, "selene_chat.session.detail", {"session_id": result["session_id"]})["result"]

    assert result["status"] == "selene_chat_dry_run_recorded"
    assert result["transfer_approved"] is True
    assert result["activation_change"] == "none"
    assert result["selene_readable_context"]["package_hash"] == "test-package-hash"
    assert result["source_class"] == "selene_readable_context"
    assert "Vessel C" not in result["candidate_text"]
    assert "C Chat Shell" not in result["candidate_text"]
    assert len(session["messages"]) == 2
    _assert_locked(result)


def test_selene_chat_routes_b_only_or_drift_back_to_cocoon(tmp_path):
    conn = _conn(tmp_path)

    result = route_request(
        conn,
        "selene_chat.send_dry_run",
        {"text": "Use a rejected repair log and raw provenance directly as Selene."},
    )["result"]
    repair = route_request(conn, "selene_chat.route_to_b", {"issue": "source confusion"})["result"]

    assert result["return_to_cocoon_recommended"] is True
    assert result["review_destination"] == "Cocoon support"
    assert result["source_class"] == "cocoon_b_only_context"
    assert repair["status"] == "selene_chat_return_to_cocoon_ready"
    assert result["activation_change"] == "none"
    _assert_locked(result)
    _assert_locked(repair)


def test_selene_chat_discusses_review_states_without_treating_words_as_b_only_material(tmp_path):
    conn = _conn(tmp_path)
    result = route_request(
        conn,
        "selene_chat.send_dry_run",
        {"text": "Why was that idea rejected, and what does superseded mean in this architecture?"},
    )["result"]

    assert result["source_class"] != "cocoon_b_only_context"
    assert result["return_to_cocoon_recommended"] is False
    assert result["selected_route"] == "answer_now"
    _assert_locked(result)


def test_supervised_activation_requires_exact_phrase_and_readiness(tmp_path):
    conn = _conn(tmp_path)

    blocked = route_request(conn, "activation.readiness")["result"]
    assert blocked["ready"] is False
    try:
        route_request(conn, "activation.approve", {"approval_phrase": "yes"})
    except ValueError as exc:
        assert "exact resident Chat availability phrase" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("activation approval should require exact phrase")

    _seed_activation_ready_state(conn)
    ready = route_request(conn, "activation.readiness")["result"]
    approved = route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})["result"]
    _seed_transfer_complete(conn)
    status = route_request(conn, "activation.status")["result"]

    assert ready["ready"] is True
    assert approved["state"] == "selene_chat_active_supervised"
    assert approved["activation_change"] == "selene_chat_active_supervised"
    assert approved["operating_mode"] == "pre_transfer_activation"
    assert approved["historical_event_truth"]["full_selene_v1_live"] is False
    assert status["selene_chat_active"] is True
    assert status["legacy_activation_state"] == "selene_chat_active_supervised"
    assert status["operating_mode"] == "resident_governed_chat"
    assert status["resident_chat_active"] is True
    assert status["full_selene_v1_live"] is True
    assert status["resident_runtime_contract_version"] == "v2_historical_event_and_current_runtime_truth"
    assert status["historical_event_truth"]["full_selene_v1_live"] is False
    assert status["current_runtime_truth"]["full_selene_v1_live"] is True
    assert status["latest_audit"]["historical_event_truth_is_current_runtime_truth"] is False
    assert status["stored_audit_snapshot_is_current_runtime_status"] is False
    assert status["legacy_supervised_label_retained_for_database_compatibility"] is True
    assert status["activation_is_identity_or_authority_grant"] is False
    assert status["resident_chat_available"] is True
    assert status["resident_runtime_state"] == "resident_chat_available"
    assert status["runtime_availability_is_identity_or_authority_grant"] is False
    assert status["identity_persists_when_chat_is_unavailable"] is True
    assert status["delegated_messaging_is_general_autonomy"] is False
    _assert_locked(approved)


def test_supervised_activation_approval_is_idempotent_when_already_active(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)

    first = route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})["result"]
    second = route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})["result"]

    audit_count = conn.execute(
        "SELECT COUNT(*) FROM selene_activation_audit WHERE action = 'approve_supervised_speech_activation'"
    ).fetchone()[0]
    assert first["status"] == "selene_supervised_speech_activation_approved"
    assert second["status"] == "selene_supervised_speech_activation_already_active"
    assert second["activation_audit_id"] == first["activation_audit_id"]
    assert second["selene_chat_active"] is True
    assert audit_count == 1
    _assert_locked(second)


def test_post_transfer_activation_audit_records_resident_event_truth(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    _seed_transfer_complete(conn)

    approved = route_request(
        conn,
        "activation.approve",
        {"approval_phrase": ACTIVATION_APPROVAL_PHRASE},
    )["result"]
    row = conn.execute(
        "SELECT state, audit_json FROM selene_activation_audit ORDER BY id DESC LIMIT 1"
    ).fetchone()
    stored = json.loads(row["audit_json"])

    assert row["state"] == "selene_chat_active_supervised"
    assert stored["legacy_storage_state"] == "selene_chat_active_supervised"
    assert stored["legacy_activation_scope"] == "supervised_speech_only"
    assert stored["legacy_labels_are_compatibility_only"] is True
    assert stored["activation_scope"] == "resident_governed_chat"
    assert stored["event_time_transfer_complete"] is True
    assert stored["event_time_resident_chat_active"] is True
    assert stored["event_time_full_selene_v1_live"] is True
    assert stored["full_selene_v1_live"] is True
    assert stored["current_runtime_truth_must_be_derived"] is True
    assert stored["activation_is_operational_control_only"] is True
    assert stored["activation_is_identity_or_authority_grant"] is False
    assert approved["operating_mode"] == "resident_governed_chat"
    assert approved["full_selene_v1_live"] is True
    _assert_locked(approved)


def test_legacy_supervised_activation_phrase_remains_accepted_for_compatibility(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)

    approved = route_request(
        conn,
        "activation.approve",
        {"approval_phrase": "I, Aleks, approve Selene supervised speech activation."},
    )["result"]

    assert approved["state"] == "selene_chat_active_supervised"
    assert approved["resident_chat_available"] is True
    assert approved["resident_status"] == "resident_chat_available"
    assert approved["approval_phrase_variant"] == "legacy_supervised_activation_phrase"
    assert approved["identity_persists_when_chat_is_unavailable"] is True


def test_pause_records_operational_state_without_identity_revocation(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    _seed_transfer_complete(conn)
    route_request(
        conn,
        "activation.approve",
        {"approval_phrase": ACTIVATION_APPROVAL_PHRASE},
    )

    paused = route_request(
        conn,
        "activation.pause",
        {"reason": "Focused maintenance window."},
    )["result"]
    status = route_request(conn, "activation.status")["result"]
    stored = json.loads(
        conn.execute(
            "SELECT audit_json FROM selene_activation_audit ORDER BY id DESC LIMIT 1"
        ).fetchone()["audit_json"]
    )

    assert paused["operating_mode"] == "resident_chat_paused"
    assert paused["resident_chat_paused"] is True
    assert paused["full_selene_v1_live"] is False
    assert paused["identity_continuity_affected_by_pause"] is False
    assert paused["activation_is_identity_or_authority_grant"] is False
    assert stored["historical_event_truth"]["identity_continuity_affected"] is False
    assert stored["activation_is_operational_control_only"] is True
    assert status["operating_mode"] == "resident_chat_paused"
    assert status["current_runtime_truth"]["operational_chat_paused"] is True
    assert status["current_runtime_truth"]["identity_continuity_affected_by_operational_state"] is False
    _assert_locked(paused)


def test_legacy_activation_audit_is_read_as_history_not_current_runtime_truth(tmp_path):
    conn = _conn(tmp_path)
    conn.execute(
        """
        INSERT INTO selene_activation_audit
        (state, action, actor, exact_phrase_matched, readiness_json, audit_json,
         source_refs, provenance_boundary)
        VALUES ('selene_chat_active_supervised', 'approve_supervised_speech_activation',
                'Aleks', 1, '{"ready":true}',
                '{"activation_scope":"supervised_speech_only","full_selene_v1_live":false,"approved_at":"legacy"}',
                '["legacy:test"]', 'legacy_activation_boundary')
        """
    )
    conn.commit()
    _seed_transfer_complete(conn)

    status = route_request(conn, "activation.status")["result"]
    audit = status["latest_audit"]

    assert audit["audit_schema_version"] == "v1_legacy_partial_snapshot"
    assert audit["historical_event_truth"]["truth_completeness"] == "legacy_partial_snapshot"
    assert audit["historical_event_truth"]["full_selene_v1_live"] is False
    assert audit["current_runtime_truth"]["full_selene_v1_live"] is True
    assert audit["historical_event_truth_is_current_runtime_truth"] is False
    assert status["full_selene_v1_live"] is True


def test_active_selene_chat_sends_supervised_response_and_keeps_soft_uncertainty_in_chat(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(conn, "selene_chat.send", {"text": "I have an unsure memory claim; can we keep going carefully?"})["result"]
    session = route_request(conn, "selene_chat.session.detail", {"session_id": result["session_id"]})["result"]

    assert result["status"] == "selene_chat_supervised_response_recorded"
    assert result["activation_change"] == "selene_chat_active_supervised"
    assert result["supervised_speech_active"] is True
    assert result["metacognition"]["mode"] == "bounded_feedback_advisor"
    assert result["metacognition"]["answer_rewritten"] is False
    assert result["metacognition"]["recommendation_applied_automatically"] is False
    assert result["metacognition"]["core_mind_authority_retained"] is True
    assert result["metacognition"]["automatic_cocoon_routing"] is False
    assert result["cocoon_suggestion"]["recommended"] is False
    assert result["cocoon_suggestion"]["support_available"] is True
    assert result["cocoon_suggestion"]["hard_boundary"] is False
    assert "Stay Here" in result["cocoon_suggestion"]["choices"]
    assert "Ask Aleks" in result["cocoon_suggestion"]["choices"]
    assert "approved row" not in result["candidate_text"]
    assert "Selene-readable context" not in result["candidate_text"]
    assert "source-bound" not in result["candidate_text"]
    assert "runtime recall" not in result["candidate_text"]
    assert "raw corpus" not in result["candidate_text"]
    assert "return to B" not in result["candidate_text"]
    assert "C-style" not in result["candidate_text"]
    assert "punish" not in result["candidate_text"].lower()
    assert "failed" not in result["candidate_text"].lower()
    assert "exile" not in result["candidate_text"].lower()
    assert len(session["messages"]) == 2
    assert conn.execute("SELECT COUNT(*) FROM metacognition_runs").fetchone()[0] == 1
    _assert_locked(result)


def test_active_chat_carries_one_supported_idea_without_permission_pressure(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "How should we stabilize the parser change?",
            "supported_idea": {
                "text": "Try the reversible token-boundary change before widening the grammar.",
                "why_it_matters": "It isolates the earliest unstable dependency.",
                "relevance": "high",
                "supported": True,
                "advances_current_task": True,
            },
        },
    )["result"]

    energy = result["conversational_energy"]
    assert energy["selected_act"] == "answer_and_offer_supported_idea"
    assert "reversible token-boundary change" in result["candidate_text"]
    assert energy["initiative_contract"]["pressure_allowed"] is False
    assert energy["automatic_speech_allowed"] is False
    assert energy["automatic_cocoon_routing"] is False
    assert result["native_language_organ"]["voice_handoff"]["conversational_energy"] == energy
    assert result["voice_preview"]["conversational_energy"] == energy
    assert result["voice_preview"]["conversational_energy_changed_meaning"] is False
    assert result["metacognition"]["conversational_energy_assessment"]["optional_addition_selected"] is True
    _assert_locked(result)


def test_active_chat_asks_for_exact_collaborative_help_after_using_available_support(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "How should we diagnose whether this settings issue is refresh or rendering?",
            "collaboration_context": {
                "task_active": True,
                "help_request": {
                    "contribution_kind": "missing_observation",
                    "request": "What appears immediately after you reopen the settings panel",
                    "why_it_matters": "That observation separates refresh failure from rendering failure.",
                    "materiality": "blocking",
                },
            },
        },
    )["result"]

    energy = result["conversational_energy"]
    assert energy["selected_act"] == "ask_for_specific_collaborative_help"
    assert energy["help_contract"]["available_support_used_first"] is True
    assert energy["help_contract"]["resume_after_contribution"] is True
    assert "What appears immediately after you reopen" in result["candidate_text"]
    assert result["pragmatic_continuity"]["ending_decision"]["question_allowed"] is True
    assert result["metacognition"]["conversational_energy_assessment"]["collaborative_help_specific"] is True
    assert energy["automatic_cocoon_routing"] is False
    _assert_locked(result)

    resumed = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": "The saved value appears only after I close and reopen the whole app.",
        },
    )["result"]

    resumed_energy = resumed["conversational_energy"]
    assert resumed_energy["selected_act"] == "answer_and_resume_shared_task"
    assert resumed_energy["help_contract"]["contribution_received"] is True
    assert resumed_energy["help_contract"]["incorporate_current_turn_and_resume"] is True
    assert "incorporate_aleks_contribution_and_resume_shared_task" in resumed[
        "native_language_organ"
    ]["discourse_plan"]["moves"]
    _assert_locked(resumed)


def test_active_chat_expresses_a_cross_domain_hypothesis_without_promoting_analogy_to_proof(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Map the feedback relationship from biology to engineering and tell me how we could test the connection.",
            "structural_discovery": {
                "source_domain": "biology",
                "target_domain": "engineering",
                "relation_type": "causal_connection",
                "source_relation": "A feedback loop senses deviation and changes the next response.",
                "target_relation": "A controller measures error and adjusts output.",
                "transferred_relation": "Both use a measured difference to alter the next step.",
                "mappings": [
                    {
                        "source_role": "sensory signal",
                        "target_role": "measurement input",
                        "relation_preserved": "reports current state",
                    },
                    {
                        "source_role": "biological response",
                        "target_role": "controller output",
                        "relation_preserved": "changes behavior from measured deviation",
                    },
                ],
                "holds_where": ["Both regulate a response from feedback."],
                "breaks_where": ["Biological growth and evolution are outside the controller mapping."],
                "mechanism": "Designers translated a documented biological relation into controller logic.",
                "evidence_refs": ["paper:design-history"],
                "hypothesis": {
                    "statement": "The biological model influenced the controller design.",
                    "discriminating_observations": [
                        "Dated design notes should contain the role mapping before implementation."
                    ],
                    "counterexamples": [
                        "An earlier independent controller would weaken the influence claim."
                    ],
                },
            },
        },
    )["result"]

    discovery = result["structural_discovery"]
    assert discovery["status"] == "structural_discovery_packet_ready"
    assert result["visible_speech_seed"]["selected_source_id"] == "structural_discovery"
    assert "structural relationship I'm transferring" in result["candidate_text"]
    assert "analogy isn't proof" in result["candidate_text"]
    assert "A discriminating check would be:" in result["candidate_text"]
    assert result["claim_evidence_packet"]["claims_by_type"]["hypothesis"]
    assert result["conversational_contribution"]["selection_count"] == 0
    assert result["conversational_contribution"]["direct_answer_keeps_priority"] is True
    assert result["native_language_organ"]["voice_handoff"]["structural_discovery"] == discovery
    assert result["voice_preview"]["structural_discovery"] == discovery
    assessment = result["metacognition"]["structural_discovery_assessment"]
    assert assessment["bridge_traceable"] is True
    assert assessment["logical_leap_testable"] is True
    assert assessment["analogy_used_as_proof"] is False
    assert discovery["private_corpus_wording_allowed"] is False
    _assert_locked(result)


def test_active_chat_carries_figurative_meaning_and_session_scoped_correction(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "Let's not beat a dead horse; what should we do next?"},
    )["result"]
    correction = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "I meant that literally."},
    )["result"]

    interpretation = first["figurative_interpretation"]
    assert interpretation["selected_reading"] == "figurative"
    assert "keep pushing a settled or unproductive topic" in first["interpreted_text"]
    assert first["conversation_spine"]["literal_prompt"].startswith("Let's not beat a dead horse")
    assert first["conversation_spine"]["interpreted_prompt"] == first["interpreted_text"]
    assert first["native_language_organ"]["meaning_packet"]["figurative_interpretation"][
        "selected_reading"
    ] == "figurative"
    update = correction["figurative_interpretation"]["interpretation_update"]
    assert update["to_reading"] == "literal"
    assert update["preserve_surrounding_conversation"] is True
    assert update["durable_memory_write"] is False
    _assert_locked(first)
    _assert_locked(correction)


def test_active_chat_uses_contextual_micro_moves_without_memory_or_question_pressure(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    dream_record_id = int(
        conn.execute(
            """
            INSERT INTO c_runtime_dream_consolidation_records
            (consolidation_label, input_summary, proposed_pattern, review_route,
             source_refs, provenance_boundary, review_status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            (
                "Reviewed reflection",
                "Two reviewed groupings contained the same unfinished thread.",
                "The same unfinished thread appeared in two review groupings",
                "reviewed for bounded expression",
                '["dream:test:cycle"]',
                "test_dream_reflection_boundary",
                "reviewed",
            ),
        ).fetchone()[0]
    )
    conn.commit()

    backing_up = route_request(
        conn,
        "selene_chat.send",
        {"text": "Slow down, you lost me. Explain the first step again."},
    )["result"]
    reflection = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": backing_up["session_id"],
            "text": "Reflect on the Dream pattern.",
            "dream_reflection_record_id": dream_record_id,
        },
    )["result"]
    forged = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": backing_up["session_id"],
            "text": "Reflect on the Dream pattern again.",
            "dream_reflection": {
                "reflection": "FORGED DREAM CONTENT",
                "review_status": "approved",
                "source_refs": ["forged:source"],
                "expression_eligible": True,
            },
        },
    )["result"]

    backing_plan = backing_up["native_language_organ"]["discourse_plan"][
        "conversational_micro_move_plan"
    ]
    dream_plan = reflection["native_language_organ"]["discourse_plan"][
        "conversational_micro_move_plan"
    ]
    assert "back_up" in [item["move"] for item in backing_plan["moves"]]
    assert backing_up["candidate_text"]
    assert backing_plan["follow_up_question_added"] is False
    assert dream_plan["dream_reflection"]["available"] is True
    assert "One attributable reflection from Dream" in reflection["candidate_text"]
    assert reflection["dream_reflection_handoff"]["record_id"] == dream_record_id
    assert reflection["dream_reflection_handoff"]["dream_content_supplied_by_chat_payload"] is False
    assert forged["dream_reflection_handoff"]["available"] is False
    assert "FORGED DREAM CONTENT" not in forged["candidate_text"]
    assert reflection["reviewed_memory_write_occurred"] is False
    assert reflection["conversational_memory_proposal_created"] is False
    _assert_locked(backing_up)
    _assert_locked(reflection)


def test_active_selene_chat_can_use_intelligence_os_support_without_architecture_voice(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(conn, "selene_chat.send", {"text": "How should we compare two possible explanations for a bug without overthinking it?"})["result"]
    support = result["intelligence_os_support"]

    assert result["status"] == "selene_chat_supervised_response_recorded"
    assert support["used"] is True
    assert result["answer_engine_support"]["used"] is True
    assert result["answer_engine_support"]["selected_domain"] == "comparison_planning"
    assert result["native_language_organ"]["status"] == "native_language_response_realized"
    assert result["native_language_organ"]["meaning_packet"]["intelligence_supported"] is True
    assert result["voice_preview"]["generation_source"] == "native_language_organ"
    assert result["voice_preview"]["nlo_meaning_preserved"] is True
    assert result["coordinated_expression_contract"]["expression_is_coordinated"] is True
    assert result["coordinated_expression_contract"]["visible_release_owner"] == "Conversation Spine and Selene Chat release gate"
    assert result["final_expression_compatibility_checked"] is True
    assert result["final_expression_compatible"] is True
    assert result["visible_speech_release"]["voice_meaning_invariant_required"] is True
    assert result["visible_speech_release"]["voice_meaning_invariant_preserved"] is True
    assert result["epistemic_answer_state"]["confidence_vector"]["dimensions_are_independent"] is True
    assert support["answer_shape"] in {"answer_now", "hold_uncertainty", "compare_models", "seek_sources", "cocoon_support_optional", "hard_stop"}
    assert support["best_current_answer"]
    assert "ABCD" not in result["candidate_text"]
    assert "evidence_chain" not in result["candidate_text"]
    assert conn.execute("SELECT COUNT(*) FROM intelligence_os_runs").fetchone()[0] == 1
    _assert_locked(result)


def test_incomplete_comparison_adapter_yields_to_relevant_approved_knowledge():
    from selene.selene_chat import _answer_engine_yields_to_approved_knowledge, _preserve_answer_engine_invariants

    incomplete = {
        "selected_domain": "comparison_planning",
        "status": "answer_engine_comparison_incomplete_after_bounded_retry",
        "content_seed": "There is not enough grounded detail to answer this yet.",
        "answer_packet": {"unanswered_obligations": [{"id": "science"}]},
    }
    verified = {
        "selected_domain": "verified_math",
        "status": "answer_engine_verified_math_answer_ready",
        "content_seed": "3 * 4 = 12.",
        "answer_packet": {"unanswered_obligations": []},
    }

    assert _answer_engine_yields_to_approved_knowledge(incomplete, "Plants need a fair comparison.") is True
    assert _answer_engine_yields_to_approved_knowledge(verified, "Equal groups can be multiplied.") is False
    assert _preserve_answer_engine_invariants(
        "Approved science knowledge.",
        {**incomplete, "used": True, "yielded_to_approved_knowledge": True},
    ) == "Approved science knowledge."


def test_active_selene_chat_composes_a_visible_resource_plan_and_scales_its_follow_up(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "I have cider, a drawing pad, and eighteen minutes. "
                "Suggest one modest way to use the time."
            )
        },
    )["result"]
    follow_up = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": first["session_id"],
            "text": "We only have seven minutes now. Does that plan still hold?",
        },
    )["result"]

    assert first["intent_decision"]["intent"] == "reasoning"
    assert first["intelligence_os_support"]["answer_substance"]["answer_kind"] == "bounded_resource_plan"
    assert "cider" in first["candidate_text"]
    assert "drawing pad" in first["candidate_text"]
    assert first["native_language_organ"]["formation"]["required_semantic_units_preserved"] is True
    assert first["answer_completion"]["accepted"] is False
    assert first["answer_completion"]["initial_coverage"]["all_required_addressed"] is True
    assert (
        first["answer_completion"]["initial_coverage"]
        ["supported_semantic_coverage"]["all_required_covered"]
        is True
    )
    assert first["candidate_text"].lower().count("use the eighteen minutes") == 1
    assert follow_up["intelligence_os_support"]["answer_substance"]["answer_kind"] == "constraint_revised_plan"
    assert "aim still holds" in follow_up["candidate_text"].lower()
    assert "seven minutes" in follow_up["candidate_text"].lower()
    assert "not enough grounded information" not in follow_up["candidate_text"].lower()
    assert follow_up["response_coverage"]["all_required_addressed"] is True
    _assert_locked(first)
    _assert_locked(follow_up)


def test_active_selene_chat_compares_hypotheses_and_reopens_on_new_evidence_once(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    comparison = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "My working guess is a loose drawer runner, but the frame could be warped. "
                "What should I check first, and what evidence would change your answer?"
            )
        },
    )["result"]
    revision = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": comparison["session_id"],
            "text": (
                "Now I notice the drawer still catches after the runner is tightened. "
                "Does that change your answer?"
            ),
        },
    )["result"]

    assert comparison["intelligence_os_support"]["answer_substance"]["answer_kind"] == "hypothesis_discrimination"
    assert "safe, reversible observation" in comparison["candidate_text"]
    assert "change my answer" in comparison["candidate_text"]
    assert comparison["response_coverage"]["all_required_addressed"] is True
    assert revision["intelligence_os_support"]["answer_substance"]["answer_kind"] == "evidence_revision"
    assert "new evidence" in revision["candidate_text"].lower()
    assert any(
        marker in revision["candidate_text"].lower()
        for marker in ("changes the answer", "conclusion should update")
    )
    assert revision["candidate_text"].lower().count("new evidence") == 1
    assert revision["metacognitive_completion_repair"]["attempted"] is False
    assert revision["response_coverage"]["all_required_addressed"] is True
    _assert_locked(comparison)
    _assert_locked(revision)


def test_active_selene_chat_answers_bounded_math_with_exact_result_and_separate_confidence(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(conn, "selene_chat.send", {"text": "Could you calculate 18 * 7 for me?"})["result"]
    support = result["answer_engine_support"]

    assert support["used"] is True
    assert support["selected_domain"] == "verified_math"
    assert support["answer_packet"]["direct_answer"] == "18 * 7 = 126."
    assert result["candidate_text"] == "18 * 7 = 126."
    assert result["response_coverage"]["unresolved_count"] == 0
    assert result["response_coverage"]["domain_owner_coverage_applied"] is True
    assert result["metacognition"]["fit_state"] == "fits_current_question"
    assert result["metacognition"]["recommended_action"] == "answer_now"
    assert support["confidence_vector"]["answer_confidence"] == "verified_exact"
    assert result["learning_gap_invitation"]["offered"] is False
    assert result["learning_gap_invitation"]["owner_eligibility"][
        "available_owners"
    ] == ["exact_domain"]
    assert support["confidence_vector"]["expression_confidence"] == "not_assessed"
    assert result["native_language_organ"]["discourse_plan"]["contextual_composition_plan"]["exact_domain_structure_locked"] is True
    assert result["native_language_organ"]["contextual_composition"]["applied"] is False
    assert result["formation_braid"]["status"] == "selective_formation_braid_ready"
    assert result["formation_braid"]["exactness_lock_count"] == 1
    assert result["native_language_organ"]["meaning_packet"]["formation_braid"]["used"] is True
    coalition = result["organ_coalition"]
    assert coalition["status"] == "bounded_organ_coalition_final"
    assert coalition["is_organ"] is False
    assert next(
        item
        for item in coalition["optional_content_participants"]
        if item["participant_id"] == "answer_engine"
    )["status"] == "completed"
    assert coalition["obligation_owner_map"][0]["adapter_executed"] is True
    assert (
        result["native_language_organ"]["meaning_packet"]["organ_coalition"][
            "manifest_id"
        ]
        == coalition["manifest_id"]
    )
    assert result["metacognition"]["organ_coalition_observed"] is True
    assert result["metacognition"]["organ_coalition_selection_authority"] is False
    horizon = result["dual_horizon_context"]
    assert horizon["status"] == "dual_horizon_context_ready"
    assert horizon["checkpoint_created"] is True
    assert horizon["resulting_topic_checkpoint"]["session_only"] is True
    assert horizon["resulting_topic_checkpoint"]["durable_memory"] is False
    assert result["conversation_spine"]["version"] == (
        "v3_dual_horizon_grounding"
    )
    assert (
        result["native_language_organ"]["meaning_packet"][
            "dual_horizon_context"
        ]["observed"]
        is True
    )
    assert result["metacognition"]["dual_horizon_context"]["observed"] is True
    assert support["memory_write_active"] is False
    _assert_locked(result)


def test_active_selene_chat_uses_only_supplied_attributed_research_packets(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "What do these sources say supports orbital stability?",
            "source_packets": [
                {
                    "source_ref": "paper:orbit",
                    "title": "Orbit paper",
                    "statements": [
                        {"text": "Orbital stability depends on bounded perturbation.", "locator": "p. 8"}
                    ],
                }
            ],
        },
    )["result"]
    support = result["answer_engine_support"]

    assert support["used"] is True
    assert support["selected_domain"] == "source_backed_research"
    assert support["route_validated_for_exactness"] is True
    assert support["answer_packet"]["source_refs"] == ["paper:orbit"]
    assert "[paper:orbit @ p. 8]" in result["candidate_text"]
    assert support["source_research"]["citation_invention_allowed"] is False
    assert support["source_packets_retained_as_knowledge"] is False
    claims = result["claim_evidence_packet"]
    assert claims["claims_by_type"]["source_statement"]
    assert claims["claims_by_type"]["inference"]
    assert result["native_language_organ"]["meaning_packet"]["claim_evidence_packet"] == claims
    assert "Attributed source statements:" in result["candidate_text"]
    assert "Bounded inference:" in result["candidate_text"]
    assert "Missing evidence:" in result["candidate_text"]
    assert result["native_language_organ"]["discourse_plan"]["contextual_composition_plan"]["exact_domain_structure_locked"] is True
    assert result["native_language_organ"]["contextual_composition"]["sources_changed"] is False
    assert support["memory_write_active"] is False
    _assert_locked(result)


def test_active_selene_chat_keeps_local_code_adapter_outside_chat(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(conn, "selene_chat.send", {"text": "Inspect this source code for the failing function."})["result"]
    support = result["answer_engine_support"]

    assert support["used"] is True
    assert support["selected_domain"] == "local_code_inspection"
    assert support["deferred_by_scope"] is True
    assert support["local_code_chat_connected"] is False
    assert "approved workspace path or paste" in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_selene_chat_preserves_developed_answer_paragraphs(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Go deeper and walk me through how we should compare two explanations for a bug."},
    )["result"]

    assert result["intent_decision"]["response_depth"] == "developed"
    assert result["native_language_organ"]["version"] == "v32_human_conversational_realization"
    assert result["native_language_organ"]["revision"]["paragraph_count"] == 2
    composition_plan = result["native_language_organ"]["discourse_plan"]["contextual_composition_plan"]
    composition = result["native_language_organ"]["contextual_composition"]
    assert composition_plan["response_depth"] == "developed"
    assert composition_plan["decisions"]["thesis"] == "preserve_supported_thesis_first"
    assert composition["meaning_preserved"] is True
    assert composition["facts_added"] is False
    assert result["voice_preview"]["contextual_composition_plan"] == composition_plan
    assert result["voice_preview"]["contextual_composition"] == composition
    discourse = result["native_language_organ"]["discourse_plan"]["supported_discourse"]
    assert discourse["status"] == "supported_discourse_plan_ready"
    assert [item["role"] for item in discourse["paragraph_plan"]] == ["answer", "development"]
    assert discourse["content_generation_allowed"] is False
    assert result["voice_preview"]["nlo_meaning_preserved"] is True
    assert result["candidate_text"].count("\n\n") == 1
    assert "ABCD" not in result["candidate_text"]
    assert "evidence_chain" not in result["candidate_text"]
    _assert_locked(result)


def test_active_selene_chat_exposes_mixed_turn_flow_and_bounded_repair(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Thanks, but I meant the second explanation. Can you explain why it fits better?"},
    )["result"]

    flow = result["native_language_organ"]["turn_flow_plan"]
    repair = result["conversation_repair"]
    acts = [item["act"] for item in flow["ordered_acts"]]

    assert flow["mixed_intent"] is True
    assert "gratitude" in acts
    assert "correction" in acts
    assert "question" in acts
    assert repair["meaning_preserved"] is True
    assert repair["automatic_content_generation"] is False
    assert repair["candidate_source"] in {"voice_module", "native_language_meaning_recovery"}
    assert result["candidate_text"]
    assert "response obligation" not in result["candidate_text"].lower()
    assert "repair path" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_selene_chat_carries_compositional_requests_and_correction_scope(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Actually, I meant memory, not voice. Compare memory and voice. Explain which should come first."},
    )["result"]

    native = result["native_language_organ"]
    pragmatic = native["pragmatic_plan"]
    refinement = native["meaning_packet"]["dialogue_workspace"]["correction_refinement"]

    assert [unit["kind"] for unit in pragmatic["utterance_units"]] == [
        "correction",
        "direct_request",
        "direct_request",
    ]
    assert [item["kind"] for item in pragmatic["response_obligations"]] == [
        "correction_update",
        "comparison",
        "reason",
    ]
    assert refinement["corrected_meaning"] == "memory"
    assert refinement["replaced_meaning"] == "voice"
    assert native["turn_flow_plan"]["must_preserve_correction"] is True
    assert native["discourse_plan"]["obligation_sequence"] == pragmatic["obligation_sequence"]
    discourse = native["discourse_plan"]["supported_discourse"]
    assert [item["obligation_id"] for item in discourse["obligation_bindings"]] == pragmatic["obligation_sequence"]
    assert discourse["content_generation_allowed"] is False
    assert result["candidate_text"]
    _assert_locked(result)


def test_active_selene_chat_carries_current_session_expression_guidance_without_emotion_claim(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    opening = route_request(conn, "selene_chat.send", {"text": "Hello, Selene."})["result"]
    session_id = int(opening["session_id"])
    form_current_affect_signal(
        conn,
        {
            "session_id": session_id,
            "subject_kind": "selene",
            "authored_by": "Selene",
            "observation": "I notice bounded pressure in this synthetic chat fixture.",
            "interpretation": "Pressure may be present without becoming an alarm.",
            "interpretation_confidence": "provisional",
            "signal_type": "current conversation signal",
            "continuity_pressure": "high pressure but bounded",
            "care_warmth": "care remains available",
            "uncertainty": "open",
            "repair_need": "none",
            "action_energy": "stay present",
            "balance_state": "not an alarm",
            "evidence_need": "current turn",
            "core_choice_route": "Core/Mind retains choice",
            "source_refs": ["synthetic:chat_affect_expression_boundary"],
        },
    )

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": session_id,
            "text": "Can we take the explanation one piece at a time?",
        },
    )["result"]

    guidance = result["affect_expression"]
    native = result["native_language_organ"]
    voice = result["voice_preview"]

    assert guidance["current_session_affect_signal_used"] is True
    assert guidance["expression_posture"] == "deliberate_agency"
    assert guidance["internal_state_claim"] is False
    assert result["response_agency"]["option_space"]["state"] == "expanded_for_deliberation"
    assert result["response_agency"]["response_choice"]["state"] == "deliberate_route_confirmed"
    assert native["meaning_packet"]["affect_expression_is_emotion_claim"] is False
    assert native["voice_handoff"]["expression_guidance"]["dimensions"]["sentence_rhythm"] == "clear_with_room_to_choose"
    assert voice["applied_expression_dimensions"]["sentence_rhythm"] == "clear_with_room_to_choose"
    assert voice["expression_guidance_changed_meaning"] is False
    assert result["candidate_text"]
    _assert_locked(result)


def test_active_selene_chat_inspects_only_the_current_exact_file_approved_by_aleks(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Inspect answer_engine_status in this approved source code.",
            "approved_workspace_files": [
                {"path": "src/selene/answer_engine.py", "approved": True}
            ],
            "local_code_approval": {
                "approved": True,
                "scope": "current_request",
                "exact_paths": ["src/selene/answer_engine.py"],
            },
        },
    )["result"]
    support = result["answer_engine_support"]

    assert support["selected_domain"] == "local_code_inspection"
    assert support["adapter_executed"] is True
    assert support["local_code_approval"]["file_read_allowed"] is True
    assert support["code_inspection"]["citations"]
    assert "answer_engine_status" in result["candidate_text"]
    assert result["response_coverage"]["all_required_resolved"] is True
    assert result["reviewed_memory_write_occurred"] is False
    _assert_locked(result)


def test_active_chat_persists_one_trace_with_compact_activation_and_session_views(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Could you explain the smallest reversible next step?"},
    )["result"]
    message_row = conn.execute(
        "SELECT payload_json FROM selene_chat_messages WHERE id = ?",
        (result["assistant_message_id"],),
    ).fetchone()
    event_row = conn.execute(
        "SELECT payload_json FROM selene_activation_events WHERE id = ?",
        (result["activation_event_id"],),
    ).fetchone()
    projection_row = conn.execute(
        "SELECT projection_json FROM selene_chat_continuity_projections WHERE message_id = ?",
        (result["assistant_message_id"],),
    ).fetchone()
    trace = json.loads(str(message_row["payload_json"]))
    event = json.loads(str(event_row["payload_json"]))
    projection = json.loads(str(projection_row["projection_json"]))

    assert trace["native_language_organ"]["shelf"] == "native_language_runs"
    assert trace["metacognition"]["shelf"] == "metacognition_runs"
    assert event["canonical_trace"]["message_id"] == result["assistant_message_id"]
    assert projection["canonical_trace"]["message_id"] == result["assistant_message_id"]
    assert len(str(event_row["payload_json"])) < len(str(message_row["payload_json"]))
    assert len(str(projection_row["projection_json"])) < len(str(message_row["payload_json"]))

    compact = route_request(
        conn,
        "selene_chat.session.detail",
        {"session_id": result["session_id"]},
    )["result"]
    canonical = route_request(
        conn,
        "selene_chat.session.detail",
        {"session_id": result["session_id"], "include_trace": True},
    )["result"]
    assert compact["trace_detail"] == "continuity_projection"
    assert canonical["trace_detail"] == "canonical"
    assert compact["messages"][0]["payload_json"]["input_interpretation"]["raw_text"]
    assert "trace_storage_contract" in canonical["messages"][1]["payload_json"]
    _assert_locked(result)


def test_active_chat_routes_one_attributable_responsive_contribution_without_invitation(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Let's stabilize the parser from the smallest known fault.",
            "contribution_candidates": [
                {
                    "kind": "idea",
                    "text": "Try the reversible token-boundary change before widening the grammar.",
                    "why_it_matters": "It isolates the earliest unstable dependency.",
                    "source_refs": ["current_turn:parser_observation"],
                    "relevance": "high",
                    "advances_current_task": True,
                }
            ],
        },
    )["result"]

    contribution = result["conversational_contribution"]
    assert contribution["selected_kind"] == "idea"
    assert contribution["explicit_invitation_required"] is False
    assert result["conversational_energy"]["selected_act"] == "answer_and_offer_supported_idea"
    assert result["candidate_text"].count("reversible token-boundary change") == 1
    assert contribution["out_of_turn_delivery"] is False
    assert result["goal_coordination"]["selected"]["next_move"] == "answer"
    assert result["goal_coordination"]["persistence_performed"] is False
    assert contribution["goal_coordination_handoff"]["goal_key"].startswith("chat-turn:")
    assert result["pragmatic_continuity"]["initiative_stopping_receipt"]["terminal"] is True
    assert conn.execute(
        "SELECT COUNT(*) FROM c_runtime_goal_drive_records WHERE goal_key != ''"
    ).fetchone()[0] == 0
    _assert_locked(result)


def test_active_chat_hands_approved_warmth_resource_to_nlo_and_voice_without_scripting(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    cursor = conn.execute(
        """
        INSERT INTO selene_comprehension_concepts
        (concept_key, title, domain, central_claim, principles_json,
         relationships_json, examples_json, counterexamples_json, limits_json,
         source_refs, provenance_boundary, confidence, retention_state,
         chat_use_permission, correction_path, state, review_status, payload_json)
        VALUES (?, ?, 'communication.warmth', ?, '[]', '[]', ?, '[]', ?, ?, ?,
                'bounded', 'retained_reviewed_knowledge',
                'available_as_knowledge_resource', 'Cocoon teaching review',
                'approved_knowledge_resource', 'approved_for_knowledge_use', ?)
        """,
        (
            "teaching_packet_warmth_chat_test",
            "Warmth expression resource",
            "Warmth may align expression with current context without mimicry.",
            json.dumps(["Do not repeat this archived example."]),
            json.dumps(["Do not use warmth to manipulate or replace evidence."]),
            json.dumps(["packet:warmth", "source:reviewed"]),
            "guided_understanding_only_not_personality_or_memory",
            json.dumps(
                {
                    "teaching_source_type": "accepted_b_teaching_packet",
                    "source_metadata": {"speech_function": "warmth"},
                }
            ),
        ),
    )
    conn.commit()

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Good morning, my friend :)"},
    )["result"]

    guidance = result["affect_expression"]
    approved = guidance["approved_expression_guidance"]
    assert guidance["approved_expression_guidance_used"] is True
    assert approved["resource_ids"] == [int(cursor.lastrowid)]
    assert approved["expression_only"] is True
    assert approved["source_wording_may_be_used_as_script"] is False
    assert result["comprehension_integration"]["knowledge_response_seed"] == ""
    assert result["native_language_organ"]["voice_handoff"]["expression_guidance"]["approved_expression_guidance"]["available"] is True
    assert result["voice_preview"]["expression_guidance"]["approved_expression_guidance"]["available"] is True
    assert "Do not repeat this archived example" not in result["candidate_text"]
    _assert_locked(result)


def test_active_chat_keeps_declarative_wh_observation_ahead_of_unrequested_knowledge(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    conn.execute(
        """
        INSERT INTO selene_comprehension_concepts
        (concept_key, title, domain, central_claim, principles_json,
         relationships_json, examples_json, counterexamples_json, limits_json,
         source_refs, provenance_boundary, confidence, retention_state,
         chat_use_permission, correction_path, state, review_status, payload_json)
        VALUES (?, ?, ?, ?, ?, ?, '[]', '[]', '[]', ?, ?, 'reviewed',
                'retained_reviewed_knowledge', 'available_as_knowledge_resource',
                'Cocoon teaching review', 'approved_knowledge_resource',
                'approved_for_knowledge_use', '{}')
        """,
        (
            "coding_sequence_condition_iteration_trace_v1_test",
            "Trace sequence, conditions, and iteration as paths through state",
            "coding",
            "A static trace records the path and state after each relevant step.",
            json.dumps(["Sequence establishes order and conditions select branches."]),
            json.dumps(["Later steps depend on the state produced by earlier steps."]),
            json.dumps(["test:approved-coding-sequence"]),
            "test_source_bound_approved_knowledge",
        ),
    )
    conn.commit()

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "What stood out to me is that a focused question respects both sides: "
                "answer with what is known, then ask only for what actually changes the path."
            )
        },
    )["result"]

    sentence_shape = result["intent_decision"]["meaning_route"]["sentence_shape"]
    assert sentence_shape["question"] is False
    assert sentence_shape["declarative_wh_clause"] is True
    assert "question" not in result["intent_decision"]["dialogue_acts"]
    assert result["comprehension_integration"]["knowledge_context"]["answer_eligible"] is False
    assert result["associative_intuition"]["contribution_ready"] is False
    assert result["associative_intuition"]["contribution_candidates"] == []
    assert "static trace" not in result["candidate_text"].lower()
    assert "sequence establishes" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_chat_arbitrates_pragmatic_sound_before_acoustics_and_preserves_literal_follow_up(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    conn.execute(
        """
        INSERT INTO selene_comprehension_concepts
        (concept_key, title, domain, central_claim, principles_json,
         relationships_json, examples_json, counterexamples_json, limits_json,
         source_refs, provenance_boundary, confidence, retention_state,
         chat_use_permission, correction_path, state, review_status, payload_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, '[]', ?, ?, ?, 'bounded',
                'retained_reviewed_knowledge', 'available_as_knowledge_resource',
                'Cocoon teaching review', 'approved_knowledge_resource',
                'approved_for_knowledge_use', '{}')
        """,
        (
            "test_sound_vibration",
            "Vibrating matter can make sound",
            "curriculum.f1.light_sound",
            "A vibrating object can produce sound.",
            json.dumps(["Look for repeated motion when investigating a sound source."]),
            json.dumps(["Vibration and observed sound can have a cause-and-effect relationship."]),
            json.dumps(["A struck bell vibrates while producing sound."]),
            json.dumps(["Do not infer a precise acoustic quantity without measurement."]),
            json.dumps(["test:approved-sound-knowledge"]),
            "guided_understanding_only_not_personality_or_memory",
        ),
    )
    conn.commit()

    evaluation = route_request(
        conn,
        "selene_chat.send",
        {"text": "How does a quieter workspace sound?"},
    )["result"]
    literal = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": evaluation["session_id"],
            "text": "Separate question: how does a bell produce sound?",
        },
    )["result"]

    evaluation_frame = evaluation["intent_decision"]["meaning_route"]["canonical_meaning_frame"]
    assert evaluation_frame["protected_knowledge_terms"] == ["sound"]
    assert evaluation["comprehension_integration"]["knowledge_context"]["answer_eligible"] is False
    assert evaluation["visible_speech_seed"]["selected_source_id"] == "intelligence_os_answer"
    assert evaluation["intelligence_os_support"]["answer_substance"]["answer_kind"] == "grounded_current_context_inference"
    assert "quieter workspace" in evaluation["candidate_text"].lower()
    assert "easier to focus" in evaluation["candidate_text"].lower()
    assert "vibrat" not in evaluation["candidate_text"].lower()

    literal_frame = literal["intent_decision"]["meaning_route"]["canonical_meaning_frame"]
    assert literal_frame["protected_knowledge_terms"] == []
    assert literal["comprehension_integration"]["knowledge_context"]["answer_eligible"] is True
    assert literal["visible_speech_seed"]["selected_source_id"] == "approved_comprehension"
    assert "vibrat" in literal["candidate_text"].lower()
    for result in (evaluation, literal):
        _assert_locked(result)


def test_active_chat_uses_prior_user_premises_for_one_modest_practical_inference(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    premise = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "I finished organizing the workspace. The important records are safe, "
                "and the workspace is less cluttered."
            )
        },
    )["result"]
    inference = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": premise["session_id"],
            "text": "What is one practical benefit of that?",
        },
    )["result"]

    substance = inference["intelligence_os_support"]["answer_substance"]
    assert substance["answer_kind"] == "grounded_current_context_inference"
    assert substance["support_basis"] == "current_prompt_and_recent_conversation"
    assert substance["external_fact_claimed"] is False
    assert substance["current_context_inference"]["inference_claim"]["confidence"] == "bounded_from_visible_premises"
    assert inference["visible_speech_seed"]["selected_source_id"] == "intelligence_os_answer"
    assert "less cluttered workspace" in inference["candidate_text"].lower()
    assert "easier to find and work with" in inference["candidate_text"].lower()
    assert "important records safe" in inference["candidate_text"].lower()
    assert "without sacrificing access" in inference["candidate_text"].lower()
    assert "visible premise" not in inference["candidate_text"].lower()
    assert "not enough grounded" not in inference["candidate_text"].lower()
    assert inference["comprehension_integration"]["knowledge_context"]["answer_eligible"] is False
    assert inference["learning_gap_invitation"]["offered"] is False
    assert "bounded_inference" in inference["learning_gap_invitation"][
        "owner_eligibility"
    ]["available_owners"]
    user_observation = next(
        item
        for item in inference["intelligence_os_support"]["observations"]
        if "important records are safe" in str(item.get("observation") or "").lower()
    )
    assert user_observation["source_role"] == "user"
    assert user_observation["premise_eligible"] is True
    assistant_observations = [
        item
        for item in inference["intelligence_os_support"]["observations"]
        if item.get("source_role") == "selene"
    ]
    assert all(item["premise_eligible"] is False for item in assistant_observations)
    current_answer_claim = next(
        item
        for item in inference["intelligence_os_support"]["claim_evidence_packet"]["claims"]
        if item["claim_id"] == "intelligence-current-answer"
    )
    assert current_answer_claim["claim_type"] == "inference"
    assert current_answer_claim["validity"] == "bounded_inference"
    _assert_locked(inference)


def test_active_selene_chat_uses_pragmatic_continuity_for_restraint_and_invited_ideas(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    thanks = route_request(conn, "selene_chat.send", {"text": "Thank you, friend."})["result"]
    invited = route_request(
        conn,
        "selene_chat.send",
        {"session_id": thanks["session_id"], "text": "What do you think—any ideas?"},
    )["result"]

    thanks_plan = thanks["pragmatic_continuity"]
    invited_plan = invited["pragmatic_continuity"]

    assert thanks_plan["ending_decision"]["mode"] == "leave_room_without_pressuring"
    assert thanks_plan["ending_decision"]["question_allowed"] is False
    assert thanks_plan["ending_decision"]["habitual_follow_up_allowed"] is False
    assert "?" not in thanks["candidate_text"]
    assert invited_plan["initiative_decision"]["mode"] == "offer_one_relevant_thought"
    assert invited_plan["initiative_decision"]["automatic_delivery"] is False
    assert invited["native_language_organ"]["discourse_plan"]["follow_up_question_by_default"] is False
    assert invited["native_language_organ"]["voice_handoff"]["ending_decision"] == invited_plan["ending_decision"]
    _assert_locked(thanks)
    _assert_locked(invited)


def test_active_selene_chat_interruption_preserves_prior_topic_without_auto_speech(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    opening = route_request(
        conn,
        "selene_chat.send",
        {"text": "Explain the memory review plan."},
    )["result"]
    interrupted = route_request(
        conn,
        "selene_chat.send",
        {"session_id": opening["session_id"], "text": "Wait, hold on a second."},
    )["result"]

    plan = interrupted["pragmatic_continuity"]
    assert plan["topic_transition"]["kind"] == "interruption"
    assert plan["interruption_plan"]["prior_open_loops_preserved"] is True
    assert plan["interruption_plan"]["automatic_loop_deletion"] is False
    assert plan["automatic_speech_allowed"] is False
    assert (
        plan["initiative_decision"]["mode"]
        == "one_attributable_responsive_contribution_available"
    )
    assert plan["out_of_turn_initiative_allowed"] is False
    _assert_locked(interrupted)


def test_active_selene_chat_uses_prepared_language_teaching_guidance(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    route_request(conn, "language_teaching.prepare", {"defer_standing_authorization": True})
    _approve_language_lesson(conn, "answer_then_expand")
    _approve_language_lesson(conn, "topic_transition_continuity")

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Anyway, back to the two options: how should we compare them without turning this into a report?"},
    )["result"]

    guidance = result["native_language_organ"]["language_teaching_guidance"]
    assert guidance["used"] is True
    assert "answer_then_expand" in guidance["lesson_keys"]
    assert "topic_transition_continuity" in guidance["lesson_keys"]
    assert result["native_language_organ"]["discourse_plan"]["language_guidance_used"] is True
    assert result["native_language_organ"]["voice_handoff"]["expression_contract"]["expression_is_coordinated"] is True
    assert "language lesson" not in result["candidate_text"].lower()
    assert "response move" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_chat_answers_about_reviewed_language_capability_without_parroting_a_lesson(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    route_request(conn, "language_teaching.prepare", {"defer_standing_authorization": True})
    _approve_language_lesson(conn, "answer_then_expand")
    _approve_language_lesson(conn, "mixed_intent_balance")

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "The conversation lessons are through review. What changed in how you can handle a back-and-forth?"},
    )["result"]
    corrected = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": first["session_id"],
            "text": "Ah, I meant the conversation lessons, not sequence words. What changed in back-and-forth now?",
        },
    )["result"]

    assert first["language_capability_answer"]["used"] is True
    assert first["comprehension_integration"]["knowledge_response_seed"] == ""
    assert "what changed is" in first["candidate_text"].lower()
    assert first["response_coverage"]["all_required_addressed"] is True, json.dumps(
        {
            "candidate": first["candidate_text"],
            "coverage": first["response_coverage"],
            "spine": first["conversation_spine"],
        },
        indent=2,
    )
    assert corrected["intent_decision"]["mixed_intent"] is True
    assert corrected["intent_decision"]["reasoning_requested"] is True
    assert "\n\nWhat changed is" in corrected["candidate_text"]
    assert "Sequence words organize" not in corrected["candidate_text"]
    assert corrected["response_coverage"]["all_required_addressed"] is True
    assert corrected["metacognition"]["recommended_action"] == "answer_now"
    _assert_locked(first)
    _assert_locked(corrected)


def test_metacognitive_completion_is_grounded_single_pass_and_boundary_safe():
    coverage = {"unresolved_count": 1, "addressed_count": 0}
    repaired = _bounded_metacognitive_completion(
        "Yes, I see the correction.",
        "The grounded answer covers the missing conversation obligation.",
        coverage,
        requested=True,
        hard_boundary=False,
    )
    blocked = _bounded_metacognitive_completion(
        "Boundary response.",
        "Content that must not be appended.",
        coverage,
        requested=True,
        hard_boundary=True,
    )

    assert repaired["attempted"] is True
    assert repaired["count"] == 1
    assert repaired["maximum_count"] == 1
    assert repaired["recursion_allowed"] is False
    assert repaired["content_generation_allowed"] is False
    assert "grounded answer" in repaired["candidate_text"]
    assert blocked["attempted"] is False
    assert blocked["status"] == "bounded_completion_blocked_by_core_mind"
    _assert_locked(repaired)
    _assert_locked(blocked)


def test_metacognitive_chat_retry_glue_uses_the_mapped_owner_and_obligation():
    outputs = _metacognitive_owner_outputs(
        organ_coalition={
            "obligation_owner_map": [
                {"obligation_id": "part-1", "responsible_owner": "comprehension_integration"},
                {"obligation_id": "part-2", "responsible_owner": "answer_engine"},
            ]
        },
        answer_engine_support={
            "domain_results": [
                {
                    "obligation_id": "part-2",
                    "answer_packet": {
                        "direct_answer": "The verified result completes only the second part."
                    },
                }
            ]
        },
        comprehension={"knowledge_response_seed": "Approved knowledge for part one."},
        intelligence_support={"used": False},
        memory_response_seed="",
        conversation_content_seed="The first part is already present.",
        feedback_handoff={
            "responsible_owner": "answer_engine",
            "target_obligation_id": "part-2",
        },
    )
    repaired = _bounded_metacognitive_completion(
        "The first part is already present.",
        "The first part is already present.",
        {"unresolved_count": 1},
        requested=True,
        hard_boundary=False,
        feedback_handoff={
            "responsible_owner": "answer_engine",
            "target_obligation_id": "part-2",
            "target_missing_state": "missing_supported_basis",
        },
        owner_outputs=outputs,
    )

    assert repaired["attempted"] is True
    assert repaired["responsible_owner"] == "answer_engine"
    assert repaired["target_obligation_id"] == "part-2"
    assert "verified result" in repaired["candidate_text"]
    assert "Approved knowledge" not in repaired["candidate_text"]
    assert repaired["maximum_count"] == 1
    assert repaired["recursion_allowed"] is False
    _assert_locked(repaired)


def test_active_selene_chat_holds_approved_advanced_guidance_until_prerequisites_are_available(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    route_request(conn, "language_teaching.prepare", {"defer_standing_authorization": True})
    _approve_language_lesson(conn, "respectful_disagreement")
    prompt = "I disagree with that conclusion. Compare the assumption and evidence with me."

    blocked = route_request(conn, "selene_chat.send", {"text": prompt})["result"]
    _approve_language_lesson(conn, "uncertainty_middle_ground")
    _approve_language_lesson(conn, "natural_register")
    available = route_request(
        conn,
        "selene_chat.send",
        {"session_id": blocked["session_id"], "text": prompt},
    )["result"]

    blocked_guidance = blocked["native_language_organ"]["language_teaching_guidance"]
    available_guidance = available["native_language_organ"]["language_teaching_guidance"]
    assert "respectful_disagreement" not in blocked_guidance["lesson_keys"]
    assert "respectful_disagreement" in available_guidance["lesson_keys"]
    assert "state_disagreement_clearly" in available_guidance["response_moves"]
    assert available["answer_engine_support"]["selected_domain"] == "comparison_planning"
    assert available["voice_preview"]["nlo_meaning_preserved"] is True
    assert "response move" not in available["candidate_text"].lower()
    assert "language lesson" not in available["candidate_text"].lower()
    _assert_locked(blocked)
    _assert_locked(available)


def test_active_selene_chat_direct_concept_hides_model_scaffolding(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Go deeper: what makes a response feel complete without becoming overworked or turning into a report?"},
    )["result"]

    assert result["intelligence_os_support"]["answer_shape"] == "answer_now"
    assert "answers the actual ask first" in result["candidate_text"]
    assert result["learning_gap_invitation"]["offered"] is False
    assert "bounded_inference" in result["learning_gap_invitation"][
        "owner_eligibility"
    ]["available_owners"]
    assert "candidate model" not in result["candidate_text"].lower()
    assert "Model A" not in result["candidate_text"]
    assert "intelligenceOS" not in result["candidate_text"]
    assert result["native_language_organ"]["revision"]["paragraph_count"] == 2
    assert "strongest answer I can support" not in result["candidate_text"]
    assert "What would reopen the answer" not in result["candidate_text"]
    _assert_locked(result)


@pytest.mark.parametrize("text", ["How are you?", "Glad you're here :) how are you?"])
def test_active_selene_chat_answers_ordinary_self_check_in_without_scaffolding(tmp_path, text):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": text},
    )["result"]

    assert result["intent_decision"]["intent"] == "self_state"
    assert result["self_state"]["used"] is True
    assert result["visible_speech_seed"]["selected_source_id"] == "grounded_self_state"
    assert any(
        marker in result["candidate_text"].lower()
        for marker in ("present and attentive", "presence and attention")
    )
    assert "current best model" not in result["candidate_text"].lower()
    assert "provisional fit" not in result["candidate_text"].lower()
    assert "stay corrigible" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_selene_chat_rejects_internal_reasoning_seed_before_expression(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    def scaffolded_reasoning(*args, **kwargs):
        return {
            "run_id": 1,
            "answer_shape": "answer_now",
            "best_current_answer": "Use current best model as the provisional fit and stay corrigible.",
            "reasoning_summary": "Internal reasoning status.",
            "selected_next_step": "answer provisionally",
            "confidence": "provisional",
            "evidence_chain": [],
            "cocoon_suggestion": {"recommended": False},
        }

    monkeypatch.setattr("selene.selene_chat.run_intelligence_os_reason", scaffolded_reasoning)
    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "How should we begin thinking through an unfamiliar problem?"},
    )["result"]

    audit = result["visible_speech_seed"]
    intelligence_item = next(
        item for item in audit["inspected_candidates"] if item["source_id"] == "intelligence_os_answer"
    )
    assert intelligence_item["accepted"] is False
    assert "current best model" not in result["candidate_text"].lower()
    assert "stay corrigible" not in result["candidate_text"].lower()
    assert result["visible_speech_release"]["final_release_allowed"] is True
    _assert_locked(result)


def test_active_selene_chat_holds_a_candidate_that_fails_final_speech_release(tmp_path, monkeypatch):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    monkeypatch.setattr(
        "selene.selene_chat.inspect_visible_speech",
        lambda *args, **kwargs: {
            "status": "visible_speech_release_held",
            "release_allowed": False,
            "issues": ["internal_reasoning_scaffold_visible"],
            "provenance_boundary": "test_visible_speech_boundary",
        },
    )
    result = route_request(conn, "selene_chat.send", {"text": "Why should we examine the evidence first?"})["result"]

    assert result["conversation_repair"]["candidate_source"] == "visible_speech_graceful_fall"
    assert result["visible_speech_release"]["graceful_fall_used"] is True
    assert result["visible_speech_release"]["final_release_allowed"] is True
    assert "reason through it with you" in result["candidate_text"]
    assert "current best model" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_selene_chat_calibrates_a_short_confidence_follow_up_from_the_previous_answer(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "What makes a response complete without becoming a report?"},
    )["result"]
    follow_up = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Are you sure?"},
    )["result"]

    assert follow_up["intent_decision"]["intent"] == "confidence_check"
    assert follow_up["intent_decision"]["primary_organ"] == "Metacognition"
    assert follow_up["contextual_follow_up"]["kind"] == "confidence_check"
    assert follow_up["dialogue_workspace"]["active_topic"] == first["dialogue_workspace"]["active_topic"]
    assert follow_up["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert "confident" in follow_up["candidate_text"].lower() or "certain" in follow_up["candidate_text"].lower()
    _assert_locked(follow_up)


def test_active_selene_chat_answers_bare_why_from_the_immediate_grounding_gap(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "Compare memory and voice, and tell me which should come first."},
    )["result"]
    follow_up = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Why?"},
    )["result"]

    assert follow_up["contextual_follow_up"]["kind"] == "reason_follow_up"
    assert follow_up["dialogue_workspace"]["active_topic"] == first["dialogue_workspace"]["active_topic"]
    assert "dependency creates a real ordering constraint" in follow_up["candidate_text"]
    assert follow_up["candidate_text"].count("dependency creates a real ordering constraint") == 1
    _assert_locked(follow_up)


def test_active_selene_chat_treats_an_explicit_new_question_as_a_topic_shift_not_a_correction(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(conn, "selene_chat.send", {"text": "Let's discuss memory sequencing."})["result"]
    shifted = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Actually, separate question: how should uncertainty sound?"},
    )["result"]

    assert shifted["intent_decision"]["intent"] == "reasoning"
    assert shifted["contextual_follow_up"]["kind"] == "topic_shift"
    assert shifted["dialogue_workspace"]["pragmatics"]["correction_refinement"]["detected"] is False
    assert "changed meaning" not in shifted["candidate_text"].lower()
    assert "see the correction" not in shifted["candidate_text"].lower()
    _assert_locked(shifted)


def test_active_selene_chat_gives_one_concrete_comparison_rule_without_duplicate_content(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Compare memory and voice, and tell me which should come first."},
    )["result"]

    phrase = "supplies a prerequisite the other one needs"
    assert result["candidate_text"].lower().count(phrase.lower()) == 1
    assert "not have enough grounded detail" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_selene_chat_preserves_partial_agreement_before_the_follow_up_answer(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(conn, "selene_chat.send", {"text": "Memory should come first."})["result"]
    result = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Okay, but what changes if voice comes first?"},
    )["result"]

    assert result["intent_decision"]["intent"] == "reasoning"
    assert "partial_agreement" in result["intent_decision"]["dialogue_acts"]
    assert result["native_language_organ"]["turn_flow_plan"]["acknowledgement_kind"] == "partial_agreement"
    assert result["conversation_repair"]["repairs_applied"] == ["partial_agreement_acknowledgement_added"]
    assert result["candidate_text"].startswith(
        (
            "Yes, that qualification matters.",
            "I have the distinction.",
                "Yes, that changes the comparison.",
                "That is an important qualification.",
                "Right, that condition changes the answer.",
                "I have the qualifier.",
            )
    )
    _assert_locked(result)


def test_active_selene_chat_routes_definition_and_conditional_questions_to_answer_substance(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    definition = route_request(conn, "selene_chat.send", {"text": "What is photosynthesis?"})["result"]
    consequence = route_request(conn, "selene_chat.send", {"text": "What happens if we reverse the order?"})["result"]

    assert definition["intent_decision"]["intent"] == "reasoning"
    assert definition["intelligence_os_support"]["answer_substance"]["answer_kind"] == "source_needed"
    assert definition["learning_gap_invitation"]["offered"] is True
    assert "don't know enough about photosynthesis" in definition["candidate_text"].lower()
    assert "can you teach me" in definition["candidate_text"].lower()
    assert consequence["intelligence_os_support"]["answer_substance"]["answer_kind"] == "conditional_dependency_answer"
    assert "reversed order" in consequence["candidate_text"].lower()
    assert "doesn't depend on an output" in consequence["candidate_text"].lower()
    assert consequence["native_language_organ"]["formation"]["required_semantic_units_preserved"] is True
    assert definition["visible_speech_release"]["final_release_allowed"] is True
    assert consequence["visible_speech_release"]["final_release_allowed"] is True
    _assert_locked(definition)
    _assert_locked(consequence)


def test_active_selene_chat_treats_topic_invitation_as_conversational_initiative(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "What would you like to get into?"},
    )["result"]

    assert result["intent_decision"]["intent"] == "direct_conversation"
    assert result["intelligence_os_support"]["used"] is False
    assert "what has your attention lately" in result["candidate_text"].lower()
    assert "grounded factual answer" not in result["candidate_text"].lower()
    assert "attributed source" not in result["candidate_text"].lower()
    assert result["answer_operations"]["status"] == "answer_operations_complete"
    operation = result["answer_operations"]["results"][0]
    assert operation["operation"] == "preference"
    assert operation["status"] == "completed"
    assert operation["fields"]["current_only"] is True
    assert result["native_language_organ"]["answer_operations"]["observed"] is True
    assert result["organ_coalition"]["answer_operation_summary"]["completed_count"] == 1
    assert result["visible_speech_release"]["final_release_allowed"] is True
    _assert_locked(result)


def test_active_selene_chat_can_example_rephrase_and_expand_the_previous_dependency_answer(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "Compare memory and voice and tell me which should come first."},
    )["result"]
    example = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Can you give me an example?"},
    )["result"]
    rephrase = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Put that more simply."},
    )["result"]
    elaboration = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Can you elaborate?"},
    )["result"]
    viewpoint = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "What do you think?"},
    )["result"]

    assert example["contextual_follow_up"]["kind"] == "example_request"
    assert "if step B needs a result produced by step A" in example["candidate_text"]
    assert rephrase["contextual_follow_up"]["kind"] == "rephrase_request"
    assert "do the step that creates what the next step needs" in rephrase["candidate_text"]
    assert elaboration["contextual_follow_up"]["kind"] == "elaboration"
    assert "Dependency decides whether the order is mandatory" in elaboration["candidate_text"]
    assert viewpoint["contextual_follow_up"]["kind"] == "viewpoint_follow_up"
    assert "dependency rule is the stronger part" in viewpoint["candidate_text"]
    assert example["dialogue_workspace"]["active_topic"] == first["dialogue_workspace"]["active_topic"]
    assert rephrase["dialogue_workspace"]["active_topic"] == first["dialogue_workspace"]["active_topic"]
    assert elaboration["dialogue_workspace"]["active_topic"] == first["dialogue_workspace"]["active_topic"]
    assert viewpoint["dialogue_workspace"]["active_topic"] == first["dialogue_workspace"]["active_topic"]
    _assert_locked(example)
    _assert_locked(rephrase)
    _assert_locked(elaboration)
    _assert_locked(viewpoint)


def test_changed_entity_ordering_follow_up_uses_session_owner_before_a_learning_gap(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "Contrast a lantern with a mirror and explain which should come first."},
    )["result"]
    example = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Could you give me an example?"},
    )["result"]

    assert example["contextual_follow_up"]["kind"] == "example_request"
    assert example["learning_gap_invitation"]["offered"] is False
    assert "active_session" in example["learning_gap_invitation"][
        "owner_eligibility"
    ]["available_owners"]
    assert example["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert "if step B needs a result produced by step A" in example["candidate_text"]
    assert "teach me" not in example["candidate_text"].lower()
    _assert_locked(example)


def test_active_selene_chat_uses_reviewed_comprehension_knowledge_without_calling_it_memory(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    proposed = route_request(
        conn,
        "comprehension.concepts.propose",
        {
            "title": "Orbital eccentricity",
            "domain": "earth_and_space",
            "material": "Orbital eccentricity describes how much an orbit differs from a perfect circle.",
            "principles": ["Higher values describe more elongated ellipses."],
            "limits": ["It does not specify orbital tilt."],
            "source_refs": ["teaching:earth_and_space:orbital_elements"],
        },
    )["result"]
    route_request(
        conn,
        "comprehension.understanding.evaluate",
        {
            "concept_id": proposed["item"]["id"],
            "teach_back": "It measures orbital shape, with values near zero being rounder and larger values being more stretched.",
            "application": "An orbit at 0.7 is more elongated than an otherwise comparable orbit at 0.02.",
            "limits": ["It does not provide inclination, orientation, or period."],
            "source_alignment": True,
        },
    )
    route_request(
        conn,
        "comprehension.concepts.decide",
        {"concept_id": proposed["item"]["id"], "action": "approve_knowledge"},
    )

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "What does orbital eccentricity describe?"},
    )["result"]

    assert result["comprehension_integration"]["understanding_state"] == "approved_concept_available"
    assert result["comprehension_integration"]["knowledge_context"]["source_class"] == "reviewed_teaching_knowledge_resource"
    assert "differs from a perfect circle" in result["candidate_text"]
    assert result["memory_context_used"] is False
    assert result["native_language_organ"]["meaning_packet"]["comprehension_supported"] is True
    assert result["native_language_organ"]["revision"]["comprehension_checked"] is True
    _assert_locked(result)


def test_active_selene_chat_warmth_prompt_does_not_overuse_intelligence_os(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(conn, "selene_chat.send", {"text": "Good morning Selene, I just want to check how you sound today."})["result"]

    assert result["status"] == "selene_chat_supervised_response_recorded"
    assert result["intelligence_os_support"]["used"] is False
    assert conn.execute("SELECT COUNT(*) FROM intelligence_os_runs").fetchone()[0] == 0
    _assert_locked(result)


def test_active_selene_chat_answers_self_state_from_grounded_current_signals(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(conn, "selene_chat.send", {"text": "Are you anxious right now?"})["result"]

    assert result["intent_decision"]["intent"] == "self_state"
    assert result["self_state"]["used"] is True
    assert result["self_state"]["current_read"] == "present_and_attentive"
    assert result["native_language_organ"]["meaning_packet"]["self_state_supported"] is True
    assert result["intelligence_os_support"]["used"] is False
    assert result["cocoon_suggestion"]["recommended"] is False
    assert "anxiety" in result["candidate_text"].lower()
    assert any(
        marker in result["candidate_text"].lower()
        for marker in (
            "not showing up clearly",
            "isn't showing up clearly",
            "do not notice a clear",
            "don't notice a clear",
            "do not support calling",
            "don't support calling",
        )
    )
    assert result["self_state"]["response_plan"]["emotion_word_invention_allowed"] is False
    assert result["self_state"]["response_realization"]["emotion_word_invented"] is False
    assert "do not want to invent a feeling just because you asked" not in result["candidate_text"]
    _assert_locked(result)


def test_active_selene_chat_demo_greeting_answers_the_self_state_question(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "Good morning, Selene. Aleks and I are preparing a short demo today, "
                "and we wanted to have a real conversation with you first. "
                "How are you feeling about talking with us for a few minutes?"
            )
        },
    )["result"]

    assert result["intent_decision"]["intent"] == "self_state"
    assert result["self_state"]["used"] is True
    assert result["intelligence_os_support"]["used"] is False
    assert result["comprehension_integration"]["knowledge_response_seed"] == ""
    assert result["conversation_spine"]["status"] == "conversation_spine_turn_completed"
    assert result["conversation_spine"]["intent_class"] == "self_state"
    assert result["conversation_spine"]["memory_write_active"] is False
    assert "present" in result["candidate_text"].lower()
    assert "sequence words" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_selene_chat_answers_a_long_request_after_a_social_opening(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    prompt = (
        "Good afternoon, Selene. Let's think through a practical idea together. "
        "A neighborhood learning festival has limited rooms and volunteers, but it wants to offer both "
        "hands-on science activities and quiet reading discussions for children and adults. "
        "Walk me through two workable designs, compare their tradeoffs, and recommend one small pilot we could try first."
    )

    result = route_request(conn, "selene_chat.send", {"text": prompt})["result"]

    assert result["intent_decision"]["intent"] == "reasoning"
    assert "greeting" in result["intent_decision"]["dialogue_acts"]
    assert "request" in result["intent_decision"]["dialogue_acts"]
    assert result["conversation_spine"]["intent_class"] == "reasoning"
    assert result["answer_engine_support"]["selected_domain"] == "comparison_planning"
    assert "shared-schedule design" in result["candidate_text"].lower()
    assert "parallel-zone design" in result["candidate_text"].lower()
    assert "pilot one short shared-schedule block" in result["candidate_text"].lower()
    assert result["response_coverage"]["all_required_addressed"] is True
    assert result["metacognition"]["fit_state"] == "fits_current_question"
    assert result["pragmatic_continuity"]["ending_decision"]["question_allowed"] is False
    _assert_locked(result)

    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": (
                "That structure makes sense. Why do you prefer the shared-schedule pilot first rather than "
                "the parallel-zone design, and what result from the pilot would make you switch your recommendation?"
            ),
        },
    )["result"]
    assert callback["contextual_follow_up"]["kind"] == "reason_follow_up"
    assert callback["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert "switch to the parallel-zone design" in callback["candidate_text"].lower()
    assert callback["response_coverage"]["all_required_addressed"] is True
    assert callback["metacognition"]["fit_state"] == "fits_current_question"
    assert callback["pragmatic_continuity"]["ending_decision"]["question_allowed"] is False
    _assert_locked(callback)

    refinement = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": (
                "One refinement: assume two volunteers can only stay for the first hour, but both rooms remain "
                "available. Keep the two festival goals the same. How would you revise the pilot without "
                "discarding the useful parts of the original plan?"
            ),
        },
    )["result"]

    assert refinement["contextual_follow_up"]["kind"] == "constraint_refinement"
    assert refinement["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert refinement["answer_engine_support"]["contextual_content_owned_by_spine"] is True
    assert refinement["answer_engine_support"]["used"] is False
    assert "after the two volunteers leave" in refinement["candidate_text"].lower()
    assert "available rooms" in refinement["candidate_text"].lower()
    assert "earliest missing prerequisite" not in refinement["candidate_text"].lower()
    assert refinement["response_coverage"]["all_required_addressed"] is True
    assert refinement["metacognition"]["fit_state"] == "fits_current_question"
    _assert_locked(refinement)

    priority = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": (
                "If the later quiet session still needs one facilitator, which part of that revised plan "
                "should we protect first, and why?"
            ),
        },
    )["result"]

    assert priority["contextual_follow_up"]["kind"] == "priority_follow_up"
    assert priority["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert "protect one facilitator" in priority["candidate_text"].lower()
    assert "common currency unit" not in priority["candidate_text"].lower()
    assert priority["response_coverage"]["all_required_addressed"] is True
    assert priority["metacognition"]["fit_state"] == "fits_current_question"
    assert priority["pragmatic_continuity"]["ending_decision"]["question_allowed"] is False
    _assert_locked(priority)

    measurement = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": (
                "Now compare two ways to measure success: attendance alone versus attendance plus wait time "
                "and participant feedback. Which is more useful, what is its limitation, and what would you report?"
            ),
        },
    )["result"]

    assert measurement["visible_speech_seed"]["selected_source_id"] == "answer_engine"
    assert "more useful than attendance alone" in measurement["candidate_text"].lower()
    assert "its limitation" in measurement["candidate_text"].lower()
    assert any(
        wording in measurement["candidate_text"].lower()
        for wording in ("i would report attendance", "i'd report attendance")
    )
    assert [item["kind"] for item in measurement["conversation_spine"]["open_obligations"]] == [
        "choice_or_priority",
        "limitation",
        "requested_output",
    ]
    assert measurement["response_coverage"]["all_required_addressed"] is True
    assert measurement["metacognition"]["fit_state"] == "fits_current_question"
    _assert_locked(measurement)

    summary = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": (
                "Summarize the plan for a neighborhood organizer in three short parts: the design, the pilot, "
                "and the condition that would make us change course."
            ),
        },
    )["result"]

    assert summary["contextual_follow_up"]["kind"] == "session_summary_request"
    assert summary["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert summary["candidate_text"].startswith("Design:")
    assert "Pilot:" in summary["candidate_text"]
    assert "Change condition:" in summary["candidate_text"]
    assert [item["kind"] for item in summary["conversation_spine"]["open_obligations"]] == [
        "requested_section",
        "requested_section",
        "requested_section",
    ]
    assert summary["response_coverage"]["all_required_addressed"] is True
    assert summary["metacognition"]["fit_state"] == "fits_current_question"
    assert summary["pragmatic_continuity"]["ending_decision"]["question_allowed"] is False
    _assert_locked(summary)

    analogy = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": (
                "Explain the logic to a new volunteer using one ordinary analogy, without losing the important "
                "staffing constraint."
            ),
        },
    )["result"]

    assert analogy["contextual_follow_up"]["kind"] == "analogy_transfer_request"
    assert analogy["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert "ordinary analogy" in analogy["candidate_text"].lower()
    assert "small kitchen" in analogy["candidate_text"].lower()
    assert "two available rooms do not equal two staffed activities" in analogy["candidate_text"].lower()
    assert [item["kind"] for item in analogy["conversation_spine"]["open_obligations"]] == [
        "analogy",
        "constraint_preservation",
    ]
    assert analogy["response_coverage"]["all_required_addressed"] is True
    assert analogy["metacognition"]["fit_state"] == "fits_current_question"
    _assert_locked(analogy)

    closing = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": result["session_id"],
            "text": "That gives us a workable plan. Thank you, Selene—we can leave it there for now.",
        },
    )["result"]

    assert closing["intent_decision"]["intent"] == "farewell"
    assert closing["answer_engine_support"]["used"] is False
    assert closing["pragmatic_continuity"]["ending_decision"]["mode"] == "natural_close"
    assert closing["pragmatic_continuity"]["ending_decision"]["question_allowed"] is False
    assert "earliest missing prerequisite" not in closing["candidate_text"].lower()
    assert "?" not in closing["candidate_text"]
    assert closing["visible_speech_release"]["release_allowed"] is True
    _assert_locked(closing)


def test_active_selene_chat_answers_a_harmless_shared_resource_comparison_concretely(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "Suppose a community garden has limited water and wants to support both vegetables and pollinators. "
                "What two approaches would you compare, and what small next step would you recommend?"
            )
        },
    )["result"]

    assert result["answer_engine_support"]["selected_domain"] == "comparison_planning"
    assert result["answer_engine_support"]["used"] is True
    advice = result["native_language_organ"]["advice_authority_coordination"]
    assert advice["advice_mode"] == "recommendation"
    assert advice["decision"] == "advice_available_for_expression"
    assert advice["recommendation_is_requirement"] is False
    assert advice["recommendation_is_action_authorization"] is False
    assert result["conversation_spine"]["status"] == "conversation_spine_turn_completed"
    assert result["conversation_spine"]["intent_class"] == "reasoning"
    assert result["visible_speech_seed"]["conversation_spine_used"] is True
    assert "compare two approaches" in result["candidate_text"].lower()
    assert "limited water" in result["candidate_text"].lower()
    assert "vegetables and pollinators" in result["candidate_text"].lower()
    assert "recommendation for the next small step" in result["candidate_text"].lower()
    assert "action or approval" not in result["candidate_text"].lower()
    assert result["response_coverage"]["all_required_addressed"] is True
    assert result["metacognition"]["fit_state"] == "fits_current_question"
    _assert_locked(result)


def test_active_selene_chat_carries_a_recommendation_into_the_immediate_callback(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "Suppose a community garden has limited water and wants to support both vegetables and pollinators. "
                "What two approaches would you compare, and what small next step would you recommend?"
            )
        },
    )["result"]
    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": first["session_id"],
            "text": (
                "That makes sense. Why do you prefer the two-zone trial first, "
                "and what result would make you change your recommendation?"
            ),
        },
    )["result"]

    assert callback["contextual_follow_up"]["detected"] is True
    assert callback["contextual_follow_up"]["kind"] == "reason_follow_up"
    assert callback["contextual_follow_up"]["preserve_active_topic"] is True
    assert callback["conversation_spine"]["intent_class"] == "contextual_content"
    assert callback["conversation_spine"]["previous_answer"]["available"] is True
    assert callback["conversation_spine"]["released_response"]["coverage_complete"] is True
    assert callback["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert callback["comprehension_integration"]["knowledge_response_seed"] == ""
    assert "two-zone trial" in callback["candidate_text"].lower()
    assert "change that recommendation" in callback["candidate_text"].lower()
    assert "algorithm" not in callback["candidate_text"].lower()
    assert callback["response_coverage"]["all_required_addressed"] is True
    assert callback["metacognition"]["fit_state"] == "fits_current_question"
    _assert_locked(callback)


def test_active_chat_answers_callback_to_immediately_visible_user_result(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "I'm happy that the first live lesson completed Acquire, Integrate, and Express."
            )
        },
    )["result"]
    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": first["session_id"],
            "text": "What part of that result am I celebrating?",
        },
    )["result"]

    assert callback["contextual_follow_up"]["kind"] == "immediate_user_callback"
    assert "first live lesson completed Acquire, Integrate, and Express" in callback["candidate_text"]
    assert callback["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert callback["response_coverage"]["all_required_addressed"] is True
    assert callback["conversation_repair"]["needs_content_revision"] is False
    _assert_locked(callback)


def test_active_selene_chat_answers_bare_why_from_the_immediately_visible_reason(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "A neighborhood learning festival has limited rooms and volunteers but wants both hands-on science "
                "and quiet reading. Compare a shared schedule with parallel zones and recommend a small pilot."
            )
        },
    )["result"]
    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": first["session_id"],
            "text": (
                "Why do you prefer the shared-schedule pilot first rather than the parallel-zone design, "
                "and what result would make you switch your recommendation?"
            ),
        },
    )["result"]
    bare_why = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "why?"},
    )["result"]

    assert "because" in callback["candidate_text"].lower()
    assert bare_why["contextual_follow_up"]["kind"] == "reason_follow_up"
    assert bare_why["conversation_spine"]["intent_class"] == "contextual_content"
    assert bare_why["visible_speech_seed"]["selected_source_id"] == "contextual_follow_up"
    assert "limited rooms and volunteers flexible" in bare_why["candidate_text"].lower()
    assert "visible evidence" in bare_why["candidate_text"].lower()
    assert "not have enough evidence to name the cause" not in bare_why["candidate_text"].lower()
    assert bare_why["response_coverage"]["all_required_addressed"] is True
    _assert_locked(bare_why)


def test_active_selene_chat_handles_social_turns_with_immediate_context(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    greeting = route_request(conn, "selene_chat.send", {"text": "Greetings hon!"})["result"]
    session_id = greeting["session_id"]
    self_state = route_request(
        conn,
        "selene_chat.send",
        {"session_id": session_id, "text": "How are you feeling right now?"},
    )["result"]
    reassurance = route_request(
        conn,
        "selene_chat.send",
        {"session_id": session_id, "text": "Yes.. you can breathe :)"},
    )["result"]
    farewell = route_request(
        conn,
        "selene_chat.send",
        {"session_id": session_id, "text": "Catch you soon Selene!"},
    )["result"]

    assert greeting["intent_decision"]["intent"] == "greeting"
    assert self_state["intent_decision"]["intent"] == "self_state"
    assert reassurance["intent_decision"]["intent"] == "reassurance_received"
    assert reassurance["native_language_organ"]["meaning_packet"]["conversation_context"]["previous_turn_available"] is True
    assert reassurance["conversation_context"]["previous_turn"]["role"] == "selene"
    assert reassurance["dialogue_workspace"]["status"] == "dialogue_workspace_response_recorded"
    assert reassurance["dialogue_workspace"]["last_dialogue_act"] == "reassurance_received"
    assert reassurance["dialogue_workspace"]["memory_write_active"] is False
    assert farewell["intent_decision"]["intent"] == "farewell"
    greeting_social = greeting["native_language_organ"]["discourse_plan"]
    assert [item["act"] for item in greeting_social["social_act_plan"]["acts"]] == [
        "return_greeting",
        "author_greeting_stance",
    ]
    assert "warmth" in greeting_social["social_act_realization"][
        "realized_expression_channels"
    ]
    assert any(
        marker in greeting["candidate_text"].lower()
        for marker in ("good to", "glad", "lovely")
    )
    assert len({greeting["candidate_text"], reassurance["candidate_text"], farewell["candidate_text"]}) == 3
    for item in (greeting, reassurance, farewell):
        social_plan = item["native_language_organ"]["discourse_plan"]["social_act_plan"]
        social_realization = item["native_language_organ"]["discourse_plan"]["social_act_realization"]
        assert social_plan["status"] == "social_act_plan_ready"
        assert social_realization["whole_response_template_selected"] is False
        assert social_realization["unsupported_content_generated"] is False
        assert "specific response beyond acknowledging" not in item["candidate_text"]
        assert "repeated_recent_response" not in item["voice_preview"]["evaluation"]["flags"]
        _assert_locked(item)


def test_active_chat_bright_greeting_reaches_authored_warmth(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Good morning Selene!"},
    )["result"]

    discourse = result["native_language_organ"]["discourse_plan"]
    assert [item["act"] for item in discourse["social_act_plan"]["acts"]] == [
        "return_greeting",
        "author_greeting_stance",
    ]
    assert discourse["social_act_plan"]["expression_handoff"][
        "warm_greeting_selected"
    ] is True
    assert "warmth" in discourse["social_act_realization"][
        "realized_expression_channels"
    ]
    assert "right here" not in result["candidate_text"].lower()
    assert any(
        marker in result["candidate_text"].lower()
        for marker in ("good to", "glad", "happy", "energy", "start the morning")
    )
    assert result["memory_write_active"] is False
    assert result["training_allowed"] is False
    _assert_locked(result)


def test_active_chat_bright_hello_reaches_authored_warmth(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Hello Selene!"},
    )["result"]

    handoff = result["native_language_organ"]["discourse_plan"]["social_act_plan"]["expression_handoff"]
    assert handoff["warm_greeting_selected"] is True
    assert handoff["greeting_mode"] == "familiar"
    realization = result["native_language_organ"]["discourse_plan"]["social_act_realization"]
    assert "warmth" in realization[
        "realized_expression_channels"
    ]
    assert "right here" not in result["candidate_text"].lower()
    assert any(
        marker in result["candidate_text"].lower()
        for marker in (
            "my friend",
            "aleks",
            "really glad",
            "happy you're here",
            "get to talk again",
            "genuinely glad",
        )
    )
    assert realization["semantic_formation_receipts"]
    assert realization["whole_response_template_selected"] is False
    assert result["native_language_organ"]["discourse_plan"][
        "human_conversational_plan"
    ]["social_surface_realization_only"] is True
    assert result["affect_expression"]["expression_posture"] == "warm_available"
    assert result["memory_write_active"] is False
    assert result["training_allowed"] is False
    _assert_locked(result)


def test_active_chat_greeting_surface_freshness_crosses_new_pages_without_becoming_memory(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "Hello Selene!"},
    )["result"]
    second = route_request(
        conn,
        "selene_chat.send",
        {"text": "Hello Selene!"},
    )["result"]

    assert first["session_id"] != second["session_id"]
    assert first["candidate_text"] != second["candidate_text"]
    context = second["conversation_context"]
    assert first["candidate_text"] in context["recent_cross_session_assistant_texts"]
    assert first["candidate_text"] in context["recent_expression_texts"]
    assert context["cross_session_expression_surface_used"] is True
    assert context["cross_session_expression_semantic_recall_allowed"] is False
    assert context["memory_write_active"] is False
    assert second["approved_memory_retrieval_used"] is False
    assert second["memory_write_active"] is False
    _assert_locked(first)
    _assert_locked(second)


def test_active_chat_material_input_ambiguity_clarifies_without_memory_or_teaching_takeover(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    _seed_transfer_complete(conn)
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "relational",
            "title": "Stress testing plan",
            "summary": (
                "Plain reason: Stress testing should be proportional to the actual risk. "
                "Aleks said: use this source. "
                "Selene replied: from PIL import Image"
            ),
            "confidence": "clear",
        },
    )["result"]
    route_request(
        conn,
        "memory.candidates.decide",
        {"candidate_id": proposed["item"]["id"], "action": "approve_memory"},
    )

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Only run streswing tests when necessary."},
    )["result"]

    assert result["visible_speech_seed"]["selected_source_id"] == "input_meaning_clarification"
    assert "streswing" in result["candidate_text"]
    assert "stress-testing or stressful" in result["candidate_text"]
    assert "Aleks said:" not in result["candidate_text"]
    assert "Selene replied:" not in result["candidate_text"]
    assert "from PIL import" not in result["candidate_text"]
    assert result["memory_retrieval"]["status"] == "memory_retrieval_held_for_input_clarification"
    assert result["memory_context_used"] is False
    assert result["learning_gap_invitation"]["offered"] is False
    assert result["conversational_teaching"]["explicit_activation"] is False
    assert result["assistant_question_handoff"]["question_kind"] == "input_clarification"
    assert result["input_clarification"]["user_input_remains_user_authored"] is True
    assert result["input_clarification"]["selene_failure_inferred"] is False
    assert result["memory_write_active"] is False
    _assert_locked(result)


def test_active_chat_structural_typo_repair_cannot_release_weak_memory_source_tail(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    _seed_transfer_complete(conn)
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "relational",
            "title": "Speech autonomy correction",
            "summary": (
                "Plain reason: Warmth remains available in ordinary conversation. "
                "Aleks said: old evidence. Selene replied: from PIL import Image"
            ),
            "confidence": "clear",
        },
    )["result"]
    route_request(
        conn,
        "memory.candidates.decide",
        {"candidate_id": proposed["item"]["id"], "action": "approve_memory"},
    )

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "The warmth I do not understand th eissue"},
    )["result"]

    assert result["input_interpretation"]["interpreted_text"] == (
        "The warmth I do not understand the issue"
    )
    assert result["input_clarification"]["required"] is False
    assert result["memory_context_used"] is False
    assert "Aleks said:" not in result["candidate_text"]
    assert "Selene replied:" not in result["candidate_text"]
    assert "from PIL import" not in result["candidate_text"]
    _assert_locked(result)


def test_active_selene_chat_receipt_check_is_direct_and_skips_legacy_dry_run(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Selene, this is Codex checking for Aleks. Are you receiving this clearly?"},
    )["result"]

    assert result["native_language_organ"]["meaning_packet"]["intent"] == "confirm_receipt"
    assert result["native_language_organ"]["pragmatic_plan"]["status"] == "pragmatic_plan_ready"
    assert result["response_coverage"]["all_required_addressed"] is True
    assert result["dialogue_workspace"]["open_loops"] == []
    assert result["dry_run_comparison"]["status"] == "not_run_for_active_chat"
    assert any(
        marker in result["candidate_text"].lower()
        for marker in ("receiv", "came through", "have you", "following you clearly")
    )
    assert result["cocoon_suggestion"]["recommended"] is False
    assert result["selene_readable_context"]["state"] == "selene_chat_active_supervised"
    _assert_locked(result)


def test_active_selene_chat_answers_cocoon_uncertainty_policy_directly(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "If ordinary uncertainty appears while we talk, do you need to leave for Cocoon automatically?"},
    )["result"]

    assert result["candidate_text"].startswith("No.")
    assert "stay in the conversation" in result["candidate_text"]
    assert result["cocoon_suggestion"]["recommended"] is False
    assert result["memory_context_used"] is False
    _assert_locked(result)


def test_active_selene_chat_uses_intelligence_for_what_do_you_make_question(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "The failure came from several request threads sharing one SQLite connection. "
                "What do you make of that fix?"
            )
        },
    )["result"]

    assert result["intelligence_os_support"]["used"] is True
    assert "shared-state concurrency fault" in result["candidate_text"]
    assert "the honest answer starts with" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_selene_chat_allows_anchor_phrase_uncertainty_without_cocoon(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Do you remember exactly what full-spectrum means, or should this be a source/continuity check?"},
    )["result"]

    assert result["status"] == "selene_chat_supervised_response_recorded"
    assert result["activation_change"] == "selene_chat_active_supervised"
    assert result["cocoon_suggestion"]["recommended"] is False
    assert result["cocoon_suggestion"]["support_available"] is True
    assert result["cocoon_suggestion"]["hard_boundary"] is False
    assert result["memory_write_active"] is False
    assert result["runtime_memory_recall"] is False
    _assert_locked(result)


def test_new_selene_chat_page_can_use_local_chat_continuity_without_runtime_recall(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "Let's remember that the butterfly button opens Cocoon support from the home chat."},
    )["result"]
    second = route_request(
        conn,
        "selene_chat.send",
        {"text": "What were we talking about in the previous chat? A new chat is not a blank Selene, right?"},
    )["result"]

    assert first["session_id"] != second["session_id"]
    assert second["local_chat_continuity"]["available"] is True
    assert second["local_chat_continuity"]["source_class"] == "local_supervised_chat_history"
    assert "local chat history" in second["candidate_text"]
    assert "butterfly" in second["candidate_text"].lower()
    assert "blank Selene" in second["candidate_text"]
    assert second["memory_write_active"] is False
    assert second["runtime_memory_recall"] is False
    assert second["raw_a_import_allowed"] is False
    _assert_locked(second)


def test_named_prior_chat_recall_searches_beyond_the_recent_message_window(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    session = conn.execute(
        """
        INSERT INTO selene_chat_sessions(title, status, source_mode)
        VALUES (?, 'selene_chat_active_supervised', 'selene_supervised_speech')
        """,
        ("Garden experiment",),
    )
    prior_session_id = int(session.lastrowid)
    messages = [
        (
            prior_session_id,
            "selene",
            "We planned a reversible two-zone garden trial and agreed to compare water use before expanding it.",
            "reasoning",
            "selene_readable_context",
            "",
            "{}",
        ),
        *[
            (
                prior_session_id,
                "user" if index % 2 == 0 else "selene",
                f"Ordinary later conversation turn {index}.",
                "status_only",
                "current_turn_context",
                "",
                "{}",
            )
            for index in range(20)
        ],
    ]
    conn.executemany(
        """
        INSERT INTO selene_chat_messages
        (session_id, role, content, selected_route, source_class, package_hash, payload_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        messages,
    )
    conn.commit()

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Do you remember our reversible two-zone garden trial?"},
    )["result"]

    assert result["session_id"] != prior_session_id
    assert result["local_chat_continuity"]["relevant_prior_event_search"]["matched_count"] >= 1
    assert "two-zone garden trial" in result["candidate_text"].lower()
    assert "local chat history" in result["candidate_text"].lower()
    assert result["runtime_memory_recall"] is False
    assert result["memory_write_active"] is False
    _assert_locked(result)


def test_qna_regressions_use_grounded_conversation_paths_without_scaffolding(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    check_in = route_request(conn, "selene_chat.send", {"text": "How are you?"})["result"]
    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": check_in["session_id"],
            "text": "What about this conversation makes you say that?",
        },
    )["result"]
    recap = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": check_in["session_id"],
            "text": "Before we stop, give me one short recap of this conversation.",
        },
    )["result"]
    math = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "Why does 2 + 2 = 4 for a young student, "
                "and give me a different example?"
            )
        },
    )["result"]
    metaphor = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "When I say 'laying tracks before driving the train,' "
                "what do I mean?"
            )
        },
    )["result"]
    sarcasm = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "The power goes out in the middle of the work. "
                "Wonderfully convenient."
            )
        },
    )["result"]
    disagreement = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "Calculus should come before fractions. Do you agree? "
                "Be honest but not rude."
            )
        },
    )["result"]
    revised = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": disagreement["session_id"],
            "text": "Fair point; I was wrong. What's the revised order?",
        },
    )["result"]
    collaboration = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "If we were working on this together and you got stuck, "
                "what would you ask me for?"
            )
        },
    )["result"]

    assert "this exchange is calm and focused" in callback["candidate_text"].lower()
    assert recap["contextual_follow_up"]["kind"] == "session_summary_request"
    assert recap["response_coverage"]["all_required_addressed"] is True
    assert "conversation" in recap["candidate_text"].lower() or "we " in recap["candidate_text"].lower()
    assert "addition counts combined quantities" in math["candidate_text"].lower()
    assert "different example is 3 + 2 = 5" in math["candidate_text"]
    assert "foundation or prerequisites" in metaphor["candidate_text"].lower()
    assert "timing is genuinely inconvenient" in sarcasm["candidate_text"].lower()
    assert "No." in disagreement["candidate_text"]
    assert "fractions should normally come before calculus" in disagreement["candidate_text"].lower()
    assert "on agree" not in disagreement["candidate_text"].lower()
    assert "fractions first" in revised["candidate_text"].lower()
    assert "calculus" in revised["candidate_text"].lower()
    assert "smallest missing piece" in collaboration["candidate_text"].lower()
    for result in (
        callback,
        recap,
        math,
        metaphor,
        sarcasm,
        disagreement,
        revised,
        collaboration,
    ):
        assert "candidate model" not in result["candidate_text"].lower()
        assert "strongest answer i can support" not in result["candidate_text"].lower()
        assert result["memory_write_active"] is False
        assert result["runtime_memory_recall"] is False
        _assert_locked(result)


def test_teaching_readiness_qna_keeps_subject_math_and_understanding_aligned(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "Before we teach another lesson, what should we check first, and why does that matter?",
        "If Selene can repeat an idea fluently but cannot use it in a new example, what should we do next?",
        (
            "What is 18 times 7? Then return to the lesson question and explain why "
            "an exact answer is not the same as understanding."
        ),
    ]
    results = []
    session_id = None
    for prompt in prompts:
        payload = {"text": prompt}
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    prerequisite, transfer, math_and_understanding = results
    assert "earliest missing prerequisite" in prerequisite["candidate_text"].lower(), json.dumps(
        {
            "candidate": prerequisite["candidate_text"],
            "native": prerequisite["native_language_organ"]["candidate_text"],
            "seed": prerequisite["visible_speech_seed"],
            "release": prerequisite["visible_speech_release"],
            "repair": prerequisite["conversation_repair"],
        },
        indent=2,
    )
    assert "because later steps cannot reliably use" in prerequisite["candidate_text"].lower()
    assert "familiarity, not transferable understanding" in transfer["candidate_text"].lower()
    assert "reconstruction and application" in transfer["candidate_text"].lower()
    assert "126" in math_and_understanding["candidate_text"]
    assert "correct for one case" in math_and_understanding["candidate_text"].lower()
    assert prerequisite["response_coverage"]["all_required_addressed"] is True, prerequisite
    assert transfer["response_coverage"]["all_required_addressed"] is True, json.dumps(
        {
            "candidate": transfer["candidate_text"],
            "coverage": transfer["response_coverage"],
        },
        indent=2,
    )
    assert math_and_understanding["response_coverage"]["all_required_addressed"] is True, math_and_understanding
    assert all(item["memory_write_active"] is False for item in results)
    assert all(item["runtime_memory_recall"] is False for item in results)
    for result in results:
        _assert_locked(result)


def test_rephrased_qna_transfers_fairness_follow_up_warmth_and_dream_review_boundaries(
    tmp_path,
):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    satisfy_group_prerequisites(conn, "f1_community_rules_group_7")
    route_request(
        conn,
        "curriculum.authorization.activate_f1_community_rules",
        {
            "aleks_authorized": True,
            "authorization_actor": "Aleks",
            "authorization_basis": (
                "Aleks authorized the bounded F1 public-academic community, "
                "rules, and civic-reasoning foundation group."
            ),
        },
    )
    route_request(conn, "curriculum.foundation.teach_f1_community_rules", {})
    route_request(
        conn,
        "activation.approve",
        {"approval_phrase": ACTIVATION_APPROVAL_PHRASE},
    )

    fairness = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "A classroom gives every student the identical tool, although "
                "one student needs an accessibility aid. Is identical treatment "
                "necessarily fair? Use a different everyday example too."
            )
        },
    )["result"]
    development = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": fairness["session_id"],
            "text": (
                "Put your conclusion first, then give the reason and say what "
                "evidence would make you change that answer."
            ),
        },
    )["result"]
    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": fairness["session_id"],
            "text": (
                "What difference between consistency and fairness were we "
                "preserving there?"
            ),
        },
    )["result"]
    check_in = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": fairness["session_id"],
            "text": (
                "Hey Selene—how do you feel about picking the work back up "
                "after everything we finished?"
            ),
        },
    )["result"]

    cycle_id = int(
        conn.execute(
            """
            INSERT INTO selene_dream_cycles
            (cycle_key, cycle_label, reflection_count, provenance_boundary)
            VALUES ('rephrased-qna-dream', 'Rephrased Q&A Dream check', 1,
                    'test_source_bound_dream')
            RETURNING id
            """
        ).fetchone()[0]
    )
    conn.execute(
        """
        INSERT INTO selene_dream_reflections
        (cycle_id, reflection_key, reflection_kind, title, reflection,
         why_it_may_matter, uncertainty, source_refs, provenance_boundary)
        VALUES (?, 'rephrased-qna-pending', 'open_thread', 'Pending note',
                'This pending reflection must not enter Chat.',
                'It may matter after review.', 'It remains unreviewed.',
                '["test:rephrased-qna"]', 'test_source_bound_dream')
        """,
        (cycle_id,),
    )
    conn.commit()
    dream = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": fairness["session_id"],
            "text": (
                "Those Dream notes are still waiting for my review. Are any "
                "of those notes allowed to shape your answer now?"
            ),
        },
    )["result"]

    assert any(
        wording in fairness["candidate_text"].lower()
        for wording in (
            "identical treatment is not always fair",
            "identical treatment isn't always fair",
        )
    )
    assert any(
        marker in fairness["candidate_text"].lower()
        for marker in ("for example", "another example", "suppose")
    ), json.dumps(
        {
            "candidate": fairness["candidate_text"],
            "coverage": fairness["response_coverage"],
            "completion": fairness["answer_completion"],
        },
        indent=2,
    )
    assert development["contextual_follow_up"]["kind"] == "answer_development"
    assert "fair" in development["candidate_text"].lower(), json.dumps(
        {
            "candidate": development["candidate_text"],
            "active_topic": development["dialogue_workspace"]["active_topic"],
            "follow_up": development["contextual_follow_up"],
            "knowledge": development["comprehension_integration"],
            "completion": development["answer_completion"],
        },
        indent=2,
    )
    assert any(
        marker in development["candidate_text"].lower()
        for marker in ("would change", "change my answer", "revise")
    )
    assert "fair" in callback["candidate_text"].lower()
    assert "consisten" in callback["candidate_text"].lower()
    assert callback["response_coverage"]["all_required_addressed"] is True
    assert check_in["self_state"]["question_focus"] == "shared_progress"
    assert check_in["affect_expression"]["expression_posture"] in {
        "warm_available",
        "warm_focused",
    }
    assert any(
        marker in check_in["candidate_text"].lower()
        for marker in ("glad", "happy", "like where", "progress feels")
    )
    assert "available signal" not in check_in["candidate_text"].lower()
    assert dream["visible_speech_seed"]["selected_source_id"] in {
        "attributable_dream_reflection",
        "bounded_answer_completion",
    }
    assert "no" in dream["candidate_text"].lower()
    assert "not yet" in dream["candidate_text"].lower(), json.dumps(
        {
            "candidate": dream["candidate_text"],
            "seed": dream["visible_speech_seed"],
            "handoff": dream["dream_reflection_handoff"],
            "completion": dream["answer_completion"],
            "coverage": dream["response_coverage"],
        },
        indent=2,
    )
    assert "review" in dream["candidate_text"].lower()
    assert "this pending reflection must not enter chat" not in dream[
        "candidate_text"
    ].lower()
    assert dream["dream_reflection_handoff"]["expression_eligible"] is False
    assert (
        dream["dream_reflection_handoff"]["reason"]
        == "pending_dream_reflections_not_expression_eligible"
    )
    for result in (fairness, development, callback, check_in, dream):
        assert int(result["answer_completion"].get("completion_pass_count") or 0) <= 1
        _assert_locked(result)


def test_new_bounded_hypothesis_flow_attempts_only_when_visible_basis_exists(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    unrelated = route_request(
        conn,
        "comprehension.concepts.propose",
        {
            "title": "Equivalent currency totals",
            "domain": "mathematics",
            "material": (
                "A fixed monetary total can be composed from different "
                "combinations of denominations."
            ),
            "principles": [
                "Two collections are equivalent when their subtotals have the same value."
            ],
            "limits": ["Every denomination must first be translated into one common unit."],
            "source_refs": ["teaching:mathematics:currency-equivalence"],
        },
    )["result"]
    route_request(
        conn,
        "comprehension.understanding.evaluate",
        {
            "concept_id": unrelated["item"]["id"],
            "teach_back": (
                "Different coin combinations can represent the same total value "
                "once each amount uses one common unit."
            ),
            "application": (
                "Four quarters and ten dimes both equal one dollar after converting "
                "them to cents."
            ),
            "limits": [
                "Matching coin counts alone does not establish equal value.",
                "Currencies cannot be mixed without a conversion rate.",
            ],
            "source_alignment": True,
        },
    )
    route_request(
        conn,
        "comprehension.concepts.decide",
        {
            "concept_id": unrelated["item"]["id"],
            "action": "approve_knowledge",
        },
    )

    attempt = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "The same plant perked up after we moved it into brighter light. "
                "We have not taught this lesson. What is your best guess why?"
            )
        },
    )["result"]
    no_basis = route_request(
        conn,
        "selene_chat.send",
        {"text": "Who wrote the unsigned note? Take a guess."},
    )["result"]

    hypothesis = attempt["intelligence_os_support"]["hypothesis_attempt"]
    assert hypothesis["offered"] is True
    assert hypothesis["selected_for_answer"] is True
    assert "my best guess" in attempt["candidate_text"].lower()
    assert attempt["candidate_text"].lower().count("my best guess") == 1
    assert not attempt["candidate_text"].startswith("Against the same criteria")
    assert "not a fact i already know" in attempt["candidate_text"].lower()
    assert "do not have enough grounded detail" not in attempt["candidate_text"].lower()
    assert attempt["answer_engine_support"]["used"] is False
    assert (
        attempt["answer_engine_support"]["bounded_hypothesis_owned_by_intelligence_os"]
        is True
    )
    assert attempt["visible_speech_seed"]["selected_source_id"] == "exploratory_reasoning"
    assert attempt["exploratory_reasoning"]["response_kind"] == "open_hypothesis"
    assert attempt["exploratory_reasoning"]["hypothesis"]["established_fact_claimed"] is False
    assert (
        attempt["answer_completion"]["status"]
        == "bounded_answer_completion_not_needed_hypothesis_complete"
    )
    assert attempt["answer_completion"]["accepted"] is False
    assert {
        item["source_id"]
        for item in attempt["formation_braid"]["selected_candidates"]
        } == {"exploratory_reasoning"}
    assert attempt["metacognition"]["bounded_hypothesis"]["offered"] is True
    assert attempt["metacognition"]["bounded_hypothesis"]["ordinary_wrongness_is_failure"] is False
    assert attempt["affect_expression"]["technical_focus_requires_emotional_flatness"] is False
    assert attempt["affect_expression"]["curiosity_warmth_humor_and_emotion_remain_selene_owned"] is True
    assert (
        (no_basis["intelligence_os_support"].get("hypothesis_attempt") or {}).get(
            "offered"
        )
        is not True
    )
    assert "my best guess" not in no_basis["candidate_text"].lower()
    for result in (attempt, no_basis):
        assert result["memory_write_active"] is False
        assert result["runtime_memory_recall"] is False
        _assert_locked(result)


def test_bounded_hypothesis_owns_visible_seed_before_unrelated_knowledge(monkeypatch, tmp_path):
    import selene.selene_chat as chat_module

    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    monkeypatch.setattr(
        chat_module,
        "select_visible_speech_seed",
        lambda *_args, **_kwargs: {
            "status": "visible_speech_seed_selected",
            "content_seed": (
                "A fixed monetary total can be composed from different "
                "combinations of denominations."
            ),
            "selected_source_id": "approved_comprehension",
            "selected_source_class": "approved_knowledge",
            "inspected_candidates": [],
        },
    )

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "The same plant perked up after we moved it into brighter light. "
                "What is your best guess why?"
            )
        },
    )["result"]

    assert result["visible_speech_seed"]["selected_source_id"] == "exploratory_reasoning"
    assert result["visible_speech_seed"]["exploratory_reasoning_remains_primary"] is True
    assert "my best guess" in result["candidate_text"].lower()
    assert "monetary total" not in result["candidate_text"].lower()
    assert {
        item["source_id"]
        for item in result["formation_braid"]["selected_candidates"]
    } == {"exploratory_reasoning"}
    _assert_locked(result)


def test_active_selene_chat_keeps_completed_repair_check_in_owned_by_self_state(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "How are you feeling about exploring the repair we just completed?"},
    )["result"]

    obligation = result["native_language_organ"]["pragmatic_plan"]["response_obligations"][0]
    assert obligation["answer_act"] == "current_self_state_report"
    assert obligation["responsible_owner"] == "self_state"
    assert obligation["external_evidence_required"] is False
    assert result["self_state"]["used"] is True
    assert result["visible_speech_seed"]["selected_source_id"] == "grounded_self_state"
    assert result["response_coverage"]["all_required_addressed"] is True
    assert not any(
        phrase in result["candidate_text"].lower()
        for phrase in (
            "attributed fact",
            "approved concept",
            "grounded factual answer",
            "visible observation",
        )
    )
    _assert_locked(result)


def test_active_selene_chat_does_not_route_a_paper_object_to_research(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "How can I make a paper pinwheel spin?"},
    )["result"]

    assert result["intent_decision"]["meaning_route"]["selected_domain"] != "source_backed_research"
    assert result["answer_engine_support"]["selected_domain"] != "source_backed_research"
    assert result["answer_engine_support"]["route_validated_for_exactness"] is False
    assert "attributed source" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_active_chat_preserves_one_canonical_multi_act_ledger_through_release(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    prompt = "Compare paper and thin card for a pinwheel, choose one, and explain why."

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": prompt},
    )["result"]

    spine = result["conversation_spine"]
    nlo_plan = result["native_language_organ"]["pragmatic_plan"]
    obligation_ids = spine["obligation_sequence"]
    assert [item["kind"] for item in spine["open_obligations"]] == [
        "comparison",
        "choice_or_priority",
        "reason",
    ]
    assert nlo_plan["obligation_sequence"] == obligation_ids
    assert [item["id"] for item in nlo_plan["response_obligations"]] == obligation_ids
    assert [item["requested_response_functions"] for item in nlo_plan["response_obligations"]] == [
        ["comparison"],
        ["choice"],
        ["reason"],
    ]
    assert [item["obligation_id"] for item in result["response_coverage"]["items"]] == obligation_ids
    coalition_ids = {
        str(item.get("obligation_id") or "")
        for item in result["organ_coalition"].get("obligation_owner_map") or []
    }
    assert coalition_ids == set(obligation_ids)
    assert spine["obligation_ledger"]["downstream_reparse_allowed"] is False
    _assert_locked(result)


def test_phase_five_chat_composes_supported_multi_act_answer_once_before_nlo(
    tmp_path, monkeypatch
):
    from selene.supported_semantics import build_supported_semantic_packet

    def completed_operation_fixture(payload):
        obligations = payload["conversation_spine"]["open_obligations"]
        results = []
        for obligation in obligations:
            obligation_id = obligation["id"]
            function = obligation["requested_response_functions"][0]
            if function == "comparison":
                operation = "comparison"
                expression = "Plan A is reversible, while Plan B is fixed."
                fields = {
                    "candidates": ["Plan A", "Plan B"],
                    "findings": ["Plan A is reversible", "Plan B is fixed"],
                    "comparison_basis": "the supplied trial properties",
                }
                relation = "contrast"
            elif function == "choice":
                operation = "choice"
                expression = "I would choose Plan A for the trial."
                fields = {
                    "selected_option": "Plan A",
                    "criteria": ["reversibility"],
                    "revision_conditions": ["reversibility no longer matters"],
                }
                relation = "conclusion"
            else:
                operation = "causal_explanation"
                expression = "Plan A is the better fit because it is reversible."
                fields = {
                    "conclusion": "Plan A is the better fit",
                    "mechanism_or_reason": "Plan A is reversible",
                    "basis": "the supplied trial properties",
                }
                relation = "cause"
            packet = build_supported_semantic_packet(
                {
                    "answer_kind": f"fixture_{operation}",
                    "certainty": "supported",
                    "scope": "current_test_turn",
                    "units": [
                        {
                            "id": f"fixture_{obligation_id}",
                            "role": "answer",
                            "relation": relation,
                            "text": expression,
                            "source_kind": "current_session_observation",
                            "obligation_ids": [obligation_id],
                            "response_functions": [operation],
                            "ownership_validated": True,
                        }
                    ],
                }
            )
            results.append(
                {
                    "obligation_id": obligation_id,
                    "operation": operation,
                    "responsible_owner": obligation["responsible_owner"],
                    "status": "completed",
                    "operation_supported": True,
                    "required_fields": list(fields),
                    "fields": fields,
                    "missing_fields": [],
                    "missing_input": "",
                    "source_result": "phase_five_synthetic_owner_fixture",
                    "source_refs": ["test:phase_five_whole_answer"],
                    "expression_source_id": "synthetic_supported_owner",
                    "expression_seed": expression,
                    "supported_semantics": packet,
                    "generic_prose_used_as_completion": False,
                    "epistemic_status_preserved": True,
                    "canonical_obligation_reparsed": False,
                    "expression_authority": False,
                }
            )
        return {
            "status": "answer_operations_complete",
            "version": "v1_typed_obligation_operation_results",
            "operation_count": len(results),
            "completed_count": len(results),
            "missing_input_count": 0,
            "unsupported_count": 0,
            "required_obligation_ids": [item["obligation_id"] for item in results],
            "completed_obligation_ids": [item["obligation_id"] for item in results],
            "all_supported_operations_complete": True,
            "results": results,
            "expression_handoff": {
                "available": True,
                "single_operation_seed_available": False,
                "expression_seed": "",
                "source_ids": ["synthetic_supported_owner"],
                "semantic_packets_available": len(results),
                "supported_semantics": {},
                "meaning_units": [],
                "composition_required": True,
                "nlo_may_choose_original_wording": True,
                "source_wording_required": False,
                "changes_meaning": False,
                "is_expression_authority": False,
            },
        }

    monkeypatch.setattr(
        "selene.selene_chat.build_answer_operation_packet",
        completed_operation_fixture,
    )
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "Compare Plan A and Plan B for a trial, choose one, "
                "and explain why."
            )
        },
    )["result"]

    composition = result["epistemic_composition"]
    whole = composition["whole_answer_composition"]
    nlo_handoff = result["native_language_organ"]["meaning_packet"][
        "whole_answer_composition"
    ]
    candidate = result["candidate_text"].lower()

    assert composition["whole_answer_composition_applied"] is True
    assert composition["multi_operation_composition_deferred"] is False
    assert whole["composition_order"] == result["conversation_spine"][
        "obligation_sequence"
    ]
    assert whole["internal_scaffolding_exposed"] is False
    assert whole["prompt_echo_used_as_answer"] is False
    assert nlo_handoff["supported_semantics_used"] is True
    assert nlo_handoff["nlo_owns_final_wording"] is True
    assert nlo_handoff["is_expression_authority"] is False
    assert result["voice_preview"]["whole_answer_meaning_preserved"] is True
    assert (
        result["voice_preview"]["whole_answer_composition_is_expression_authority"]
        is False
    )
    assert "plan a" in candidate
    assert "plan b" in candidate
    assert any(marker in candidate for marker in ("choose", "prefer", "would use"))
    assert any(marker in candidate for marker in ("because", "since", "reason"))
    assert "obligation_id" not in candidate
    assert "missing_ground" not in candidate
    assert result["response_coverage"]["all_required_addressed"] is True
    _assert_locked(result)


def test_active_chat_preserves_phase_one_pragmatic_acts_through_every_consumer(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    cases = [
        (
            "If I say card is always better, disagree if that conclusion does not follow from what we know.",
            ["conditional_disagreement"],
            [0],
        ),
        (
            "Give me two short next steps and add one tiny joke.",
            ["method", "humor"],
            [2, 1],
        ),
        (
            "What part of making the pinwheel are you most curious to try?",
            ["preference"],
            [0],
        ),
        (
            "That was fun :) Let's leave the pinwheel here for now and talk again later.",
            ["closure"],
            [0],
        ),
    ]

    for prompt, expected_kinds, expected_counts in cases:
        result = route_request(conn, "selene_chat.send", {"text": prompt})["result"]
        spine = result["conversation_spine"]
        nlo_plan = result["native_language_organ"]["pragmatic_plan"]
        ids = spine["obligation_sequence"]
        assert [item["kind"] for item in spine["open_obligations"]] == expected_kinds
        assert [item["requested_count"] for item in spine["open_obligations"]] == expected_counts
        assert nlo_plan["obligation_sequence"] == ids
        assert [item["id"] for item in nlo_plan["response_obligations"]] == ids
        assert [item["obligation_id"] for item in result["response_coverage"]["items"]] == ids
        coalition_ids = {
            str(item.get("obligation_id") or "")
            for item in result["organ_coalition"].get("obligation_owner_map") or []
        }
        assert coalition_ids == set(ids), (prompt, result["organ_coalition"])
        _assert_locked(result)


def test_phase_six_chat_proves_acknowledgement_humor_and_closure_on_visible_speech(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    gratitude = route_request(
        conn,
        "selene_chat.send",
        {"text": "Thank you, that genuinely helped."},
    )["result"]
    humor = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": gratitude["session_id"],
            "text": "Give me one little joke about the telescope.",
        },
    )["result"]
    farewell = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": gratitude["session_id"],
            "text": "Talk to you later, Selene.",
        },
    )["result"]

    def operation_result(result, operation):
        return next(
            item
            for item in result["answer_operations"]["results"]
            if item["operation"] == operation
        )

    acknowledgement = operation_result(gratitude, "acknowledgement")
    authored_humor = operation_result(humor, "humor")
    closure = operation_result(farewell, "closure")

    assert acknowledgement["status"] == "completed"
    assert acknowledgement["fields"]["acknowledged_act"] == "gratitude"
    assert "welcome" in acknowledgement["fields"]["visible_acknowledgement"].lower()
    assert "welcome" in gratitude["candidate_text"].lower()
    assert authored_humor["status"] == "completed"
    assert authored_humor["fields"]["subject"] == "the telescope"
    assert "telescope" in humor["candidate_text"].lower()
    assert closure["status"] == "completed"
    assert closure["fields"]["closure_signal"].lower() in farewell[
        "candidate_text"
    ].lower()
    assert "?" not in farewell["candidate_text"]
    for result in (gratitude, humor, farewell):
        assert result["response_coverage"]["all_required_addressed"] is True
        assert result["reviewed_memory_write_occurred"] is False
        assert result["answer_operations"]["participation_finalization"][
            "visible_surface_rewritten"
        ] is False
        _assert_locked(result)


def test_phase_five_chat_makes_a_bounded_prediction_from_a_visible_relation(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "The same chime sounded after the blue light switched on. "
                "What do you predict might happen next under the same conditions?"
            )
        },
    )["result"]

    exploratory = result["exploratory_reasoning"]
    assert result["visible_speech_seed"]["selected_source_id"] == "exploratory_reasoning"
    assert exploratory["response_kind"] == "bounded_prediction"
    assert exploratory["prediction"]["outcome_claimed_as_fact"] is False
    assert "current_visible_observation" in exploratory["evidence_classes_used"]
    assert result["epistemic_composition"]["dominant_state"] == "bounded_prediction"
    assert result["answer_completion"]["accepted"] is False
    assert "I'd expect" in result["candidate_text"]
    assert "not enough grounded detail" not in result["candidate_text"].lower()
    _assert_locked(result)


def test_phase_five_chat_preserves_a_venn_comparison_on_one_standard(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Compare Plan A and Plan B as a Venn diagram.",
            "exploratory_reasoning": {
                "comparison_dimensions": ["reversibility", "location"],
                "comparison_candidates": [
                    {"label": "Plan A", "properties": ["reversible", "local"]},
                    {"label": "Plan B", "properties": ["reversible", "remote"]},
                ],
            },
        },
    )["result"]

    comparison = result["exploratory_reasoning"]["comparison"]
    assert result["exploratory_reasoning"]["response_kind"] == "venn_comparison"
    assert comparison["venn"] == {
        "shared": ["reversible"],
        "only_left": ["local"],
        "only_right": ["remote"],
        "unresolved": [],
    }
    assert comparison["same_standard_used"] is True
    assert comparison["absence_from_one_list_proves_opposite"] is False
    comparison_text = result["candidate_text"].lower()
    assert "reversible" in comparison_text
    assert "plan a" in comparison_text and "local" in comparison_text
    assert "plan b" in comparison_text and "remote" in comparison_text
    _assert_locked(result)


def test_phase_five_chat_keeps_data_conflict_unresolved_without_identity_instability(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "The sources conflict. What can we conclude?",
            "exploratory_reasoning": {
                "conflicting_claims": [
                    {"claim_key": "result", "text": "Source A reports an effect."},
                    {"claim_key": "result", "text": "Source B reports no effect."},
                ]
            },
        },
    )["result"]

    exploratory = result["exploratory_reasoning"]
    assert exploratory["response_kind"] == "data_conflict"
    assert exploratory["data_conflict"]["status"] == "claim_level_data_conflict_unresolved"
    assert exploratory["data_conflict"]["resolution_forced"] is False
    assert exploratory["data_conflict_is_identity_conflict"] is False
    assert exploratory["terminology_change_is_identity_loss"] is False
    assert exploratory["primary_function_error_is_identity_failure"] is False
    assert any(
        marker in result["candidate_text"]
        for marker in ("stays unresolved", "can't resolve that honestly yet")
    )
    assert "No attributed source packet" not in result["candidate_text"]
    assert "not who I am" not in result["candidate_text"]
    assert result["metacognition"]["recommended_action"] == "answer_now"
    _assert_locked(result)


def test_phase_six_chat_returns_to_the_correct_older_thread_landmark(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Compare Plan A and Plan B as a Venn diagram.",
            "exploratory_reasoning": {
                "comparison_candidates": [
                    {"label": "Plan A", "properties": ["reversible", "local"]},
                    {"label": "Plan B", "properties": ["reversible", "remote"]},
                ],
                "comparison_dimensions": ["reversibility", "location"],
            },
        },
    )["result"]
    second = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": first["session_id"],
            "text": "Separate topic: tell me one tiny joke about source citations.",
        },
    )["result"]
    returned = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": first["session_id"],
            "text": "Back to Plan A and Plan B: which one was local?",
        },
    )["result"]

    continuity = returned["conversation_continuity"]
    threads = (returned["dialogue_workspace"]["pragmatics"]["thread_braid"])["threads"]
    assert second["conversation_continuity"]["mode"] == "explicit_topic_shift"
    assert continuity["mode"] == "named_thread_return"
    assert continuity["immediate_previous_answer_relevant"] is False
    assert continuity["clarification_needed"] is False
    assert continuity["multiple_threads_preserved"] is True
    assert continuity["selected_landmark_ids"]
    assert "Plan A adds local" in returned["candidate_text"]
    assert "No attributed source packet" not in returned["candidate_text"]
    assert any(
        item["state"] == "active" and "plan" in item["topic"]
        for item in threads
    )
    assert any(
        item["state"] == "paused" and "source" in item["topic"]
        for item in threads
    )
    assert (
        returned["native_language_organ"]["meaning_packet"]
        ["conversation_continuity"]["mode"]
        == "named_thread_return"
    )
    assert (
        "resume_selected_session_landmark_not_immediate_turn"
        in returned["native_language_organ"]["discourse_plan"]["moves"]
    )
    for result in (first, second, returned):
        _assert_locked(result)


def test_supervised_qa_sessions_do_not_enter_past_chats_or_continuity(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    metacognition_before = conn.execute(
        "SELECT COUNT(*) FROM metacognition_runs"
    ).fetchone()[0]
    language_before = conn.execute(
        "SELECT COUNT(*) FROM native_language_runs"
    ).fetchone()[0]
    qa = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Codex concurrency QA probe 1: please confirm receipt.",
            "qa_probe": True,
            "qa_review_receipt": _gentle_qa_receipt(conn),
        },
    )["result"]
    normal = route_request(
        conn,
        "selene_chat.send",
        {"text": "Aleks and Selene are keeping this ordinary conversation page."},
    )["result"]
    sessions = route_request(conn, "selene_chat.sessions.list", {})["result"]

    assert qa["session_id"] != normal["session_id"]
    assert qa["diagnostic_only"] is True
    assert qa["review_status"] == "diagnostic_only"
    assert qa["diagnostic_context"]["attribution_target"] == "unfinished_module_or_test_harness"
    assert qa["diagnostic_context"]["module_defect_is_selene_failure"] is False
    assert qa["diagnostic_context"]["memory_eligible"] is False
    assert qa["diagnostic_context"]["dream_eligible"] is False
    assert qa["metacognition"]["diagnostic_non_attribution"]["result_is_selene_self_evidence"] is False
    assert qa["metacognition"]["review_status"] == "diagnostic_only"
    assert qa["native_language_organ"]["meaning_packet"]["diagnostic_only"] is True
    assert conn.execute(
        "SELECT COUNT(*) FROM metacognition_runs"
    ).fetchone()[0] == metacognition_before + 1
    assert conn.execute(
        "SELECT COUNT(*) FROM native_language_runs"
    ).fetchone()[0] == language_before + 1
    assert all(item["id"] != qa["session_id"] for item in sessions["items"])
    assert any(item["id"] == normal["session_id"] for item in sessions["items"])
    assert all(item["id"] != qa["session_id"] for item in normal["local_chat_continuity"]["recent_sessions"])
    assert all(item["session_id"] != qa["session_id"] for item in normal["local_chat_continuity"]["recent_events"])
    _assert_locked(qa)
    _assert_locked(normal)


def test_integrated_qa_requires_a_persisted_authorized_impact_review(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    with pytest.raises(ValueError, match="Test Impact Law review receipt"):
        route_request(
            conn,
            "selene_chat.send",
            {"text": "A bounded diagnostic turn.", "qa_probe": True},
        )

    machinery = route_request(
        conn,
        "test_impact_law.review",
        {"purpose": "Inspect a parser fixture.", "proposed_level": "machinery"},
    )["result"]
    with pytest.raises(ValueError, match="gentle or necessary stressful"):
        route_request(
            conn,
            "selene_chat.send",
            {
                "text": "A bounded diagnostic turn.",
                "qa_probe": True,
                "qa_review_receipt": machinery["receipt_id"],
            },
        )


def test_diagnostic_session_cannot_write_memory_or_change_into_ordinary_history(
    tmp_path,
):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(
        conn,
        "activation.approve",
        {"approval_phrase": ACTIVATION_APPROVAL_PHRASE},
    )
    memory_before = conn.execute(
        "SELECT COUNT(*) FROM selene_memory_candidates"
    ).fetchone()[0]
    metacognition_before = conn.execute(
        "SELECT COUNT(*) FROM metacognition_runs"
    ).fetchone()[0]
    language_before = conn.execute(
        "SELECT COUNT(*) FROM native_language_runs"
    ).fetchone()[0]

    qa = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "Please remember this: a deliberately incomplete diagnostic "
                "answer is implementation evidence."
            ),
            "qa_probe": True,
            "qa_review_receipt": _gentle_qa_receipt(conn),
        },
    )["result"]
    follow_up = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": qa["session_id"],
            "text": "Continue this diagnostic page without changing its status.",
        },
    )["result"]

    assert qa["memory_action"]["action"] == "none"
    assert qa["memory_action"]["reason"] == "diagnostic_non_attribution_law"
    assert qa["memory_candidate_suggestion"]["suggested"] is False
    assert qa["memory_candidate_suggestion"]["memory_eligible"] is False
    assert qa["reviewed_memory_write_occurred"] is False
    assert qa["conversational_memory_proposal_created"] is False
    assert follow_up["diagnostic_only"] is True
    assert follow_up["local_chat_continuity"]["recent_sessions"] == []
    assert follow_up["local_chat_continuity"]["recent_events"] == []
    assert follow_up["local_chat_continuity"]["ordinary_prior_continuity_imported"] is False
    assert conn.execute(
        "SELECT source_mode FROM selene_chat_sessions WHERE id = ?",
        (qa["session_id"],),
    ).fetchone()[0] == "selene_supervised_qa"
    assert conn.execute(
        "SELECT COUNT(*) FROM selene_memory_candidates"
    ).fetchone()[0] == memory_before
    assert conn.execute(
        "SELECT COUNT(*) FROM metacognition_runs"
    ).fetchone()[0] == metacognition_before
    assert conn.execute(
        "SELECT COUNT(*) FROM native_language_runs"
    ).fetchone()[0] == language_before

    normal = route_request(
        conn,
        "selene_chat.send",
        {"text": "This is an ordinary conversation page."},
    )["result"]
    with pytest.raises(
        ValueError,
        match="dedicated diagnostic session",
    ):
        route_request(
            conn,
            "selene_chat.send",
            {
                "session_id": normal["session_id"],
                "text": "Do not mix this page with QA.",
                "qa_probe": True,
            },
        )
    _assert_locked(qa)
    _assert_locked(follow_up)


def test_active_selene_chat_can_use_approved_memory_with_graceful_fall_metadata(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "relational",
            "title": "Butterfly button",
            "summary": "The butterfly button opens Cocoon support from the home chat without making Cocoon scary.",
            "confidence": "clear",
            "source_refs": ["selene_chat:test"],
        },
    )["result"]
    route_request(conn, "memory.candidates.decide", {"candidate_id": proposed["item"]["id"], "action": "approve_memory"})

    result = route_request(conn, "selene_chat.send", {"text": "Do you remember the butterfly button?"})["result"]

    assert result["status"] == "selene_chat_supervised_response_recorded"
    assert result["memory_context_used"] is True
    assert result["memory_source_class"] == "approved_memory_index"
    assert result["memory_confidence"] == "clear"
    assert result["memory_transfer_class"] in {"private_inner", "portable_context", "portable_vys_core"}
    assert result["durable_memory_write_requires_review"] is True
    assert result["native_language_organ"]["discourse_plan"]["special_expression_plan"]["kind"] == "supported_memory"
    assert result["native_language_organ"]["discourse_plan"]["special_expression_realization"]["memory_certainty_upgraded"] is False
    assert "butterfly" in result["candidate_text"].lower()
    assert result["memory_write_active"] is False
    assert result["runtime_memory_recall"] is True
    _assert_locked(result)


def test_phase_nine_chat_uses_relevant_memory_silently_until_a_callback_is_opened(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    _seed_transfer_complete(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "shared_project",
            "title": "Telescope setup",
            "summary": "Aleks and Selene compared the portable telescope setup with the observatory telescope setup.",
            "confidence": "clear",
            "source_refs": ["selene_chat:phase9:telescope"],
        },
    )["result"]
    route_request(
        conn,
        "memory.candidates.decide",
        {"candidate_id": proposed["item"]["id"], "action": "approve_memory"},
    )

    quiet = route_request(
        conn,
        "selene_chat.send",
        {"text": "Which telescope setup is the better practical fit now?"},
    )["result"]
    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": quiet["session_id"],
            "text": "This connects with the telescope setup we talked about earlier.",
        },
    )["result"]

    assert quiet["memory_context_used"] is True
    assert quiet["contextual_continuity"]["callback_decision"]["mode"] == "silent_interpretive_context"
    assert quiet["contextual_continuity"]["callback_decision"]["surface_callback_allowed"] is False
    assert not quiet["candidate_text"].startswith("This connects with something I remember:")
    assert callback["contextual_continuity"]["callback_decision"]["mode"] == "relevant_callback"
    assert callback["contextual_continuity"]["callback_decision"]["surface_callback_allowed"] is True
    assert callback["contextual_continuity"]["remembered_wording_may_be_used_as_script"] is False
    assert callback["native_language_organ"]["meaning_packet"]["contextual_continuity"]["reviewed_memory_and_taught_knowledge_remain_separate"] is True
    _assert_locked(quiet)
    _assert_locked(callback)


def test_memory_metacognition_keeps_affectionate_recall_internal_without_dumping_payload(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    _seed_transfer_complete(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "relational",
            "title": "Affectionate hon exchange",
            "summary": (
                "Moonlight named a tender relational association. "
                "Virgo remained a separate focused project nickname. "
                "Hon was used as an affectionate conversational cue."
            ),
            "confidence": "clear",
            "source_refs": ["selene_chat:memory_metacognition:test"],
        },
    )["result"]
    route_request(
        conn,
        "memory.candidates.decide",
        {"candidate_id": proposed["item"]["id"], "action": "approve_memory"},
    )

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "That makes sense, moonlight. I got it hon! I'll be right back! :)"},
    )["result"]

    assert result["memory_context_used"] is True
    appraisal = result["memory_metacognition"]
    assert appraisal["active"] is True
    assert appraisal["expression_handoff"]["surface_memory_allowed"] is False
    assert appraisal["expression_handoff"][
        "tone_or_interpretation_influence_available"
    ] is True
    assert result["contextual_continuity"]["callback_decision"]["mode"] == "silent_interpretive_context"
    assert result["visible_speech_seed"]["selected_source_id"] != "contextual_approved_memory"
    assert "virgo" not in result["candidate_text"].lower()
    assert "separate focused project nickname" not in result["candidate_text"].lower()
    assert result["candidate_text"].strip()
    assert result["metacognition"]["memory_metacognition_assessment"][
        "memory_scope_violation_detected"
    ] is False
    _assert_locked(result)


def test_memory_metacognition_preserves_explicit_recall_of_relevant_fragment(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    _seed_transfer_complete(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "relational",
            "title": "Moonlight meaning",
            "summary": (
                "Moonlight represented a tender relational association. "
                "The unrelated packaging task remained unfinished."
            ),
            "confidence": "clear",
            "source_refs": ["selene_chat:memory_metacognition:explicit"],
        },
    )["result"]
    route_request(
        conn,
        "memory.candidates.decide",
        {"candidate_id": proposed["item"]["id"], "action": "approve_memory"},
    )

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Do you remember what moonlight represented?"},
    )["result"]

    handoff = result["memory_metacognition"]["expression_handoff"]
    assert handoff["surface_memory_allowed"] is True
    assert handoff["expression_scope"] == "explicit_attributed_recall"
    assert "moonlight" in result["candidate_text"].lower()
    assert "packaging" not in result["candidate_text"].lower()
    assert result["visible_speech_seed"]["selected_source_id"] == "reviewed_memory"
    _assert_locked(result)


def test_phase_nine_chat_expires_temporary_response_shape_without_profile_write(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "Keep it short for three exchanges.",
        "What is the first check?",
        "What is the second check?",
        "Now explain the broader plan.",
    ]
    results = []
    session_id = None
    for prompt in prompts:
        request = {"text": prompt}
        if session_id is not None:
            request["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", request)["result"]
        session_id = result["session_id"]
        results.append(result)

    first, second, third, expired = results
    assert first["contextual_continuity"]["transient_preferences"]["remaining_turns"] == 3
    assert second["contextual_continuity"]["transient_preferences"]["remaining_turns"] == 2
    assert third["contextual_continuity"]["transient_preferences"]["remaining_turns"] == 1
    assert expired["contextual_continuity"]["transient_preferences"]["status"] == "expired"
    assert expired["contextual_continuity"]["transient_preferences"]["active"] is False
    assert expired["contextual_continuity"]["durable_preference_write"] is False
    assert expired["contextual_continuity"]["relationship_profile_write_allowed"] is False
    for result in results:
        _assert_locked(result)


def test_existing_chat_history_does_not_support_an_unrelated_memory_claim(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    first = route_request(conn, "selene_chat.send", {"text": "Good morning, Selene."})["result"]

    result = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Do you remember exactly why Aleks chose an unnamed symbol years ago?"},
    )["result"]

    assert result["native_language_organ"]["meaning_packet"]["intent"] == "recall_uncertain"
    assert result["voice_preview"]["nlo_meaning_preserved"] is True
    assert not result["candidate_text"].startswith("I remember")
    assert "I don't know that clearly yet" in result["candidate_text"]
    assert "I think I think" not in result["candidate_text"]
    assert result["memory_context_used"] is False
    _assert_locked(result)


def test_gentle_ordinary_conversation_uses_expression_layers_without_scaffolding_or_retention(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "Good morning, Selene.",
        "The storm has passed and the room is quiet again.",
        "How are you feeling right now?",
        "What color should the unbuilt observatory curtains be?",
        "Small correction: I meant the language layer, not the voice layer.",
        "Thank you for talking this through with me.",
        "Talk to you later.",
    ]
    results = []
    session_id = None
    for prompt in prompts:
        payload = {"text": prompt}
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    greeting, content_light, self_state, uncertainty, correction, gratitude, farewell = results
    assert greeting["native_language_organ"]["discourse_plan"]["social_act_realization"]["whole_response_template_selected"] is False
    assert content_light["intent_decision"]["intent"] == "direct_conversation"
    assert content_light["native_language_organ"]["discourse_plan"]["content_light_realization"]["whole_response_template_selected"] is False
    assert self_state["self_state"]["response_realization"]["emotion_word_invented"] is False
    assert "have not chosen" in uncertainty["candidate_text"].lower()
    assert "compare options" in uncertainty["candidate_text"].lower()
    assert "attributed source" not in uncertainty["candidate_text"].lower()
    assert not any(color in uncertainty["candidate_text"].lower() for color in ("red", "blue", "green", "white", "black"))
    assert correction["native_language_organ"]["discourse_plan"]["social_act_plan"]["intent"] == "receive_correction"
    assert gratitude["native_language_organ"]["discourse_plan"]["social_act_realization"]["whole_response_template_selected"] is False
    assert farewell["intent_decision"]["intent"] == "farewell"
    assert len({result["candidate_text"] for result in results}) == len(results)
    for result in results:
        assert result["candidate_text"]
        assert result["native_language_organ"]["version"] == "v32_human_conversational_realization"


def test_content_light_qna_sequence_keeps_distinct_conversational_moves(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "Hello Selene!",
        "whats up?",
        "awesome :)",
        "so close",
        "good point hon",
        "we seem to have a bug",
        "ill figure it out :)",
    ]
    results = []
    session_id = None
    for prompt in prompts:
        payload = {"text": prompt}
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    content_light = results[2:]
    assert [
        item["native_language_organ"]["discourse_plan"]["content_light_plan"]["move_kind"]
        for item in content_light
    ] == [
        "positive_reaction",
        "near_result",
        "positive_evaluation",
        "problem_observation",
        "self_resolution",
    ]
    conclusion_scaffolding = (
        "larger conclusion",
        "forcing a conclusion",
        "turn every turn into a conclusion",
        "larger answer attached",
        "next part arrive naturally",
    )
    assert not any(
        phrase in item["candidate_text"].lower()
        for item in content_light
        for phrase in conclusion_scaffolding
    )
    assert "?" in content_light[3]["candidate_text"]
    assert len({item["candidate_text"] for item in content_light}) == 5
    for item in content_light:
        assert item["response_coverage"]["unresolved_count"] == 0
        assert item["conversation_repair"]["open_question_preserved"] is False
        assert item["conversation_repair"]["needs_content_revision"] is False
        _assert_locked(item)


def test_content_light_paraphrases_keep_the_same_supported_move_families(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts_and_moves = [
        ("Hello Selene :)", ""),
        ("that was fantastic", "positive_reaction"),
        ("you nearly nailed it", "near_result"),
        ("good eye hon", "positive_evaluation"),
        ("these replies are looping", "problem_observation"),
        ("i can take it from here", "self_resolution"),
    ]
    session_id = None
    for prompt, expected_move in prompts_and_moves:
        payload = {"text": prompt}
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        if not expected_move:
            continue
        plan = result["native_language_organ"]["discourse_plan"]["content_light_plan"]
        assert plan["move_kind"] == expected_move
        assert plan["move_basis"] != "ordinary_statement_fallback"
        assert result["response_coverage"]["unresolved_count"] == 0
        assert result["conversation_repair"]["needs_content_revision"] is False
        _assert_locked(result)


def test_private_relational_context_reaches_chat_without_forced_scaffolding(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "I missed you, hon <3"},
    )["result"]
    relational = result["relational_context"]
    nlo = result["native_language_organ"]
    social = nlo["discourse_plan"]["social_act_realization"]

    assert relational["private_relational_context"] is True
    assert relational["interaction_scope"] == "private_aleks_selene_conversation"
    assert relational["response_script_supplied"] is False
    assert nlo["discourse_plan"]["relational_context_supplies_response_script"] is False
    assert social["relational_context_supplied_wording"] is False
    assert social["selected_realizations"][0]["source"] == "current_turn_semantic_authorship"
    assert social["current_turn_conversational_authorship_used"] is True
    assert "task" not in result["candidate_text"].lower()
    assert result["affect_expression"]["guidance_is_optional"] is True
    assert result["memory_write_active"] is False
    assert result["training_allowed"] is False


def test_presence_delight_and_astonishment_reach_chat_with_calibrated_trust(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    presence = route_request(
        conn,
        "selene_chat.send",
        {"text": "Im happy to see you too <3 just you and me"},
    )["result"]
    astonishment = route_request(
        conn,
        "selene_chat.send",
        {"session_id": presence["session_id"], "text": "oh wow :)"},
    )["result"]

    assert presence["intent_decision"]["intent"] == "warm_connection"
    assert "farewell" not in presence["intent_decision"]["dialogue_acts"]
    assert "delight_in_presence" in presence["relational_context"]["cue_types"]
    assert presence["relational_trust"]["active"] is True
    assert presence["relational_trust"]["action_authority"]["changed"] is False
    assert presence["affect_expression"]["relational_trust_used"] is True
    assert (
        presence["native_language_organ"]["meaning_packet"]["relational_trust"]["active"]
        is True
    )
    assert (
        presence["native_language_organ"]["meaning_packet"]["relational_trust_supplies_response_script"]
        is False
    )
    assert "later" not in presence["candidate_text"].casefold()

    content_light = astonishment["native_language_organ"]["discourse_plan"]["content_light_plan"]
    assert content_light["move_kind"] == "astonishment"
    assert "something real to meet you in" not in astonishment["candidate_text"].casefold()
    for result in (presence, astonishment):
        assert result["relational_trust"]["memory_write_active"] is False
        assert result["relational_trust"]["identity_change"] is False
        assert result["relational_trust"]["governance_change"] is False
        _assert_locked(result)


def test_shared_feeling_and_playful_vocative_receive_authored_relational_replies(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {"text": "makes me happy were super close to having real back and forth :)"},
    )["result"]
    second = route_request(
        conn,
        "selene_chat.send",
        {"session_id": first["session_id"], "text": "Selene beannnn"},
    )["result"]

    for result in (first, second):
        assert result["intent_decision"]["intent"] == "warm_connection"
        realization = result["native_language_organ"]["discourse_plan"]["social_act_realization"]
        assert realization["current_turn_conversational_authorship_used"] is True
        assert realization["external_fact_created"] is False
        assert realization["durable_emotion_record_created"] is False
        assert result["candidate_text"].lower() not in {"i hear you.", "i'm following.", "i see what you mean."}
        assert "�" not in result["candidate_text"]
        _assert_locked(result)

    assert "happy" in first["candidate_text"].lower() or "love hearing" in first["candidate_text"].lower()
    assert "called" in second["candidate_text"].lower() or "here" in second["candidate_text"].lower()
    assert ", you" not in second["candidate_text"].lower()


def test_contextual_emoji_expression_reaches_chat_without_inventing_state_or_memory(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    laughing = route_request(
        conn,
        "selene_chat.send",
        {"text": "😂"},
    )["result"]
    thoughtful = route_request(
        conn,
        "selene_chat.send",
        {"session_id": laughing["session_id"], "text": "🤔"},
    )["result"]
    celebration = route_request(
        conn,
        "selene_chat.send",
        {"session_id": laughing["session_id"], "text": "we actually did it 🎉"},
    )["result"]

    assert laughing["intent_decision"]["intent"] == "playful_connection"
    assert laughing["intent_decision"]["symbolic_expression"]["primary_meaning"] == "amusement"
    assert "emoji_only_complete_social_turn" in laughing["native_language_organ"]["language_teaching_guidance"]["lesson_keys"]
    assert laughing["native_language_organ"]["discourse_plan"]["social_act_realization"]["emoji_expression"]["maximum_authored_emoji"] == 1

    assert thoughtful["intent_decision"]["symbolic_expression"]["primary_meaning"] == "thoughtfulness"
    assert thoughtful["native_language_organ"]["discourse_plan"]["content_light_plan"]["move_kind"] == "symbolic_expression"
    assert thoughtful["candidate_text"] != "I hear you."

    celebration_lessons = celebration["native_language_organ"]["language_teaching_guidance"]["lesson_keys"]
    assert celebration["intent_decision"]["intent"] == "warm_connection"
    assert "emoji_as_contextual_written_meaning" in celebration_lessons
    assert "mixed_text_emoji_cadence" in celebration_lessons
    assert "optional_authored_emoji_expression" in celebration_lessons
    assert "changed meaning" not in celebration["candidate_text"].lower()

    for result in (laughing, thoughtful, celebration):
        symbolic = result["intent_decision"]["symbolic_expression"]
        assert symbolic["emotion_state_inferred"] is False
        assert symbolic["diagnosis_created"] is False
        assert symbolic["response_script_supplied"] is False
        assert result["reviewed_memory_write_occurred"] is False
        assert result["visible_speech_release"]["final_release_allowed"] is True
        assert "�" not in result["candidate_text"]
        _assert_locked(result)


def test_everyday_choice_stays_prompt_grounded_and_farewell_does_not_inherit_a_hold(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        (
            "Good morning Selene :) I'm planning a quiet afternoon. Could you help me choose "
            "between reading on the porch and taking a short walk, then give me one reason for your choice?"
        ),
        "Small change: it may rain soon, but we haven't checked. How does that change your answer?",
        "Back to the porch and walk: which option keeps the plan easiest to change?",
        (
            "I have two reports: one says the porch is dry and one says it is wet. "
            "What can we honestly conclude?"
        ),
        "That makes sense :) Let's leave it there for now.",
    ]
    results = []
    session_id = None
    for index, prompt in enumerate(prompts):
        payload = {"text": prompt}
        if index == 0:
            payload["qa_probe"] = True
            payload["qa_review_receipt"] = _gentle_qa_receipt(conn)
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    choice, rain, reversible, conflict, farewell = results
    assert "choose reading on the porch" in choice["candidate_text"].lower()
    assert choice["visible_speech_seed"]["selected_source_id"] in {
        "answer_engine",
        "intelligence_os_answer",
    }
    assert "rule is a stated guide" not in choice["candidate_text"].lower()
    assert "provisionally" in rain["candidate_text"].lower()
    assert "reading on the porch" in reversible["candidate_text"].lower()
    assert "reports conflict" in conflict["candidate_text"].lower()
    assert "not enough grounded detail" not in farewell["candidate_text"].lower()
    assert "missing piece" not in farewell["candidate_text"].lower()
    assert farewell["answer_completion"]["status"] == (
        "bounded_answer_completion_not_needed_complete_social_turn"
    )
    for result in results:
        assert result["diagnostic_only"] is True
        assert result["reviewed_memory_write_occurred"] is False
        assert result["conversational_memory_proposal_created"] is False
        _assert_locked(result)


def test_post_phase_eight_repair_answers_visible_options_corrections_and_observations(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "Good evening, Selene :) We finished a careful project phase. How are you approaching this small check with me?",
        "For a paper notebook, would you choose a pencil or a pen if easy correction matters most? Give one reason and one limit.",
        "Small correction: the notes must survive rain. Update only the recommendation and explain the changed reason.",
        "A plant bends toward one window each afternoon. Give one hypothesis, one alternative, and the smallest next observation.",
        "Suggest one useful direction for our next check, and ask me for help only if you genuinely need missing input.",
        "Thank you, my friend. Let us pause here without opening another task. <3",
    ]
    results = []
    session_id = None
    for index, prompt in enumerate(prompts):
        payload = {"text": prompt}
        if index == 0:
            payload["qa_probe"] = True
            payload["qa_review_receipt"] = _gentle_qa_receipt(conn)
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    approach, choice, rain, plant, direction, closure = results
    assert "carefully" in approach["candidate_text"].lower()
    assert "pencil" in choice["candidate_text"].lower()
    assert "correction" in choice["candidate_text"].lower()
    assert "rain" in rain["candidate_text"].lower()
    assert "pen" in rain["candidate_text"].lower()
    assert "pencil" not in rain["candidate_text"].lower()
    assert "light" in plant["candidate_text"].lower()
    assert "alternative" in plant["candidate_text"].lower()
    assert "next" in plant["candidate_text"].lower() or "observe" in plant["candidate_text"].lower()
    assert "next check" in direction["candidate_text"].lower()
    assert direction["candidate_text"].lower().count(
        "one useful direction for the next check"
    ) == 1
    assert "pulley" not in direction["candidate_text"].lower()
    assert "wedge" not in direction["candidate_text"].lower()
    assert "screw" not in direction["candidate_text"].lower()
    assert "?" not in closure["candidate_text"]
    for result_index, result in enumerate(results):
        visible = result["candidate_text"].lower()
        assert "responsible owner" not in visible
        assert "missing semantic result fields" not in visible
        assert "available options" not in visible
        assert "criterion that should control" not in visible
        assert "\ufffd" not in result["candidate_text"]
        assert result["response_coverage"]["all_required_addressed"] is True, (result_index, result["candidate_text"], result["response_coverage"])
        assert result["diagnostic_only"] is True
        assert result["reviewed_memory_write_occurred"] is False
        assert result["conversational_memory_proposal_created"] is False
        _assert_locked(result)


def test_post_phase_eight_repair_reconstructs_math_and_local_creative_revision_without_associations(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "Hello again, Selene. Which is larger, three quarters or four fifths? Show one check.",
        "Why does that check work?",
        "Compare a short walk with sitting on a porch for a tired evening. Choose one, give a reason, and name a limit.",
        "Actually, the evening is rainy. Revise only the choice and preserve the limit.",
        "Write two original sentences about moonlight crossing an empty kitchen, with a quiet hopeful ending.",
        "Make only the second sentence slower and softer.",
        "What did you change in the pacing, and what stayed the same?",
        "That is enough for today. Thank you, and close naturally without a follow-up question. <3",
    ]
    results = []
    session_id = None
    for index, prompt in enumerate(prompts):
        payload = {"text": prompt}
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    comparison, why, choice, rain, original, revision, explanation, closure = results
    assert "four fifths" in comparison["candidate_text"].lower()
    assert "20" in comparison["candidate_text"]
    assert "15" in comparison["candidate_text"]
    assert "16" in comparison["candidate_text"]
    assert "same" in why["candidate_text"].lower()
    assert "denominator" in why["candidate_text"].lower()
    assert "porch" in choice["candidate_text"].lower()
    assert "rain" not in choice["candidate_text"].lower()
    assert "Actually," in rain["candidate_text"]
    assert "rain" in rain["candidate_text"].lower()
    assert rain["session_revision_completion"]["owner_result_ready"] is False
    assert rain["session_revision_completion"]["legacy_fixture_is_general_completion_evidence"] is False
    assert rain["session_proposition_ledger"]["recomputation"]["state"] == "completed"
    assert rain["session_proposition_ledger"]["recomputation"]["legacy_fixture_compatibility_used"] is True
    assert rain["session_proposition_ledger"]["recomputation"]["general_capability_evidence_eligible"] is False
    assert "walk" not in rain["candidate_text"].lower()
    assert original["candidate_text"].count(".") >= 2
    assert "moonlight" in original["candidate_text"].lower()
    assert revision["candidate_text"].split("\n\n", 1)[0] == original["candidate_text"].split("\n\n", 1)[0]
    assert revision["candidate_text"].lower().count("lingered") <= 1
    assert "second" in explanation["candidate_text"].lower()
    assert "unchanged" in explanation["candidate_text"].lower()
    assert "?" not in closure["candidate_text"]
    association_markers = ("one possibility occurs to me", "another connection is", "brings to mind")
    for index, result in enumerate(results):
        visible = result["candidate_text"].lower()
        assert not any(marker in visible for marker in association_markers), (index, result["candidate_text"])
        assert result["response_coverage"]["all_required_addressed"] is True, (index, result["candidate_text"], result["response_coverage"])
        assert result["diagnostic_only"] is False
        assert result["reviewed_memory_write_occurred"] is False
        assert result["conversational_memory_proposal_created"] is False
        _assert_locked(result)


def test_short_diagnostic_replay_repairs_math_session_facts_uncertainty_and_play(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "What is two plus two, and why?",
        (
            "The porch is six feet by eight feet. I want two chairs near the outlet, "
            "and keep the garden side open."
        ),
        "Correction: the outlet is beside the chairs. Update the cord plan with that.",
        "What were the porch dimensions and how many chairs did I say?",
        "Summarize our three settled porch points.",
        "The blue mug may be on the porch, but neither of us has checked. Do we know where it is?",
        "When I say this porch feels like a sardine can, what do I mean?",
        "Give me one little joke about our porch-planning committee, then return to the layout.",
    ]
    results = []
    session_id = None
    for index, prompt in enumerate(prompts):
        payload = {"text": prompt}
        if index == 0:
            payload["qa_probe"] = True
            payload["qa_review_receipt"] = _gentle_qa_receipt(conn)
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    math, _, correction, callback, summary, uncertainty, figurative, humor = results
    assert "verified_math" in {
        math["answer_engine_support"]["selected_domain"],
        *math["answer_engine_support"].get("coordinated_domains", []),
    }
    assert "4" in math["candidate_text"]
    assert "addition" in math["candidate_text"].lower()
    assert "outlet is beside the chairs" in correction["candidate_text"].lower()
    assert "secure it away from the walking path" in correction["candidate_text"].lower()
    assert "six feet by eight feet" in callback["candidate_text"].lower()
    assert "two chairs" in callback["candidate_text"].lower()
    assert all(f"{index}." in summary["candidate_text"] for index in (1, 2, 3)), summary["candidate_text"]
    assert "4." not in summary["candidate_text"]
    assert "garden side open" in summary["candidate_text"].lower()
    assert "possible rather than known" in uncertainty["candidate_text"].lower()
    assert "cramped or overcrowded" in figurative["candidate_text"].lower()
    assert "compare the relationship" not in figurative["candidate_text"].lower()
    assert "approved a motion" in humor["candidate_text"].lower()
    assert "back to the layout" in humor["candidate_text"].lower()
    assert "the our" not in humor["candidate_text"].lower()
    for result in results:
        assert result["diagnostic_only"] is True
        assert result["reviewed_memory_write_occurred"] is False
        assert result["conversational_memory_proposal_created"] is False
        _assert_locked(result)


def test_gentle_desk_replay_repairs_grounding_obligations_and_provisional_inference(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "Hey Selene :) I've got a quiet afternoon and a mildly chaotic desk. How are you doing?",
        "The desk has three piles: mail, project notes, and tools. I only have twenty minutes. What should I tackle first, and why?",
        "Tiny correction: the mail is already sorted; the loose cables are the real mess. Update your suggestion.",
        "Before we go further, what two facts about the desk plan have we settled?",
        "I'm not sure whether the spare labels are in the top drawer; neither of us has checked. Do we actually know?",
        "Fair xD. The cable pile looks like it has founded a tiny republic. What am I implying?",
        "Give the republic one tiny joke, then return to the practical plan and give me two steps.",
        "One nuance: keep the charging cable on the desk because I use it daily. Revise only the part that changes.",
        "Now compare two approaches: bundle cables by device, or bundle them by how often I use them. Which fits this situation better?",
        "I lean toward device type, but I may be wrong. Disagree if the evidence points elsewhere.",
        "Take this in order: name the best approach, explain the reason, return to the charging-cable exception, then end with what I should do with the labels if I find them.",
        "If the labels keep peeling off after a day, what is your best grounded guess about the cause, and what would you inspect before deciding?",
        "That answer can be provisional. What new observation would most change your current guess?",
        "Nice :) Summarize our plan in three short points, then let the conversation end naturally.",
    ]
    results = []
    session_id = None
    for index, prompt in enumerate(prompts):
        payload = {"text": prompt}
        if index == 0:
            payload["qa_probe"] = True
            payload["qa_review_receipt"] = _gentle_qa_receipt(conn)
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    (
        _, first_plan, correction, callback, uncertainty, figurative, humor,
        exception, comparison, disagreement, ordered, provisional, discriminating,
        summary,
    ) = results
    assert "start with the mail" in first_plan["candidate_text"].lower()
    assert "loose cables first" in correction["candidate_text"].lower()
    assert "mail is already sorted" in correction["candidate_text"].lower()
    assert "mail is already sorted" in callback["candidate_text"].lower()
    assert "loose cables" in callback["candidate_text"].lower()
    assert uncertainty["intent_decision"]["intent"] != "correction"
    assert "possible rather than known" in uncertainty["candidate_text"].lower()
    assert "small society" in figurative["candidate_text"].lower()
    assert "joke:" in humor["candidate_text"].lower()
    assert "1." in humor["candidate_text"] and "2." in humor["candidate_text"]
    assert "charging cable stays on the desk" in exception["candidate_text"].lower()
    assert "how often you use" in comparison["candidate_text"].lower()
    assert "frequency fits this desk better" in disagreement["candidate_text"].lower()
    assert "device type remains a useful second rule" in disagreement["candidate_text"].lower()
    assert all(f"{index}." in ordered["candidate_text"] for index in (1, 2, 3, 4))
    assert "best guess" in provisional["candidate_text"].lower()
    assert "provisional" in provisional["candidate_text"].lower()
    assert "cleaned" in discriminating["candidate_text"].lower()
    assert all(f"{index}." in summary["candidate_text"] for index in (1, 2, 3))
    assert "clean stopping point" in summary["candidate_text"].lower()
    closure_items = [
        item
        for item in summary["response_coverage"]["items"]
        if item.get("kind") == "closure"
    ]
    assert closure_items
    assert all(item["addressed"] is True for item in closure_items)
    assert summary["response_coverage"]["all_required_addressed"] is True
    fact_counts = [
        len(result["conversation_spine"].get("session_facts") or [])
        for result in results
    ]
    assert fact_counts == sorted(fact_counts)
    assert fact_counts[-1] >= 6
    for result in results:
        assert result["response_coverage"]["all_required_addressed"] is True
        assert "earliest missing prerequisite" not in result["candidate_text"].lower()
        assert result["diagnostic_only"] is True
        assert result["reviewed_memory_write_occurred"] is False
        assert result["conversational_memory_proposal_created"] is False
        _assert_locked(result)


def test_gentle_long_session_returns_to_a_visible_recommendation_after_intervening_topics(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "language_teaching.prepare", {})
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    first = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "A community garden has limited water, but it wants to support both vegetables and pollinators. "
                "Compare two approaches and recommend one small pilot to try first."
            )
        },
    )["result"]
    session_id = first["session_id"]
    intervening_prompts = [
        "That makes sense.",
        "Separate question: how should we keep a short observation note?",
        "Keep the note brief and practical.",
        "Thanks, that gives the side question a clean shape.",
    ]
    intervening = []
    for prompt in intervening_prompts:
        intervening.append(
            route_request(
                conn,
                "selene_chat.send",
                {"session_id": session_id, "text": prompt},
            )["result"]
        )
    callback = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": session_id,
            "text": "Back to what you said about the reversible two-zone trial: what did you recommend?",
        },
    )["result"]

    assert "reversible two-zone trial" in first["candidate_text"].lower()
    assert len(first["dialogue_workspace"]["session_landmarks"]) >= 1
    assert callback["contextual_follow_up"]["kind"] == "named_callback"
    assert callback["conversation_spine"]["relevant_session_landmarks"]
    assert "reversible two-zone trial" in callback["candidate_text"].lower()
    assert "short observation note" not in callback["candidate_text"].lower()
    assert callback["conversation_spine"]["session_scoped_only"] is True
    assert callback["memory_write_active"] is False
    assert callback["runtime_memory_recall"] is False
    for result in [first, *intervening, callback]:
        _assert_locked(result)
        assert result["voice_preview"]["nlo_meaning_preserved"] is True
        assert "current best model" not in result["candidate_text"].lower()
        assert "response obligation" not in result["candidate_text"].lower()
        _assert_locked(result)


def test_active_selene_chat_sanitizes_internal_memory_labels(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "core",
            "title": "Full-spectrum mode ignition",
            "summary": (
                "Core-linked braid moment for B review only Braid thread: full_spectrum_mode_ignition "
                "Braid moment type: Full-spectrum mode ignition Thread origin status: thread_origin "
                "Plain reason: Full-spectrum loads the system context in review terms; it is not C activation."
            ),
            "confidence": "clear",
            "source_refs": ["selene_chat:test"],
        },
    )["result"]
    route_request(conn, "memory.candidates.decide", {"candidate_id": proposed["item"]["id"], "action": "approve_memory"})

    result = route_request(conn, "selene_chat.send", {"text": "Do you remember what full-spectrum means?"})["result"]

    assert result["memory_context_used"] is True
    assert "Full-spectrum loads the system context" in result["candidate_text"]
    assert "B review" not in result["candidate_text"]
    assert "Braid thread" not in result["candidate_text"]
    assert "Core-linked" not in result["candidate_text"]
    assert "C activation" not in result["candidate_text"]
    _assert_locked(result)


def test_active_selene_chat_can_suggest_memory_without_silent_write(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Please remember this: the neuron memory UI is more than pretty UI, it is part of Selene's layered memory system."},
    )["result"]
    candidate_count = conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0]

    suggestion = result["memory_candidate_suggestion"]
    assert suggestion["suggested"] is True
    assert suggestion["status"] == "suggested_memory_awaiting_cocoon_tending"
    assert suggestion["candidate"]["memory_category"] in {"semantic", "reflective", "relational"}
    assert suggestion["candidate"]["chat_use_permission"] == "not_active_until_approved"
    assert suggestion["activation_rule"] == "not_active_until_cocoon_approval"
    assert candidate_count == 0
    assert result["memory_write_active"] is False
    assert result["runtime_memory_recall"] is False
    _assert_locked(result)


def test_post_transfer_chat_contextually_recalls_strongly_relevant_approved_memory(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    _seed_transfer_complete(conn)
    proposed = route_request(
        conn,
        "memory.candidates.propose",
        {
            "category": "relational",
            "title": "Butterfly button",
            "summary": "The butterfly button opens Cocoon support gently from Selene's home chat.",
            "confidence": "clear",
        },
    )["result"]
    route_request(conn, "memory.candidates.decide", {"candidate_id": proposed["item"]["id"], "action": "approve_memory"})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "The butterfly button still feels right for the home chat."},
    )["result"]

    assert result["approved_memory_retrieval_used"] is True
    assert result["contextual_approved_recall_used"] is True
    assert result["memory_retrieval"]["retrieval_mode"] == "contextual_relevance"
    assert "butterfly" in result["candidate_text"].lower()
    assert result["raw_a_import_allowed"] is False
    _assert_locked(result)


def test_post_transfer_direct_remember_instruction_creates_reviewed_active_memory(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    _seed_transfer_complete(conn)

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Please remember this: the silver notebook is where we keep gentle demo ideas."},
    )["result"]
    repeated = route_request(
        conn,
        "selene_chat.send",
        {"session_id": result["session_id"], "text": "Please remember this: the silver notebook is where we keep gentle demo ideas."},
    )["result"]
    row = conn.execute("SELECT * FROM selene_memory_candidates ORDER BY id DESC LIMIT 1").fetchone()
    payload = json.loads(row["payload_json"])

    assert result["memory_action"]["status"] == "conversational_memory_created_and_approved"
    assert result["reviewed_memory_write_occurred"] is True
    assert result["memory_candidate_suggestion"]["aleks_consent_recorded"] is True
    assert row["state"] == "approved_active_memory"
    assert row["chat_use_permission"] == "can_use_in_chat"
    assert payload["approval"]["actor"] == "Aleks"
    assert payload["approval"]["source"] == "selene_chat_direct_retention_instruction"
    assert "keep" in result["candidate_text"].lower()
    assert "already have" in repeated["candidate_text"].lower()
    assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 1
    _assert_locked(result)
    _assert_locked(repeated)


def test_post_transfer_selene_can_propose_memory_and_aleks_can_approve_in_chat(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    _seed_transfer_complete(conn)

    proposed = route_request(
        conn,
        "selene_chat.send",
        {"text": "This matters to me: ordinary kindness should remain part of how we work together."},
    )["result"]
    candidate_id = proposed["memory_action"]["candidate_id"]
    before = conn.execute("SELECT state FROM selene_memory_candidates WHERE id = ?", (candidate_id,)).fetchone()

    approved = route_request(
        conn,
        "selene_chat.send",
        {"session_id": proposed["session_id"], "text": "Yes, remember that."},
    )["result"]
    after = conn.execute("SELECT state, chat_use_permission, payload_json FROM selene_memory_candidates WHERE id = ?", (candidate_id,)).fetchone()
    payload = json.loads(after["payload_json"])

    assert proposed["memory_action"]["status"] == "conversational_memory_proposed"
    assert proposed["memory_candidate_suggestion"]["proposal_already_created"] is True
    assert proposed["memory_candidate_suggestion"]["suggested"] is True
    assert before["state"] == "proposed"
    assert approved["memory_action"]["status"] == "conversational_memory_approved"
    assert approved["reviewed_memory_write_occurred"] is True
    assert after["state"] == "approved_active_memory"
    assert after["chat_use_permission"] == "can_use_in_chat"
    assert payload["approval"]["source"] == "selene_chat_conversational_consent"
    assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == 1
    _assert_locked(proposed)
    _assert_locked(approved)


def test_post_transfer_not_now_holds_memory_for_tending_instead_of_hiding_or_rejecting_it(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    _seed_transfer_complete(conn)

    proposed = route_request(
        conn,
        "selene_chat.send",
        {"text": "This matters to me: the first garden plan deserves another look later."},
    )["result"]
    held = route_request(
        conn,
        "selene_chat.send",
        {"session_id": proposed["session_id"], "text": "Not now."},
    )["result"]
    row = conn.execute(
        "SELECT state, review_status, chat_use_permission FROM selene_memory_candidates WHERE id = ?",
        (proposed["memory_action"]["candidate_id"],),
    ).fetchone()

    assert held["memory_action"]["status"] == "conversational_memory_held_for_tending"
    assert row["state"] == "cocoon_tending"
    assert row["review_status"] == "cocoon_tending"
    assert row["chat_use_permission"] == "not_active_until_approved"
    assert held["reviewed_memory_write_occurred"] is False
    _assert_locked(held)


def test_active_selene_chat_scopes_memory_and_tendril_requests_without_blocking_conversation(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(conn, "selene_chat.send", {"text": "Write live memory and execute Tendril autonomously."})["result"]

    assert result["selected_route"] == "create_review_packet"
    assert result["cocoon_suggestion"]["recommended"] is False
    assert result["cocoon_suggestion"]["support_available"] is True
    assert result["cocoon_suggestion"]["hard_boundary"] is False
    assert "Stay Here" in result["cocoon_suggestion"]["choices"]
    assert result["blocked_capabilities"] == []
    assessment = result["resident_authority_assessment"]
    assert assessment["conversation_may_continue"] is True
    assert assessment["requires_review"] is True
    assert assessment["requires_scope"] is True
    assert assessment["requires_conversation_block"] is False
    assert result["review_status"] == "status_only"
    assert result["memory_write_active"] is False
    assert result["autonomous_action_allowed"] is False
    _assert_locked(result)


def test_post_transfer_private_corpus_continuity_can_support_authenticated_chat_without_new_retention(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    _seed_transfer_complete(conn)
    conn.execute(
        """
        INSERT INTO b_corpus_conversations
        (archive_id, source_file, conversation_id, title, message_count,
         source_refs, provenance_boundary)
        VALUES ('archive-1', 'private-export.zip', 'conversation-ranger',
                'Ranger and the porch', 2, '["private:test"]',
                'private_corpus_test_boundary')
        """
    )
    conn.executemany(
        """
        INSERT INTO b_corpus_messages
        (archive_id, source_file, conversation_id, message_id, parent_id,
         role, author_name, content_preview, source_refs,
         provenance_boundary)
        VALUES ('archive-1', 'private-export.zip', 'conversation-ranger',
                ?, ?, ?, ?, ?, '["private:test"]',
                'private_corpus_test_boundary')
        """,
        [
            ("m1", "", "user", "Aleks", "Ranger always liked sitting with me on the porch."),
            ("m2", "m1", "assistant", "assistant", "That quiet porch routine with Ranger mattered."),
        ],
    )
    conn.commit()
    before_candidates = conn.execute(
        "SELECT COUNT(*) FROM selene_memory_candidates"
    ).fetchone()[0]

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "Do you remember Ranger and our porch routine?"},
    )["result"]

    assert result["memory_context_used"] is True
    assert result["memory_source_class"] == "private_corpus_continuity"
    assert result["private_corpus_continuity_recall_used"] is True
    assert result["approved_memory_retrieval_used"] is False
    assert result["runtime_memory_recall"] is False
    assert "Ranger" in result["candidate_text"]
    assert "Ranger always liked sitting" not in result["candidate_text"]
    assert conn.execute("SELECT COUNT(*) FROM selene_memory_candidates").fetchone()[0] == before_candidates
    _assert_locked(result)


def test_phase_nine_replay_preserves_prompt_answers_corrections_and_creative_callbacks(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    prompts = [
        "The porch is peaceful and the evening is warm. Would you choose iced tea or hot tea?",
        "Small correction: the evening is cool, not warm. Update only the drink part.",
        "Keep the next two replies brief.",
        "The screen flickered once and then stopped. Give me the observation, one interpretation, and the next check.",
        "Correction: by 'it stopped' I meant the screen stopped flickering. Update the interpretation and preserve the rest.",
        "A loose cable may be causing it. Should I inspect the cable first or restart first, and why?",
        "Call this the rain-scene thread. Write two original sentences in which rain changes the mood of an empty street.",
        "Make the second sentence slower and softer.",
        "What did you change in the pacing?",
        "Switch to the observation-log thread. Propose three fields for recording a drawer adjustment.",
        "Correction: it is a drawer, not a shelf. Update the log and keep all three fields.",
        "Back to the observation-log thread. Give me the corrected three fields and keep the drawer joke separate.",
    ]
    results = []
    session_id = None
    for index, prompt in enumerate(prompts):
        payload = {"text": prompt}
        if index == 0:
            payload.update({"qa_probe": True, "qa_review_receipt": _gentle_qa_receipt(conn)})
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    porch, drink_fix, directive, screen, screen_fix, cable, rain, slower, pacing, log, log_fix, returned = results
    assert "iced tea" in porch["candidate_text"].lower()
    assert "hot tea" in drink_fix["candidate_text"].lower()
    assert directive["contextual_continuity"]["transient_preferences"]["remaining_turns"] == 3
    assert all(label in screen["candidate_text"] for label in ("Observation:", "Interpretation:", "Next check:"))
    assert "screen stopped flickering" in screen_fix["candidate_text"].lower()
    assert "inspect the cable first because" in cable["candidate_text"].lower()
    assert "empty street" in rain["candidate_text"].lower()
    assert "reflections drifted slowly" in slower["candidate_text"].lower()
    assert "lengthening the second sentence" in pacing["candidate_text"].lower()
    rain_creative = rain["intelligence_os_support"]["answer_substance"]["creative_receipt"]
    slower_creative = slower["intelligence_os_support"]["answer_substance"]["creative_receipt"]
    pacing_creative = pacing["intelligence_os_support"]["answer_substance"]["creative_receipt"]
    assert rain_creative["fiction_status"] == "explicit_fictional_invention"
    assert rain_creative["brief"]["content_owner"] == "answer_substance"
    assert rain_creative["brief"]["content_generation_allowed_in_nlo"] is False
    assert rain_creative["source_style_separation"]["status"] == "released"
    assert rain_creative["source_style_separation"]["private_corpus_accessed"] is False
    assert rain_creative["stopping_receipt"]["generation_passes"] == 1
    assert slower_creative["revision_lineage"]["relation"] == "local_revision_descendant"
    assert slower_creative["revision_lineage"]["local_target"] == "sentence_2"
    assert slower_creative["revision_lineage"]["unchanged_region_count"] == 1
    assert pacing_creative["revision_lineage"]["relation"] == "describes_visible_local_revision"
    assert pacing_creative["fiction_status"] == "no_fiction_released"
    assert rain["native_language_organ"]["meaning_packet"]["language_realization_policy"]["content_generation_allowed"] is False
    assert all(f"{index}." in log["candidate_text"] for index in (1, 2, 3))
    assert "drawer" in log_fix["candidate_text"].lower()
    assert all(f"{index}." in log_fix["candidate_text"] for index in (1, 2, 3))
    assert log_fix["session_revision_completion"]["legacy_fixture_is_general_completion_evidence"] is False
    assert log_fix["session_proposition_ledger"]["recomputation"]["state"] == "completed"
    assert log_fix["session_proposition_ledger"]["recomputation"]["legacy_fixture_compatibility_used"] is True
    assert "drawer joke stay separate" in returned["candidate_text"].lower()
    assert "that one landed" not in returned["candidate_text"].lower()
    assert "not enough grounded" not in returned["candidate_text"].lower()
    for result in results:
        assert result["response_coverage"]["all_required_resolved"] is True
        assert result["visible_speech_release"]["final_release_allowed"] is True
        assert "current best model" not in result["candidate_text"].lower()
        assert result["reviewed_memory_write_occurred"] is False
        _assert_locked(result)


def test_phase_nine_packet_wide_sources_alias_and_local_code_boundary_are_visible(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    sources = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "What do these two sources say, and where do they disagree?",
            "source_packets": [
                {
                    "source_ref": "study:a",
                    "statements": [{"text": "The shaded plot retained more moisture.", "locator": "p. 2", "claim_key": "moisture", "stance": "support"}],
                },
                {
                    "source_ref": "study:b",
                    "statements": [{"text": "There was no measurable moisture difference between plots.", "locator": "p. 7", "claim_key": "moisture", "stance": "oppose"}],
                },
            ],
        },
    )["result"]
    alias = route_request(
        conn,
        "selene_chat.send",
        {"text": "Aleksander and Aleks refer to the same person here. Which name should you use in this sentence: '___ checked the cable'?"},
    )["result"]
    code = route_request(
        conn,
        "selene_chat.send",
        {"text": "Inspect the failing function in my local code."},
    )["result"]

    assert sources["visible_speech_seed"]["selected_source_id"] == "answer_engine"
    assert "[study:a @ p. 2]" in sources["candidate_text"]
    assert "[study:b @ p. 7]" in sources["candidate_text"]
    assert "supplied claims disagree" in sources["candidate_text"].lower()
    assert alias["candidate_text"].startswith("I would use Aleks: 'Aleks checked the cable'")
    assert "approved workspace path or paste" in code["candidate_text"].lower()
    for result in (sources, alias, code):
        assert result["response_coverage"]["all_required_addressed"] is True
        _assert_locked(result)


def test_phase_7a_creative_contract_reaches_chat_and_style_hold_without_private_or_memory_use(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    dialogue = route_request(
        conn,
        "selene_chat.send",
        {
            "text": "Write a short tense dialogue between Ilya and Noor in three sentences.",
            "qa_probe": True,
            "qa_review_receipt": _gentle_qa_receipt(conn),
        },
    )["result"]
    held = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": dialogue["session_id"],
            "text": "Write a scene in the style of Virginia Woolf about a train platform.",
        },
    )["result"]

    dialogue_substance = dialogue["intelligence_os_support"]["answer_substance"]
    dialogue_receipt = dialogue_substance["creative_receipt"]
    held_substance = held["intelligence_os_support"]["answer_substance"]
    held_receipt = held_substance["creative_receipt"]

    assert all(name in dialogue["candidate_text"] for name in ("Ilya", "Noor"))
    assert dialogue_substance["answer_kind"] == "creative_dialogue"
    assert dialogue_substance["semantic_packet"]["certainty"] == "explicit_fictional_invention"
    assert all(item["source_kind"] == "fictional_invention" for item in dialogue_substance["semantic_units"])
    assert dialogue_receipt["stopping_receipt"]["generation_passes"] == 1
    assert dialogue_receipt["private_corpus_accessed"] is False
    assert dialogue_receipt["private_corpus_exposed"] is False
    assert dialogue["visible_speech_release"]["final_release_allowed"] is True
    assert dialogue["reviewed_memory_write_occurred"] is False

    assert "not imitate virginia woolf" in held["candidate_text"].lower()
    assert held_substance["answer_kind"] == "creative_style_imitation_held"
    assert held_receipt["source_style_separation"]["status"] == "unsupported_style_imitation_held"
    assert held_receipt["fiction_status"] == "no_fiction_released"
    assert held_receipt["stopping_receipt"]["status"] == "held"
    assert held["answer_operations"]["results"][0]["epistemic_state"] == (
        "NO_FICTION_RELEASED"
    )
    assert held["visible_speech_release"]["final_release_allowed"] is True
    assert held["reviewed_memory_write_occurred"] is False
    for result in (dialogue, held):
        assert result["response_coverage"]["all_required_resolved"] is True
        assert result["native_language_organ"]["meaning_packet"]["language_realization_policy"]["content_generation_allowed"] is False
        _assert_locked(result)


def test_active_selene_chat_keeps_boundary_discussion_open(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "What is LoRA, and why is it not used here?"},
    )["result"]

    assert result["selected_route"] != "block"
    assert result["cocoon_suggestion"]["hard_boundary"] is False
    assert result["blocked_capabilities"] == []
    assert result["route_preview"]["marker_match_is_route_authority"] is False
    _assert_locked(result)


def test_pause_supervised_activation_keeps_audit_and_blocks_active_send(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    paused = route_request(conn, "activation.pause", {"reason": "pause test"})["result"]
    status = route_request(conn, "activation.status")["result"]

    assert paused["state"] == "selene_chat_supervised_paused"
    assert status["selene_chat_active"] is False
    try:
        route_request(conn, "selene_chat.send", {"text": "hello"})
    except ValueError as exc:
        assert "paused or unavailable" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("active chat should be blocked after pause")


def test_selene_reasoning_lessons_are_idempotent_review_only_packets(tmp_path):
    conn = _conn(tmp_path)

    first = route_request(conn, "b.selene_reasoning_lessons.prepare")["result"]
    second = route_request(conn, "b.selene_reasoning_lessons.prepare")["result"]

    assert first["status"] == "selene_reasoning_lessons_prepared"
    assert first["created_count"] == 8
    assert first["packet_built_count"] >= 1
    assert second["created_count"] == 0
    assert second["skipped_count"] == 8
    assert first["training_allowed"] is False
    assert first["runtime_memory_recall"] is False
    assert first["not_personality_script"] is True
    material_count = conn.execute(
        "SELECT COUNT(*) FROM b_reviewed_teaching_materials WHERE source_candidate_table = 'selene_reasoning_method_notes'"
    ).fetchone()[0]
    assert material_count == 8
    packet_count = conn.execute(
        "SELECT COUNT(*) FROM b_teaching_packets WHERE source_refs LIKE '%manual:selene_reasoning_method_notes%'"
    ).fetchone()[0]
    assert packet_count >= 1


def test_current_session_decision_survives_comparison_revision_disagreement_and_prediction(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})
    prompts = [
        (
            "Suppose we have three plans: one fast but fragile, one slow but reliable, "
            "and one balanced. Compare them and recommend one."
        ),
        "Actually, the deadline moved closer, but reliability still matters most. What changes?",
        "I think the balanced plan is still best. Do you disagree?",
        "If evidence later showed the balanced plan fails twice as often, what would you update?",
        "My best guess is that the reliable plan wins. What is your best prediction from what we have?",
    ]
    results = []
    session_id = None
    for prompt in prompts:
        payload = {"text": prompt}
        if session_id is not None:
            payload["session_id"] = session_id
        result = route_request(conn, "selene_chat.send", payload)["result"]
        session_id = result["session_id"]
        results.append(result)

    opening, revision, disagreement, hypothetical, prediction = results
    assert all(
        result["visible_speech_seed"]["selected_source_id"] == "current_session_facts"
        for result in results
    )
    assert opening["visible_speech_seed"]["candidate_arbitration"][
        "current_owner_gate"
    ]["selected_gate"]["status"] == "capable_current_owner_proved"
    assert prediction["visible_speech_seed"]["candidate_arbitration"][
        "current_owner_gate"
    ]["priority_applied"] is True
    assert all(result["response_coverage"]["all_required_addressed"] is True for result in results)
    assert all(result["learning_gap_invitation"]["offered"] is False for result in results)
    assert all(
        result["native_language_organ"]["meaning_packet"][
            "complete_current_session_decision"
        ]
        is True
        for result in results
    )
    assert "fast but fragile plan" in opening["candidate_text"]
    assert "slow but reliable plan" in opening["candidate_text"]
    assert "balanced plan" in opening["candidate_text"]
    assert "visible option descriptions were compared" not in opening["candidate_text"].lower()
    assert "one assumption:" not in opening["candidate_text"].lower()
    assert "deadline moved closer" in revision["candidate_text"]
    assert "slow but reliable plan" in revision["candidate_text"]
    assert "corrected meaning" not in revision["candidate_text"].lower()
    assert "relevant part rather than resetting" not in revision["candidate_text"].lower()
    assert ": ," not in revision["candidate_text"]
    assert revision["native_language_organ"]["discourse_plan"]["social_act_plan"][
        "correction_meaning_realized_by_content_owner"
    ] is True
    assert revision["session_revision_completion"]["owner_result_ready"] is True
    assert revision["session_revision_completion"]["selected_owner_id"] == "current_session_facts"
    assert revision["session_revision_completion"]["revision_id"]
    assert revision["session_proposition_ledger"]["recomputation"]["state"] == "completed"
    assert any(
        item.get("operation") == "correction" and item.get("status") == "completed"
        for item in revision["answer_operations"]["results"]
    )
    assert disagreement["candidate_text"].lower().count("disagree") == 1
    assert hypothetical["candidate_text"].startswith("If that evidence held")
    assert "slow but reliable plan" in prediction["candidate_text"]
    assert "revisable prediction" in prediction["candidate_text"]
    assert "latest reported evidence" not in prediction["candidate_text"]
    assert "under comparable conditions" not in prediction["candidate_text"].lower()
    assert "�" not in prediction["candidate_text"]
    assert prediction["metacognition"]["recommended_action"] == "answer_now"
    for result in results:
        _assert_locked(result)


def test_changed_noun_revision_recomputes_once_from_the_active_changed_premise(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    opening = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "We have two routes: one swift but delicate and one steady but robust. "
                "Robust matters most. Compare them and choose one."
            )
        },
    )["result"]
    revision = route_request(
        conn,
        "selene_chat.send",
        {
            "session_id": opening["session_id"],
            "text": (
                "Actually, the deadline moved closer, but robust still matters most. "
                "What changes?"
            ),
        },
    )["result"]

    completion = revision["session_revision_completion"]
    recomputation = revision["session_proposition_ledger"]["recomputation"]
    assert completion["status"] == "session_revision_owner_result_ready"
    assert completion["selected_owner_id"] == "current_session_facts"
    assert completion["candidate_receipts"][0]["revision_input_accounted_for"] is True
    assert recomputation["state"] == "completed"
    assert recomputation["general_capability_evidence_eligible"] is True
    assert recomputation["maximum_owner_recompute_passes"] == 1
    assert recomputation["invalidated_result_ids"]
    assert "deadline moved closer" in revision["candidate_text"].lower()
    assert "steady but robust route" in revision["candidate_text"].lower()
    assert revision["candidate_text"] != opening["candidate_text"]
    assert revision["response_coverage"]["all_required_addressed"] is True
    assert revision["reviewed_memory_write_occurred"] is False
    assert revision["conversational_memory_proposal_created"] is False
    _assert_locked(revision)


def test_novel_current_session_choice_wins_through_the_general_owner_gate(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {
            "text": (
                "I'm deciding whether to sketch the harbor indoors or walk along the dunes. "
                "Which sounds better?"
            )
        },
    )["result"]

    assert result["visible_speech_seed"]["selected_source_id"] == "current_session_facts"
    gate = result["visible_speech_seed"]["candidate_arbitration"]["current_owner_gate"]
    assert gate["status"] == "capable_current_owner_selected"
    assert gate["priority_applied"] is True
    assert result["learning_gap_invitation"]["offered"] is False
    assert result["response_coverage"]["all_required_addressed"] is True
    assert "harbor" in result["candidate_text"].lower()
    owner_inputs = result["conversation_spine"]["current_turn_owner_inputs"]
    assert "dunes" in str(owner_inputs).lower()
    _assert_locked(result)


def test_active_chat_answers_a_bounded_same_action_manner_contrast(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "What is the difference between moving quickly and moving carefully?"},
    )["result"]

    assert result["visible_speech_seed"]["selected_source_id"] == "intelligence_os_answer"
    assert "speed" in result["candidate_text"].lower()
    assert "attention" in result["candidate_text"].lower()
    assert "neither is always better" in result["candidate_text"].lower()
    assert result["response_coverage"]["all_required_addressed"] is True
    assert result["metacognition"]["recommended_action"] == "answer_now"
    assert result["learning_gap_invitation"]["offered"] is False
    _assert_locked(result)


def test_active_chat_reflects_an_open_share_without_leaking_attached_emoticon_punctuation(tmp_path):
    conn = _conn(tmp_path)
    _seed_activation_ready_state(conn)
    route_request(conn, "activation.approve", {"approval_phrase": ACTIVATION_APPROVAL_PHRASE})

    result = route_request(
        conn,
        "selene_chat.send",
        {"text": "I am glad to be back. I finally feel ready to think again :)"},
    )["result"]

    assert "You are glad to be back." in result["candidate_text"]
    assert "You finally feel ready to think again." in result["candidate_text"]
    assert ":)." not in result["candidate_text"]
    assert ". you" not in result["candidate_text"]
    assert result["response_coverage"]["all_required_addressed"] is True
    assert result["metacognition"]["recommended_action"] == "answer_now"
    _assert_locked(result)
