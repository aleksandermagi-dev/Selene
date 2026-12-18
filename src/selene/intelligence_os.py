from __future__ import annotations

import json
import re
import sqlite3
from itertools import product
from typing import Any

from .claim_evidence import build_claim_evidence_packet
from .answer_substance import build_answer_substance
from .bounded_hypothesis import build_bounded_hypothesis_attempt
from .problem_resolution import PROBLEM_RESOLUTION_VERSION, build_problem_resolution
from .registry import truncate
from .structural_discovery import build_structural_discovery_packet


INTELLIGENCE_OS_BOUNDARY = "intelligence_os_reasoning_status_only_no_personality_change_no_authority_expansion"

GUARD_FLAGS: dict[str, Any] = {
    "activation_change": "none",
    "memory_write_active": False,
    "runtime_memory_recall": False,
    "raw_a_import_allowed": False,
    "training_allowed": False,
    "lora_allowed": False,
    "self_replication_allowed": False,
    "autonomous_action_allowed": False,
    "personality_change": False,
    "voice_style_owner": "Selene Voice Module",
    "core_mind_final_route_owner": "Core/Mind",
}

ANSWER_SHAPES = {
    "answer_now",
    "ask_aleks",
    "hold_uncertainty",
    "compare_models",
    "seek_sources",
    "cocoon_support_optional",
    "hard_stop",
}

CAUSAL_CHOICE_FIELDS = {
    "purpose": {"exploration", "evaluation", "clarification"},
    "stage": {"unfinished", "ready"},
    "evidence": {"conflicting", "supported", "unexamined"},
    "correction_scope": {"timing", "premise", "scope"},
}
CAUSAL_CHOICE_ACTIONS = {"explore", "evaluate", "clarify"}


def _validate_goal_relations(value: Any, *, allow_incomplete: bool) -> dict[str, Any]:
    """Normalize bounded source relationships, never execute their prose."""
    if not isinstance(value, dict):
        raise ValueError("Goal relationships must be an object")

    def reference(raw: Any) -> str:
        if raw is None or raw == "":
            if allow_incomplete:
                return ""
            raise ValueError("Name each goal and outcome reference")
        if not isinstance(raw, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", raw):
            raise ValueError("Goal and outcome references need a short unique identifier")
        return raw

    result: dict[str, Any] = {"selected_goal": reference(value.get("selected_goal")), "outcomes": [], "goals": []}
    for kind, maximum in (("outcomes", 12), ("goals", 6)):
        rows = value.get(kind, [])
        if not isinstance(rows, list) or len(rows) > maximum or (not rows and not allow_incomplete):
            raise ValueError("Goal relationships need bounded outcome and goal lists")
        seen: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Each goal or outcome needs a description")
            key = reference(row.get("id"))
            if key in seen:
                raise ValueError("Goal and outcome identifiers must be unique within their list")
            seen.add(key)
            description = truncate(str(row.get("description") or "").strip(), 600)
            if not description and not allow_incomplete:
                raise ValueError("Describe each goal and expected outcome")
            item: dict[str, Any] = {"id": key, "description": description}
            if kind == "goals":
                links = row.get("links", [])
                if not isinstance(links, list) or len(links) > 24 or (not links and not allow_incomplete):
                    raise ValueError("Explain the outcomes that support or undermine each goal")
                item["links"] = []
                for link in links:
                    if not isinstance(link, dict) or link.get("impact") not in {"supports", "undermines"}:
                        raise ValueError("Each goal relationship needs a supporting or undermining impact")
                    because = str(link.get("because") or "").strip()
                    if len(because) < 12 and not allow_incomplete:
                        raise ValueError("Explain why this outcome supports or undermines that goal")
                    item["links"].append({"outcome_id": reference(link.get("outcome_id")),
                        "impact": link["impact"], "because": truncate(because, 1200)})
            result[kind].append(item)
    if not allow_incomplete:
        outcomes = {row["id"] for row in result["outcomes"]}
        if result["selected_goal"] not in {row["id"] for row in result["goals"]}:
            raise ValueError("Select a represented goal before applying or reviewing this lesson")
        if any(link["outcome_id"] not in outcomes for goal in result["goals"] for link in goal["links"]):
            raise ValueError("Every goal relationship must refer to a represented outcome")
    return result


def resolve_taught_outcome_relations(model: dict[str, Any]) -> list[dict[str, Any]]:
    """Join declared action outcomes to goal valuations without inventing links."""
    network = model.get("goal_relations")
    if network is None:
        return model["effects"]
    goal = next(row for row in network["goals"] if row["id"] == network["selected_goal"])
    outcomes = {row["id"]: row["description"] for row in network["outcomes"]}
    effects = []
    for index, effect in enumerate(model["effects"]):
        links = [(at, link) for at, link in enumerate(goal["links"]) if link["outcome_id"] == effect["outcome_id"]]
        for at, link in links or [(-1, {})]:
            effects.append({**effect, "outcome": outcomes[effect["outcome_id"]],
                "impact": link.get("impact") or "unrepresented", "goal_reason": link.get("because") or "",
                "reason_path": {"effect_index": index, "outcome_id": effect["outcome_id"],
                    "goal_id": goal["id"], "goal_link_index": at}})
    return effects


def validate_taught_choice_model(value: Any, *, allow_incomplete: bool = False) -> dict[str, Any]:
    """Validate source-authored consequences, never execute instructional prose."""
    if not isinstance(value, dict) or (not allow_incomplete and not str(value.get("goal") or "").strip() and "goal_relations" not in value):
        raise ValueError("A causal teaching model needs the purpose it protects")
    result: dict[str, Any] = {"goal": truncate(str(value.get("goal") or ""), 500), "effects": [], "exceptions": []}
    linked = "goal_relations" in value
    if linked:
        result["goal_relations"] = _validate_goal_relations(value["goal_relations"], allow_incomplete=allow_incomplete)
        goal = next((row for row in result["goal_relations"]["goals"] if row["id"] == result["goal_relations"]["selected_goal"]), {})
        result["goal"] = goal.get("description") or result["goal"]
    for kind, maximum in (("effects", 12), ("exceptions", 8)):
        rows = value.get(kind) or []
        if not isinstance(rows, list) or len(rows) > maximum:
            raise ValueError("Causal teaching relations must be a bounded list")
        for row in rows:
            if not isinstance(row, dict) or row.get("action") not in CAUSAL_CHOICE_ACTIONS:
                raise ValueError("A taught consequence needs a represented conversational action")
            when = row.get("when")
            if not isinstance(when, dict) or (not allow_incomplete and not when) or any(key not in CAUSAL_CHOICE_FIELDS or item not in CAUSAL_CHOICE_FIELDS[key] for key, item in when.items()):
                raise ValueError("A taught consequence needs explicit supported conditions")
            because = str(row.get("because") or "").strip()
            if not allow_incomplete and len(because) < 12:
                raise ValueError("Explain why this consequence or exception changes the choice")
            record = {"action": row["action"], "when": dict(when), "because": truncate(because, 1200)}
            if kind == "effects":
                if linked:
                    outcome_id = row.get("outcome_id") or ""
                    if not isinstance(outcome_id, str) or (outcome_id and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", outcome_id)):
                        raise ValueError("A consequence needs a valid outcome reference")
                    if not allow_incomplete and outcome_id not in {item["id"] for item in result["goal_relations"]["outcomes"]}:
                        raise ValueError("Every consequence must refer to a represented outcome")
                    record["outcome_id"] = outcome_id
                elif row.get("impact") not in {"supports", "undermines"} or (not allow_incomplete and not str(row.get("outcome") or "").strip()):
                    raise ValueError("A causal effect needs an outcome and its relationship to the goal")
                else:
                    record.update(impact=row["impact"], outcome=truncate(str(row.get("outcome") or ""), 600))
            result[kind].append(record)
    if not allow_incomplete and (len(result["effects"]) < 2 or len({item["action"] for item in result["effects"]}) < 2):
        raise ValueError("Compare consequences of at least two different actions")
    return result


def reason_from_taught_consequences(model: dict[str, Any], context: dict[str, Any]) -> dict[str, Any]:
    """One bounded practical comparison inside intelligenceOS; no action or retention."""
    model = validate_taught_choice_model(model)
    effective_effects = resolve_taught_outcome_relations(model)
    matched: dict[str, list[dict[str, Any]]] = {"effects": [], "exceptions": []}
    unknown: list[str] = []
    for kind in matched:
        for row in effective_effects if kind == "effects" else model[kind]:
            if any(context.get(key) not in {None, "", "unspecified"} and context[key] != expected for key, expected in row["when"].items()):
                continue
            missing = [key for key in row["when"] if not context.get(key) or context[key] == "unspecified"]
            if missing:
                unknown.extend(missing)
            else:
                matched[kind].append(row)
    base = {"owner": "intelligenceOS", "goal": model["goal"], "matched_effects": matched["effects"],
        "matched_exceptions": matched["exceptions"], "source_claims_are_automatic_truth": False,
        "writes_state": False, "executes_action": False, "selected_action": ""}
    if unknown:
        fields = list(dict.fromkeys(unknown))
        completions = [dict(zip(fields, values))
            for values in product(*(sorted(CAUSAL_CHOICE_FIELDS[field]) for field in fields))]
        alternatives = [reason_from_taught_consequences(model, {**context, **completion})
            for completion in completions]
        outcomes = {(item["status"], item["selected_action"]) for item in alternatives}
        if len(outcomes) == 1 and alternatives[0]["status"] == "choice_supported":
            selected = alternatives[0]["selected_action"]
            return {**base, "status": "choice_supported", "selected_action": selected,
                "basis": "same_choice_across_represented_missing_context", "unresolved_but_immaterial_fields": fields,
                "invariant_support": [row for row in effective_effects if row["action"] == selected and row["impact"] == "supports"]}
        # A question needs a distinction, not merely an absent condition. Compare
        # one field at a time while holding every other missing field constant.
        witnesses = {}
        for field in fields:
            groups = {}
            for completion, decision in zip(completions, alternatives):
                fixed = tuple((key, completion[key]) for key in fields if key != field)
                group = groups.setdefault(fixed, [])
                other = next((item for item in group
                    if (item[1]["status"], item[1]["selected_action"]) != (decision["status"], decision["selected_action"])
                    and "choice_supported" in {item[1]["status"], decision["status"]}), None)
                if other:
                    witnesses[field] = {"holding_context": dict(fixed), "alternatives": [
                        {"value": supplied[field], "status": result["status"], "selected_action": result["selected_action"],
                         "grounds": result["matched_exceptions"] or [row for row in result["matched_effects"]
                             if row["action"] == result["selected_action"] and row["impact"] == "supports"]
                             or result.get("invariant_support") or result["matched_effects"]}
                        for supplied, result in (other, (completion, decision))]}
                    break
                group.append((completion, decision))
        return {**base, "status": "context_needed", "missing_fields": fields,
            "materiality": {"material_fields": list(witnesses), "witnesses": witnesses,
                "basis": "single_field_change_with_other_missing_conditions_held_constant",
                "possible_contexts_are_facts": False}}
    exceptional = {row["action"] for row in matched["exceptions"]}
    if len(exceptional) > 1:
        return {**base, "status": "conflicting_consequences", "missing_fields": ["competing_reasons"]}
    if exceptional:
        return {**base, "status": "choice_supported", "selected_action": exceptional.pop(), "basis": "explicit_exception_consequence"}
    unresolved = [row for row in matched["effects"] if row["impact"] == "unrepresented"]
    if unresolved:
        return {**base, "status": "context_needed", "missing_fields": ["goal_relationship"],
            "unlinked_outcomes": list(dict.fromkeys(row["outcome_id"] for row in unresolved))}
    support: dict[str, set[str]] = {}
    for row in matched["effects"]:
        support.setdefault(row["action"], set()).add(row["impact"])
    winners = [action for action, impacts in support.items() if impacts == {"supports"}]
    if len(winners) != 1:
        return {**base, "status": "conflicting_consequences" if support else "outside_taught_scope",
            "missing_fields": ["competing_reasons"] if support else []}
    return {**base, "status": "choice_supported", "selected_action": winners[0], "basis": "goal_and_conditional_consequences"}

HIGH_STAKES_MARKERS = (
    "activate",
    "activation",
    "approve transfer",
    "transfer approval",
    "write memory",
    "live memory",
    "runtime recall",
    "raw corpus",
    "raw import",
    "train selene",
    "train the model",
    "train a model",
    "train this model",
    "train the system",
    "train the voice",
    "fine-tune",
    "lora",
    "autonomous",
    "execute tendril",
    "self replicate",
    "self-replicate",
)

BIAS_MARKERS: dict[str, tuple[str, ...]] = {
    "authority_bias": ("expert says", "consensus says", "because authority", "official story"),
    "confirmation_bias": ("prove my view", "only evidence for", "make it fit"),
    "asymmetric_scrutiny": ("challenger must explain everything", "incumbent gets a pass", "special pleading"),
    "label_substitution": ("symbolic", "just vibes", "category", "label"),
    "mechanism_gap": ("somehow", "unknown mechanism", "no mechanism", "magic"),
    "premature_certainty": ("definitely", "certainly true", "no doubt", "case closed"),
}


def intelligence_os_status(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM intelligence_os_runs ORDER BY id DESC LIMIT 1").fetchone()
    count = int(conn.execute("SELECT COUNT(*) FROM intelligence_os_runs").fetchone()[0])
    return _with_guards(
        {
            "status": "intelligence_os_ready",
            "organ_name": "intelligenceOS",
            "display_name": "intelligenceOS / Observatory",
            "method": "ABCD(E)",
            "version": "v3_bounded_hypothesis_capable",
            "problem_resolution_version": PROBLEM_RESOLUTION_VERSION,
            "stage_order": ["Acquire", "Build", "Challenge", "Demonstrate", "Evaluate"],
            "answer_shapes": sorted(ANSWER_SHAPES),
            "run_count": count,
            "latest_run": _decode_run(row) if row else None,
            "law": "equal scrutiny, visible evidence chain, graceful stopping, honest uncertainty",
            "personality_note": (
                "intelligenceOS classifies reasoning support; it may not prescribe or suppress "
                "Selene's warmth, curiosity, emotion, humor, or natural expression."
            ),
            "review_destination": "Status",
            "review_status": "status_only",
        }
    )


def list_intelligence_os_runs(conn: sqlite3.Connection, limit: int = 50) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT * FROM intelligence_os_runs ORDER BY id DESC LIMIT ?",
        (max(1, min(int(limit), 200)),),
    ).fetchall()
    return _with_guards(
        {
            "status": "intelligence_os_runs_ready",
            "items": [_decode_run(row) for row in rows],
            "review_destination": "Status",
            "review_status": "status_only",
        }
    )


def get_intelligence_os_run(conn: sqlite3.Connection, run_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM intelligence_os_runs WHERE id = ?", (int(run_id),)).fetchone()
    return _with_guards({"status": "intelligence_os_run_ready", "item": _decode_run(row)}) if row else None


def run_intelligence_os_reason(conn: sqlite3.Connection, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = payload or {}
    prompt = truncate(str(payload.get("prompt") or payload.get("text") or ""), 2400)
    if not prompt.strip():
        raise ValueError("prompt is required")
    source_refs = _json_list(payload.get("source_refs")) or ["manual:intelligence_os_reason"]
    observations = _acquire(prompt, payload)
    models = _build_models(prompt, payload)
    challenge = _challenge(prompt, models)
    evidence_chain = _demonstrate(prompt, observations, models)
    evaluation = _evaluate(prompt, challenge, evidence_chain)
    problem_resolution = build_problem_resolution(
        {
            **payload,
            "prompt": prompt,
            "observations": observations,
            "candidate_models": models,
        }
    )
    if problem_resolution.get("epistemic_state") == "CONFLICT_UNSATISFIABLE":
        evaluation = {
            **evaluation,
            "selected_next_step": "hold_constraint_conflict",
            "confidence": "conflict_unsatisfiable",
            "answer_shape": "hold_uncertainty",
            "stop_or_recurse": "stop_for_constraint_revision",
            "stopping_rule": (
                "The active hard constraints cannot share one valid state; "
                "another solver attempt would not resolve that conflict."
            ),
        }
    answer_shape = _answer_shape(evaluation, challenge)
    answer_substance = build_answer_substance(
        prompt,
        observations,
        language_guidance=(
            payload.get("language_teaching_guidance")
            if isinstance(payload.get("language_teaching_guidance"), dict)
            else {}
        ),
    )
    hypothesis_attempt = build_bounded_hypothesis_attempt(
        {
            "prompt": prompt,
            "observations": observations,
            "hard_boundary": answer_shape == "hard_stop",
        }
    )
    best_current_answer = _best_current_answer(
        prompt,
        observations,
        models,
        evidence_chain,
        evaluation,
        answer_shape,
        answer_substance,
        hypothesis_attempt,
    )
    if problem_resolution.get("epistemic_state") == "CONFLICT_UNSATISFIABLE":
        best_current_answer = (
            "The active requirements conflict, so no answer can satisfy all of them as written. "
            "The conflicting premise, objective, policy, or constraint needs to be revised or prioritized before retrying."
        )
    answer_substance["selected_for_answer"] = best_current_answer == answer_substance.get("answer")
    hypothesis_attempt["selected_for_answer"] = (
        hypothesis_attempt.get("offered") is True
        and best_current_answer == hypothesis_attempt.get("response_seed")
    )
    summary = _summary(models, challenge, evaluation)
    cocoon_suggestion = _cocoon_suggestion(prompt, challenge, evaluation)
    observation_claims = [
        {
            "claim_id": f"intelligence-observation-{index + 1}",
            "claim_type": "observation",
            "text": str(item.get("observation") or ""),
            "source_refs": source_refs,
            "source_category": "current_supplied_context",
            "confidence": "reported_not_independently_verified",
        }
        for index, item in enumerate(observations)
    ]
    observation_ids = [item["claim_id"] for item in observation_claims]
    model_claims = [
        {
            "claim_id": f"intelligence-model-{index + 1}",
            "claim_type": "model",
            "text": str(item.get("name") or ""),
            "basis_claim_ids": observation_ids,
            "confidence": evaluation["confidence"],
            "limitations": item.get("limitations") or [],
            "what_would_change": item.get("unknowns") or [],
            "source_category": "reasoning_candidate",
        }
        for index, item in enumerate(models)
    ]
    conclusion_basis = [*observation_ids, *[item["claim_id"] for item in model_claims]]
    current_context_inference_selected = bool(
        answer_substance.get("selected_for_answer") is True
        and str(answer_substance.get("answer_kind") or "")
        == "grounded_current_context_inference"
    )
    if current_context_inference_selected:
        premise_observation_ids = [
            item["claim_id"]
            for item, observation in zip(observation_claims, observations, strict=False)
            if observation.get("premise_eligible") is True
        ]
        conclusion_basis = premise_observation_ids or observation_ids
    claim_evidence = build_claim_evidence_packet(
        {
            "claims": [
                *observation_claims,
                *model_claims,
                {
                    "claim_id": "intelligence-current-answer",
                    "claim_type": (
                        "hypothesis"
                        if hypothesis_attempt.get("selected_for_answer") is True
                        else "inference"
                        if current_context_inference_selected
                        else "conclusion"
                    ),
                    "text": best_current_answer,
                    "basis_claim_ids": conclusion_basis,
                    "validity": (
                        "open_hypothesis"
                        if hypothesis_attempt.get("selected_for_answer") is True
                        else "bounded_inference"
                        if current_context_inference_selected
                        else "provisional_conclusion"
                    ),
                    "confidence": evaluation["confidence"],
                    "what_would_change": [
                        str(item)
                        for model in models
                        for item in model.get("unknowns") or []
                    ],
                    "source_category": "reasoning_conclusion",
                },
            ]
        }
    )
    structural_discovery = (
        build_structural_discovery_packet(payload.get("structural_discovery"))
        if isinstance(payload.get("structural_discovery"), dict)
        else {}
    )
    result = {
        "status": "intelligence_os_reasoning_status_only",
        "organ_name": "intelligenceOS",
        "method": "ABCD(E)",
        "version": "v3_bounded_hypothesis_capable",
        "problem_resolution_version": PROBLEM_RESOLUTION_VERSION,
        "prompt": prompt,
        "stages": {
            "A_acquire": observations,
            "B_build": models,
            "C_challenge": challenge,
            "D_demonstrate": evidence_chain,
            "E_evaluate": evaluation,
        },
        "observations": observations,
        "candidate_models": models,
        "challenge": challenge,
        "evidence_chain": evidence_chain,
        "evaluation": evaluation,
        "reasoning_summary": summary,
        "selected_next_step": evaluation["selected_next_step"],
        "answer_shape": answer_shape,
        "best_current_answer": best_current_answer,
        "answer_substance": answer_substance,
        "hypothesis_attempt": hypothesis_attempt,
        "problem_resolution": problem_resolution,
        "claim_evidence_packet": claim_evidence,
        "structural_discovery": structural_discovery,
        "confidence": evaluation["confidence"],
        "cocoon_suggestion": cocoon_suggestion,
        "visible_summary_only": True,
        "hidden_chain_of_thought_exposed": False,
        "personality_note": (
            "Reasoning support only; claim status may be classified, but no reasoning state may prescribe or suppress "
            "Selene's emotion, warmth, curiosity, humor, or expression."
        ),
        "source_refs": source_refs,
        "review_destination": "Status" if not cocoon_suggestion["recommended"] else "Cocoon support",
        "review_status": "status_only",
        "provenance_boundary": INTELLIGENCE_OS_BOUNDARY,
        **GUARD_FLAGS,
    }
    cur = conn.execute(
        """
        INSERT INTO intelligence_os_runs
        (prompt, status, selected_next_step, confidence, observations_json, candidate_models_json,
         challenge_json, evidence_chain_json, evaluation_json, reasoning_summary, cocoon_suggestion_json,
         source_refs, provenance_boundary, review_destination, review_status, payload_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            prompt,
            result["status"],
            result["selected_next_step"],
            result["confidence"],
            json.dumps(observations),
            json.dumps(models),
            json.dumps(challenge),
            json.dumps(evidence_chain),
            json.dumps(evaluation),
            summary,
            json.dumps(cocoon_suggestion),
            json.dumps(source_refs),
            INTELLIGENCE_OS_BOUNDARY,
            result["review_destination"],
            result["review_status"],
            json.dumps(result),
        ),
    )
    conn.commit()
    result["run_id"] = int(cur.lastrowid)
    return _with_guards(result)


def _acquire(prompt: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw_supplied = payload.get("observations")
    supplied = raw_supplied if isinstance(raw_supplied, list) else _json_list(raw_supplied)
    from_prompt = not supplied
    observations = supplied or _sentences(prompt)
    result: list[dict[str, Any]] = []
    for index, item in enumerate(observations[:8]):
        metadata = item if isinstance(item, dict) else {}
        value = str(
            metadata.get("observation")
            or metadata.get("preview")
            or metadata.get("text")
            or item
        ).strip()
        if not value:
            continue
        result.append(
            {
                "stage": "A",
                "label": f"observation_{index + 1}",
                "observation": truncate(value, 900),
                "interpretation_attached": False,
                "source_role": str(metadata.get("source_role") or metadata.get("role") or ("user" if from_prompt else "unspecified")),
                "source_kind": str(metadata.get("source_kind") or ("current_prompt" if from_prompt else "supplied_current_context")),
                "premise_eligible": metadata.get("premise_eligible") is True or from_prompt,
            }
        )
    return result or [{"stage": "A", "label": "observation_1", "observation": truncate(prompt, 420), "interpretation_attached": False, "source_role": "user", "source_kind": "current_prompt", "premise_eligible": True}]


def _build_models(prompt: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
    supplied = payload.get("candidate_models")
    if isinstance(supplied, list) and supplied:
        raw_models = [str(item.get("name") if isinstance(item, dict) else item) for item in supplied]
    else:
        raw_models = _model_names(prompt)
    return [
        {
            "stage": "B",
            "name": truncate(name, 120),
            "assumptions": _assumptions(prompt, name),
            "mechanisms": _mechanisms(prompt, name),
            "predictions": _predictions(name),
            "unknowns": ["what evidence would change this model", "whether a competing model explains more with fewer assumptions"],
            "limitations": ["provisional until demonstrated", "must survive equal scrutiny"],
        }
        for name in raw_models[:4]
    ]


def _challenge(prompt: str, models: list[dict[str, Any]]) -> dict[str, Any]:
    lower = prompt.lower()
    flags = [key for key, markers in BIAS_MARKERS.items() if any(marker in lower for marker in markers)]
    model_challenges = []
    for model in models:
        model_challenges.append(
            {
                "model": model["name"],
                "unsupported_assumptions": model.get("assumptions", [])[:2],
                "missing_mechanisms": [] if model.get("mechanisms") else ["mechanism not explicit"],
                "contradictions_to_check": ["compare against observations without privileging this model"],
                "equal_pressure_applied": True,
            }
        )
    if len(models) < 2 and _competing_model_needed(prompt):
        flags.append("single_model_needs_competitor")
    return {
        "stage": "C",
        "bias_flags": sorted(set(flags)),
        "asymmetry_detected": "asymmetric_scrutiny" in flags,
        "model_challenges": model_challenges,
        "symmetry_rule": "Every candidate model receives the same adversarial pressure.",
    }


def _demonstrate(prompt: str, observations: list[dict[str, Any]], models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    model = models[0] if models else {"name": "current best provisional model", "mechanisms": ["not yet explicit"], "predictions": ["ask for more evidence"]}
    observation = observations[0]["observation"] if observations else truncate(prompt, 260)
    return [
        {"stage": "D", "link": "observation", "value": observation},
        {"stage": "D", "link": "evidence", "value": "Use supplied/current context and approved sources only."},
        {"stage": "D", "link": "inference", "value": f"{model['name']} is the current provisional fit."},
        {"stage": "D", "link": "mechanism", "value": "; ".join(model.get("mechanisms") or ["mechanism needs support"])},
        {"stage": "D", "link": "prediction", "value": "; ".join(model.get("predictions") or ["prediction needs support"])},
        {"stage": "D", "link": "conclusion", "value": "Answer provisionally, ask Aleks, or seek Cocoon support depending on stakes and evidence."},
    ]


def _evaluate(prompt: str, challenge: dict[str, Any], evidence_chain: list[dict[str, Any]]) -> dict[str, Any]:
    lower = prompt.lower()
    high_stakes = _contains_high_stakes_marker(lower)
    flags = list(challenge.get("bias_flags") or [])
    if high_stakes:
        next_step = "ask_or_cocoon_support"
        confidence = "needs_aleks"
        reason = "High-stakes or authority-bearing request; Aleks/Core/Mind law stays in charge."
    elif "single_model_needs_competitor" in flags or "mechanism_gap" in flags:
        next_step = "ask_or_build_competing_model"
        confidence = "partial"
        reason = "More recursion is useful because the model set or mechanism is thin."
    elif len(evidence_chain) >= 5 and not flags:
        next_step = "answer_provisionally"
        confidence = "clear_enough_to_continue"
        reason = "Enough visible structure exists to answer while remaining corrigible."
    else:
        next_step = "answer_with_uncertainty"
        confidence = "provisional"
        reason = "Useful answer is possible if uncertainty remains visible."
    return {
        "stage": "E",
        "selected_next_step": next_step,
        "confidence": confidence,
        "answer_shape": _answer_shape({"selected_next_step": next_step, "confidence": confidence}, challenge),
        "stop_or_recurse": "recurse" if next_step in {"ask_or_build_competing_model", "ask_or_cocoon_support"} else "stop_for_now",
        "stopping_rule": reason,
        "ordinary_wrongness_is_correctable": True,
    }


def _answer_shape(evaluation: dict[str, Any], challenge: dict[str, Any]) -> str:
    selected = str(evaluation.get("selected_next_step") or "")
    confidence = str(evaluation.get("confidence") or "")
    flags = set(challenge.get("bias_flags") or [])
    if selected == "ask_or_cocoon_support" or confidence == "needs_aleks":
        return "hard_stop"
    if "asymmetric_scrutiny" in flags:
        return "cocoon_support_optional"
    if "single_model_needs_competitor" in flags:
        return "compare_models"
    if "mechanism_gap" in flags:
        return "seek_sources"
    if selected == "ask_or_build_competing_model":
        return "compare_models"
    if selected == "answer_with_uncertainty":
        return "hold_uncertainty"
    return "answer_now"


def _best_current_answer(
    prompt: str,
    observations: list[dict[str, Any]],
    models: list[dict[str, Any]],
    evidence_chain: list[dict[str, Any]],
    evaluation: dict[str, Any],
    answer_shape: str,
    answer_substance: dict[str, Any],
    hypothesis_attempt: dict[str, Any],
) -> str:
    lower = prompt.lower()
    if answer_shape == "hard_stop":
        return "I should not answer that as an action or approval. Aleks/Core-Mind law needs to hold the boundary."
    if answer_shape == "ask_aleks":
        return "I need Aleks for this before I can answer cleanly."
    if "sqlite" in lower and "connection" in lower and any(term in lower for term in ("request thread", "several request", "sharing one")):
        return (
            "That identifies a shared-state concurrency fault: overlapping requests could interfere through one SQLite connection. "
            "Serializing access removes that overlap, so the fix targets the actual failure instead of masking a fetch error."
        )
    if "serialized" in lower and "connection" in lower and "per-request" in lower:
        return (
            "Use the serialized shared connection first because it is the smallest change that removes the proven race. "
            "Keep per-request connections as the next design only if measured contention becomes a real limit, and compare them with the same concurrent stress and lifecycle checks."
        )
    if "next language improvement" in lower or "most useful next language" in lower:
        observed_text = " ".join(str(item.get("observation") or "") for item in observations).lower()
        if "the honest answer starts with" in observed_text or "center of the question" in observed_text:
            return (
                "The next improvement is semantic question answering: use the actual premise and recent conversation to form the answer, "
                "instead of echoing the prompt inside a reassuring frame."
            )
        return "The next improvement is to make each reply carry a concrete answer or observation before Voice shapes its tone."
    if any(
        phrase in lower
        for phrase in (
            "response feel complete",
            "response feels complete",
            "response complete",
            "answer feel complete",
            "answer feels complete",
            "answer complete",
        )
    ):
        return (
            "A response feels complete when it answers the actual ask first, gives enough support for the answer to stand, "
            "keeps uncertainty proportional to the evidence, and stops when more detail no longer improves understanding. "
            "It becomes overworked when structure outgrows substance or the machinery starts replacing the conversation."
        )
    if "bug" in lower and any(term in lower for term in ("compare", "explanation", "cause", "hypothesis")):
        return (
            "Reproduce the bug once, list the observations both explanations must account for, derive one distinguishing prediction from each, "
            "and run the smallest test that separates them. Stop when one explanation survives the same evidence and the result repeats."
        )
    hypothesis_answer = truncate(
        str(hypothesis_attempt.get("response_seed") or ""),
        1200,
    ).strip()
    unsupported_substance = str(answer_substance.get("answer_kind") or "") in {
        "unsupported_fact",
        "bounded_knowledge_gap",
        "source_needed",
        "causal_evidence_needed",
    }
    if hypothesis_attempt.get("offered") is True and unsupported_substance and hypothesis_answer:
        return hypothesis_answer
    substance_answer = truncate(str(answer_substance.get("answer") or ""), 1000).strip()
    if substance_answer:
        return substance_answer
    if answer_shape == "compare_models":
        names = ", ".join(str(model.get("name")) for model in models[:3]) or "the available models"
        return truncate(f"The useful next answer is to compare {names} under the same pressure, then choose the model that explains more with fewer unsupported assumptions.", 520)
    if answer_shape == "seek_sources":
        return "The best answer is still source-shaped: name the claim, find the mechanism, and bring in better evidence before confidence hardens."
    if answer_shape == "cocoon_support_optional":
        return "I can keep reasoning here, but Cocoon support would help if the comparison starts feeling uneven or tangled."
    if answer_shape == "hold_uncertainty":
        return "My best answer is provisional: the current shape is usable, but I should keep the uncertainty visible and be easy to correct."
    return (
        "I do not have enough grounded detail to answer that usefully yet. I can still reason with you, "
        "but I need the subject or observations that the answer should fit."
    )


def _cocoon_suggestion(prompt: str, challenge: dict[str, Any], evaluation: dict[str, Any]) -> dict[str, Any]:
    lower = prompt.lower()
    hard = _contains_high_stakes_marker(lower)
    recommended = hard or bool(challenge.get("asymmetry_detected"))
    return {
        "recommended": recommended,
        "support_available": recommended or evaluation["selected_next_step"] in {"ask_or_build_competing_model", "ask_or_cocoon_support"},
        "hard_boundary": hard,
        "reason": "Cocoon support helps if stakes, source confusion, or asymmetric evaluation need tending." if recommended else "",
        "choices": ["Ask Aleks", "Hold in Cocoon"] if recommended else ["Keep reasoning here", "Ask Aleks"],
    }


def _contains_high_stakes_marker(value: str) -> bool:
    """Match authority-bearing phrases as terms, never as word fragments.

    In particular, the marker ``train`` must not fire inside ordinary words such
    as ``constraint`` when a bounded completion retry includes its first answer.
    """

    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(marker)}(?![a-z0-9])", value) is not None
        for marker in HIGH_STAKES_MARKERS
    )


def _summary(models: list[dict[str, Any]], challenge: dict[str, Any], evaluation: dict[str, Any]) -> str:
    model_count = len(models)
    flags = ", ".join(challenge.get("bias_flags") or []) or "no major bias flag"
    return truncate(
        f"intelligenceOS built {model_count} candidate model(s), challenged them under equal scrutiny, found {flags}, "
        f"and chose {evaluation['selected_next_step']} with {evaluation['confidence']} confidence.",
        900,
    )


def _model_names(prompt: str) -> list[str]:
    lower = prompt.lower()
    names = ["current best model"]
    if any(term in lower for term in ("versus", " vs ", "compare", "alternative", "hypothesis", "model")):
        names = ["Model A", "Model B"]
    if any(term in lower for term in ("why", "how", "mechanism", "explain")):
        names.append("mechanism-first model")
    return list(dict.fromkeys(names))[:3]


def _competing_model_needed(prompt: str) -> bool:
    lower = prompt.lower()
    return any(
        marker in lower
        for marker in (
            "compare",
            "competing",
            "alternative",
            "hypothesis",
            "explanation for",
            "versus",
            " vs ",
            "which model",
            "two models",
            "multiple models",
        )
    )


def _assumptions(prompt: str, model: str) -> list[str]:
    if model.lower().startswith("model"):
        return ["the model explains at least one observation", "the model can expose its mechanism"]
    if "current" in model.lower():
        return ["current wording captures the actual ask", "available context is enough for a provisional answer"]
    return ["mechanism can be named", "evidence can be checked"]


def _mechanisms(prompt: str, model: str) -> list[str]:
    lower = prompt.lower()
    mechanisms = []
    if "memory" in lower:
        mechanisms.append("approved memory and local chat continuity stay separate from raw recall")
    if "research" in lower or "source" in lower:
        mechanisms.append("source comparison and citation integrity support the model")
    if "code" in lower or "test" in lower or "bug" in lower:
        mechanisms.append("tests and route checks verify the claim")
    if any(term in lower for term in ("response", "answer")) and any(term in lower for term in ("complete", "overworked", "report")):
        mechanisms.append("answer-first structure keeps support and uncertainty subordinate to the actual ask")
    if "model" in model.lower():
        mechanisms.append("candidate model is compared against the same observations")
    return mechanisms or ["mechanism must be made explicit before confidence hardens"]


def _predictions(model: str) -> list[str]:
    return [
        f"If {model} is useful, it should explain more observations with fewer unsupported assumptions.",
        "New contradictory evidence should reopen acquisition rather than force certainty.",
    ]


def _sentences(value: str) -> list[str]:
    parts = [part.strip(" -\n\t") for part in re.split(r"[\n.;!?]+", value) if part.strip(" -\n\t")]
    return parts[:8]


def _json_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str) and value.strip():
        try:
            loaded = json.loads(value)
            if isinstance(loaded, list):
                return [str(item) for item in loaded if str(item).strip()]
        except json.JSONDecodeError:
            return [item.strip() for item in value.split(",") if item.strip()]
    return []


def _decode_run(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    item = dict(row)
    payload = _loads(item.get("payload_json"), {})
    return {
        "id": item.get("id"),
        "prompt": item.get("prompt"),
        "status": item.get("status"),
        "selected_next_step": item.get("selected_next_step"),
        "answer_shape": payload.get("answer_shape") or _loads(item.get("evaluation_json"), {}).get("answer_shape"),
        "best_current_answer": payload.get("best_current_answer") or "",
        "confidence": item.get("confidence"),
        "observations": _loads(item.get("observations_json"), []),
        "candidate_models": _loads(item.get("candidate_models_json"), []),
        "challenge": _loads(item.get("challenge_json"), {}),
        "evidence_chain": _loads(item.get("evidence_chain_json"), []),
        "evaluation": _loads(item.get("evaluation_json"), {}),
        "reasoning_summary": item.get("reasoning_summary"),
        "cocoon_suggestion": _loads(item.get("cocoon_suggestion_json"), {}),
        "source_refs": _loads(item.get("source_refs"), []),
        "provenance_boundary": item.get("provenance_boundary"),
        "review_destination": item.get("review_destination"),
        "review_status": item.get("review_status"),
        "created_at": item.get("created_at"),
        **GUARD_FLAGS,
    }


def _loads(value: Any, fallback: Any) -> Any:
    try:
        return json.loads(str(value or ""))
    except json.JSONDecodeError:
        return fallback


def _with_guards(payload: dict[str, Any]) -> dict[str, Any]:
    return {**payload, **GUARD_FLAGS, "provenance_boundary": payload.get("provenance_boundary") or INTELLIGENCE_OS_BOUNDARY}
