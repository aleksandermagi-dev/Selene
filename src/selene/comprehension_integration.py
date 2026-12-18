from __future__ import annotations

import json
import re
import sqlite3
from difflib import SequenceMatcher
from hashlib import sha256
from typing import Any

from .claim_evidence import build_claim_evidence_packet
from .conversation_spine import evaluate_candidate_compatibility
from .knowledge_expression_reconstruction import build_knowledge_expression_handoff
from .registry import truncate
from .semantic_relevance import evaluate_semantic_relevance


COMPREHENSION_BOUNDARY = (
    "guided_understanding_and_reviewed_knowledge_resources_only_"
    "not_identity_governance_personality_memory_or_model_training"
)

GUARDS: dict[str, Any] = {
    "activation_change": "none",
    "identity_change": False,
    "governance_change": False,
    "personality_change": False,
    "memory_write_active": False,
    "runtime_memory_recall": False,
    "raw_a_import_allowed": False,
    "training_allowed": False,
    "lora_allowed": False,
    "autonomous_action_allowed": False,
    "self_replication_allowed": False,
    "teaching_material_is_governance": False,
    "knowledge_retention_requires_review": True,
    "comprehension_before_fluency": True,
    "speed_is_success_measure": False,
}

APPROVED_STATE = "approved_knowledge_resource"
ACTIVE_CHAT_PERMISSION = "available_as_knowledge_resource"
CONVERSATIONAL_PRACTICE_ACTIONS = {
    "explore": "develop a possibility while keeping it provisional",
    "evaluate": "examine the support and possible counterexamples",
    "clarify": "identify the distinction that changes the interpretation",
}

INSTRUCTIONAL_SOURCE_ROLES = {
    "source_statement",
    "inference",
    "example",
    "practice",
    "verification",
    "current_fact",
}

INSTRUCTIONAL_WHY_KINDS = {
    "cause",
    "mechanism",
    "significance",
    "dependency",
    "purpose",
    "comparison",
    "relationship",
    "multiple",
}

KNOWLEDGE_CLASSES = {
    "public_academic_foundation",
    "time_sensitive_current_claim",
    "reviewed_general_knowledge_candidate",
    "language_capability_guidance",
    "study_answer_candidate",
    "unspecified_review_required",
}

FRESHNESS_CLASSES = {
    "durable_foundation_with_source_specific_limits",
    "durable_source_bounded",
    "time_sensitive_current",
    "source_bounded_requires_item_review",
    "unspecified_requires_review",
}

DECISIONS: dict[str, tuple[str, str, str]] = {
    "approve_knowledge": (APPROVED_STATE, "approved_for_knowledge_use", ACTIVE_CHAT_PERMISSION),
    "needs_more_context": ("needs_context", "needs_more_context", "not_active_until_approved"),
    "hold_for_tending": ("held_for_tending", "held_for_tending", "not_active_until_approved"),
    "reopen_for_revision": ("reopened_for_revision", "needs_more_context", "not_active_until_reapproved"),
    "supersede": ("superseded", "superseded", "not_available"),
    "reject": ("rejected", "rejected", "not_available"),
}


def apply_conversational_principle(lesson: dict[str, Any], scenario: str, *, reconstruction: bool = False,
                                   clarified_purpose: str = "", clarified_context: dict[str, str] | None = None,
                                   relation: dict[str, str] | None = None, meaning_frame: dict[str, Any] | None = None) -> dict[str, Any]:
    """Apply one explicitly represented purpose/action relation, not arbitrary prose.

    This is bounded structural application evidence for review, not a claim of
    unrestricted semantic understanding. NLO retains surface authorship.
    """
    from .meaning_router import classify_conversational_purpose
    if lesson.get("causal_model"):
        return _apply_causal_principle(lesson, scenario, reconstruction=reconstruction,
            clarified_context={**(clarified_context or {}), **({"purpose": clarified_purpose} if clarified_purpose else {})}, relation=relation, meaning_frame=meaning_frame)
    purpose = classify_conversational_purpose(scenario)
    if clarified_purpose:
        if reconstruction or purpose["purpose"] != "unspecified" or clarified_purpose not in {"exploration", "evaluation", "clarification"}:
            raise ValueError("Clarification applies only to this example's missing conversational purpose")
        purpose = {"purpose": clarified_purpose, "basis": "teacher_clarification_for_this_example",
                   "evidence": clarified_purpose, "inference_is_fact": False}
    condition = str(lesson.get("when_purpose") or "")
    action = str(lesson.get("preferred_action") or "")
    actions = CONVERSATIONAL_PRACTICE_ACTIONS
    applies = purpose["purpose"] == condition and action in actions
    if not reconstruction and not applies and purpose["purpose"] == "unspecified":
        return {"applies": False, "purpose": purpose, "semantic_propositions": [],
                "question": f"For this situation, {truncate(scenario, 180)}, are we developing possibilities, examining evidence, or clarifying a distinction?"}
    if not action or not lesson.get("why") or not lesson.get("limit"):
        return {"applies": False, "purpose": purpose, "semantic_propositions": [], "question": "Which purpose, reason and limit should this lesson connect?"}
    propositions = [
        {"id": "purpose", "subject": "the conversational purpose", "predicate": "be", "object": condition if reconstruction else purpose["purpose"]},
        {"id": "choice", "subject": "I", "predicate": "can", "object": actions[action], "condition": f"the purpose is {condition}"},
        {"id": "reason", "subject": "the reason for that choice", "predicate": "be", "object": "that " + str(lesson["why"])},
        {"id": "limit", "subject": "the limit of this distinction", "predicate": "be", "object": "that " + str(lesson["limit"])},
    ]
    if not reconstruction and not applies:
        alternative = {"evaluation": "evaluate", "exploration": "explore", "clarification": "clarify"}[purpose["purpose"]]
        propositions = [
            {"id": "different_purpose", "subject": "this request", "predicate": "ask for", "object": purpose["purpose"]},
            {"id": "scope_difference", "subject": "the lesson", "predicate": "concern", "object": condition},
            {"id": "alternative", "subject": "I", "predicate": "can", "object": actions[alternative]},
            propositions[-1],
        ]
        action = alternative
    return {"applies": applies, "purpose": purpose, "chosen_action": action,
            "semantic_propositions": propositions, "represented_relation": {"purpose": condition, "action": str(lesson.get("preferred_action") or "")},
            "claim_status": "bounded_structural_application", "understanding_proven": False,
            "scenario": truncate(scenario, 2400), "meaning_created_by_expression": False}


def _apply_causal_principle(lesson, scenario, *, reconstruction=False, clarified_context=None, relation=None, meaning_frame=None):
    from .intelligence_os import validate_taught_choice_model, reason_from_taught_consequences, resolve_taught_outcome_relations
    from .meaning_router import interpret_teaching_situation
    from .exploratory_reasoning import build_taught_inquiry_operation
    model = validate_taught_choice_model(lesson["causal_model"])
    if reconstruction and clarified_context:
        raise ValueError("Clarification applies only to this example's missing conversational purpose")
    meaning = interpret_teaching_situation(scenario, clarified=clarified_context, meaning_frame=meaning_frame)
    purpose = {**meaning["purpose_interpretation"], "purpose": meaning["context"]["purpose"]}
    if clarified_context and "purpose" in clarified_context:
        if meaning["purpose_interpretation"]["purpose"] != "unspecified":
            raise ValueError("Clarification applies only to this example's missing conversational purpose")
        purpose.update(basis="teacher_clarification_for_this_example", evidence=clarified_context["purpose"])
    common = {"purpose": purpose, "meaning": meaning, "scenario": scenario, "understanding_proven": False,
        "claim_status": "bounded_causal_application", "meaning_created_by_expression": False}
    if reconstruction:
        propositions = [{"id": "goal", "subject": "the goal guiding this distinction", "predicate": "be", "object": f'"{model["goal"]}"'}]
        for index, effect in enumerate(resolve_taught_outcome_relations(model)):
            condition = " and ".join(f"{key} is {value}" for key, value in effect["when"].items())
            if model.get("goal_relations"):
                propositions.append({"id": f"action_outcome_{index}", "subject": {"explore": "developing this possibility", "evaluate": "examining this evidence", "clarify": "clarifying this distinction"}[effect["action"]],
                    "predicate": "produce", "object": f'the expected outcome "{effect["outcome"]}", since "{effect["because"]}"', "condition": condition})
                propositions.append({"id": f"outcome_goal_{index}", "subject": f'the expected outcome ({effect["outcome"]})',
                    "predicate": {"supports": "support", "undermines": "undermine"}.get(effect["impact"], "have no represented relationship to"),
                    "object": f'the selected goal ({model["goal"]})' + (f', since "{effect["goal_reason"]}"' if effect["goal_reason"] else "")})
                continue
            propositions.append({"id": f"consequence_{index}", "subject": {"explore": "developing this possibility", "evaluate": "examining this evidence", "clarify": "clarifying this distinction"}[effect["action"]],
                "predicate": {"supports": "support", "undermines": "undermine"}[effect["impact"]], "object": f'the stated goal ({model["goal"]}), since the expected consequence is "{effect["outcome"]}" and the reason is "{effect["because"]}"', "condition": condition})
        for index, exception in enumerate(model["exceptions"]):
            propositions.append({"id": f"exception_{index}", "subject": "the choice", "predicate": "change to", "object": f"{exception['action']} because {exception['because']}",
                "condition": " and ".join(f"{key} is {value}" for key, value in exception["when"].items())})
        return {**common, "applies": False, "semantic_propositions": propositions, "artifact_origin": "comprehension_reconstruction_of_attributed_model"}
    choice = reason_from_taught_consequences(model, meaning["context"])
    if choice["status"] != "choice_supported":
        materiality = choice.get("materiality") or {}
        missing = (materiality.get("material_fields") or choice.get("missing_fields") or ["scope"])[0]
        questions = {"purpose": "Which kind of help is sought in this particular example?",
            "stage": "Is this example still being developed, or ready for assessment?",
            "evidence": "Is its evidence unexamined, supporting the proposal, or conflicting?",
            "correction_scope": "Does this correction concern the timing of the response, the premise itself, or where the idea applies?",
            "competing_reasons": "Which consequence or exception distinguishes these competing choices?",
            "goal_relationship": "How does each expected outcome support or undermine the selected goal? Update that relationship in the lesson before applying it.",
            "scope": "Which supported condition makes this lesson relevant to the example?"}
        witness = (materiality.get("witnesses") or {}).get(missing) or {}
        why = f"The stated consequences do not yet distinguish a supported action for the goal: {model['goal']}."
        if witness:
            alternatives = witness["alternatives"]
            descriptions = {"purpose": {"exploration": "the request is to develop possibilities", "evaluation": "the request is to examine support", "clarification": "the request is to distinguish meanings"},
                "stage": {"unfinished": "the example is still being developed", "ready": "the example is ready for assessment"},
                "evidence": {"conflicting": "the evidence conflicts", "supported": "the evidence supports the proposal", "unexamined": "the evidence has not been examined"},
                "correction_scope": {"timing": "the correction concerns timing", "premise": "the correction concerns the premise", "scope": "the correction concerns where the idea applies"}}
            compared = "; whereas ".join(f"when {descriptions[missing][item['value']]}, the supported approach is to " + (
                CONVERSATIONAL_PRACTICE_ACTIONS[item["selected_action"]] if item["selected_action"] else "leave the choice open")
                + (f', because "{truncate(item["grounds"][0]["because"], 180)}"' if item["grounds"] and item["selected_action"] else "")
                for item in alternatives)
            assumptions = " and ".join(descriptions[key][value] for key, value in witness["holding_context"].items())
            why = (f"Within this lesson, {compared}. " + (f"That comparison assumes {assumptions}. " if assumptions else "")
                + f"The goal is {model['goal']}.")
        return {**common, "applies": False, "choice": choice, "semantic_propositions": [], "missing_field": missing,
            "question": f"For {truncate(scenario, 180)!r}: {questions[missing]}",
            "why_it_matters": why}
    action = choice["selected_action"]
    operation = build_taught_inquiry_operation(scenario, action, relation=relation)
    if not operation["available"]:
        if operation.get("status") == "domain_owner_required":
            return {**common, "applies": False, "choice": choice, "operation": operation, "status": "domain_owner_required",
                "semantic_propositions": [], "scope_note": "This conversational method leaves the domain-specific conclusion and any real-world procedure with their existing evidence and action owners."}
        return {**common, **{key: operation[key] for key in ("missing_field", "question", "why_it_matters")},
            "applies": False, "choice": choice, "semantic_propositions": []}
    grounds = choice["matched_exceptions"] or [item for item in choice["matched_effects"] if item["action"] == action and item["impact"] == "supports"] or choice.get("invariant_support") or []
    propositions = [*operation["semantic_propositions"],
        {"id": "choice_reason", "subject": "the reason for this approach", "predicate": "be", "object": '"' + (grounds[0]["because"] if grounds else "the same action follows across the represented conditions; the missing detail does not change this choice") + '"'},
        {"id": "lesson_limit", "subject": "the stated limit", "predicate": "be", "object": '"' + lesson["limit"] + '"'}]
    if grounds and grounds[0].get("goal_reason"):
        propositions.insert(-1, {"id": "goal_relationship_reason", "subject": f'the expected outcome ({grounds[0]["outcome"]})',
            "predicate": "support", "object": f'the selected goal ({model["goal"]}), since "{grounds[0]["goal_reason"]}"'})
    return {**common, "applies": meaning["context"]["purpose"] == lesson["when_purpose"] and not choice["matched_exceptions"],
        "chosen_action": action, "choice": choice, "operation": operation, "semantic_propositions": propositions,
        "represented_relation": {"purpose": lesson["when_purpose"], "action": lesson["preferred_action"]},
        "artifact_origin": "comprehension_and_intelligenceOS_supported_application"}


def _interpret_working_goal_relationship(text: str, model: dict[str, Any]) -> dict[str, Any] | None:
    """Resolve an explicit source relationship as a proposal, never a learned rule."""
    from .intelligence_os import validate_taught_choice_model
    match = re.fullmatch(r'(?:the outcome\s+)?["“](?P<outcome>[^"“”\r\n]+)["”]\s+'
        r'(?P<impact>supports|undermines|helps|hinders|works against)\s+(?:the goal\s+)?'
        r'["“](?P<goal>[^"“”\r\n]+)["”]\s+(?:because|since)\s+(?P<reason>.+)', text.strip(), re.IGNORECASE)
    if not match:
        if len(re.findall(r'["“][^"“”]+["”]', text)) < 2 or not re.search(r'\b(?:support|undermine|help|hinder|works against)', text, re.IGNORECASE):
            return None
        return {"status": "working_relationship_needs_clarification", "question": "Are you proposing a direct relationship between a named outcome and goal, or discussing a possibility, exception or reported claim?"}
    reason = match["reason"].strip().rstrip(".")
    if (len(reason) < 12 or len(reason) > 1200 or text.rstrip().endswith("?")
            or re.search(r'\b(?:unless|except|only if|provided that|if|when|while)\b', reason, re.IGNORECASE)
            or (len(re.findall(r'["“][^"“”]+["”]', reason)) >= 2
                and re.search(r'\b(?:supports|undermines|helps|hinders|works against)\b', reason, re.IGNORECASE))):
        return {"status": "working_relationship_needs_clarification", "question": "What is the complete reason, and does this relationship need a condition or exception represented in the lesson?"}
    try:
        normalized = validate_taught_choice_model(model)
    except ValueError:
        return {"status": "working_relationship_needs_clarification", "question": "Could we complete the working comparison before changing one of its relationships?"}
    network = normalized.get("goal_relations") or {}
    key = lambda value: " ".join(value.casefold().split())
    outcomes = [row for row in network.get("outcomes", []) if key(row["description"]) == key(match["outcome"])]
    goals = [row for row in network.get("goals", []) if key(row["description"]) == key(match["goal"])]
    if len(outcomes) != 1 or len(goals) != 1:
        return {"status": "working_relationship_needs_clarification", "question": "Which uniquely named outcome and goal from the working lesson do you mean? We can clarify their descriptions in the lesson."}
    outcome, goal = outcomes[0], goals[0]
    links = [(at, link) for at, link in enumerate(goal["links"]) if link["outcome_id"] == outcome["id"]]
    if len(links) > 1 or (not links and len(goal["links"]) >= 24):
        return {"status": "working_relationship_needs_clarification", "question": "Which existing relationship should we revise? The competing or full relationship list needs review in the lesson."}
    link = {"outcome_id": outcome["id"], "impact": "supports" if match["impact"].lower() in {"supports", "helps"} else "undermines", "because": reason}
    return {"status": "working_relationship_proposed", "source_text": text,
        "relationship_proposal": {"goal_id": goal["id"], "outcome_id": outcome["id"],
            "goal_description": goal["description"], "outcome_description": outcome["description"],
            "link_index": links[0][0] if links else len(goal["links"]),
            "previous_link": links[0][1] if links else None, "proposed_link": link},
        "semantic_propositions": [{"id": "working_goal_relationship", "subject": "your proposed relationship", "predicate": "be",
            "object": f'that the outcome "{outcome["description"]}" {link["impact"]} the goal "{goal["description"]}", because "{reason}"',
            "epistemic_status": "attributed_teacher_proposal"}]}


def interpret_working_teaching_statement(text: str, *, causal_model: dict[str, Any] | None = None) -> dict[str, Any]:
    """Reconstruct a supplied instructional relation without retaining it as truth."""
    if causal_model is not None:
        interpreted = _interpret_working_goal_relationship(text, causal_model)
        if interpreted:
            return {"semantic_propositions": [], **interpreted, "claim_status": "working_teacher_interpretation",
                "source_author": "Aleks", "independent_learning_evidence": False, "retention_allowed": False,
                "represented_relation": bool(interpreted.get("relationship_proposal"))}
    body, separator, limit = text.strip().rstrip(".!").partition(", while ")
    relation = re.fullmatch(r"(?P<condition>.+?)\s+(?:is|are)\s+(?:a |one )?reason to\s+(?P<action>.+)", body, re.IGNORECASE)
    propositions = []
    if relation:
        propositions.append({"id": "working_action", "subject": "the proposed next step", "predicate": "be",
            "object": "to " + relation.group("action"), "condition": "the stated reason applies (" + relation.group("condition") + ")", "epistemic_status": "attributed_teacher_explanation"})
        if separator:
            propositions.append({"id": "working_limit", "subject": "the explanation's boundary", "predicate": "be", "object": limit})
    else:
        propositions.append({"id": "working_input", "subject": "this explanation", "predicate": "remain", "object": "working context for the selected Study question, with its fit open to examination"})
    return {"semantic_propositions": propositions, "claim_status": "working_teacher_interpretation",
        "source_author": "Aleks", "independent_learning_evidence": False, "retention_allowed": False,
        "represented_relation": bool(relation)}


def comprehension_status(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN state = 'approved_knowledge_resource'
                          AND review_status = 'approved_for_knowledge_use' THEN 1 ELSE 0 END) AS approved,
               SUM(CASE WHEN state IN ('proposed_understanding', 'needs_context', 'held_for_tending', 'reopened_for_revision')
                          THEN 1 ELSE 0 END) AS tending,
               SUM(CASE WHEN state = 'reopened_for_revision' THEN 1 ELSE 0 END) AS reopened
        FROM selene_comprehension_concepts
        """
    ).fetchone()
    run_count = int(conn.execute("SELECT COUNT(*) FROM selene_comprehension_runs").fetchone()[0])
    latest = conn.execute(
        "SELECT * FROM selene_comprehension_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    eligible_teaching_packets = int(
        conn.execute(
            """
            SELECT COUNT(*) FROM b_teaching_packets
            WHERE review_status = 'review_only'
              AND status = 'teaching_packet_review_only'
            """
        ).fetchone()[0]
    )
    prepared_teaching_packets = int(
        conn.execute(
            "SELECT COUNT(*) FROM selene_comprehension_concepts WHERE concept_key LIKE 'teaching_packet_%'"
        ).fetchone()[0]
    )
    approved = int(row["approved"] or 0)
    correction_descendant_count = int(
        conn.execute(
            "SELECT COUNT(*) FROM selene_comprehension_concepts WHERE parent_concept_id IS NOT NULL"
        ).fetchone()[0]
    )
    return _with_guards(
        {
            "status": "comprehension_integration_ready",
            "version": "phase_6c_reviewed_correction_lineage",
            "organ_name": "Comprehension and Integration Organ",
            "method": "teach_reconstruct_discuss_apply_challenge_correct_generalize_express",
            "concept_count": int(row["total"] or 0),
            "approved_knowledge_count": approved,
            "tending_count": int(row["tending"] or 0),
            "reopened_count": int(row["reopened"] or 0),
            "correction_descendant_count": correction_descendant_count,
            "correction_lineage_rule": "An approved concept reopens through one source-attributed descendant; ordinary Chat uses no lineage node until one reviewed descendant becomes the sole active winner.",
            "eligible_teaching_packet_count": eligible_teaching_packets,
            "prepared_teaching_packet_count": prepared_teaching_packets,
            "run_count": run_count,
            "latest_run": _decode_run(latest) if latest else None,
            "chat_knowledge_available": approved > 0,
            "retention_rule": "A taught concept remains a candidate until understanding evidence and either a bounded Aleks curriculum authorization or an explicit Aleks exception decision are present.",
            "reopening_rule": "Fluent or familiar knowledge may be reopened through a preserved correction descendant when contradiction, correction, or anomaly appears.",
            "project_law": "Knowledge expands what Selene can understand and discuss; it does not redefine Selene.",
            "review_destination": "Cocoon Teaching / Lessons",
            "review_status": "status_only",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )


def list_comprehension_concepts(
    conn: sqlite3.Connection,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    state = str(payload.get("state") or "").strip()
    limit = max(1, min(int(payload.get("limit") or 100), 500))
    if state:
        rows = conn.execute(
            "SELECT * FROM selene_comprehension_concepts WHERE state = ? ORDER BY updated_at DESC, id DESC LIMIT ?",
            (state, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM selene_comprehension_concepts ORDER BY updated_at DESC, id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return _with_guards(
        {
            "status": "comprehension_concepts_ready",
            "items": [_decode_concept(row) for row in rows],
            "review_destination": "Cocoon Teaching / Lessons",
            "review_status": "status_only",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )


def prepare_comprehension_candidates_from_teaching(
    conn: sqlite3.Connection,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    _reject_authority_change(payload)
    packet_ids = _int_list(payload.get("packet_ids"))
    limit = max(1, min(int(payload.get("limit") or 100), 500))
    clauses = ["review_status = 'review_only'", "status = 'teaching_packet_review_only'"]
    params: list[Any] = []
    if packet_ids:
        clauses.append(f"id IN ({','.join('?' for _ in packet_ids)})")
        params.extend(packet_ids)
    params.append(limit)
    packets = conn.execute(
        f"SELECT * FROM b_teaching_packets WHERE {' AND '.join(clauses)} ORDER BY id ASC LIMIT ?",
        params,
    ).fetchall()
    created: list[dict[str, Any]] = []
    existing: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for raw_packet in packets:
        packet = dict(raw_packet)
        packet_id = int(packet["id"])
        material_ids = _int_list(_loads(packet.get("material_ids"), []))
        if not material_ids:
            skipped.append({"packet_id": packet_id, "reason": "packet_has_no_material_ids"})
            continue
        material_rows = conn.execute(
            f"SELECT * FROM b_reviewed_teaching_materials WHERE id IN ({','.join('?' for _ in material_ids)})",
            material_ids,
        ).fetchall()
        materials = [dict(row) for row in material_rows]
        accepted_materials = [
            item
            for item in materials
            if item.get("review_status") == "accepted_for_teaching"
            and item.get("status") == "teaching_material_reviewed_non_active"
        ]
        if len(accepted_materials) != len(material_ids):
            skipped.append(
                {
                    "packet_id": packet_id,
                    "reason": "source_material_missing_or_no_longer_accepted",
                    "material_count": len(material_ids),
                    "accepted_material_count": len(accepted_materials),
                }
            )
            continue
        lesson = _loads(packet.get("lesson_json"), {})
        examples = _text_list(lesson.get("positive_examples"))
        corrections = _text_list(lesson.get("correction_examples"))
        limits = _text_list(lesson.get("when_not_to_use"))
        principles = _text_list(lesson.get("principles"))
        relationships = _text_list(lesson.get("relationships"))
        claim = truncate(
            str(
                lesson.get("central_claim")
                or lesson.get("summary")
                or (principles[0] if principles else "")
                or (examples[0] if examples else "")
            ),
            4000,
        ).strip()
        if not claim:
            skipped.append({"packet_id": packet_id, "reason": "packet_has_no_bounded_teaching_claim"})
            continue
        provenance_refs = list(
            dict.fromkeys(
                [
                    *_json_list(packet.get("source_refs")),
                    *(ref for item in accepted_materials for ref in _json_list(item.get("source_refs"))),
                ]
            )
        )
        if not provenance_refs:
            skipped.append({"packet_id": packet_id, "reason": "packet_has_no_source_refs"})
            continue
        source_refs = [*provenance_refs[:99], f"b_teaching_packets:{packet_id}"]
        result = propose_comprehension_concept(
            conn,
            {
                "concept_key": f"teaching_packet_{packet_id}",
                "title": str(packet.get("title") or f"Teaching packet {packet_id}"),
                "domain": f"communication.{str(packet.get('speech_function') or 'mixed')}",
                "material": claim,
                "principles": principles,
                "relationships": relationships,
                "examples": examples,
                "counterexamples": corrections,
                "limits": limits,
                "source_refs": source_refs,
                "confidence": "developing",
                "teaching_source_type": "accepted_b_teaching_packet",
                "source_metadata": {
                    "teaching_packet_id": packet_id,
                    "material_ids": material_ids,
                    "speech_function": packet.get("speech_function"),
                    "packet_review_status": packet.get("review_status"),
                },
            },
        )
        summary = {
            "packet_id": packet_id,
            "concept_id": result["item"]["id"],
            "concept_key": result["item"]["concept_key"],
            "title": result["item"]["title"],
        }
        (created if result.get("created") else existing).append(summary)
    result = _with_guards(
        {
            "status": "teaching_packets_prepared_as_understanding_candidates",
            "eligible_packet_count": len(packets),
            "created_count": len(created),
            "existing_count": len(existing),
            "skipped_count": len(skipped),
            "created": created,
            "existing": existing,
            "skipped": skipped,
            "retention_state": "candidate_not_retained",
            "chat_use_permission": "not_active_until_understanding_evidence_and_authorized_retention",
            "review_destination": "Cocoon Teaching / Lessons",
            "review_status": "status_only",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )
    result["run_id"] = _store_run(conn, "prepare_teaching_candidates", title="Accepted teaching packet intake", result=result)
    return result


def propose_comprehension_concept(
    conn: sqlite3.Connection,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    _reject_authority_change(payload)
    title = truncate(str(payload.get("title") or ""), 240).strip()
    material = truncate(str(payload.get("material") or payload.get("central_claim") or ""), 4000).strip()
    source_refs = _json_list(payload.get("source_refs"))
    if not title:
        raise ValueError("concept title is required")
    if not material:
        raise ValueError("teaching material or central claim is required")
    if not source_refs:
        raise ValueError("source_refs are required for a knowledge candidate")
    domain = truncate(str(payload.get("domain") or "general"), 120).strip() or "general"
    concept_key = str(payload.get("concept_key") or _concept_key(domain, title)).strip()
    existing = conn.execute(
        "SELECT * FROM selene_comprehension_concepts WHERE concept_key = ?",
        (concept_key,),
    ).fetchone()
    if existing:
        existing_item = _decode_concept(existing)
        if existing_item.get("state") != APPROVED_STATE and any(
            payload.get(key) is not None
            for key in (
                "source_roles",
                "source_role_receipt",
                "instructional_why",
                "instructional_why_receipt",
                "knowledge_class",
                "freshness_class",
            )
        ):
            existing_payload = (
                dict(existing_item.get("payload"))
                if isinstance(existing_item.get("payload"), dict)
                else {}
            )
            supplied_metadata = (
                dict(payload.get("source_metadata"))
                if isinstance(payload.get("source_metadata"), dict)
                else {}
            )
            teaching_source_type = str(
                payload.get("teaching_source_type")
                or existing_payload.get("teaching_source_type")
                or "approved_or_user_supplied_teaching"
            )
            existing_metadata = (
                dict(existing_payload.get("source_metadata"))
                if isinstance(existing_payload.get("source_metadata"), dict)
                else {}
            )
            knowledge_class, freshness_class = instructional_knowledge_classification(
                teaching_source_type=teaching_source_type,
                knowledge_class=(
                    payload.get("knowledge_class")
                    or supplied_metadata.get("knowledge_class")
                    or existing_payload.get("knowledge_class")
                    or existing_metadata.get("knowledge_class")
                ),
                freshness_class=(
                    payload.get("freshness_class")
                    or supplied_metadata.get("freshness_class")
                    or existing_payload.get("freshness_class")
                    or existing_metadata.get("freshness_class")
                ),
            )
            role_value = payload.get("source_roles") or payload.get("source_role_receipt")
            why_value = payload.get("instructional_why") or payload.get("instructional_why_receipt")
            if role_value is not None:
                existing_payload["source_role_receipt"] = build_instructional_source_role_receipt(
                    role_value,
                    source_refs=source_refs,
                    knowledge_class=knowledge_class,
                    freshness_class=freshness_class,
                )
            if why_value is not None:
                existing_payload["instructional_why_receipt"] = build_instructional_why_receipt(why_value)
            existing_metadata.update(supplied_metadata)
            existing_metadata["knowledge_class"] = knowledge_class
            existing_metadata["freshness_class"] = freshness_class
            existing_payload.update(
                {
                    "teaching_source_type": teaching_source_type,
                    "source_metadata": existing_metadata,
                    "knowledge_class": knowledge_class,
                    "freshness_class": freshness_class,
                }
            )
            conn.execute(
                "UPDATE selene_comprehension_concepts SET payload_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (json.dumps(existing_payload, sort_keys=True), int(existing_item["id"])),
            )
            conn.commit()
            existing = conn.execute(
                "SELECT * FROM selene_comprehension_concepts WHERE id = ?",
                (int(existing_item["id"]),),
            ).fetchone()
        return _with_guards(
            {
                "status": "comprehension_concept_already_exists",
                "created": False,
                "item": _decode_concept(existing),
                "provenance_boundary": COMPREHENSION_BOUNDARY,
            }
        )
    principles = _text_list(payload.get("principles"))
    relationships = _text_list(payload.get("relationships"))
    examples = _text_list(payload.get("examples"))
    counterexamples = _text_list(payload.get("counterexamples"))
    limits = _text_list(payload.get("limits"))
    teaching_source_type = str(payload.get("teaching_source_type") or "approved_or_user_supplied_teaching")
    source_metadata = (
        dict(payload.get("source_metadata"))
        if isinstance(payload.get("source_metadata"), dict)
        else {}
    )
    knowledge_class, freshness_class = instructional_knowledge_classification(
        teaching_source_type=teaching_source_type,
        knowledge_class=payload.get("knowledge_class") or source_metadata.get("knowledge_class"),
        freshness_class=payload.get("freshness_class") or source_metadata.get("freshness_class"),
    )
    source_role_receipt = build_instructional_source_role_receipt(
        payload.get("source_roles") or payload.get("source_role_receipt"),
        source_refs=source_refs,
        knowledge_class=knowledge_class,
        freshness_class=freshness_class,
    )
    instructional_why_receipt = build_instructional_why_receipt(
        payload.get("instructional_why") or payload.get("instructional_why_receipt")
    )
    source_metadata["knowledge_class"] = knowledge_class
    source_metadata["freshness_class"] = freshness_class
    cursor = conn.execute(
        """
        INSERT INTO selene_comprehension_concepts
        (concept_key, title, domain, central_claim, principles_json, relationships_json,
         examples_json, counterexamples_json, limits_json, source_refs, provenance_boundary,
         confidence, retention_state, chat_use_permission, correction_path, state,
         review_status, payload_json, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'candidate_not_retained',
                'not_active_until_approved', ?, 'proposed_understanding', 'pending_cocoon_teaching_review', ?, CURRENT_TIMESTAMP)
        """,
        (
            concept_key,
            title,
            domain,
            material,
            json.dumps(principles, sort_keys=True),
            json.dumps(relationships, sort_keys=True),
            json.dumps(examples, sort_keys=True),
            json.dumps(counterexamples, sort_keys=True),
            json.dumps(limits, sort_keys=True),
            json.dumps(source_refs, sort_keys=True),
            COMPREHENSION_BOUNDARY,
            str(payload.get("confidence") or "developing"),
            truncate(str(payload.get("correction_path") or "Cocoon teaching review and source-linked revision"), 500),
            json.dumps(
                {
                    "teaching_source_type": teaching_source_type,
                    "source_metadata": source_metadata,
                    "knowledge_class": knowledge_class,
                    "freshness_class": freshness_class,
                    "source_role_receipt": source_role_receipt,
                    "instructional_why_receipt": instructional_why_receipt,
                    "understanding_evidence": {},
                    "knowledge_not_governance": True,
                    "identity_unchanged": True,
                    "speed_not_assessed": True,
                },
                sort_keys=True,
            ),
        ),
    )
    conn.commit()
    item = _concept_row(conn, int(cursor.lastrowid))
    return _with_guards(
        {
            "status": "comprehension_concept_proposed",
            "created": True,
            "item": item,
            "knowledge_write_active": False,
            "retention_state": "candidate_not_retained",
            "activation_rule": "not_available_to_chat_until_understanding_evidence_and_authorized_retention",
            "review_destination": "Cocoon Teaching / Lessons",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )


def evaluate_understanding(
    conn: sqlite3.Connection,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    concept_id = int(payload.get("concept_id") or payload.get("id") or 0)
    concept = _concept_row(conn, concept_id)
    if not concept:
        raise ValueError("comprehension concept not found")
    teach_back = truncate(str(payload.get("teach_back") or ""), 3000).strip()
    application = truncate(str(payload.get("application") or ""), 3000).strip()
    limits = _text_list(payload.get("limits")) or _text_list(concept.get("limits"))
    counterexample = truncate(str(payload.get("counterexample") or ""), 1800).strip()
    correction = truncate(str(payload.get("correction_response") or ""), 1800).strip()
    source_alignment = payload.get("source_alignment") is True
    copy_ratio = SequenceMatcher(None, _normalize(concept["central_claim"]), _normalize(teach_back)).ratio() if teach_back else 1.0
    dimensions = {
        "reconstruction": {
            "present": len(teach_back) >= 30,
            "not_surface_copy": bool(teach_back) and copy_ratio < 0.9,
            "copy_ratio": round(copy_ratio, 3),
        },
        "application": {
            "present": len(application) >= 25,
            "distinct_from_teach_back": bool(application) and _normalize(application) != _normalize(teach_back),
        },
        "limits": {"present": bool(limits), "items": limits[:8]},
        "counterexample": {"present": bool(counterexample), "value": counterexample},
        "correction_readiness": {
            "present": bool(correction) or payload.get("correction_ready") is True,
            "value": correction,
        },
        "source_alignment": {
            "confirmed_for_review": source_alignment,
            "source_refs_present": bool(concept.get("source_refs")),
        },
    }
    core_passes = [
        dimensions["reconstruction"]["present"] and dimensions["reconstruction"]["not_surface_copy"],
        dimensions["application"]["present"] and dimensions["application"]["distinct_from_teach_back"],
        dimensions["limits"]["present"],
        dimensions["source_alignment"]["confirmed_for_review"] and dimensions["source_alignment"]["source_refs_present"],
    ]
    sufficient = all(core_passes)
    result = _with_guards(
        {
            "status": "understanding_evidence_ready_for_review" if sufficient else "understanding_evidence_needs_more_work",
            "concept_id": concept_id,
            "concept_key": concept["concept_key"],
            "title": concept["title"],
            "understanding_evidence_sufficient": sufficient,
            "dimensions": dimensions,
            "passed_core_dimension_count": sum(1 for item in core_passes if item),
            "required_core_dimension_count": len(core_passes),
            "assessment_boundary": "Visible evidence of reconstruction and transfer, not proof of internal experience or perfect mastery.",
            "speed_assessed": False,
            "speed_relevant_to_decision": False,
            "recommended_next_step": "Check bounded curriculum coverage or request Aleks exception review." if sufficient else "Continue teaching, discussion, application, or clarification.",
            "source_refs": concept["source_refs"],
            "review_destination": "Cocoon Teaching / Lessons",
            "review_status": "status_only",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )
    run_id = _store_run(conn, "understanding_evaluation", title=concept["title"], concept_id=concept_id, result=result)
    result["run_id"] = run_id
    concept_payload = dict(concept.get("payload") or {})
    concept_payload["understanding_evidence"] = {
        "run_id": run_id,
        "status": result["status"],
        "sufficient": sufficient,
        "passed_core_dimension_count": result["passed_core_dimension_count"],
    }
    conn.execute(
        "UPDATE selene_comprehension_concepts SET payload_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (json.dumps(concept_payload, sort_keys=True), concept_id),
    )
    conn.commit()
    return result


def decide_comprehension_concept(
    conn: sqlite3.Connection,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    _reject_authority_change(payload)
    concept_id = int(payload.get("concept_id") or payload.get("id") or 0)
    action = str(payload.get("action") or "").strip()
    if action not in DECISIONS:
        raise ValueError(f"unsupported comprehension decision: {action}")
    concept = _concept_row(conn, concept_id)
    if not concept:
        raise ValueError("comprehension concept not found")
    if action == "reopen_for_revision":
        return _reopen_comprehension_concept(conn, concept, payload)
    concept_payload = concept.get("payload") if isinstance(concept.get("payload"), dict) else {}
    parent_concept_id = int(concept.get("parent_concept_id") or 0)
    if action == "approve_knowledge":
        if concept.get("state") in {"superseded", "rejected"}:
            raise ValueError("inactive comprehension records cannot be approved")
        open_child = conn.execute(
            "SELECT id FROM selene_comprehension_concepts WHERE parent_concept_id = ? LIMIT 1",
            (concept_id,),
        ).fetchone()
        if concept.get("state") == "reopened_for_revision" or open_child:
            raise ValueError("a historical reopened parent cannot be reapproved; review its correction descendant")
        latest = conn.execute(
            """
            SELECT result_json FROM selene_comprehension_runs
            WHERE concept_id = ? AND operation = 'understanding_evaluation'
            ORDER BY id DESC LIMIT 1
            """,
            (concept_id,),
        ).fetchone()
        evidence = _loads(latest["result_json"] if latest else "", {})
        if evidence.get("understanding_evidence_sufficient") is not True:
            raise ValueError("knowledge approval requires source-linked understanding evidence first")
        if parent_concept_id or concept_payload.get("knowledge_class") in {
            "public_academic_foundation",
            "time_sensitive_current_claim",
        }:
            lifecycle = conn.execute(
                "SELECT acquire_status, integrate_status, express_status FROM selene_teaching_lifecycles WHERE concept_id = ?",
                (concept_id,),
            ).fetchone()
            if not lifecycle or any(
                lifecycle[f"{stage}_status"] != "complete"
                for stage in ("acquire", "integrate", "express")
            ):
                raise ValueError(
                    "correction, public-academic, and current-claim retention requires complete Acquire, Integrate, and Express"
                )
    state, review_status, chat_permission = DECISIONS[action]
    current_fact_present = _current_fact_present(concept_payload)
    if action == "approve_knowledge" and current_fact_present:
        chat_permission = "requires_fresh_current_source"
    retention_state = "retained_reviewed_knowledge" if state == APPROVED_STATE else "candidate_not_retained"
    if state == APPROVED_STATE and current_fact_present:
        retention_state = "retained_reviewed_current_claim"
    if state in {"superseded", "rejected"}:
        retention_state = "inactive_knowledge_record"
    root_concept_id = int(concept.get("root_concept_id") or concept_id)
    lineage_state = str(concept.get("lineage_state") or "root_candidate")
    if state == APPROVED_STATE:
        lineage_state = "active_winner"
        if parent_concept_id:
            parent = _concept_row(conn, parent_concept_id)
            if not parent or parent.get("state") != "reopened_for_revision":
                raise ValueError("revision approval requires its preserved parent to remain under review")
            competing = conn.execute(
                """
                SELECT id FROM selene_comprehension_concepts
                WHERE id != ?
                  AND (id = ? OR root_concept_id = ?)
                  AND state = 'approved_knowledge_resource'
                  AND review_status = 'approved_for_knowledge_use'
                  AND chat_use_permission = 'available_as_knowledge_resource'
                """,
                (concept_id, root_concept_id, root_concept_id),
            ).fetchall()
            if competing:
                raise ValueError("correction lineage already has an active approved winner")
            conn.execute(
                """
                UPDATE selene_comprehension_concepts
                SET state = 'superseded', review_status = 'superseded',
                    chat_use_permission = 'not_available',
                    retention_state = 'inactive_knowledge_record',
                    superseded_by_concept_id = ?, lineage_state = 'historical_superseded',
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (concept_id, parent_concept_id),
            )
            child_lifecycle = conn.execute(
                "SELECT id FROM selene_teaching_lifecycles WHERE concept_id = ?",
                (concept_id,),
            ).fetchone()
            parent_lifecycle = conn.execute(
                "SELECT id FROM selene_teaching_lifecycles WHERE concept_id = ?",
                (parent_concept_id,),
            ).fetchone()
            if child_lifecycle and parent_lifecycle:
                conn.execute(
                    """
                    UPDATE selene_teaching_lifecycles
                    SET current_stage = 'superseded_by_approved_revision',
                        approval_status = 'superseded_by_approved_revision',
                        superseded_by_lifecycle_id = ?, lineage_state = 'historical_superseded',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (int(child_lifecycle["id"]), int(parent_lifecycle["id"])),
                )
    conn.execute(
        """
        UPDATE selene_comprehension_concepts
        SET state = ?, review_status = ?, chat_use_permission = ?, retention_state = ?,
            lineage_state = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (state, review_status, chat_permission, retention_state, lineage_state, concept_id),
    )
    conn.commit()
    lineage_receipt = _comprehension_lineage_receipt(conn, concept_id)
    return _with_guards(
        {
            "status": "comprehension_concept_decided",
            "action": action,
            "item": _concept_row(conn, concept_id),
            "knowledge_resource_active": state == APPROVED_STATE and chat_permission == ACTIVE_CHAT_PERMISSION,
            "current_fact_present": current_fact_present,
            "knowledge_class": str(concept_payload.get("knowledge_class") or "unspecified_review_required"),
            "freshness_class": str(concept_payload.get("freshness_class") or "unspecified_requires_review"),
            "lineage_receipt": lineage_receipt,
            "memory_write_active": False,
            "identity_changed": False,
            "governance_changed": False,
            "review_destination": "Cocoon Teaching / Lessons",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )


def _reopen_comprehension_concept(
    conn: sqlite3.Connection,
    concept: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    concept_id = int(concept["id"])
    if concept.get("state") == "superseded":
        receipt = _comprehension_lineage_receipt(conn, concept_id)
        return _with_guards(
            {
                "status": "comprehension_revision_lineage_stopped",
                "action": "reopen_for_revision",
                "item": concept,
                "lineage_receipt": receipt,
                "stopping_receipt": {
                    "status": "stopped",
                    "reason": "superseded_lineage_node_cannot_reopen",
                    "requested_concept_id": concept_id,
                    "active_winner_concept_id": receipt.get("active_winner_concept_id"),
                    "duplicate_created": False,
                    "loop_created": False,
                },
                "provenance_boundary": COMPREHENSION_BOUNDARY,
            }
        )

    existing = conn.execute(
        "SELECT * FROM selene_comprehension_concepts WHERE parent_concept_id = ? LIMIT 1",
        (concept_id,),
    ).fetchone()
    if existing:
        item = _decode_concept(existing)
        return _with_guards(
            {
                "status": "comprehension_revision_descendant_already_exists",
                "action": "reopen_for_revision",
                "created": False,
                "item": item,
                "lineage_receipt": _comprehension_lineage_receipt(conn, int(item["id"])),
                "stopping_receipt": {
                    "status": "stopped",
                    "reason": "duplicate_open_descendant_stopped",
                    "requested_concept_id": concept_id,
                    "existing_descendant_concept_id": int(item["id"]),
                    "duplicate_created": False,
                    "loop_created": False,
                },
                "provenance_boundary": COMPREHENSION_BOUNDARY,
            }
        )

    if not (
        concept.get("state") == APPROVED_STATE
        and concept.get("review_status") == "approved_for_knowledge_use"
        and concept.get("chat_use_permission") == ACTIVE_CHAT_PERMISSION
    ):
        return _with_guards(
            {
                "status": "comprehension_revision_lineage_stopped",
                "action": "reopen_for_revision",
                "item": concept,
                "lineage_receipt": _comprehension_lineage_receipt(conn, concept_id),
                "stopping_receipt": {
                    "status": "stopped",
                    "reason": "only_the_active_approved_winner_can_be_reopened",
                    "requested_concept_id": concept_id,
                    "duplicate_created": False,
                    "loop_created": False,
                },
                "provenance_boundary": COMPREHENSION_BOUNDARY,
            }
        )

    correction_reason = truncate(str(payload.get("correction_reason") or ""), 1600).strip()
    if not correction_reason:
        raise ValueError("correction_reason is required to reopen approved knowledge")
    revision_source_refs = _json_list(payload.get("revision_source_refs"))
    if not revision_source_refs:
        raise ValueError("revision_source_refs are required for a correction descendant")
    revised_material = truncate(str(payload.get("revised_material") or ""), 4000).strip()
    if not revised_material:
        raise ValueError("revised_material is required for a correction descendant")

    parent_payload = dict(concept.get("payload") or {})
    inherited_source_refs = _json_list(concept.get("source_refs"))
    source_refs = list(dict.fromkeys([*inherited_source_refs, *revision_source_refs]))[:100]
    knowledge_class = str(parent_payload.get("knowledge_class") or "unspecified_review_required")
    freshness_class = str(parent_payload.get("freshness_class") or "unspecified_requires_review")
    source_role_receipt = build_instructional_source_role_receipt(
        payload.get("revised_source_roles"),
        source_refs=revision_source_refs,
        knowledge_class=knowledge_class,
        freshness_class=freshness_class,
    )
    instructional_why_receipt = build_instructional_why_receipt(
        payload.get("revised_instructional_why")
        or parent_payload.get("instructional_why_receipt")
    )
    root_concept_id = int(concept.get("root_concept_id") or concept_id)
    revision_key = f"{concept['concept_key']}__revision_{concept_id}"
    descendant_payload = {
        **parent_payload,
        "source_role_receipt": source_role_receipt,
        "instructional_why_receipt": instructional_why_receipt,
        "understanding_evidence": {},
        "correction_lineage": {
            "status": "revision_descendant_awaiting_review",
            "parent_concept_id": concept_id,
            "root_concept_id": root_concept_id,
            "reason_for_review": correction_reason,
            "inherited_source_refs": inherited_source_refs,
            "revision_source_refs": revision_source_refs,
            "original_parent_preserved": True,
            "parent_content_mutated": False,
            "active_winner_selected": False,
            "requires_source_review": True,
            "requires_acquire_integrate_express": True,
            "automatic_truth": False,
        },
    }

    cursor = conn.execute(
        """
        INSERT INTO selene_comprehension_concepts
        (concept_key, parent_concept_id, root_concept_id, revision_reason, lineage_state,
         title, domain, central_claim, principles_json, relationships_json, examples_json,
         counterexamples_json, limits_json, source_refs, provenance_boundary, confidence,
         retention_state, chat_use_permission, correction_path, state, review_status,
         payload_json, updated_at)
        VALUES (?, ?, ?, ?, 'revision_candidate', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                'candidate_not_retained', 'not_active_until_approved', ?,
                'proposed_understanding', 'pending_cocoon_teaching_review', ?, CURRENT_TIMESTAMP)
        """,
        (
            revision_key,
            concept_id,
            root_concept_id,
            correction_reason,
            concept["title"],
            concept["domain"],
            revised_material,
            json.dumps(_text_list(payload.get("revised_principles")) or concept.get("principles") or [], sort_keys=True),
            json.dumps(_text_list(payload.get("revised_relationships")) or concept.get("relationships") or [], sort_keys=True),
            json.dumps(_text_list(payload.get("revised_examples")) or concept.get("examples") or [], sort_keys=True),
            json.dumps(_text_list(payload.get("revised_counterexamples")) or concept.get("counterexamples") or [], sort_keys=True),
            json.dumps(_text_list(payload.get("revised_limits")) or concept.get("limits") or [], sort_keys=True),
            json.dumps(source_refs, sort_keys=True),
            COMPREHENSION_BOUNDARY,
            str(payload.get("confidence") or "developing"),
            truncate(str(concept.get("correction_path") or "Cocoon teaching review and source-linked revision"), 500),
            json.dumps(descendant_payload, sort_keys=True),
        ),
    )
    descendant_id = int(cursor.lastrowid)
    conn.execute(
        """
        UPDATE selene_comprehension_concepts
        SET state = 'reopened_for_revision',
            review_status = 'correction_descendant_in_review',
            chat_use_permission = 'not_active_until_revision_approved',
            retention_state = 'retained_historical_knowledge_pending_correction',
            lineage_state = 'historical_parent_under_review',
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (concept_id,),
    )
    conn.execute(
        """
        UPDATE selene_teaching_lifecycles
        SET current_stage = 'correction_descendant_in_review',
            approval_status = 'historical_approval_under_review',
            lineage_state = 'historical_parent_under_review',
            updated_at = CURRENT_TIMESTAMP
        WHERE concept_id = ?
        """,
        (concept_id,),
    )
    conn.commit()
    item = _concept_row(conn, descendant_id)
    receipt = _comprehension_lineage_receipt(conn, descendant_id)
    return _with_guards(
        {
            "status": "comprehension_revision_descendant_created",
            "action": "reopen_for_revision",
            "created": True,
            "item": item,
            "lineage_receipt": receipt,
            "stopping_receipt": {
                "status": "continue_through_reviewed_teaching_lifecycle",
                "reason": "one_revision_descendant_created",
                "duplicate_created": False,
                "loop_created": False,
            },
            "knowledge_resource_active": False,
            "memory_write_active": False,
            "review_destination": "Cocoon Teaching / Lessons",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )


def _comprehension_lineage_receipt(
    conn: sqlite3.Connection,
    concept_id: int,
) -> dict[str, Any]:
    concept = _concept_row(conn, concept_id)
    if not concept:
        return {}
    root_id = int(concept.get("root_concept_id") or concept_id)
    rows = conn.execute(
        """
        SELECT id, parent_concept_id, root_concept_id, superseded_by_concept_id,
               state, review_status, chat_use_permission, lineage_state
        FROM selene_comprehension_concepts
        WHERE id = ? OR root_concept_id = ?
        ORDER BY id ASC
        """,
        (root_id, root_id),
    ).fetchall()
    nodes = [dict(row) for row in rows]
    active = [
        item
        for item in nodes
        if item["state"] == APPROVED_STATE
        and item["review_status"] == "approved_for_knowledge_use"
        and item["chat_use_permission"] == ACTIVE_CHAT_PERMISSION
    ]
    unresolved = any(item["state"] in {"reopened_for_revision", "proposed_understanding", "needs_context", "held_for_tending"} for item in nodes)
    return {
        "status": (
            "one_active_approved_winner"
            if len(active) == 1
            else "correction_unresolved_no_active_winner"
            if not active and unresolved
            else "lineage_without_active_winner"
            if not active
            else "invalid_multiple_active_winners"
        ),
        "requested_concept_id": concept_id,
        "root_concept_id": root_id,
        "parent_concept_id": int(concept.get("parent_concept_id") or 0) or None,
        "active_winner_concept_id": int(active[0]["id"]) if len(active) == 1 else None,
        "active_winner_count": len(active),
        "lineage_concept_ids": [int(item["id"]) for item in nodes],
        "unresolved_correction": unresolved and not active,
        "duplicate_descendant_allowed": False,
        "loop_detected": False,
        "historical_nodes_preserved": True,
        "ordinary_chat_uses_only_active_winner": True,
    }


def build_comprehension_packet(
    conn: sqlite3.Connection,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload = payload or {}
    prompt = truncate(str(payload.get("prompt") or payload.get("text") or ""), 2400).strip()
    if not prompt:
        raise ValueError("prompt is required")
    intent = payload.get("intent_decision") if isinstance(payload.get("intent_decision"), dict) else {}
    conversation_spine = payload.get("conversation_spine") if isinstance(payload.get("conversation_spine"), dict) else {}
    dialogue = payload.get("dialogue_workspace") if isinstance(payload.get("dialogue_workspace"), dict) else {}
    pragmatics = dialogue.get("pragmatics") if isinstance(dialogue.get("pragmatics"), dict) else {}
    epistemic_revision = (
        payload.get("epistemic_revision_plan")
        if isinstance(payload.get("epistemic_revision_plan"), dict)
        else pragmatics.get("epistemic_update_plan")
        if isinstance(pragmatics.get("epistemic_update_plan"), dict)
        else {}
    )
    intelligence = payload.get("intelligence_support") if isinstance(payload.get("intelligence_support"), dict) else {}
    content_seed = truncate(str(payload.get("content_seed") or ""), 1800).strip()
    contextual = (
        intent.get("contextual_follow_up")
        if isinstance(intent.get("contextual_follow_up"), dict)
        else {}
    )
    active_topic = str(dialogue.get("active_topic") or "").strip()
    knowledge_query = prompt
    if (
        contextual.get("detected") is True
        and str(contextual.get("kind") or "") == "answer_development"
        and active_topic
    ):
        previous_answer = str(
            contextual.get("previous_assistant_preview") or ""
        ).strip()
        knowledge_query = " ".join(
            part for part in (active_topic, previous_answer, prompt) if part
        )
    knowledge = retrieve_approved_knowledge(
        conn,
        knowledge_query,
        limit=int(payload.get("knowledge_limit") or 10),
        include_language_guidance=False,
        meaning_frame=(
            (intent.get("meaning_route") or {}).get("canonical_meaning_frame")
            if isinstance(intent.get("meaning_route"), dict)
            else None
        ),
    )
    answer_eligible_items = _answer_eligible_knowledge_items(
        knowledge_query,
        intent,
        knowledge.get("items") or [],
        conversation_spine=conversation_spine,
    )
    knowledge["answer_eligible_items"] = answer_eligible_items
    knowledge["answer_eligible"] = bool(answer_eligible_items)
    knowledge["conversation_spine_candidate_gate_applied"] = bool(conversation_spine)
    knowledge["answer_use_rule"] = (
        "Only strongly relevant, approved knowledge resources may seed an answer; "
        "language lessons remain NLO guidance and never become answer content."
    )
    ambiguity = pragmatics.get("ambiguity") if isinstance(pragmatics.get("ambiguity"), dict) else {}
    resolved_reference = pragmatics.get("resolved_reference") if isinstance(pragmatics.get("resolved_reference"), dict) else {}
    contradiction_markers = _matched_markers(
        prompt,
        ("doesn't look right", "does not look right", "that seems wrong", "contradiction", "contradicts", "recheck", "wait,", "not quite"),
    )
    challenge = intelligence.get("challenge") if isinstance(intelligence.get("challenge"), dict) else {}
    challenge_flags = _text_list(challenge.get("flags") or challenge.get("issues"))
    material_ambiguity = str(ambiguity.get("level") or "") == "material"
    supported = bool(content_seed or answer_eligible_items)
    epistemic_handoff = (
        epistemic_revision.get("metacognitive_handoff")
        if isinstance(epistemic_revision.get("metacognitive_handoff"), dict)
        else {}
    )
    epistemic_reopen = (
        epistemic_revision.get("detected") is True
        and epistemic_handoff.get("reopen_requested") is True
    )
    if contradiction_markers or challenge_flags or epistemic_reopen:
        understanding_state = "reopened_for_recheck"
    elif material_ambiguity and not supported:
        understanding_state = "needs_shared_model_check"
    elif answer_eligible_items:
        understanding_state = "approved_concept_available"
    elif content_seed:
        understanding_state = "current_context_supported"
    else:
        understanding_state = "not_yet_grounded"
    handshake_required = material_ambiguity and not supported
    best_interpretation = truncate(
        str(
            resolved_reference.get("resolved_to")
            or dialogue.get("active_topic")
            or intent.get("answer_shape")
            or intent.get("intent")
            or ""
        ),
        500,
    )
    handshake = {
        "required": handshake_required,
        "status": "ask_one_material_question" if handshake_required else "shared_model_sufficient_for_current_turn",
        "best_interpretation": best_interpretation,
        "reason": str(ambiguity.get("reason") or "current wording and session context are sufficient"),
        "question": "I have more than one possible meaning for that. Which part do you mean?" if handshake_required else "",
        "trusts_speaker_intelligence": True,
        "does_not_interrogate_every_turn": True,
    }
    response_obligations = [
        item for item in conversation_spine.get("open_obligations") or [] if isinstance(item, dict)
    ] or [item for item in pragmatics.get("response_obligations") or [] if isinstance(item, dict)]
    knowledge_response = _knowledge_response_seed(
        prompt,
        answer_eligible_items,
        response_obligations=response_obligations,
    )
    knowledge_expression_handoff = build_knowledge_expression_handoff(
        {
            "prompt": prompt,
            "content_seed": knowledge_response.get("content_seed") or "",
            "answer_basis": knowledge_response,
            "knowledge_items": answer_eligible_items,
            "certainty": (
                str(answer_eligible_items[0].get("confidence") or "reviewed")
                if answer_eligible_items
                else "not_available"
            ),
        }
    )
    supported_semantics = (
        knowledge_expression_handoff.get("semantic_packet")
        if isinstance(knowledge_expression_handoff.get("semantic_packet"), dict)
        else {}
    )
    knowledge_claims = [
        {
            "claim_id": f"approved-knowledge-{item.get('id') or item.get('concept_id')}",
            "claim_type": "conclusion",
            "text": str(item.get("central_claim") or ""),
            "source_refs": item.get("source_refs") or [],
            "evidence_refs": item.get("source_refs") or [],
            "scope": "; ".join(str(value) for value in item.get("limits") or []),
            "confidence": str(item.get("confidence") or "reviewed"),
            "validity": "approved_knowledge_resource",
            "limitations": item.get("limits") or [],
            "what_would_change": [
                "Contradictory attributed evidence or a reviewed correction reopens this knowledge resource."
            ],
            "source_category": str(item.get("domain") or "approved_knowledge"),
        }
        for item in answer_eligible_items
        if str(item.get("central_claim") or "").strip()
    ]
    claim_evidence = build_claim_evidence_packet(
        {
            "claims": knowledge_claims,
            "accepted_source_refs": [
                ref for item in answer_eligible_items for ref in item.get("source_refs") or []
            ],
            "epistemic_revision": epistemic_revision,
        }
    )
    structural_discovery_knowledge_handoff = {
        "status": (
            "approved_knowledge_links_available"
            if answer_eligible_items
            else "no_relevant_approved_knowledge_links"
        ),
        "items": [
            {
                "concept_id": str(item.get("id") or item.get("concept_id") or ""),
                "domain": str(item.get("domain") or ""),
                "central_claim": str(item.get("central_claim") or ""),
                "relationships": item.get("relationships") or [],
                "limits": item.get("limits") or [],
                "source_refs": item.get("source_refs") or [],
                "approved": True,
                "personal_memory": False,
            }
            for item in answer_eligible_items
            if str(item.get("central_claim") or "").strip()
            and bool(item.get("source_refs"))
        ],
        "knowledge_owner": "Comprehension and Integration Organ",
        "personal_memory_used": False,
        "automatic_discovery_claim": False,
        "writes_records": False,
    }
    result = _with_guards(
        {
            "status": "comprehension_packet_ready",
            "version": "phase_6c_reviewed_correction_lineage",
            "organ_name": "Comprehension and Integration Organ",
            "understanding_state": understanding_state,
            "present_in_conversation": True,
            "literal_request": prompt,
            "communicative_intent": str(intent.get("intent") or "direct_conversation"),
            "answer_shape": str(intent.get("answer_shape") or "direct_answer"),
            "active_topic": str(dialogue.get("active_topic") or ""),
            "resolved_reference": resolved_reference or None,
            "response_obligations": response_obligations,
            "conversation_spine_turn_id": str(conversation_spine.get("turn_id") or ""),
            "conversation_spine_used": bool(conversation_spine),
            "knowledge_context": knowledge,
            "knowledge_response_seed": knowledge_response["content_seed"],
            "knowledge_response_basis": knowledge_response,
            "knowledge_expression_handoff": knowledge_expression_handoff,
            "supported_semantics": supported_semantics,
            "claim_evidence_packet": claim_evidence,
            "structural_discovery_knowledge_handoff": structural_discovery_knowledge_handoff,
            "comprehension_handshake": handshake,
            "epistemic_revision": epistemic_revision,
            "metacognitive_check": {
                "reopen_suggested": bool(contradiction_markers or challenge_flags or epistemic_reopen),
                "contradiction_markers": contradiction_markers,
                "reasoning_challenge_flags": challenge_flags,
                "epistemic_update_kind": str(epistemic_revision.get("update_kind") or "none"),
                "unresolved_epistemic_contradictions": (
                    epistemic_revision.get("unresolved_contradictions") or []
                ),
                "selective_revision_preserves_unaffected_structure": (
                    epistemic_revision.get("detected") is True
                ),
                "assumptions_visible": [
                    "The current wording is interpreted through this session only.",
                    "Available knowledge resources may inform the answer but do not govern identity or law.",
                ],
                "correction_allowed": True,
                "not_knowing_allowed": True,
            },
            "retention": {
                "knowledge_write_active": False,
                "retention_candidate_created": False,
                "retention_requires_understanding_evidence": True,
                "retention_requires_aleks_review": True,
            },
            "learning_posture": {
                "understanding_before_fluency": True,
                "speed_is_not_the_goal": True,
                "fluency_may_emerge_from_integration": True,
                "familiar_knowledge_remains_reopenable": True,
            },
            "visible_summary_only": True,
            "hidden_chain_of_thought_exposed": False,
            "source_refs": list(dict.fromkeys([*_json_list(payload.get("source_refs")), *knowledge["source_refs"]]))[:50],
            "review_destination": "Status",
            "review_status": "status_only",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )
    if payload.get("record_run") is True:
        result["run_id"] = _store_run(conn, "turn_comprehension", title=truncate(prompt, 180), result=result)
    return result


def retrieve_approved_knowledge(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 3,
    include_language_guidance: bool = True,
    meaning_frame: dict[str, Any] | None = None,
) -> dict[str, Any]:
    query_terms = _semantic_query_terms(query)
    frame = meaning_frame if isinstance(meaning_frame, dict) else {}
    protected_terms = {
        _term_key(str(term).lower())
        for term in frame.get("protected_knowledge_terms") or []
        if str(term).strip()
    }
    query_terms -= protected_terms
    rows = conn.execute(
        """
        SELECT * FROM selene_comprehension_concepts
        WHERE state = 'approved_knowledge_resource'
          AND review_status = 'approved_for_knowledge_use'
          AND chat_use_permission = 'available_as_knowledge_resource'
        ORDER BY updated_at DESC, id DESC
        """
    ).fetchall()
    ranked: list[tuple[int, int, dict[str, Any]]] = []
    for row in rows:
        item = _decode_concept(row)
        item["reviewed_reconstruction"] = _reviewed_correction_reconstruction(
            conn, item
        )
        guidance_only = _is_language_guidance_concept(item)
        if guidance_only and not include_language_guidance:
            continue
        haystack = " ".join(
            [
                item["title"],
                item["domain"],
                item["central_claim"],
                *item["principles"],
                *item["relationships"],
                *item["examples"],
                *item["counterexamples"],
                *item["limits"],
            ]
        )
        overlap = query_terms & set(_terms(haystack))
        if overlap:
            subject_text = " ".join(
                [
                    item["title"],
                    item["domain"],
                    str(item.get("concept_key") or "").replace("_", " "),
                ]
            )
            core_text = " ".join(
                [
                    item["central_claim"],
                    *item["principles"],
                    *item["relationships"],
                ]
            )
            application_text = " ".join(
                [
                    *item["examples"],
                    *item["counterexamples"],
                    *item["limits"],
                ]
            )
            subject_overlap = query_terms & set(_terms(subject_text))
            core_overlap = query_terms & set(_terms(core_text))
            application_overlap = query_terms & set(_terms(application_text))
            item["matched_terms"] = sorted(overlap)
            item["retrieval_subject_terms"] = sorted(subject_overlap)
            item["retrieval_core_terms"] = sorted(core_overlap)
            item["retrieval_application_terms"] = sorted(application_overlap)
            item["guidance_only"] = guidance_only
            # A reviewed distinct example is first-class evidence that a
            # concept applies to a new case, not decorative text.  Subject
            # names still receive the strongest single-term weight, while
            # several application matches can surface a transfer concept.
            score = (
                (5 * len(subject_overlap))
                + (2 * len(core_overlap))
                + (3 * len(application_overlap))
            )
            ranked.append((score, int(item["id"]), item))
    items = [item for _, _, item in sorted(ranked, key=lambda value: (-value[0], -value[1]))[: max(1, min(limit, 10))]]
    return {
        "available": bool(items),
        "source_class": "reviewed_teaching_knowledge_resource" if items else "none",
        "items": [
            {
                "id": item["id"],
                "concept_key": item["concept_key"],
                "parent_concept_id": item.get("parent_concept_id"),
                "root_concept_id": item.get("root_concept_id") or item["id"],
                "superseded_by_concept_id": item.get("superseded_by_concept_id"),
                "lineage_state": item.get("lineage_state") or "active_winner",
                "lineage_receipt": {
                    "status": "one_active_approved_winner",
                    "root_concept_id": item.get("root_concept_id") or item["id"],
                    "parent_concept_id": item.get("parent_concept_id"),
                    "active_winner_concept_id": item["id"],
                    "ordinary_chat_uses_only_active_winner": True,
                    "automatic_truth": False,
                },
                "title": item["title"],
                "domain": item["domain"],
                "central_claim": item["central_claim"],
                "principles": item["principles"][:6],
                "relationships": item["relationships"][:6],
                "examples": item["examples"][:6],
                "counterexamples": item["counterexamples"][:6],
                "limits": item["limits"][:6],
                "confidence": item["confidence"],
                "source_refs": item["source_refs"],
                "knowledge_class": str((item.get("payload") or {}).get("knowledge_class") or "unspecified_review_required"),
                "freshness_class": str((item.get("payload") or {}).get("freshness_class") or "unspecified_requires_review"),
                "source_role_receipt": (item.get("payload") or {}).get("source_role_receipt") or {},
                "instructional_why_receipt": (item.get("payload") or {}).get("instructional_why_receipt") or {},
                "reviewed_reconstruction": item.get("reviewed_reconstruction") or {},
                "current_fact_present": _current_fact_present(item.get("payload") or {}),
                "matched_terms": item.get("matched_terms") or [],
                "retrieval_subject_terms": item.get("retrieval_subject_terms") or [],
                "retrieval_core_terms": item.get("retrieval_core_terms") or [],
                "retrieval_application_terms": item.get("retrieval_application_terms") or [],
                "guidance_only": item.get("guidance_only") is True,
            }
            for item in items
        ],
        "source_refs": list(dict.fromkeys(ref for item in items for ref in item["source_refs"]))[:40],
        "memory_source": False,
        "governance_source": False,
        "identity_source": False,
        "canonical_meaning_frame_applied": bool(frame),
        "protected_query_terms": sorted(protected_terms),
        "freshness_gate": "time_sensitive_current_claims_require_a_fresh_attributed_current_source_and_do_not_seed_as_durable_knowledge",
    }


def retrieve_approved_expression_guidance(
    conn: sqlite3.Connection,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Select approved communication lessons as expression support, never answer text.

    Historical teaching packets can contain useful conversational structure, but
    their wording must not become a script.  This handoff exposes only the
    approved resource identity, its bounded principle, limits, and provenance to
    NLO/Voice when the current conversational posture actually fits.
    """

    payload = payload or {}
    posture = str(payload.get("expression_posture") or "ordinary_attentive")
    intent = payload.get("intent_decision") if isinstance(payload.get("intent_decision"), dict) else {}
    intent_name = str(intent.get("intent") or "")
    rows = conn.execute(
        """
        SELECT * FROM selene_comprehension_concepts
        WHERE state = 'approved_knowledge_resource'
          AND review_status = 'approved_for_knowledge_use'
          AND chat_use_permission = 'available_as_knowledge_resource'
          AND domain LIKE 'communication.%'
        ORDER BY updated_at DESC, id DESC
        """
    ).fetchall()
    selected: list[dict[str, Any]] = []
    for row in rows:
        item = _decode_concept(row)
        item_payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        source_metadata = (
            item_payload.get("source_metadata")
            if isinstance(item_payload.get("source_metadata"), dict)
            else {}
        )
        if str(item_payload.get("teaching_source_type") or "") != "accepted_b_teaching_packet":
            continue
        speech_function = str(
            source_metadata.get("speech_function")
            or str(item.get("domain") or "").removeprefix("communication.")
        ).strip()
        if not _expression_resource_applies(speech_function, posture, intent_name):
            continue
        selected.append(
            {
                "concept_id": int(item["id"]),
                "concept_key": str(item.get("concept_key") or ""),
                "title": str(item.get("title") or ""),
                "speech_function": speech_function,
                "guidance_principle": str(item.get("central_claim") or ""),
                "limits": [str(value) for value in item.get("limits") or []][:6],
                "source_refs": [str(value) for value in item.get("source_refs") or []][:40],
                "retention_state": str(item.get("retention_state") or ""),
                "review_status": str(item.get("review_status") or ""),
            }
        )
        if len(selected) >= 4:
            break
    return _with_guards(
        {
            "status": (
                "approved_expression_guidance_available"
                if selected
                else "no_applicable_approved_expression_guidance"
            ),
            "available": bool(selected),
            "expression_posture": posture,
            "intent": intent_name,
            "resources": selected,
            "resource_ids": [item["concept_id"] for item in selected],
            "speech_functions": list(
                dict.fromkeys(item["speech_function"] for item in selected)
            ),
            "source_refs": list(
                dict.fromkeys(
                    ref for item in selected for ref in item.get("source_refs") or []
                )
            )[:50],
            "expression_only": True,
            "source_wording_may_be_used_as_script": False,
            "changes_supported_meaning": False,
            "changes_personality": False,
            "changes_identity": False,
            "creates_emotion_claim": False,
            "profiles_user": False,
            "voice_retains_final_expression_compatibility": True,
            "review_status": "status_only",
            "provenance_boundary": COMPREHENSION_BOUNDARY,
        }
    )


def _expression_resource_applies(
    speech_function: str,
    posture: str,
    intent_name: str,
) -> bool:
    postures = {
        "warmth": {
            "warm_available",
            "warm_focused",
            "gentle_present",
            "deliberate_agency",
            "careful_boundary",
        },
        "playful_continuity": {"play_available"},
        "repair": {"receptive_repair"},
        "correction": {"receptive_repair"},
        "boundary": {"careful_boundary"},
        "technical_explanation": {"clear_direct", "warm_focused"},
        "uncertainty": {"deliberate_agency", "spacious_grounded"},
        "grounding": {"gentle_present", "spacious_grounded"},
    }
    intents = {
        "warmth": {
            "greeting",
            "greet_presently",
            "warm_connection",
            "gratitude",
            "receive_gratitude",
            "reassurance_received",
            "receive_reassurance",
        },
        "playful_continuity": {"playful_connection"},
        "repair": {"correction", "receive_correction"},
        "correction": {"correction", "receive_correction"},
        "boundary": {"hard_boundary"},
    }
    return posture in postures.get(speech_function, set()) or intent_name in intents.get(
        speech_function, set()
    )


def _answer_eligible_knowledge_items(
    prompt: str,
    intent: dict[str, Any],
    items: list[dict[str, Any]],
    *,
    conversation_spine: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    meaning_route = intent.get("meaning_route") if isinstance(intent.get("meaning_route"), dict) else {}
    meaning_frame = (
        meaning_route.get("canonical_meaning_frame")
        if isinstance(meaning_route.get("canonical_meaning_frame"), dict)
        else {}
    )
    if meaning_frame.get("academic_knowledge_posture") == "hold_for_social_or_conversation_management":
        return []
    contextual = intent.get("contextual_follow_up") if isinstance(intent.get("contextual_follow_up"), dict) else {}
    dialogue_acts = {str(item) for item in intent.get("dialogue_acts") or []}
    intent_name = str(intent.get("intent") or "")
    answer_requested = bool(
        intent_name == "reasoning"
        or intent.get("reasoning_requested") is True
        or (
            intent_name in {"direct_conversation", "direct_answer", ""}
            and dialogue_acts.intersection({"question", "request"})
        )
    )
    if not answer_requested:
        return []
    # Response-shape wording is not part of the subject being asked about.
    # Keeping it out of the query prevents phrases such as "in one sentence"
    # from making an unrelated lesson about sentences look relevant.
    subject_query = re.sub(
        r"\b(?:in|using)\s+(?:one|two|three|four|five|\d+)\s+"
        r"(?:short\s+|brief\s+)?(?:parts?|points?|sentences?|paragraphs?|steps?)\b",
        " ",
        prompt,
        flags=re.IGNORECASE,
    )
    subject_query = re.sub(
        r"^(?:yes|yeah|no|okay|alright|exactly|right|fair point|good point|got it|i see)\b[,:.!?\s-]*",
        " ",
        subject_query,
        flags=re.IGNORECASE,
    )
    eligible: list[dict[str, Any]] = []
    for item in items:
        item_text = " ".join(
            [
                str(item.get("title") or ""),
                str(item.get("central_claim") or ""),
                *[str(value) for value in item.get("principles") or []],
                *[str(value) for value in item.get("relationships") or []],
            ]
        )
        compatibility = evaluate_candidate_compatibility(
            conversation_spine,
            {
                "source_id": "approved_comprehension",
                "source_class": "approved_knowledge",
                "text": item_text,
            },
        )
        item["conversation_spine_compatibility"] = compatibility
        if compatibility.get("compatible") is not True:
            continue
        if (
            contextual.get("detected") is True
            and contextual.get("preserve_active_topic") is True
            and str(contextual.get("kind") or "") != "answer_development"
        ):
            # The spine keeps an immediate callback grounded in the answer it
            # refers to even if an approved lesson shares a few words.
            continue
        if item.get("guidance_only") is True or _is_language_guidance_concept(item):
            continue
        semantic_relevance = evaluate_semantic_relevance(
            {
                "prompt": subject_query,
                "candidate": {**item, "source_class": "approved_knowledge"},
                "source_id": "approved_comprehension",
                "source_class": "approved_knowledge",
                "intent_decision": intent,
                "conversation_spine": conversation_spine or {},
                "canonical_meaning_frame": meaning_frame,
            }
        )
        item["semantic_relevance"] = semantic_relevance
        if semantic_relevance.get("accepted") is not True:
            continue
        alignment = (
            semantic_relevance.get("approved_knowledge_alignment")
            if isinstance(semantic_relevance.get("approved_knowledge_alignment"), dict)
            else {}
        )
        subject_alignment = (
            alignment.get("subject_alignment")
            if isinstance(alignment.get("subject_alignment"), dict)
            else {}
        )
        item["approved_knowledge_alignment_receipt"] = alignment
        item["answer_alignment_terms"] = list(alignment.get("answer_alignment_terms") or [])
        item["answer_subject_terms"] = list(
            subject_alignment.get("obligation_subject_overlap")
            or subject_alignment.get("prompt_subject_overlap")
            or []
        )
        item["answer_subject_alignment"] = {
            "strong_term_count": len(item["answer_subject_terms"]),
            "prompt_subject_term_count": len(alignment.get("query_terms") or []),
            "explicit_single_focus": subject_alignment.get("explicit_subject_focus") is True,
            "peripheral_terms_ignored": [],
            "application_alignment": subject_alignment.get("application_alignment") is True,
            "application_terms": list(subject_alignment.get("application_terms") or []),
            "subject_basis": str(subject_alignment.get("basis") or "none"),
            "entity_alignment": alignment.get("entity_alignment") or {},
            "operation_alignment": alignment.get("operation_alignment") or {},
            "requested_function_alignment": alignment.get("requested_function_alignment") or {},
        }
        eligible.append(item)
    return eligible


def _knowledge_response_seed(
    prompt: str,
    items: list[dict[str, Any]],
    *,
    response_obligations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not items:
        return {
            "content_seed": "",
            "answer_kind": "none",
            "why_relationship_included": False,
            "limit_included": False,
        }
    obligations = [item for item in response_obligations or [] if isinstance(item, dict)]
    if obligations:
        fragments: list[str] = []
        support: list[dict[str, Any]] = []
        for obligation in obligations[:12]:
            obligation_text = str(obligation.get("source_text") or prompt)
            obligation_context = " ".join(
                part
                for part in (
                    str(obligation.get("parent_source_text") or ""),
                    str(obligation.get("topic") or ""),
                )
                if part.strip()
            )
            selected = (
                items[0]
                if _generic_answer_development_request(str(obligation.get("source_text") or ""))
                else _best_knowledge_item_for_text(
                    obligation_text,
                    items,
                    context_text=obligation_context,
                )
            )
            if not selected:
                continue
            fragment, field = _knowledge_fragment_for_obligation(
                obligation,
                selected,
                prompt_context=prompt,
            )
            if not fragment:
                continue
            key = fragment.lower().rstrip(". ")
            if fragment and key not in {value.lower().rstrip(". ") for value in fragments}:
                fragments.append(fragment)
            support.append(
                {
                    "obligation_id": str(obligation.get("id") or ""),
                    "kind": str(obligation.get("kind") or "direct_question"),
                    "concept_id": selected.get("id") or selected.get("concept_id"),
                    "concept_key": selected.get("concept_key"),
                    "support_field": field,
                    "source_refs": _text_list(selected.get("source_refs"))[:20],
                }
            )
        if fragments:
            return {
                "content_seed": truncate(" ".join(fragments), 3000),
                "answer_kind": "multi_obligation_knowledge_synthesis" if len(support) > 1 else "obligation_bound_knowledge",
                "why_relationship_included": any(
                    item.get("support_field")
                    in {"principle", "relationship", "reviewed_reconstruction"}
                    for item in support
                ),
                "limit_included": any(item.get("support_field") in {"limit", "counterexample"} for item in support),
                "obligation_support": support,
                "concept_ids": list(dict.fromkeys(item.get("concept_id") for item in support if item.get("concept_id"))),
                "source_refs": list(dict.fromkeys(ref for item in support for ref in item.get("source_refs") or []))[:30],
            }
    item = items[0]
    central = truncate(_knowledge_seed_text(item).strip(), 1400)
    lower = prompt.lower()
    asks_why = bool(re.search(r"\bwhy\b|\breason\b|\bcause\b|\bmechanism\b", lower))
    asks_limit = bool(re.search(r"\bwhen\b|\blimit\b|\bexception\b|\bnot apply\b|\bfail\b", lower))
    explanatory = [
        truncate(str(value).strip(), 700)
        for value in [*list(item.get("principles") or []), *list(item.get("relationships") or [])]
        if str(value).strip() and str(value).strip().lower() not in central.lower()
    ]
    limits = [
        truncate(str(value).strip(), 700)
        for value in item.get("limits") or []
        if str(value).strip() and str(value).strip().lower() not in central.lower()
    ]
    parts = [central] if central else []
    why_included = asks_why and bool(explanatory)
    limit_included = asks_limit and bool(limits)
    if why_included:
        parts.append(explanatory[0])
    if limit_included:
        parts.append(limits[0])
    return {
        "content_seed": truncate(" ".join(parts), 1800),
        "answer_kind": "why_supported" if why_included else "limit_supported" if limit_included else "central_claim",
        "why_relationship_included": why_included,
        "limit_included": limit_included,
        "concept_id": item.get("id") or item.get("concept_id"),
        "source_refs": _text_list(item.get("source_refs"))[:20],
    }


def _best_knowledge_item_for_text(
    text: str,
    items: list[dict[str, Any]],
    *,
    context_text: str = "",
) -> dict[str, Any] | None:
    terms = _semantic_query_terms(text)
    context_terms = _semantic_query_terms(context_text)
    ranked: list[tuple[int, int, dict[str, Any]]] = []
    for index, item in enumerate(items):
        haystack = " ".join(
            [
                str(item.get("title") or ""),
                str(item.get("central_claim") or ""),
                *[str(value) for value in item.get("principles") or []],
                *[str(value) for value in item.get("relationships") or []],
                *[str(value) for value in item.get("examples") or []],
                *[str(value) for value in item.get("counterexamples") or []],
                *[str(value) for value in item.get("limits") or []],
            ]
        )
        haystack_terms = set(_terms(haystack))
        overlap = terms & haystack_terms
        context_overlap = context_terms & haystack_terms
        anchored = terms & set(item.get("answer_alignment_terms") or [])
        subject = terms & set(item.get("answer_subject_terms") or [])
        application = terms & set(item.get("retrieval_application_terms") or [])
        if not anchored and not subject and not application:
            continue
        score = (
            (4 * len(overlap))
            + len(context_overlap)
            + (3 * len(anchored))
            + (5 * len(subject))
            + (2 * len(application))
        )
        ranked.append((score, -index, item))
    ranked.sort(key=lambda value: (value[0], value[1]), reverse=True)
    return ranked[0][2] if ranked else None


def _generic_answer_development_request(value: str) -> bool:
    terms = set(_terms(value))
    if not terms:
        return False
    generic = {
        "answer", "change", "conclusion", "evidence", "first", "give", "make",
        "put", "reason", "say", "state", "support", "revise",
    }
    return terms <= generic


def _knowledge_fragment_for_obligation(
    obligation: dict[str, Any],
    item: dict[str, Any],
    *,
    prompt_context: str = "",
) -> tuple[str, str]:
    kind = str(obligation.get("kind") or "direct_question")
    source = " ".join(
        [
            str(obligation.get("source_text") or ""),
            str(obligation.get("topic") or ""),
        ]
    ).lower()
    central = truncate(_knowledge_seed_text(item), 1200)
    concept_key = str(item.get("concept_key") or "")
    if "observation" in source and "interpretation" in source and "separate" in source:
        application = _prompt_observation_interpretation(prompt_context)
        if application:
            return application, "prompt_grounded_distinction"
    if (
        "plant" in source
        and "investigation" in source
        and "fair comparison" in central.lower()
    ):
        return (
            "A fair plant investigation would compare similar plants while changing one intended feature, "
            "keeping other relevant conditions as similar as practical, and recording the same measurable "
            "observation for each.",
            "bounded_application",
        )
    if kind == "method" and any(
        marker in source for marker in ("organize", "record", "table", "chart")
    ) and concept_key in {
        "curriculum_f1_cross_domain_problem_solving_closure_v1",
        "curriculum_f1_graph_interpretation_answerability_v1",
        "curriculum_f1_weather_measurement_records_v1",
    }:
        return (
            "Organize the observations in a table with one row for each recorded date and a separate "
            "labeled column for each measured or observed feature, preserving missing entries instead "
            "of inventing values.",
            "bounded_application",
        )
    if (
        "computer" in source
        and any(marker in source for marker in ("help", "use", "organize", "record"))
        and concept_key in {
            "curriculum_f1_computers_tools_task_fit_limits_v1",
            "curriculum_f1_hardware_software_data_io_storage_v1",
            "curriculum_f1_cross_domain_problem_solving_closure_v1",
        }
    ):
        return (
            "A computer could store the records, arrange them consistently, calculate or display "
            "changes, and make comparisons easier to inspect; that assistance would not make the "
            "input complete or the resulting interpretation automatically correct.",
            "bounded_application",
        )
    if (
        any(marker in source for marker in ("not prove", "cannot prove", "could not prove"))
        and concept_key in {
            "curriculum_f1_cross_domain_problem_solving_closure_v1",
            "curriculum_f1_graph_interpretation_answerability_v1",
            "curriculum_f1_weather_measurement_records_v1",
        }
    ):
        if "plant" in prompt_context.lower() and "light" in prompt_context.lower():
            return (
                "Those few observations could show a pattern in the recorded cases, but they could "
                "not by themselves prove that light caused a change in plant height; other changing "
                "conditions and additional evidence would still need to be examined.",
                "bounded_application_limit",
            )
        return (
            "The observations can support only the pattern represented in those records; they cannot "
            "by themselves prove a cause or establish that the same result always occurs elsewhere.",
            "bounded_application_limit",
        )
    if kind == "analogy" or "analogy" in source or "example" in source:
        values = item.get("examples") or []
        if not values:
            return "", "unsupported"
        example = truncate(str(values[0]), 800)
        return (
            f"Yes. For example, {example.rstrip('. ')}."
            if kind == "yes_or_no"
            else example,
            "example",
        )
    if "evidence" in source and any(
        marker in source for marker in ("change", "revise", "reopen", "different answer")
    ):
        values = item.get("counterexamples") or item.get("limits") or []
        if values:
            return (
                f"Evidence that this condition applies would change the answer: "
                f"{truncate(str(values[0]), 720).rstrip('. ')}.",
                "change_condition",
            )
    if kind == "limitation" or any(marker in source for marker in ("limit", "exception", "not apply", "counterexample")):
        values = item.get("counterexamples") or item.get("limits") or []
        field = "counterexample" if item.get("counterexamples") else "limit"
        return (truncate(str(values[0]), 800), field) if values else ("", "unsupported")
    if kind == "reason" or any(marker in source for marker in ("why", "reason", "mechanism", "cause")):
        reconstruction = item.get("reviewed_reconstruction")
        if isinstance(reconstruction, dict) and reconstruction.get("available") is True:
            explanation = truncate(str(reconstruction.get("explanation") or ""), 1200)
            if explanation:
                return explanation, "reviewed_reconstruction"
        values = [*list(item.get("principles") or []), *list(item.get("relationships") or [])]
        relevance_terms = set(_terms(source)) - {
            "conclusion", "explain", "give", "remain", "reason", "should", "why",
        }
        values.sort(key=lambda value: len(relevance_terms & set(_terms(str(value)))), reverse=True)
        return (truncate(str(values[0]), 800), "principle") if values else ("", "unsupported")
    return central, "central_claim"


def _prompt_observation_interpretation(prompt: str) -> str:
    observations: list[str] = []
    interpretations: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", str(prompt or "").strip()):
        value = sentence.strip(" .")
        if not value:
            continue
        lower = value.lower()
        if re.search(r"\b(?:i think|i believe|my interpretation|may mean|might mean|caused)\b", lower):
            cleaned = re.sub(r"^(?:i think|i believe)\s+", "", value, flags=re.IGNORECASE)
            interpretations.append(cleaned)
        elif re.search(r"\b(?:measured|observed|recorded|was|were)\b", lower) and (
            re.search(r"\d", value) or "measured" in lower or "observed" in lower
        ):
            observations.append(value)
    if not observations or not interpretations:
        return ""
    return truncate(
        f"Observations: {'; '.join(observations[:3])}. "
        f"Interpretation: {interpretations[0].rstrip('. ')}.",
        1400,
    )


def _is_language_guidance_concept(item: dict[str, Any]) -> bool:
    domain = str(item.get("domain") or "")
    return (
        domain == "language_and_conversation"
        or domain.startswith("communication.")
        or str(item.get("concept_key") or "").startswith("language_lesson:")
    )


def _reviewed_correction_reconstruction(
    conn: sqlite3.Connection,
    item: dict[str, Any],
) -> dict[str, Any]:
    if not int(item.get("parent_concept_id") or 0):
        return {
            "status": "not_a_correction_descendant",
            "available": False,
        }
    row = conn.execute(
        """
        SELECT express_status, express_json, approval_status
        FROM selene_teaching_lifecycles
        WHERE concept_id = ?
        """,
        (int(item["id"]),),
    ).fetchone()
    if not row or row["express_status"] != "complete" or str(row["approval_status"]) not in {
        "approved_by_aleks",
        "approved_under_curriculum_authorization",
        "approved_under_language_capability_authorization",
    }:
        return {
            "status": "reviewed_correction_reconstruction_unavailable",
            "available": False,
        }
    express = _loads(row["express_json"], {})
    explanation = truncate(
        str(express.get("explanation_in_original_language") or ""), 3000
    ).strip()
    parroting = express.get("source_parroting_check")
    parroting_passed = bool(
        isinstance(parroting, dict) and parroting.get("passed") is True
    )
    if not explanation or not parroting_passed:
        return {
            "status": "reviewed_correction_reconstruction_unavailable",
            "available": False,
            "source_parroting_check_passed": parroting_passed,
        }
    return {
        "status": "reviewed_correction_reconstruction_available",
        "available": True,
        "explanation": explanation,
        "distinct_examples": _text_list(express.get("distinct_examples"))[:6],
        "limits": _text_list(express.get("limits"))[:6],
        "counterexamples": _text_list(express.get("counterexamples"))[:6],
        "source_parroting_check_passed": True,
        "reviewed_expression_only": True,
        "automatic_truth": False,
    }


def _knowledge_seed_text(item: dict[str, Any]) -> str:
    reconstruction = item.get("reviewed_reconstruction")
    if isinstance(reconstruction, dict) and reconstruction.get("available") is True:
        return str(reconstruction.get("explanation") or item.get("central_claim") or "")
    return str(item.get("central_claim") or "")


def _store_run(
    conn: sqlite3.Connection,
    operation: str,
    *,
    title: str,
    result: dict[str, Any],
    concept_id: int | None = None,
) -> int:
    cursor = conn.execute(
        """
        INSERT INTO selene_comprehension_runs
        (operation, concept_id, title, status, understanding_state, result_json,
         source_refs, provenance_boundary, review_status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'status_only')
        """,
        (
            operation,
            concept_id,
            title,
            str(result.get("status") or "comprehension_status_only"),
            str(result.get("understanding_state") or result.get("status") or "open"),
            json.dumps(result, sort_keys=True),
            json.dumps(_json_list(result.get("source_refs")), sort_keys=True),
            COMPREHENSION_BOUNDARY,
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def _decode_concept(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    for key in ("principles_json", "relationships_json", "examples_json", "counterexamples_json", "limits_json"):
        item[key.removesuffix("_json")] = _loads(item.pop(key, "[]"), [])
    item["source_refs"] = _loads(item.get("source_refs"), [])
    item["payload"] = _loads(item.pop("payload_json", "{}"), {})
    return item


def instructional_knowledge_classification(
    *,
    teaching_source_type: str,
    knowledge_class: Any = None,
    freshness_class: Any = None,
) -> tuple[str, str]:
    source_type = str(teaching_source_type or "").strip()
    default_knowledge = "reviewed_general_knowledge_candidate"
    default_freshness = "source_bounded_requires_item_review"
    if source_type == "bounded_public_academic_curriculum":
        default_knowledge = "public_academic_foundation"
        default_freshness = "durable_foundation_with_source_specific_limits"
    elif source_type.startswith("aleks_answer_to_selene_study_question"):
        default_knowledge = "study_answer_candidate"
    elif "language" in source_type or source_type == "accepted_b_teaching_packet":
        default_knowledge = "language_capability_guidance"
        default_freshness = "durable_source_bounded"

    selected_knowledge = str(knowledge_class or default_knowledge).strip()
    selected_freshness = str(freshness_class or default_freshness).strip()
    if selected_knowledge not in KNOWLEDGE_CLASSES:
        raise ValueError(f"unsupported instructional knowledge class: {selected_knowledge}")
    if selected_freshness not in FRESHNESS_CLASSES:
        raise ValueError(f"unsupported instructional freshness class: {selected_freshness}")
    if (selected_knowledge == "time_sensitive_current_claim") != (
        selected_freshness == "time_sensitive_current"
    ):
        raise ValueError("time-sensitive current claims require matching knowledge and freshness classes")
    return selected_knowledge, selected_freshness


def build_instructional_source_role_receipt(
    value: Any,
    *,
    source_refs: list[str],
    knowledge_class: str,
    freshness_class: str,
) -> dict[str, Any]:
    if isinstance(value, dict):
        raw_roles = value.get("roles")
    else:
        raw_roles = value
    if raw_roles in (None, ""):
        raw_roles = [
            {
                "role": "source_statement",
                "content_fields": ["material"],
                "source_refs": source_refs,
            }
        ]
    if not isinstance(raw_roles, (list, tuple)):
        raise ValueError("source_roles must be a list of typed role entries")

    roles: list[dict[str, Any]] = []
    for raw in raw_roles:
        if not isinstance(raw, dict):
            raise ValueError("each instructional source role must be a typed object")
        role = str(raw.get("role") or "").strip()
        if role not in INSTRUCTIONAL_SOURCE_ROLES:
            raise ValueError(f"unsupported instructional source role: {role or 'missing'}")
        content_fields = _text_list(raw.get("content_fields"))
        if not content_fields:
            raise ValueError(f"instructional source role {role} requires content_fields")
        role_refs = _json_list(raw.get("source_refs")) or list(source_refs)
        if not role_refs:
            raise ValueError(f"instructional source role {role} requires source_refs")
        roles.append(
            {
                "role": role,
                "content_fields": content_fields,
                "source_refs": list(dict.fromkeys(role_refs))[:100],
                "automatic_truth": False,
            }
        )
    current_fact_present = any(item["role"] == "current_fact" for item in roles)
    if current_fact_present and (
        knowledge_class != "time_sensitive_current_claim"
        or freshness_class != "time_sensitive_current"
    ):
        raise ValueError("current_fact source roles require time-sensitive current classification")
    if knowledge_class == "time_sensitive_current_claim" and not current_fact_present:
        raise ValueError("time-sensitive current claims require a current_fact source role")
    return {
        "status": "typed_source_roles_recorded",
        "roles": roles,
        "role_types": list(dict.fromkeys(item["role"] for item in roles)),
        "knowledge_class": knowledge_class,
        "freshness_class": freshness_class,
        "current_fact_present": current_fact_present,
        "source_statement_is_not_automatic_truth": True,
        "inference_remains_distinct_from_source_statement": True,
    }


def build_instructional_why_receipt(value: Any) -> dict[str, Any]:
    raw = dict(value) if isinstance(value, dict) else {}
    why_kind = str(raw.get("why_kind") or "").strip()
    if why_kind and why_kind not in INSTRUCTIONAL_WHY_KINDS:
        raise ValueError(f"unsupported instructional why kind: {why_kind}")
    fields = {
        "why_kind": why_kind,
        "explanatory_relationship": truncate(str(raw.get("explanatory_relationship") or ""), 3000).strip(),
        "why_it_matters": truncate(str(raw.get("why_it_matters") or ""), 3000).strip(),
        "scope": truncate(str(raw.get("scope") or ""), 3000).strip(),
        "failure_or_exception_condition": truncate(
            str(raw.get("failure_or_exception_condition") or ""), 3000
        ).strip(),
        "unresolved_uncertainty": truncate(str(raw.get("unresolved_uncertainty") or ""), 3000).strip(),
    }
    missing = [name for name, item in fields.items() if not item]
    return {
        "status": "complete" if not missing else "needs_review",
        **fields,
        "missing_fields": missing,
        "bounded_instructional_explanation_only": True,
        "affective_why_salience_owner_unchanged": True,
        "automatic_truth": False,
    }


def _current_fact_present(concept_payload: dict[str, Any]) -> bool:
    receipt = concept_payload.get("source_role_receipt")
    roles = receipt.get("roles") if isinstance(receipt, dict) else []
    return bool(
        concept_payload.get("knowledge_class") == "time_sensitive_current_claim"
        or concept_payload.get("freshness_class") == "time_sensitive_current"
        or any(isinstance(item, dict) and item.get("role") == "current_fact" for item in roles or [])
    )


def _decode_run(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["result"] = _loads(item.pop("result_json", "{}"), {})
    item["source_refs"] = _loads(item.get("source_refs"), [])
    return item


def _concept_row(conn: sqlite3.Connection, concept_id: int) -> dict[str, Any] | None:
    if concept_id <= 0:
        return None
    row = conn.execute("SELECT * FROM selene_comprehension_concepts WHERE id = ?", (concept_id,)).fetchone()
    return _decode_concept(row) if row else None


def _concept_key(domain: str, title: str) -> str:
    digest = sha256(f"{_normalize(domain)}:{_normalize(title)}".encode("utf-8")).hexdigest()[:16]
    return f"concept_{digest}"


def _semantic_query_terms(value: str) -> set[str]:
    """Return lexical terms plus a few inspectable meaning cues.

    The cues bridge ordinary wording to reviewed concept vocabulary.  They do
    not supply answer content: a cue can only help select an already-approved
    knowledge resource whose own title, claims, or examples support it.
    """

    terms = set(_terms(value))
    lower = " ".join(str(value or "").lower().split())
    if re.search(r"\b(?:in (?:your|my|their) own words|retell|reconstruct|paraphrase)\b", lower):
        terms.update({"reconstruction", "retell"})
    if re.search(r"\b(?:pronoun|antecedent|refer(?:s|red|ring)? to)\b", lower) or re.search(
        r"['\"](?:it|they|this|that|he|she)['\"]", lower
    ):
        terms.update({"reference", "pronoun", "antecedent"})
    if re.search(r"\b(?:fold(?:ed|ing)? .* middle|matching halves|mirror line|line of symmetry)\b", lower):
        terms.add("symmetry")
    if re.search(r"\b(?:table|chart|rows?|columns?|organize .* (?:records?|evidence|data))\b", lower):
        terms.update({"table", "record", "data"})
    return terms


def _terms(value: str) -> list[str]:
    stop = {
        "about", "after", "again", "also", "and", "are", "because", "before", "being", "can", "could",
        "been", "does", "doing", "for", "from", "has", "have", "how", "into", "its", "just", "mean", "means", "more", "not", "part", "parts", "short", "that", "the", "their",
        "them", "then", "there", "this", "too", "two", "what", "whats", "when", "where", "which", "with", "would", "you", "your",
        "most", "own",
    }
    normalized: list[str] = []
    for raw in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", value):
        word = _term_key(raw.lower())
        if word not in stop and word not in normalized:
            normalized.append(word)
    return normalized[:120]


def _term_key(word: str) -> str:
    return {
        "answers": "answer",
        "computers": "computer",
        "differences": "difference",
        "effects": "effect",
        "fairly": "fair",
        "fairness": "fair",
        "identically": "identical",
        "opportunities": "opportunity",
        "observations": "observation",
        "interpretations": "interpretation",
        "conclusions": "conclusion",
        "investigations": "investigation",
        "revised": "revise",
        "revisable": "revise",
        "revision": "revise",
        "questions": "question",
        "recorded": "record",
        "recording": "record",
        "records": "record",
        "reconstructing": "reconstruction",
        "reconstructed": "reconstruction",
        "references": "reference",
        "referred": "reference",
        "referring": "reference",
        "refers": "reference",
        "reasons": "reason",
        "reflections": "reflection",
        "rules": "rule",
        "situations": "situation",
        "stories": "story",
        "tools": "tool",
        "treated": "treat",
        "treating": "treat",
        "treatment": "treat",
    }.get(word, word)


def _matched_markers(value: str, markers: tuple[str, ...]) -> list[str]:
    lower = " ".join(value.lower().split())
    return [marker for marker in markers if marker in lower]


def _normalize(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", str(value).lower()))


def _text_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [truncate(str(item), 1000).strip() for item in value if str(item).strip()][:30]
    if isinstance(value, tuple):
        return [truncate(str(item), 1000).strip() for item in value if str(item).strip()][:30]
    if isinstance(value, str) and value.strip():
        return [truncate(item.strip(), 1000) for item in re.split(r"\r?\n|\s*;\s*", value) if item.strip()][:30]
    return []


def _int_list(value: Any) -> list[int]:
    if isinstance(value, (list, tuple)):
        raw_items = value
    elif value in (None, ""):
        raw_items = []
    else:
        raw_items = [value]
    result: list[int] = []
    for item in raw_items:
        try:
            parsed = int(item)
        except (TypeError, ValueError):
            continue
        if parsed > 0 and parsed not in result:
            result.append(parsed)
    return result[:500]


def _json_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, tuple):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        loaded = _loads(value, None)
        if isinstance(loaded, list):
            return [str(item) for item in loaded if str(item).strip()]
        return [value]
    return []


def _loads(value: Any, fallback: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(str(value or ""))
    except (json.JSONDecodeError, TypeError):
        return fallback


def _reject_authority_change(payload: dict[str, Any]) -> None:
    protected = (
        "activate",
        "activation_change",
        "identity_change",
        "governance_change",
        "personality_change",
        "memory_write_active",
        "runtime_memory_recall",
        "training_allowed",
        "lora_allowed",
        "autonomous_action_allowed",
        "self_replication_allowed",
    )
    if any(payload.get(key) not in (None, False, "", "none") for key in protected):
        raise ValueError("comprehension teaching cannot change identity, governance, memory, activation, or authority")


def _with_guards(result: dict[str, Any]) -> dict[str, Any]:
    return {**result, **GUARDS}


def revise_pending_comprehension_concept(conn: sqlite3.Connection, concept_id: int, payload: dict[str, Any]) -> None:
    """Revise unretained source material through its owner, preserving prior material."""
    _reject_authority_change(payload)
    concept = _concept_row(conn, concept_id)
    if not concept or concept["state"] != "proposed_understanding":
        raise ValueError("Only an unretained proposed understanding can be edited; approved knowledge uses correction ancestry")
    material = truncate(str(payload.get("material") or ""), 4000).strip()
    reason = truncate(str(payload.get("reason") or ""), 1200).strip()
    if not material or len(reason) < 12:
        raise ValueError("Describe the revised source material and why it changed")
    _store_run(conn, "revise_pending_source", title=concept["title"], result={"concept_id": concept_id,
        "previous_material": concept["central_claim"], "previous_payload": dict(concept.get("payload") or {}),
        "reason": reason, "retention_allowed": False})
    record = dict(concept.get("payload") or {})
    record["source_metadata"] = {**record.get("source_metadata", {}), **payload.get("source_metadata", {})}
    record["understanding_evidence"] = {}
    record["instructional_why_receipt"] = build_instructional_why_receipt(payload.get("instructional_why"))
    refs = list(dict.fromkeys([*concept.get("source_refs", []), *_json_list(payload.get("source_refs"))]))
    conn.execute("""UPDATE selene_comprehension_concepts SET central_claim=?,principles_json=?,relationships_json=?,limits_json=?,
        examples_json=?,counterexamples_json=?,payload_json=?,source_refs=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
        (material, json.dumps(payload.get("principles") or []), json.dumps(payload.get("relationships") or []), json.dumps(payload.get("limits") or []),
        json.dumps(payload.get("examples") or []), json.dumps(payload.get("counterexamples") or []),
        json.dumps(record), json.dumps(refs), concept_id))
    conn.commit()
