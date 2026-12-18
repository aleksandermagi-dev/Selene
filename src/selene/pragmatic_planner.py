from __future__ import annotations

import re
from hashlib import sha256
from typing import Any

from .answer_ownership import current_preference_requested, enrich_obligation_ownership
from .capability_self_assessment import capability_status_request_signal
from .conversation_signals import (
    correction_signal,
    explicit_conversational_closure_request,
    explicit_humor_request,
)
from .contextual_speech import recent_comparison_requested
from .registry import truncate
from .meaning_router import interpret_teaching_situation, split_unquoted_text


PRAGMATIC_BOUNDARY = (
    "conversation_pragmatics_and_response_coverage_only_no_memory_identity_profile_authority_or_hidden_reasoning"
)

GUARDS: dict[str, Any] = {
    "activation_change": "none",
    "memory_write_active": False,
    "runtime_memory_recall": False,
    "raw_a_import_allowed": False,
    "training_allowed": False,
    "lora_allowed": False,
    "autonomous_action_allowed": False,
    "self_replication_allowed": False,
}

CONTENT_STOP_WORDS = {
    "a", "about", "and", "are", "as", "at", "be", "but", "can", "could", "did", "do", "does", "for",
    "from", "how", "i", "if", "in", "is", "it", "me", "my", "of", "on", "or", "please", "should", "so",
    "that", "the", "this", "to", "we", "what", "when", "where", "which", "who", "why", "will", "with",
    "would", "you", "your", "selene",
}

GENERIC_ALIGNMENT_TERMS = {
    "answer", "approach", "best", "change", "changed", "explain", "first", "give", "make", "matter", "name", "next", "question", "reason",
    "result", "say", "second", "step", "tell", "then",
}


def build_pragmatic_plan(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    prompt = truncate(str(payload.get("prompt") or payload.get("text") or ""), 2400)
    conversation_spine = (
        payload.get("conversation_spine")
        if isinstance(payload.get("conversation_spine"), dict)
        else {}
    )
    intent = payload.get("intent_decision") if isinstance(payload.get("intent_decision"), dict) else {}
    dialogue = payload.get("dialogue_workspace") if isinstance(payload.get("dialogue_workspace"), dict) else {}
    pragmatics = dialogue.get("pragmatics") if isinstance(dialogue.get("pragmatics"), dict) else {}
    questions = [
        truncate(str(item), 480)
        for item in pragmatics.get("question_units") or []
        if str(item).strip() and not _is_response_format_directive(str(item))
    ]
    open_loops = [
        item
        for item in dialogue.get("open_loops") or []
        if isinstance(item, dict)
        and item.get("eligible_current_turn") is not False
        and str(item.get("lifecycle_state") or "") not in {"closed", "completed", "superseded"}
    ]
    new_ids = {str(item) for item in dialogue.get("new_loop_ids") or [] if str(item)}
    relevant_loops = [item for item in open_loops if not new_ids or str(item.get("id") or "") in new_ids]
    reference = pragmatics.get("resolved_reference") if isinstance(pragmatics.get("resolved_reference"), dict) else None
    indirect = pragmatics.get("indirect_request") if isinstance(pragmatics.get("indirect_request"), dict) else {}
    input_interpretation = (
        pragmatics.get("input_interpretation")
        if isinstance(pragmatics.get("input_interpretation"), dict)
        else {}
    )
    utterance_units = [item for item in pragmatics.get("utterance_units") or [] if isinstance(item, dict)] or _utterance_units(prompt)
    correction = pragmatics.get("correction_refinement") if isinstance(pragmatics.get("correction_refinement"), dict) else {}
    contextual = pragmatics.get("contextual_follow_up") if isinstance(pragmatics.get("contextual_follow_up"), dict) else {}
    implicit = _implicit_meaning(prompt, previous_available=pragmatics.get("previous_turn_available") is True)
    ellipsis = _ellipsis_resolution(prompt, reference, str(dialogue.get("active_topic") or ""))
    obligations = _question_obligations(questions, relevant_loops)
    obligations.extend(_unit_obligations(utterance_units, obligations, correction, str(dialogue.get("active_topic") or "")))
    if intent.get("self_state_requested") is True or str(intent.get("intent") or "") == "self_state":
        specialized: list[dict[str, Any]] = []
        for item in obligations:
            source_text = str(item.get("source_text") or "")
            if _contains_self_state_check_in(source_text):
                specialized.append(
                    {
                        **item,
                        "kind": "self_state_check_in",
                        "coverage_terms": _self_state_context_terms(source_text),
                        "goal": "answer_present_state_and_named_context",
                    }
                )
            elif _contains_session_summary_request(source_text):
                specialized.append({**item, "kind": "session_summary", "coverage_terms": [], "goal": "summarize_current_session"})
            elif len(obligations) == 1 and str(item.get("kind") or "") == "direct_question":
                specialized.append({**item, "kind": "self_state_check_in", "coverage_terms": [], "goal": "answer_present_state"})
            else:
                specialized.append(item)
        obligations = specialized
    elif str(contextual.get("kind") or "") == "rephrase_request":
        obligations = [
            {
                **item,
                "kind": "rephrase_request" if str(item.get("kind") or "") == "direct_question" else item.get("kind"),
                "coverage_terms": [] if str(item.get("kind") or "") == "direct_question" else item.get("coverage_terms") or [],
                "goal": "rephrase_previous_answer" if str(item.get("kind") or "") == "direct_question" else item.get("goal"),
            }
            for item in obligations
        ]
    if not obligations and (indirect.get("detected") is True or implicit.get("inferred") is True):
        inferred_goal = str(implicit.get("goal") or "respond_to_request")
        obligations.append(
            {
                "id": _obligation_id(prompt, 0),
                "loop_id": "",
                "kind": "implied_request",
                "source_text": prompt,
                "topic": str(dialogue.get("active_topic") or ""),
                "coverage_terms": _content_terms(prompt),
                "required": True,
                "inference_level": "bounded",
                "goal": inferred_goal,
            }
        )
    if (
        not obligations
        and intent.get("content_response_requested") is True
        and intent.get("social_turn") is not True
    ):
        obligations.append(
            {
                "id": _obligation_id(prompt, 0),
                "loop_id": "",
                "kind": "direct_question" if "?" in prompt else "direct_request",
                "source_text": prompt,
                "topic": str(dialogue.get("active_topic") or ""),
                "coverage_terms": _content_terms(prompt),
                "required": True,
                "inference_level": "literal",
                "goal": "answer_content_request",
            }
        )
    obligations.extend(
        _participation_obligations(
            prompt,
            intent,
            contextual,
            obligations,
        )
    )
    spine_obligations = [
        item
        for item in conversation_spine.get("open_obligations") or []
        if isinstance(item, dict)
    ]
    if spine_obligations:
        # Once the turn spine exists, downstream organs share its obligation
        # identities instead of reconstructing a slightly different list.
        obligations = [dict(item) for item in spine_obligations]
    thread_braid = (
        conversation_spine.get("thread_braid")
        if isinstance(conversation_spine.get("thread_braid"), dict)
        else pragmatics.get("thread_braid")
        if isinstance(pragmatics.get("thread_braid"), dict)
        else {}
    )
    obligations = _bind_obligations_to_threads(obligations, thread_braid)
    obligations = [
        enrich_obligation_ownership(item, intent_decision=intent)
        for item in obligations
    ]
    obligations = _canonicalize_obligations(obligations, prompt)
    obligation_ledger = _obligation_ledger(prompt, obligations)
    content_seed = truncate(str(payload.get("content_seed") or ""), 1800)
    response_units = [
        {
            "id": _obligation_id(sentence, index),
            "kind": "supported_content",
            "text": sentence,
            "source": "supplied_content_seed",
            "required": True,
        }
        for index, sentence in enumerate(_sentences(content_seed)[:8])
    ]
    ambiguity = _ambiguity_posture(prompt, reference, implicit, ellipsis, input_interpretation)
    return _with_guards(
        {
            "status": "pragmatic_plan_ready",
            "version": "v4_canonical_obligation_ledger",
            "conversation_spine_turn_id": str(conversation_spine.get("turn_id") or ""),
            "conversation_spine_used": bool(conversation_spine),
            "literal_utterance": prompt,
            "dialogue_act": str(intent.get("dialogue_act") or intent.get("intent") or "direct_conversation"),
            "inferred_goal": str(implicit.get("goal") or intent.get("answer_shape") or "respond_directly"),
            "implicit_meaning": implicit,
            "ellipsis_resolution": ellipsis,
            "resolved_reference": reference,
            "utterance_units": utterance_units,
            "correction_refinement": correction,
            "response_obligations": obligations,
            "obligation_sequence": [str(item.get("id") or "") for item in obligations],
            "obligation_ledger": obligation_ledger,
            "thread_braid": thread_braid,
            "thread_traversal": thread_braid.get("turn_traversal") or [],
            "response_units": response_units,
            "answer_strategy": ambiguity["answer_strategy"],
            "ambiguity": ambiguity,
            "meaning_constraints": [
                "answer the literal request before optional expansion",
                "treat implied meaning as bounded inference, not fact",
                "preserve supplied content and uncertainty",
                "leave unsupported questions visibly open",
                "carry explicit corrections into the relevant obligation only",
                "preserve visible topic branches, returns, dependencies, and landings",
            ],
            "response_constraints": _response_constraints(pragmatics, correction, obligations),
            "session_scoped_only": True,
            "visible_summary_only": True,
            "hidden_chain_of_thought_exposed": False,
            "provenance_boundary": PRAGMATIC_BOUNDARY,
        }
    )


def evaluate_response_coverage(
    plan: dict[str, Any] | None,
    candidate_text: str,
    *,
    conversation_spine: dict[str, Any] | None = None,
    supported_semantics: dict[str, Any] | None = None,
    epistemic_composition: dict[str, Any] | None = None,
    resolution_evidence: list[dict[str, Any]] | None = None,
    answer_operations: dict[str, Any] | None = None,
) -> dict[str, Any]:
    plan = plan if isinstance(plan, dict) else {}
    candidate = truncate(str(candidate_text or ""), 3000)
    obligations = [
        item
        for item in plan.get("response_obligations") or []
        if isinstance(item, dict)
    ]
    # Imported at evaluation time to avoid coupling pragmatic-plan creation to
    # the later supported-meaning selection pass.
    from .selective_formation_braid import map_supported_semantics_to_obligations
    from .semantic_fulfillment import evaluate_operation_fulfillment

    semantic_coverage = map_supported_semantics_to_obligations(
        supported_semantics,
        obligations,
    )
    semantic_matches = semantic_coverage.get("matched_unit_ids") or {}
    operation_packet = answer_operations if isinstance(answer_operations, dict) else {}
    operation_results = {
        str(item.get("obligation_id") or ""): item
        for item in operation_packet.get("results") or []
        if isinstance(item, dict) and str(item.get("obligation_id") or "")
    }
    composition_parts = {
        str(item.get("obligation_id") or ""): item
        for item in (epistemic_composition or {}).get("parts") or []
        if isinstance(item, dict) and str(item.get("obligation_id") or "")
    }
    items: list[dict[str, Any]] = []
    answered_loop_ids: list[str] = []
    for obligation in obligations:
        obligation_candidate = _candidate_without_request_echo(
            candidate,
            str(obligation.get("source_text") or ""),
        )
        candidate_lower = obligation_candidate.lower()
        candidate_terms = set(_content_terms(obligation_candidate, limit=80))
        expected = {str(item).lower() for item in obligation.get("coverage_terms") or [] if str(item)}
        overlap = sorted(expected & candidate_terms)
        lexical_score = len(overlap) / len(expected) if expected else 0.0
        kind = str(obligation.get("kind") or "direct_question")
        signal_score = _answer_signal_score(kind, candidate_lower)
        minimum_term_matches = 2 if len(expected) >= 6 else 1
        distinctive_expected = expected - GENERIC_ALIGNMENT_TERMS
        distinctive_overlap = sorted(distinctive_expected & candidate_terms)
        topic_terms = set(_content_terms(str(obligation.get("topic") or ""))) - GENERIC_ALIGNMENT_TERMS
        topic_overlap = sorted(topic_terms & candidate_terms)
        distinctive_alignment = not distinctive_expected or bool(distinctive_overlap or topic_overlap)
        semantic_match = len(overlap) >= minimum_term_matches and distinctive_alignment
        requested_item_count = int(obligation.get("requested_count") or 0) or _requested_item_count(
            str(obligation.get("source_text") or "").lower()
        )
        signal_can_stand_alone = (
            kind == "self_state_check_in" and not expected
        ) or kind in {
            "rephrase_request", "closure", "choice_or_priority", "constraint_preservation",
            "preference", "conditional_disagreement",
        } or (
            kind == "reason" and not distinctive_expected
        ) or (
            kind in {"method", "session_summary"} and requested_item_count > 0
        )
        signal_required = kind in {
            "analogy",
            "constraint_preservation",
            "limitation",
            "reason",
            "requested_output",
            "requested_section",
        }
        score = lexical_score
        if semantic_match and signal_score > 0:
            score = min(1.0, lexical_score + 0.25)
        elif signal_can_stand_alone:
            score = max(score, signal_score)
        special_semantic_gate = _special_semantic_gate(
            kind,
            candidate_lower,
            distinctive_alignment=distinctive_alignment,
            expected_terms=expected,
            request_text=" ".join(
                [
                    str(obligation.get("source_text") or ""),
                    str(obligation.get("parent_source_text") or ""),
                ]
            ).lower(),
            requested_count=requested_item_count,
        )
        visible_text_addressed = bool(candidate.strip()) and special_semantic_gate and (
            semantic_match and (not signal_required or signal_score > 0)
            or signal_can_stand_alone and signal_score > 0
            or kind in {"correction_update", "yes_or_no", "session_summary"} and signal_score > 0
        )
        obligation_id = str(obligation.get("id") or "")
        typed_operation_result = operation_results.get(obligation_id, {})
        semantic_fulfillment = (
            evaluate_operation_fulfillment(
                obligation,
                obligation_candidate,
                typed_operation_result,
            )
            if typed_operation_result
            else {}
        )
        matched_semantic_unit_ids = [
            str(item) for item in semantic_matches.get(obligation_id) or []
        ]
        performance_gate_required = kind in {
            "humor",
            "closure",
            "method",
            "requested_output",
            "session_summary",
        }
        semantic_addressed = bool(
            candidate.strip()
            and matched_semantic_unit_ids
            and (special_semantic_gate or not performance_gate_required)
        )
        obligation_language = " ".join(
            [
                str(obligation.get("source_text") or ""),
                str(obligation.get("parent_source_text") or ""),
            ]
        ).lower()
        quantitative_required = bool(
            re.search(r"\b(?:how many|altogether|calculate|count|total)\b", obligation_language)
        )
        quantitative_answer_present = bool(
            re.search(
                r"\b(?:\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|"
                r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)\b",
                candidate_lower,
            )
        )
        if quantitative_required and not quantitative_answer_present:
            visible_text_addressed = False
            semantic_addressed = False
        composition_part = composition_parts.get(obligation_id, {})
        missing_resolution_visible = _visible_missing_ground_resolution(
            obligation_candidate,
            obligation,
            composition_part,
        )
        owner_resolution = _matching_owner_resolution(
            obligation,
            # Owner evidence is already bound to this current-turn obligation.
            # Compare it with the full visible candidate so a legitimate answer
            # may repeat the subject of the user's question; request-echo
            # stripping remains in force for ordinary lexical coverage above.
            candidate,
            resolution_evidence,
        )
        owner_semantic_alignment = _owner_resolution_semantically_addresses(
            obligation,
            owner_resolution,
            candidate,
        )
        if (
            owner_resolution.get("resolution_kind") == "answer"
            and owner_semantic_alignment
        ):
            semantic_addressed = True
        if (
            str(composition_part.get("epistemic_state") or "") == "missing_ground"
            and missing_resolution_visible
            and owner_resolution.get("resolution_kind") != "answer"
        ):
            visible_text_addressed = False
            semantic_addressed = False
        heuristic_addressed = visible_text_addressed or semantic_addressed
        if semantic_fulfillment:
            # A canonical obligation ID or nearby prose is only a claim that an
            # operation was performed. Typed owner output plus visible semantic
            # realization is the proof.
            addressed = semantic_fulfillment.get("fulfilled") is True
            explicit_hold = bool(
                not addressed
                and semantic_fulfillment.get("missing_state_visible") is True
            )
            supported_route = bool(
                not addressed
                and semantic_fulfillment.get("supported_route_visible") is True
            )
        else:
            addressed = heuristic_addressed
            explicit_hold = bool(not addressed and missing_resolution_visible)
            supported_route = bool(
                owner_resolution.get("resolution_kind") == "supported_route"
                or explicit_hold
                and _visible_supported_route(obligation_candidate, composition_part)
            )
        resolved_for_release = bool(addressed or explicit_hold or supported_route)
        resolution_state = (
            "answered"
            if addressed
            else "supported_route"
            if supported_route
            else "explicitly_held"
            if explicit_hold
            else "unresolved"
        )
        loop_id = str(obligation.get("loop_id") or "")
        if addressed and loop_id:
            answered_loop_ids.append(loop_id)
        items.append(
            {
                "obligation_id": obligation_id,
                "loop_id": loop_id,
                "kind": kind,
                "answer_act": str(obligation.get("answer_act") or ""),
                "responsible_owner": str(obligation.get("responsible_owner") or ""),
                "answer_domain": str(obligation.get("answer_domain") or ""),
                "requested_response_functions": [
                    str(item)
                    for item in obligation.get("requested_response_functions") or []
                    if str(item)
                ],
                "answer_ownership_classified": obligation.get("answer_ownership_classified") is True,
                "addressed": addressed,
                "resolved_for_release": resolved_for_release,
                "resolution_state": resolution_state,
                "explicitly_held": explicit_hold,
                "supported_route_present": supported_route,
                "owner_resolution_evidence": owner_resolution,
                "owner_resolution_semantic_alignment": owner_semantic_alignment,
                "visible_text_addressed": visible_text_addressed,
                "semantic_addressed": semantic_addressed,
                "heuristic_addressed_before_typed_fulfillment": heuristic_addressed,
                "typed_operation_required": bool(semantic_fulfillment),
                "semantic_fulfillment": semantic_fulfillment,
                "matched_semantic_unit_ids": matched_semantic_unit_ids,
                "semantic_match_basis": (semantic_coverage.get("match_basis") or {}).get(obligation_id) or [],
                "coverage_basis": (
                    "typed_operation_visible_semantic_fulfillment"
                    if semantic_fulfillment and addressed
                    else "typed_operation_precise_missing_state"
                    if semantic_fulfillment and (explicit_hold or supported_route)
                    else "typed_operation_not_visibly_fulfilled"
                    if semantic_fulfillment
                    else
                    "visible_text_and_supported_semantics"
                    if visible_text_addressed and semantic_addressed
                    else "supported_semantics"
                    if semantic_addressed
                    else "visible_text"
                    if visible_text_addressed
                    else "unresolved"
                ),
                "coverage_score": round(score, 3),
                "matched_terms": overlap,
                "matched_distinctive_terms": distinctive_overlap,
                "matched_topic_terms": topic_overlap,
                "required_terms": sorted(expected),
                "minimum_term_matches": minimum_term_matches,
                "semantic_alignment_required": not signal_can_stand_alone,
                "answer_signal_required": signal_required,
                "distinctive_alignment_required": bool(distinctive_expected),
                "status": "addressed" if addressed else "still_open",
            }
        )
    required = [item for item in items if item.get("status")]
    addressed_count = sum(1 for item in required if item["addressed"])
    obligation_coverage_complete = addressed_count == len(required)
    resolved_count = sum(1 for item in required if item["resolved_for_release"])
    obligation_resolution_complete = resolved_count == len(required)
    if conversation_spine:
        # Imported at evaluation time to keep the spine free to construct its
        # initial pragmatic plan without a module-import cycle.
        from .conversation_spine import spine_response_alignment

        spine_alignment = spine_response_alignment(conversation_spine, candidate)
    else:
        spine_alignment = {
            "status": "conversation_spine_not_supplied",
            "aligned": True,
            "required": False,
            "matched_terms": [],
            "distinctive_terms": [],
        }
    semantic_grounding_override = bool(
        candidate.strip()
        and semantic_coverage.get("all_required_covered") is True
        and obligation_coverage_complete
    )
    answer_bearing_alignment = bool(required) or semantic_coverage.get("packet_supported") is True
    grounding_unresolved = int(
        spine_alignment.get("required") is True
        and spine_alignment.get("aligned") is not True
        and not semantic_grounding_override
        and answer_bearing_alignment
    )
    release_grounding_unresolved = int(
        spine_alignment.get("required") is True
        and spine_alignment.get("aligned") is not True
        and not semantic_grounding_override
        and answer_bearing_alignment
        and not obligation_resolution_complete
    )
    return _with_guards(
        {
            "status": "response_coverage_checked",
            "candidate_present": bool(candidate.strip()),
            "obligation_count": len(required),
            "addressed_count": addressed_count,
            "resolved_count": resolved_count,
            "all_required_addressed": obligation_coverage_complete and grounding_unresolved == 0,
            "unresolved_count": len(required) - addressed_count + grounding_unresolved,
            # "Resolved" remains answer-semantic: a safe hold may permit
            # release, but it is not an answer and must not report completion.
            "all_required_resolved": obligation_coverage_complete and grounding_unresolved == 0,
            "all_required_release_safe": obligation_resolution_complete and release_grounding_unresolved == 0,
            "unresolved_release_count": len(required) - resolved_count + release_grounding_unresolved,
            "release_resolution_states": {
                str(item.get("obligation_id") or ""): str(item.get("resolution_state") or "unresolved")
                for item in items
            },
            "explicit_holds_are_answers": False,
            "supported_routes_are_answers": False,
            "release_safety_is_answer_completion": False,
            "answered_loop_ids": answered_loop_ids,
            "items": items,
            "conversation_spine_alignment": spine_alignment,
            "conversation_spine_used": bool(conversation_spine),
            "supported_semantic_coverage": semantic_coverage,
            "answer_operations_observed": bool(operation_packet),
            "typed_operation_obligation_count": sum(
                1 for item in items if item.get("typed_operation_required") is True
            ),
            "typed_operation_fulfilled_count": sum(
                1
                for item in items
                if item.get("typed_operation_required") is True
                and item.get("addressed") is True
            ),
            "obligation_ids_are_completion_proof": False,
            "missing_ground_statements_are_answers": False,
            "semantic_grounding_override": semantic_grounding_override,
            "answer_bearing_alignment_required": answer_bearing_alignment,
            "method": (
                "conservative_visible_and_supported_semantic_obligation_and_spine_alignment"
                if conversation_spine
                else "conservative_visible_and_supported_semantic_obligation_alignment"
            ),
            "visible_summary_only": True,
            "hidden_chain_of_thought_exposed": False,
            "provenance_boundary": PRAGMATIC_BOUNDARY,
        }
    )


def _visible_missing_ground_resolution(
    candidate: str,
    obligation: dict[str, Any],
    part: dict[str, Any],
) -> bool:
    if str(part.get("epistemic_state") or "") != "missing_ground":
        return False
    lower = " ".join(candidate.lower().replace("’", "'").split())
    if not lower:
        return False
    hold_markers = (
        "i cannot",
        "i can't",
        "i do not know",
        "i don't know",
        "i do not have enough",
        "i don't have enough",
        "i'm missing",
        "i am missing",
        "still can't support",
        "still cannot support",
        "remains open",
        "not established",
    )
    if not any(marker in lower for marker in hold_markers):
        return False
    part_text = " ".join(str(part.get("text") or "").lower().split())
    if part_text and part_text in lower:
        return True
    missing_terms = set(_content_terms(str(part.get("missing_ground") or ""), limit=20))
    candidate_terms = set(_content_terms(lower, limit=100))
    if missing_terms and missing_terms & candidate_terms:
        return True
    kind = str(obligation.get("kind") or "")
    kind_markers = {
        "yes_or_no": ("yes or no", "distinguishes yes from no"),
        "analogy": ("analogy", "relationship"),
        "choice_or_priority": ("choose", "deciding outcome", "constraints"),
        "reason": ("reason", "mechanism", "explains"),
        "limitation": ("limit", "boundary", "exception", "counterexample"),
        "method": ("steps", "method", "inputs", "constraints"),
        "requested_output": ("requested part", "supported content"),
        "requested_section": ("requested section", "supported content"),
    }
    return any(marker in lower for marker in kind_markers.get(kind, ()))


def _visible_supported_route(candidate: str, part: dict[str, Any]) -> bool:
    lower = " ".join(candidate.lower().replace("’", "'").split())
    route_markers = (
        "i would need",
        "i'd need",
        "what would help",
        "what i need",
        "if you give me",
        "if you can give me",
        "the smallest useful check",
        "the next useful check",
    )
    if not any(marker in lower for marker in route_markers):
        return False
    missing_terms = set(_content_terms(str(part.get("missing_ground") or ""), limit=20))
    return not missing_terms or bool(missing_terms & set(_content_terms(lower, limit=100)))


def _matching_owner_resolution(
    obligation: dict[str, Any],
    candidate: str,
    evidence_items: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    obligation_id = str(obligation.get("id") or "")
    matches: list[dict[str, Any]] = []
    for raw in evidence_items or []:
        if not isinstance(raw, dict):
            continue
        ids = {str(item) for item in raw.get("obligation_ids") or [] if str(item)}
        if obligation_id not in ids:
            continue
        fragment = str(raw.get("text") or "").strip()
        if not fragment or not _candidate_preserves_owner_fragment(candidate, fragment):
            continue
        kind = str(raw.get("resolution_kind") or "answer")
        if kind not in {"answer", "supported_route"}:
            continue
        matches.append({
            "matched": True,
            "owner": str(raw.get("owner") or "current_turn_owner"),
            "resolution_kind": kind,
            "source_id": str(raw.get("source_id") or ""),
            "text": fragment,
            "current_turn_only": True,
        })
    for match in matches:
        if _owner_resolution_semantically_addresses(obligation, match, candidate):
            return match
    if matches:
        return matches[0]
    return {"matched": False, "resolution_kind": ""}


def _owner_resolution_semantically_addresses(
    obligation: dict[str, Any],
    resolution: dict[str, Any],
    candidate: str,
) -> bool:
    """Require owner evidence to fit this obligation, not merely the turn.

    A selected source can appear verbatim in the final candidate and still be
    unrelated to one of several requested parts.  Current-turn ownership is
    therefore necessary but not sufficient for semantic completion.
    """

    if resolution.get("matched") is not True:
        return False
    if (
        str(resolution.get("owner") or "") == "conversational_energy"
        and str(resolution.get("source_id") or "") in {"idea", "supported_idea"}
    ):
        # Conversational Energy only emits this handoff after the supplied
        # idea has been marked supported, relevant, and advancing the current
        # task. Preserve that explicit current-turn relationship even when the
        # idea uses narrower technical vocabulary than the user's question.
        return True
    obligation_terms = set(
        _content_terms(
            " ".join(
                str(obligation.get(key) or "")
                for key in ("source_text", "parent_source_text", "topic")
            ),
            limit=60,
        )
    ) - GENERIC_ALIGNMENT_TERMS
    if not obligation_terms:
        return True
    fragment_terms = set(
        _content_terms(str(resolution.get("text") or candidate), limit=100)
    ) - GENERIC_ALIGNMENT_TERMS
    overlap = obligation_terms & fragment_terms
    kind = str(obligation.get("kind") or "")
    minimum = 2 if len(obligation_terms) >= 4 else 1
    if kind in {"closure", "humor", "self_state_check_in"}:
        return _special_semantic_gate(
            kind,
            candidate.lower(),
            distinctive_alignment=bool(overlap),
            expected_terms=obligation_terms,
            request_text=str(obligation.get("source_text") or "").lower(),
        )
    return len(overlap) >= minimum


def _candidate_preserves_owner_fragment(candidate: str, fragment: str) -> bool:
    candidate_normalized = " ".join(candidate.lower().replace("’", "'").split())
    fragment_normalized = " ".join(fragment.lower().replace("’", "'").split())
    if fragment_normalized in candidate_normalized:
        return True
    fragment_terms = set(_content_terms(fragment_normalized, limit=60))
    if not fragment_terms:
        return False
    candidate_terms = set(_content_terms(candidate_normalized, limit=160))
    minimum = max(1, (len(fragment_terms) * 2 + 2) // 3)
    return len(fragment_terms & candidate_terms) >= minimum


def _question_obligations(questions: list[str], loops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    obligations: list[dict[str, Any]] = []
    unused = list(loops)
    for question in questions:
        loop = next((item for item in unused if str(item.get("question") or "").strip() == question.strip()), None)
        if loop is not None:
            unused.remove(loop)
        for part in _compound_question_parts(question):
            if _is_response_format_directive(part):
                continue
            answer_part = _strip_thread_navigation_prefix(part)
            obligations.append(
                {
                    "id": _obligation_id(answer_part, len(obligations)),
                    "loop_id": str((loop or {}).get("id") or ""),
                    "kind": _question_kind(part),
                    "source_text": answer_part,
                    "parent_source_text": question,
                    "topic": str((loop or {}).get("topic") or ""),
                    "coverage_terms": _content_terms(answer_part),
                    "required": True,
                    "inference_level": "literal",
                    "goal": "answer_question",
                }
            )
    return obligations


def _unit_obligations(
    units: list[dict[str, Any]],
    existing: list[dict[str, Any]],
    correction: dict[str, Any],
    active_topic: str,
) -> list[dict[str, Any]]:
    existing_sources = {
        " ".join(str(value or "").lower().split())
        for item in existing
        for value in (item.get("source_text"), item.get("parent_source_text"))
        if str(value or "").strip()
    }
    obligations: list[dict[str, Any]] = []
    substantive_unit_present = any(
        str(item.get("kind") or "") in {"question", "direct_request"}
        for item in units
        if isinstance(item, dict)
    )
    for index, unit in enumerate(units):
        text = truncate(str(unit.get("text") or ""), 480).strip()
        kind = str(unit.get("kind") or "statement")
        normalized_text = " ".join(text.lower().strip(" .?!").split())
        if not text or any(
            normalized_text == source.strip(" .?!")
            or len(normalized_text) >= 12 and normalized_text in source
            for source in existing_sources
        ):
            continue
        if _is_response_format_directive(text):
            continue
        if _is_thread_routing_directive(text):
            continue
        if (
            correction.get("detected") is True
            and kind in {"direct_request", "indirect_request"}
            and re.fullmatch(
                r"(?:please\s+)?(?:update|revise|adjust)\s+(?:your\s+|the\s+)?"
                r"(?:suggestion|answer|plan|recommendation)",
                text.strip(" .?!"),
                flags=re.IGNORECASE,
            )
        ):
            # Applying the corrected meaning is already the correction
            # obligation's explicit goal; a short "update your suggestion"
            # clause must not create a second obligation that can only be
            # satisfied by parroting the request words.
            continue
        if (
            kind == "indirect_request"
            and substantive_unit_present
            and re.match(r"^(?:let's|lets)\s+think\b.*\btogether[.!]?$", text, flags=re.IGNORECASE)
        ):
            # A collaborative invitation can frame a later concrete request;
            # it is not a second content obligation that the answer must quote.
            continue
        inferred_statement_kind = _request_kind(text) if kind == "statement" else ""
        request_like_statement = bool(
            kind == "statement"
            and (
                inferred_statement_kind in {"closure", "conditional_disagreement"}
                or re.search(
                r"(?:^|[):.!?]\s*)(?:(?:also|additionally)\s+)?(?:summarize|recap|calculate|count|take\s+(?:this|these)\s+in\s+order|"
                r"give|tell|show|look\s+at|compare|contrast|explain|name|revise|update|adjust|return|"
                r"recommend|choose|pick|select|suggest|propose|ask|write|make|sort|arrange|describe|identify|state|disagree|"
                r"let\s+the\s+(?:conversation|chat)\s+end|close)\b",
                text,
                flags=re.IGNORECASE,
                )
            )
        )
        if kind in {"question", "direct_request", "indirect_request"} or request_like_statement:
            request_parts = (
                _compound_question_parts(text)
                if kind == "question"
                else _structured_request_parts(text)
            )
            for part in request_parts:
                answer_part = _strip_thread_navigation_prefix(part)
                obligation_kind = (
                    _question_kind(answer_part)
                    if kind == "question"
                    else "requested_section"
                    if len(request_parts) > 1 and ":" in text and re.search(r"\b(?:parts|sections|items)\b", text, flags=re.IGNORECASE)
                    else _request_kind(answer_part)
                )
                obligations.append(
                    {
                        "id": _obligation_id(answer_part, len(existing) + len(obligations) + index),
                        "loop_id": "",
                        "kind": obligation_kind,
                        "dialogue_act": "direct_request" if request_like_statement else kind,
                        "source_text": answer_part,
                        "parent_source_text": text,
                        "topic": active_topic,
                        "coverage_terms": _content_terms(answer_part),
                        "required": True,
                        "priority": "content",
                        "inference_level": "literal" if kind == "question" else "literal_request",
                        "goal": "answer_question" if kind == "question" else "perform_requested_language_act",
                    }
                )
        elif kind == "correction":
            corrected = str(correction.get("corrected_meaning") or "")
            obligations.append(
                {
                    "id": _obligation_id(text, len(existing) + index),
                    "loop_id": "",
                    "kind": "correction_update",
                    "dialogue_act": "correction",
                    "source_text": text,
                    "topic": active_topic,
                    "coverage_terms": _content_terms(corrected or text),
                    "required": True,
                    "priority": "meaning_update",
                    "inference_level": "literal_correction",
                    "goal": "acknowledge_and_apply_corrected_meaning",
                }
            )
    return obligations


def _request_kind(text: str) -> str:
    lower = text.lower()
    if current_preference_requested(lower):
        return "preference"
    if (
        "observation" in lower
        and re.search(r"\binterpret(?:ation|ations|ing)?\b", lower)
        and re.search(r"\b(?:next\s+)?(?:check|test|observation|step)\b", lower)
    ):
        return "observation_analysis"
    if _explicit_humor_request(lower):
        return "humor"
    if (
        re.search(
            r"\b(?:write|create|compose|draft|invent|imagine|describe|revise|rewrite|make)\b",
            lower,
        )
        and re.search(
            r"\b(?:dialogue|metaphor|description|scene|paragraph|story|narrative|sentences?|pacing)\b",
            lower,
        )
    ):
        return "creative_expression"
    if re.search(
        r"\b(?:disagree|push back|challenge (?:that|the|my) (?:claim|conclusion|assumption))\b",
        lower,
    ):
        return "conditional_disagreement" if " if " in f" {lower} " else "disagreement"
    if explicit_conversational_closure_request(lower):
        return "closure"
    if re.search(r"\b(?:summarize|recap|summary|takeaways?)\b", lower):
        return "session_summary"
    if "analogy" in lower:
        return "analogy"
    if (
        "constraint" in lower
        or "without losing" in lower
        or "without dropping" in lower
        or re.search(r"\b(?:revise|update|adjust)\b.*\bonly\b.*\bpart\b.*\bchanges?\b", lower)
    ):
        return "constraint_preservation"
    if any(token in lower for token in ("compare", "contrast", "difference", "versus", " vs ")):
        return "comparison"
    if any(token in lower for token in ("explain", "why", "reason")):
        return "reason"
    if any(token in lower for token in ("steps", "walk me through", "show me how", "how to")):
        return "method"
    if any(token in lower for token in ("choose", "pick", "select", "recommend", "priority", "first")):
        return "choice_or_priority"
    if re.search(r"\b(?:name|state)\b.*\b(?:best|preferred)\s+(?:approach|option|choice)\b", lower):
        return "choice_or_priority"
    if re.match(r"^(?:then\s+|next\s+|finally\s+)?return\s+to\b", lower):
        return "callback"
    return "direct_request"


def _participation_obligations(
    prompt: str,
    intent: dict[str, Any],
    contextual: dict[str, Any],
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Declare conversational acts that must later be visibly performed.

    These are current-turn participation obligations, not factual questions.
    NLO and the social/continuity owners still author the surface; this ledger
    entry only prevents an acknowledgement or ending from being inferred from
    answer-shaped prose after the fact.
    """

    for item in existing:
        if str(item.get("kind") or "") == "closure":
            item["dialogue_act"] = "farewell"
            item["participation_act"] = "farewell"
            item["priority"] = "participation"
            item["goal"] = "visibly_close_the_current_exchange"
    existing_kinds = {str(item.get("kind") or "") for item in existing}
    dialogue_acts = {
        str(item)
        for item in intent.get("dialogue_acts") or []
        if str(item)
    }
    intent_name = str(intent.get("intent") or "")
    if intent_name:
        dialogue_acts.add(intent_name)
    additions: list[dict[str, Any]] = []

    acknowledgement_act = next(
        (
            item
            for item in (
                "gratitude",
                "affirmation",
                "reassurance_received",
            )
            if item in dialogue_acts
        ),
        "",
    )
    if acknowledgement_act and "acknowledgement" not in existing_kinds:
        additions.append(
            {
                "id": _obligation_id(
                    f"participation:{acknowledgement_act}:{prompt}",
                    len(existing) + len(additions),
                ),
                "loop_id": "",
                "kind": "acknowledgement",
                "dialogue_act": acknowledgement_act,
                "participation_act": acknowledgement_act,
                "source_text": _dialogue_act_source(prompt, acknowledgement_act),
                "topic": "",
                "coverage_terms": [],
                "required": True,
                "priority": "participation",
                "inference_level": "typed_dialogue_act",
                "goal": f"visibly_respond_to_{acknowledgement_act}",
            }
        )

    contextual_kind = str(contextual.get("kind") or "")
    if (
        (intent_name == "farewell" or "farewell" in dialogue_acts)
        and "closure" not in existing_kinds
    ):
        additions.append(
            {
                "id": _obligation_id(
                    f"participation:closure:{prompt}",
                    len(existing) + len(additions),
                ),
                "loop_id": "",
                "kind": "closure",
                "dialogue_act": "farewell",
                "participation_act": "farewell",
                "source_text": prompt,
                "topic": "",
                "coverage_terms": [],
                "required": True,
                "priority": "participation",
                "inference_level": "typed_dialogue_act",
                "goal": "visibly_close_the_current_exchange",
            }
        )
    if (
        contextual_kind == "session_summary_request"
        and "session_summary" not in existing_kinds
        and "requested_section" not in existing_kinds
    ):
        # A structured summary such as "in three parts: design, pilot,
        # condition" is already represented by its named required sections.
        # Adding an aggregate summary obligation as well would count one
        # language act twice and could make a complete answer look partial.
        additions.append(
            {
                "id": _obligation_id(
                    f"participation:summary:{prompt}",
                    len(existing) + len(additions),
                ),
                "loop_id": "",
                "kind": "session_summary",
                "dialogue_act": "session_summary_request",
                "participation_act": "session_summary_request",
                "source_text": prompt,
                "topic": "",
                "coverage_terms": [],
                "required": True,
                "priority": "participation",
                "inference_level": "bounded_session_context",
                "goal": "summarize_current_session",
            }
        )
    return additions


def _dialogue_act_source(prompt: str, act: str) -> str:
    """Keep one participation act from inheriting a neighbor's constraints."""

    patterns = {
        "gratitude": r"\b(?:thank(?:s|\s+you)?|appreciate)\b",
        "affirmation": r"\b(?:exactly|absolutely|agreed|right)\b",
        "reassurance_received": r"\b(?:that helps|feel better|reassur)\w*\b",
    }
    marker = patterns.get(str(act or ""), "")
    if not marker:
        return prompt
    for sentence in re.split(r"(?<=[.!?])\s+", str(prompt or "")):
        if re.search(marker, sentence, flags=re.IGNORECASE):
            return truncate(sentence.strip(), 480)
    return prompt


def _explicit_humor_request(lower: str) -> bool:
    return explicit_humor_request(lower)


def _bind_obligations_to_threads(
    obligations: list[dict[str, Any]],
    thread_braid: dict[str, Any],
) -> list[dict[str, Any]]:
    traversal = [item for item in thread_braid.get("turn_traversal") or [] if isinstance(item, dict)]
    if not obligations or not traversal:
        return obligations
    bound: list[tuple[int, int, dict[str, Any]]] = []
    for original_index, obligation in enumerate(obligations):
        terms = set(
            _content_terms(
                " ".join(
                    [
                        str(obligation.get("source_text") or ""),
                        str(obligation.get("topic") or ""),
                    ]
                ),
                limit=40,
            )
        )
        scored: list[tuple[int, int, dict[str, Any]]] = []
        for visit_index, visit in enumerate(traversal):
            overlap = terms & set(_content_terms(str(visit.get("text") or ""), limit=40))
            if overlap:
                scored.append((len(overlap), -visit_index, visit))
        if scored:
            scored.sort(reverse=True, key=lambda item: (item[0], item[1]))
            visit = scored[0][2]
            enriched = {
                **obligation,
                "thread_id": str(visit.get("thread_id") or ""),
                "thread_action": str(visit.get("action") or "continue"),
                "thread_traversal_index": int(visit.get("index") or original_index + 1),
                "dependency_thread_id": str(visit.get("dependency_thread_id") or ""),
            }
            bound.append((int(visit.get("index") or original_index + 1), original_index, enriched))
        else:
            bound.append((len(traversal) + original_index + 1, original_index, dict(obligation)))
    bound.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in bound]


def _response_constraints(
    pragmatics: dict[str, Any],
    correction: dict[str, Any],
    obligations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    constraints: list[dict[str, Any]] = []
    preference = str(pragmatics.get("response_preference") or "")
    if preference:
        constraints.append({"kind": "response_depth", "value": preference, "scope": "current_session_only"})
    if correction.get("detected") is True:
        constraints.append(
            {
                "kind": "correction_scope",
                "corrected_meaning": str(correction.get("corrected_meaning") or ""),
                "replaced_meaning": str(correction.get("replaced_meaning") or ""),
                "scope": "current_session_refinement_only",
            }
        )
    for obligation in obligations:
        shape = obligation.get("response_shape") if isinstance(obligation.get("response_shape"), dict) else {}
        if not shape.get("explicit"):
            continue
        constraints.append(
            {
                "kind": "obligation_response_shape",
                "obligation_id": str(obligation.get("id") or ""),
                "requested_count": int(shape.get("requested_count") or 0),
                "counted_unit": str(shape.get("counted_unit") or ""),
                "brevity": str(shape.get("brevity") or ""),
                "ordered": shape.get("ordered") is True,
                "scope": "current_turn_only",
            }
        )
    return constraints


def _question_kind(question: str) -> str:
    lower = question.lower().strip()
    if capability_status_request_signal(lower).get("requested") is True:
        return "capability_status"
    if _contains_self_state_check_in(lower):
        return "self_state_check_in"
    if _contains_session_summary_request(lower):
        return "session_summary"
    if current_preference_requested(lower):
        return "preference"
    if any(token in lower for token in ("compare", "difference", "versus", " vs ")):
        return "comparison"
    if re.search(r"\b(?:best grounded guess|best guess|current guess|provisional)\b", lower):
        return "provisional_inference"
    if re.search(
        r"\b(?:predict|prediction|forecast)\b|"
        r"\bwhat (?:would|should|might) (?:follow|happen|occur|we expect|you expect)\b|"
        r"\bwhat would we (?:see|observe) if\b",
        lower,
    ):
        return "prediction"
    if lower.startswith("why") or " why " in lower:
        return "reason"
    if re.search(
        r"\bwhat changed in how\b|"
        r"\bhow (?:can|could|do|does) (?:you|selene)\s+"
        r"(?:handle|use|apply|respond|speak|remember|work)\b",
        lower,
    ):
        return "direct_question"
    if re.search(r"\bhow (?:does|would|did)\b.{0,180}\b(?:sound|feel|look|seem)\b", lower):
        return "direct_question"
    if lower.startswith("how") or " how " in lower:
        return "method"
    if "limitation" in lower or lower.startswith("what is its limit"):
        return "limitation"
    if re.search(r"\bwhat (?:would|should) you report\b", lower):
        return "requested_output"
    situation = interpret_teaching_situation(question)
    if (situation["context"]["purpose"] == "evaluation"
            and situation["purpose_interpretation"]["basis"] == "bounded_contextual_relationship"):
        return "direct_question"
    if any(
        token in lower
        for token in (
            "which",
            "what should",
            "first",
            "priority",
            "choose",
            "pick",
            "select",
            "recommend",
        )
    ):
        return "choice_or_priority"
    if re.match(r"^(is|are|do|does|did|can|could|would|will|should|have|has)\b", lower):
        return "yes_or_no"
    return "direct_question"


def _is_response_format_directive(value: str) -> bool:
    text = " ".join(value.lower().strip(" .,:;!?").split())
    return bool(
        re.fullmatch(
            r"(?:in )?(?:one|two|three|four|five|\d+) (?:short |brief )?"
            r"(?:parts|points|sentences|paragraphs|steps)|"
            r"(?:in|using) (?:your|different) (?:own )?words",
            text,
        )
    )


def _is_thread_routing_directive(value: str) -> bool:
    """Treat explicit thread naming as routing, not visible answer content."""

    text = " ".join(value.lower().strip(" .,:;!?").split())
    return bool(
        re.fullmatch(
            r"(?:(?:pause|leave)\s+that(?:\s+for\s+now)?\s+)?"
            r"(?:separate|new)\s+topic(?:\s*[—-]\s*|\s*:\s*|\s+)?"
            r"(?:call|name|label)\s+this\s+(?:the\s+)?[a-z0-9_-]+(?:\s+thread)?"
            r"|(?:start|open)\s+(?:a\s+|the\s+)?[a-z0-9_-]+\s+thread",
            text,
        )
    )


def _strip_thread_navigation_prefix(value: str) -> str:
    stripped = re.sub(
        r"^(?:back|return|going back)\s+to\s+(?:the\s+)?"
        r"[a-z0-9_-]+(?:\s+[a-z0-9_-]+){0,3}\s+thread\s*:\s*",
        "",
        value.strip(),
        flags=re.IGNORECASE,
    ).strip()
    return stripped or value.strip()


def _contains_self_state_check_in(value: str) -> bool:
    return bool(
        re.search(
            r"\bhow are you(?: doing| feeling| holding up)?\b|\bwhat(?:'s|s| is) up(?: with you)?\b",
            value,
            flags=re.IGNORECASE,
        )
    )


def _contains_session_summary_request(value: str) -> bool:
    return recent_comparison_requested(value) or bool(
        re.search(
            r"\b(?:(?:give|tell|show)\s+(?:me|us)\s+(?:a\s+)?(?:short\s+|brief\s+)?"
            r"(?:summary|recap)|(?:summarize|sum up|recap)\s+(?:this|our|the)\s+"
            r"(?:conversation|chat)|what (?:has|have) (?:this|our) (?:conversation|chat) been about|"
            r"what have we been (?:talking|speaking) about|"
            r"(?:give|tell|show)\s+(?:me|us)\s+(?:one|two|three|four|five|\d+)\s+"
            r"(?:short\s+|brief\s+)?takeaways?\s+from\s+(?:this|our|the)\s+"
            r"(?:conversation|chat|discussion)|"
            r"what\s+(?:one|two|three|four|five|\d+)\s+facts?.*\bsettled)\b",
            value,
            flags=re.IGNORECASE,
        )
    )


def _self_state_context_terms(value: str) -> list[str]:
    remainder = re.sub(
        r"\bhow are you(?: doing| feeling| holding up)?\b|\bwhat(?:'s|s| is) up(?: with you)?\b",
        " ",
        value,
        flags=re.IGNORECASE,
    )
    return [
        term
        for term in _content_terms(remainder)
        if term not in {"feeling", "holding", "up"}
    ][:8]


def _compound_question_parts(question: str) -> list[str]:
    """Keep explicit interrogative clauses as separate visible obligations."""
    parts = _split_coordinated_acts(
        question,
        interrogative=True,
    )
    if len(parts) > 1 and re.match(
        r"^(?:if|when|assuming|given that)\b",
        parts[0],
        flags=re.IGNORECASE,
    ):
        parts = parts[1:]
    return parts or [question]


def _structured_request_parts(text: str) -> list[str]:
    summary_and_humor = re.match(
        r"^(?P<summary>(?:please\s+)?(?:give|tell|show)\s+(?:me|us)\s+"
        r"(?:\d+|one|two|three|four|five)\s+(?:short\s+|brief\s+)?"
        r"(?:takeaways?|points?|facts?)\b.+?)\s+and\s+"
        r"(?P<humor>(?:\d+|one|a|an)\s+(?:tiny\s+|little\s+|small\s+|quick\s+|short\s+)?"
        r"(?:[a-z][a-z0-9'-]*\s+){0,3}(?:joke|pun))\s*[.?!]?$",
        text,
        flags=re.IGNORECASE,
    )
    if summary_and_humor:
        return [
            summary_and_humor.group("summary").strip(" ,.?!"),
            f"Give me {summary_and_humor.group('humor').strip(' ,.?!')}",
        ]
    ordered = re.match(r"^(?:take|do|answer)\s+(?:this|these)\s+in\s+order\s*:\s*(.+)$", text, flags=re.IGNORECASE)
    if ordered:
        parts = [
            part.strip(" ,.?!")
            for part in re.split(r",\s*(?:then\s+)?|\s+then\s+", ordered.group(1), flags=re.IGNORECASE)
            if part.strip(" ,.?!")
        ]
        if len(parts) >= 2:
            return parts
    if re.match(r"^(?:if|when|unless|assuming|given that)\b", text, flags=re.IGNORECASE) and re.search(
        r"\b(?:disagree|push back|challenge)\b",
        text,
        flags=re.IGNORECASE,
    ):
        # The leading clause controls the later act; it is not an independent
        # answer request.
        return [text]
    if re.match(r"^(?:then|next|finally)\s+return\b", text, flags=re.IGNORECASE) and re.search(
        r"\band\s+(?:explain|answer|summarize)\b",
        text,
        flags=re.IGNORECASE,
    ):
        # "Return to X and explain Y" is one content act. The return phrase
        # selects the thread; it is not a separate answerable request.
        return [text]
    if "analogy" in text.lower() and re.search(r",\s*without\b", text, flags=re.IGNORECASE):
        parts = [part.strip(" ,.?!") for part in re.split(r",\s*(?=without\b)", text, maxsplit=1, flags=re.IGNORECASE)]
        return [part for part in parts if part]
    if ":" in text and re.search(r"\b(?:parts|sections|items)\b", text, flags=re.IGNORECASE):
        tail = text.split(":", 1)[1].strip()
        parts = [
            part.strip(" ,.?!")
            for part in re.split(r",\s*|\s+and\s+", tail, flags=re.IGNORECASE)
            if part.strip(" ,.?!")
        ]
        if len(parts) >= 2:
            return parts
    return _split_coordinated_acts(text, interrogative=False)


def _candidate_without_request_echo(candidate: str, source_text: str) -> str:
    """Do not let an echoed request label count as its own answer."""
    normalized_candidate = " ".join(candidate.split())
    normalized_source = " ".join(source_text.strip(" .?!").split())
    if normalized_source and normalized_candidate.lower().startswith(
        f"{normalized_source.lower()}:"
    ):
        return normalized_candidate[len(normalized_source) + 1 :].strip()
    if ":" not in candidate:
        return candidate
    lead, remainder = candidate.split(":", 1)
    if not remainder.strip() or not re.search(
        r"\b(?:answer|back to|explain|question|recap|return to|summarize)\b",
        lead,
        flags=re.IGNORECASE,
    ):
        return candidate
    lead_terms = set(_content_terms(lead, limit=30))
    source_terms = set(_content_terms(source_text, limit=30))
    if len(lead_terms & source_terms) >= 2:
        return remainder.strip()
    return candidate


def _split_coordinated_acts(text: str, *, interrogative: bool) -> list[str]:
    """Split only visibly coordinated asks, preserving ordinary noun lists."""
    action = (
        r"(?:what|which|how|why|when|where|who|"
        r"(?:please\s+)?(?:can|could|would|will|"
        r"explore|evaluate|critique|compare|contrast|explain|give|tell|show|look\s+at|list|summarize|recap|say|"
        r"recommend|choose|pick|select|name|describe|identify|state|separate|distinguish|revise|update|adjust|"
        r"calculate|count|walk|use|add|include|put|return|end|close|let|disagree|challenge))"
    )
    normalized = re.sub(
        r"(?i)\b(?:first|second|third|finally|lastly)\s*,?\s*",
        "",
        text,
    ).strip()
    normalized = re.sub(
        r"(?i)^(?:before we [^,]{2,80}|after that|at this point|for now)\s*,\s*",
        "",
        normalized,
    ).strip()
    parts = [
        part.strip(" ,.?!")
        for part in split_unquoted_text(
            normalized,
            rf"(?i)(?:;\s*|,\s*(?:and\s+)?|\s+and\s+|\s+then\s+)(?={action}\b)",
        )
        if part.strip(" ,.?!")
    ]
    if len(parts) < 2:
        return [text]
    if interrogative and text.rstrip().endswith("?"):
        parts = [f"{part}?" for part in parts]
    return parts


def _implicit_meaning(prompt: str, *, previous_available: bool) -> dict[str, Any]:
    lower = " ".join(prompt.lower().split())
    patterns = (
        (("i'm stuck", "im stuck", "i am stuck", "can't figure out", "cannot figure out"), "help_work_through"),
        (("that doesn't sound right", "that does not sound right", "something is off", "not quite"), "invite_correction_or_recheck"),
        (("i'm not sure how", "im not sure how", "i do not know how", "i don't know how"), "explain_or_help_begin"),
        (("we need to think", "let's think", "lets think"), "reason_together"),
    )
    for markers, goal in patterns:
        marker = next((item for item in markers if item in lower), "")
        if marker:
            requires_previous = goal == "invite_correction_or_recheck"
            return {
                "inferred": not requires_previous or previous_available,
                "goal": goal if not requires_previous or previous_available else "",
                "marker": marker,
                "confidence": "bounded",
                "basis": "current wording and immediate dialogue only",
                "not_treated_as_fact": True,
            }
    return {
        "inferred": False,
        "goal": "",
        "marker": "",
        "confidence": "not_inferred",
        "basis": "no bounded pragmatic marker",
        "not_treated_as_fact": True,
    }


def _ellipsis_resolution(prompt: str, reference: dict[str, Any] | None, active_topic: str) -> dict[str, Any]:
    lower = " ".join(prompt.lower().split())
    reference_marker = next(
        (item for item in ("and the other one", "the other one", "that one", "and that") if item in lower),
        "",
    )
    expansion_marker = next((item for item in ("what about", "how about", "why not") if item in lower), "")
    marker = reference_marker or expansion_marker
    if not marker:
        return {"detected": False, "marker": "", "resolved_to": "", "confidence": "not_needed"}
    if reference_marker:
        resolved_to = str((reference or {}).get("resolved_to") or "")
        source = str((reference or {}).get("source") or "")
    else:
        explicit_tail = re.split(re.escape(expansion_marker), lower, maxsplit=1)[-1].strip(" ,.?\t\n")
        resolved_to = explicit_tail or str((reference or {}).get("resolved_to") or active_topic or "")
        source = "current_utterance_explicit" if explicit_tail else str((reference or {}).get("source") or "session_active_topic")
    return {
        "detected": True,
        "marker": marker,
        "resolved_to": truncate(resolved_to, 300),
        "confidence": "bounded" if resolved_to else "unresolved",
        "source": source if resolved_to else "",
        "ask_if_materially_ambiguous": not bool(resolved_to),
    }


def _ambiguity_posture(
    prompt: str,
    reference: dict[str, Any] | None,
    implicit: dict[str, Any],
    ellipsis: dict[str, Any],
    input_interpretation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    lower = prompt.lower()
    explicit_uncertainty = any(item in lower for item in ("maybe", "i think", "not sure", "unclear"))
    unresolved_ellipsis = ellipsis.get("detected") is True and not ellipsis.get("resolved_to")
    input_ambiguities = [
        item
        for item in (input_interpretation or {}).get("ambiguities") or []
        if isinstance(item, dict)
    ]
    if input_ambiguities:
        return {
            "level": "material_input_ambiguity",
            "answer_strategy": "answer_from_unambiguous_context_or_ask_briefly_if_word_changes_answer",
            "reason": "the input detangler found more than one plausible meaning and did not choose one",
            "input_ambiguities": input_ambiguities,
        }
    if (reference or {}).get("resolution_reason") == "ordinal_has_no_available_member":
        return {
            "level": "material",
            "answer_strategy": "ask_brief_clarifying_question",
            "reason": "the requested referent is not determined by the available session alternatives",
        }
    if unresolved_ellipsis:
        return {
            "level": "material",
            "answer_strategy": "ask_brief_clarifying_question",
            "reason": "elliptical reference has no bounded session referent",
        }
    if explicit_uncertainty:
        return {
            "level": "visible_uncertainty",
            "answer_strategy": "answer_provisionally_and_leave_revision_open",
            "reason": "the user marked uncertainty in the current turn",
        }
    if implicit.get("inferred") is True or reference:
        return {
            "level": "bounded",
            "answer_strategy": "answer_with_visible_bounded_interpretation",
            "reason": "immediate dialogue supports a conservative interpretation",
        }
    return {"level": "low", "answer_strategy": "answer_directly", "reason": "literal request is sufficient"}


def _answer_signal_score(kind: str, candidate: str) -> float:
    signals = {
        "comparison": ("both", "whereas", "while", "difference", "compared", "than"),
        "reason": ("because", "since", "reason", "therefore", "so "),
        "method": ("first", "then", "through", "by ", "step", "start", "1.", "2."),
        "choice_or_priority": ("first", "start", "priority", "choose", "should", "bundle", "group"),
        "limitation": ("limit", "limitation", "but", "however", "only"),
        "requested_output": ("report", "include", "show", "state", "summary"),
        "requested_section": ("design", "pilot", "condition", "section", "part"),
        "analogy": ("analogy", "like", "similar", "think of"),
        "constraint_preservation": (
            "constraint", "must", "cannot", "do not", "does not",
            "only that part changes", "the rest", "remains", "stays",
        ),
        "yes_or_no": (
            "yes",
            "no",
            "not yet",
            "not completely",
            "not always",
            "not necessarily",
            "i agree",
            "i disagree",
            "that is",
            "that isn't",
            "that is not",
            "still hold",
            "still applies",
            "continues to",
            "changes the answer",
        ),
        "implied_request": ("can", "let's", "we can", "start", "help"),
        "direct_request": ("here", "first", "start", "use", "the answer", "result"),
        "correction_update": (
            "you're right", "you are right", "i understand the correction",
            "i understand the corrected meaning", "i have the changed meaning",
            "i'll use", "i will use", "instead",
        ),
        "self_state_check_in": ("i ", "i'm", "my ", "present", "current", "attentive", "here"),
        "rephrase_request": ("put simply", "in plain terms", "said that awkwardly", "what i mean"),
        "session_summary": ("this conversation has been about", "we have been", "we've been", "we covered", "we discussed", "recap:", "summary:", "settled points"),
        "humor": ("joke:", "pun:", "one little joke", "one quick joke"),
        "closure": ("for now", "leave it there", "stop there", "talk later", "clean stopping point", "good place to leave"),
        "callback": ("back to", "returning to", "keep", "exception"),
        "provisional_inference": (
            "best guess", "provisional", "my current guess", "i would inspect",
            "before deciding", "change my guess", "would change the guess",
        ),
        "preference": ("i'd", "i would", "my pick", "i prefer", "i'm curious", "i am curious"),
        "conditional_disagreement": (
            "i disagree", "does not follow", "doesn't follow", "not supported", "not justified"
        ),
    }
    return 0.5 if any(token in candidate for token in signals.get(kind, ())) else 0.0


def _special_semantic_gate(
    kind: str,
    candidate: str,
    *,
    distinctive_alignment: bool,
    expected_terms: set[str],
    request_text: str = "",
    requested_count: int = 0,
) -> bool:
    if kind == "humor":
        return bool(re.search(r"\b(?:joke|pun)\s*:", candidate))
    if kind == "closure":
        return bool(
            re.search(
                r"\b(?:for now|leave (?:it|the conversation) (?:here|there)|"
                r"good place to (?:leave|stop)|clean stopping point|talk (?:later|soon)|"
                r"we can (?:pause|stop|leave it))\b",
                candidate,
            )
        )
    if kind in {"method", "requested_output"}:
        requested_count = requested_count or _requested_item_count(request_text)
        if requested_count > 1:
            numbered = {
                int(item)
                for item in re.findall(r"(?:^|\s)([1-9])\s*[.):]", candidate)
            }
            named = sum(
                1
                for marker in ("first", "second", "third", "fourth", "fifth")[:requested_count]
                if re.search(rf"\b{marker}\b", candidate)
            )
            return len(numbered) >= requested_count or named >= requested_count
    if kind == "session_summary":
        requested_count = requested_count or _requested_item_count(request_text)
        if requested_count > 1:
            numbered = {
                int(item)
                for item in re.findall(r"(?:^|\s)([1-9])\s*[.):]", candidate)
            }
            named = sum(
                1
                for marker in ("first", "second", "third", "fourth", "fifth")[:requested_count]
                if re.search(rf"\b{marker}\b", candidate)
            )
            return len(numbered) >= requested_count or named >= requested_count
    if kind == "provisional_inference":
        return bool(
            re.search(
                r"\b(?:best guess|provisional|current guess|change my guess|"
                r"would change (?:my|the) guess)\b",
                candidate,
            )
        )
    if kind == "constraint_preservation":
        return bool(
            re.search(
                r"\b(?:constraint\b|only (?:that|this|the) part changes?|"
                r"the rest (?:of [^.;]{1,80} )?(?:stays?|remains?) (?:the )?same|"
                r"the rest [^.;]{0,80}\b(?:stays?|remains?)\b)",
                candidate,
            )
        )
    if kind == "yes_or_no":
        expected_present = bool(expected_terms)
        expected_stance_only = (
            expected_present
            and not distinctive_alignment
            and expected_terms
            <= {
                "agree", "agreement", "believe", "confident", "correct",
                "right", "sure", "think", "true",
            }
        )
        return bool(
            re.search(
                r"^(?:(?:got it|understood|all right|okay|fair)[.!,:;]?\s+)?"
                r"(?:yes|no|not yet)\b|\b(?:i agree|i disagree|that is correct|that is not correct|"
                r"not completely|not always|not necessarily|i would|i would not|i do|i do not|"
                r"(?:the\s+)?(?:aim|plan|idea|recommendation)\s+still\s+holds?|"
                r"(?:the\s+)?(?:aim|plan|idea|recommendation)\s+still\s+applies|"
                r"(?:the\s+)?(?:new\s+)?evidence\s+changes?\s+the\s+answer)\b",
                candidate.strip(),
            )
        ) and (distinctive_alignment or not expected_present or expected_stance_only)
    if kind == "correction_update":
        expected_present = bool(expected_terms)
        return bool(
            re.search(
                r"\b(?:you(?:'re| are) right|i (?:understand|have) the correction|"
                r"i understand the corrected meaning|i have the changed meaning|"
                r"i(?:'ll| will) use|instead|rather than|that changes)\b",
                candidate,
            )
        ) and (distinctive_alignment or not expected_present)
    if kind == "session_summary":
        return bool(
            re.search(
                r"\b(?:this conversation|this chat|we (?:have|'ve) (?:covered|discussed|been)|"
                r"we talked|recap|summary)\b",
                candidate,
            )
        )
    return True


def _requested_item_count(value: str) -> int:
    words = {
        "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    }
    match = re.search(
        r"\b(?P<count>\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:tiny\s+|little\s+|small\s+|short\s+|brief\s+|practical\s+)?"
        r"(?:next\s+)?"
        r"(?:parts?|points?|steps?|items?|sections?|facts?|takeaways?|examples?|questions?|jokes?|puns?|options?|reasons?)\b",
        value,
    )
    if not match:
        return 0
    token = match.group("count")
    return int(token) if token.isdigit() else words.get(token, 0)


def _content_terms(value: str, *, limit: int = 20) -> list[str]:
    words = [
        _term_key(word.lower())
        for word in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", value)
    ]
    return list(dict.fromkeys(word for word in words if word not in CONTENT_STOP_WORDS))[:limit]


def _term_key(word: str) -> str:
    return {
        "answers": "answer",
        "differences": "difference",
        "effects": "effect",
        "fairly": "fair",
        "fairness": "fair",
        "identically": "identical",
        "holds": "hold",
        "opportunities": "opportunity",
        "observations": "observation",
        "interpretations": "interpret",
        "interpretation": "interpret",
        "interpreting": "interpret",
        "summaries": "summarize",
        "summarizing": "summarize",
        "summary": "summarize",
        "conclusions": "conclusion",
        "investigations": "investigation",
        "revised": "revise",
        "revisable": "revise",
        "revision": "revise",
        "plans": "plan",
        "questions": "question",
        "reasons": "reason",
        "slower": "slow",
        "slowly": "slow",
        "softer": "soft",
        "softly": "soft",
        "reflections": "reflection",
        "rules": "rule",
        "situations": "situation",
        "treated": "treat",
        "treating": "treat",
        "treatment": "treat",
    }.get(word, word)


def _sentences(value: str) -> list[str]:
    return [item.strip() for item in re.split(r"(?<=[.!?])\s+|\n+", value.strip()) if item.strip()]


def _utterance_units(value: str) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for index, text in enumerate(_sentences(value)):
        lower = text.lower()
        if text.endswith("?"):
            kind = "question"
        elif correction_signal(lower):
            kind = "correction"
        elif re.match(
            r"^(?:(?:then|next|finally)\s+)?(?:please\s+)?"
            r"(?:explore|evaluate|critique|compare|contrast|explain|show|tell|look\s+at|help|give|list|summarize|check|"
            r"recommend|choose|pick|select|suggest|propose|ask|acknowledge|write|make|sort|arrange|outline|walk|describe|identify|state|revise|update|adjust|"
            r"separate|distinguish|calculate|count|disagree|challenge|return\b.*\b(?:explain|answer|summarize))\b",
            lower,
        ):
            kind = "direct_request"
        elif re.match(
            r"^(?:if|when|given)\b.+,\s*(?:compare|explain|give|tell|show|list|"
            r"recommend|suggest|write|make|sort|arrange|describe|identify|state|disagree|challenge)\b",
            lower,
        ):
            kind = "direct_request"
        elif re.search(r"\b(?:could you|would you|can you|i need you to|let's|lets)\b", lower):
            kind = "indirect_request"
        else:
            kind = "statement"
        units.append({"id": f"utterance_{index + 1}", "text": truncate(text, 480), "kind": kind, "position": index})
    return units[:12]


def _canonicalize_obligations(
    obligations: list[dict[str, Any]],
    prompt: str,
) -> list[dict[str, Any]]:
    """Freeze the turn's answer obligations before any content organ runs.

    Later organs may enrich an obligation with results, but they should not
    infer its count, condition, function, or response shape again from prose.
    """

    canonical: list[dict[str, Any]] = []
    search_from = 0
    prompt_lower = prompt.lower()
    for index, obligation in enumerate(obligations):
        item = dict(obligation)
        source = str(item.get("source_text") or "").strip()
        parent = str(item.get("parent_source_text") or "").strip()
        span_start = prompt_lower.find(source.lower(), search_from) if source else -1
        if span_start < 0 and source:
            span_start = prompt_lower.find(source.lower())
        span_end = span_start + len(source) if span_start >= 0 else -1
        if span_end >= 0:
            search_from = span_end
        kind = str(item.get("kind") or "direct_question")
        response_functions = [
            str(value)
            for value in item.get("requested_response_functions") or []
            if str(value)
        ] or [_response_function_for_kind(kind)]
        shape = _response_shape_metadata(source or parent, kind)
        condition = _condition_metadata(parent or source)
        canonical.append(
            {
                **item,
                "canonical_index": index,
                "canonical": True,
                "source_span": {"start": span_start, "end": span_end},
                "condition": condition,
                "requested_count": int(shape.get("requested_count") or 0),
                "response_shape": shape,
                "requested_response_functions": list(dict.fromkeys(response_functions)),
            }
        )
    return canonical


def _obligation_ledger(prompt: str, obligations: list[dict[str, Any]]) -> dict[str, Any]:
    signature = sha256(
        "|".join(
            f"{item.get('id')}:{item.get('kind')}:{','.join(item.get('requested_response_functions') or [])}"
            for item in obligations
        ).encode("utf-8")
    ).hexdigest()[:16]
    return {
        "status": "canonical_obligation_ledger_ready",
        "version": "v1_typed_turn_obligations",
        "ledger_id": f"obligation-ledger-{signature}",
        "literal_prompt": prompt,
        "obligations": obligations,
        "obligation_sequence": [str(item.get("id") or "") for item in obligations],
        "obligation_count": len(obligations),
        "built_before_content_generation": True,
        "downstream_reparse_allowed": False,
        "session_scoped_only": True,
        "hidden_chain_of_thought_exposed": False,
    }


def _response_function_for_kind(kind: str) -> str:
    return {
        "comparison": "comparison",
        "choice_or_priority": "choice",
        "reason": "reason",
        "method": "method",
        "humor": "humor",
        "closure": "closure",
        "preference": "preference",
        "conditional_disagreement": "disagreement",
        "disagreement": "disagreement",
        "correction_update": "correction",
        "creative_expression": "creative_expression",
        "observation_analysis": "observation_analysis",
    }.get(kind, "answer")


def _condition_metadata(text: str) -> dict[str, Any]:
    normalized = " ".join(str(text or "").strip().split())
    leading = re.match(
        r"^(?P<marker>if|when|unless|assuming|given that)\s+"
        r"(?P<condition>.+?),\s*(?P<request>.+)$",
        normalized,
        flags=re.IGNORECASE,
    )
    execution = re.search(
        r"\b(?:disagree|challenge|push back)\b.*?\bif\s+(?P<condition>.+?)(?:[.?!]|$)",
        normalized,
        flags=re.IGNORECASE,
    )
    return {
        "present": bool(leading or execution),
        "marker": str(leading.group("marker") if leading else "if" if execution else "").lower(),
        "leading_condition": truncate(str(leading.group("condition") if leading else ""), 360),
        "execution_condition": truncate(str(execution.group("condition") if execution else ""), 360),
        "condition_changes_whether_act_is_performed": bool(execution),
    }


def _response_shape_metadata(text: str, kind: str) -> dict[str, Any]:
    lower = " ".join(str(text or "").lower().split())
    count = _requested_item_count(lower)
    counted = re.search(
        r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:(?P<count_brevity>tiny|little|small|short|brief|concise|practical)\s+)?"
        r"(?:next\s+)?"
        r"(?P<unit>parts?|points?|steps?|items?|sections?|facts?|takeaways?|examples?|questions?|jokes?|puns?|options?|reasons?)\b",
        lower,
    )
    # "Small correction" and "tiny correction" describe the size of the
    # revision, not the desired answer length. Treat smallness as a response
    # shape only when it modifies an actual response unit; explicit
    # short/brief/concise language must also modify the response or be used as
    # an answer-length instruction; a "short walk" or "brief delay" is prompt
    # content, not a hidden word limit.
    brevity_match = re.search(
        r"\b(?:keep|make)\s+(?:it|the\s+answer|the\s+reply|the\s+response)?\s*"
        r"(short|brief|concise)\b|"
        r"\b(short|brief|concise|tiny|little|small)\s+"
        r"(?:answer|reply|response|summary|explanation|paragraph|note)\b",
        lower,
    )
    ordered = bool(
        count > 1
        or re.search(r"\b(?:first|second|third|next|then|finally|in order)\b", lower)
    )
    return {
        "explicit": bool(count or brevity_match or ordered),
        "requested_count": count,
        "counted_unit": str(counted.group("unit") if counted else "").rstrip("s"),
        "brevity": str(
            next(
                (
                    group
                    for group in (brevity_match.groups() if brevity_match else ())
                    if group
                ),
                "",
            )
            or (counted.group("count_brevity") if counted else "")
        ),
        "ordered": ordered,
        "act_kind": kind,
    }


def _obligation_id(value: str, index: int) -> str:
    digest = sha256(f"{index}:{value}".encode("utf-8")).hexdigest()[:12]
    return f"response_obligation_{digest}"


def _with_guards(result: dict[str, Any]) -> dict[str, Any]:
    return {**result, **GUARDS}
