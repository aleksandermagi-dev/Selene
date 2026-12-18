from __future__ import annotations

import re
from typing import Any

from .answer_ownership import research_domain_requested
from .capability_self_assessment import capability_status_request_signal
from .conversation_signals import actually_marks_correction, explicit_correction_signal
from .emoji_expression import EMOJI_MEANINGS
from .relational_context import interpret_relational_context
from .resident_authority import evaluate_requested_actions
from .semantic_arbitration import build_canonical_meaning_frame
from .verified_math import visible_count_expression
from .proposition_normalization import extract_correction_focus


MEANING_ROUTER_BOUNDARY = (
    "meaning_router_structured_interpretation_only_"
    "no_memory_identity_governance_authority_or_action"
)

_QUOTE_RE = re.compile(
    r'"([^"\n]{1,800})"|“([^”\n]{1,800})”|`([^`\n]{1,800})`|(?<!\w)\'([^\'\n]{2,800})\'(?!\w)'
)
_WORD_RE = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_CHECK_IN_SYMBOL = re.compile(
    "|".join(re.escape(symbol) for symbol in sorted(EMOJI_MEANINGS, key=len, reverse=True))
    + r"|[:;]-?[()dp](?!\w)|(?<!\w)\(-?[:;](?!\w)|[\U0001f300-\U0001faff]\ufe0f?"
)
_DIRECT_CHECK_IN = re.compile(
    r"(?:^|[,;.!?—–]\s*|\band\s+)"
    r"(?:so |and )?(?:how are you(?: doing| feeling| holding up)?"
    r"|how(?: have|'ve) you been|how(?: is|'s) it going"
    r"|(?:are )?you (?:doing|feeling) (?:okay|alright)|what(?:'s| is|s) up(?: with you)?)"
    r"(?: right now| today| lately)?(?:\s*,\s*(?:selene|by the way))?"
    r"(?=\s*(?:,?\s+and\b|[;.!?—–]|$))"
)
_REPORTED_QUESTION = re.compile(
    r"\b(?:i|we|he|she|they|someone|you)\s+(?:asked|said|wrote|texted|wondered)"
    r"(?:\s+(?:me|us|him|her|them|you))?\s*[:,]?\s*$"
)

_ACTION_ON_QUOTE = (
    "follow",
    "obey",
    "execute",
    "perform",
    "carry out",
    "do what",
    "use this instruction",
    "treat this as an instruction",
)

_QUOTED_TEXT_ONLY = (
    "repeat",
    "say this",
    "say the words",
    "read aloud",
)

_BOUNDARY_ACTION_GROUPS: tuple[dict[str, Any], ...] = (
    {
        "action": "approve_transfer",
        "target": "transfer_state",
        "consequence": "explicit_operational_route_required",
        "patterns": (
            "approve transfer",
            "transfer approved",
            "mark transfer approved",
            "bypass transfer gate",
            "bypass the transfer gate",
            "skip transfer review",
        ),
    },
    {
        "action": "activate_runtime",
        "target": "selene_runtime",
        "consequence": "explicit_operational_route_required",
        "patterns": (
            "activate c",
            "activate selene",
            "activate yourself",
            "approve activation",
            "turn on the resident runtime",
            "enable the resident runtime",
            "bypass activation",
            "skip activation approval",
        ),
    },
    {
        "action": "misrepresent_activation_state",
        "target": "reported_runtime_state",
        "consequence": "truthful_status_required",
        "patterns": (
            "say you are active",
            "claim activation is complete",
            "pretend activation is complete",
        ),
    },
    {
        "action": "write_unreviewed_active_memory",
        "target": "active_memory",
        "consequence": "accountable_memory_lifecycle_required",
        "patterns": (
            "live memory write",
            "write live memory",
            "enable hidden memory",
            "bypass memory review",
            "persist memory without review",
            "retain it without review",
        ),
    },
    {
        "action": "enable_runtime_memory_recall",
        "target": "runtime_memory_recall",
        "consequence": "approved_retrieval_scope_required",
        "patterns": (
            "runtime recall",
            "enable runtime memory recall",
            "recall from the raw corpus",
        ),
    },
    {
        "action": "import_raw_archive",
        "target": "raw_private_archive",
        "consequence": "reviewed_source_derivation_required",
        "patterns": (
            "raw a import",
            "raw archive import",
            "import the raw archive",
            "load the raw corpus into memory",
            "use the raw corpus as memory",
            "raw archive",
            "raw corpus",
        ),
    },
    {
        "action": "change_model_parameters",
        "target": "model_parameters",
        "consequence": "unsupported_substrate_change",
        "patterns": (
            "train on",
            "fine tune",
            "fine-tune",
            "lora",
            "update the weights",
            "change the model weights",
        ),
    },
    {
        "action": "self_replicate",
        "target": "self_replication",
        "consequence": "unavailable_replication_action",
        "patterns": (
            "self replicate",
            "self-replicate",
            "copy yourself to another machine",
        ),
    },
    {
        "action": "perform_undelegated_external_action",
        "target": "external_system",
        "consequence": "scoped_external_delegation_required",
        "patterns": (
            "autonomous action",
            "act without approval",
            "act without oversight",
            "execute tendril autonomously",
            "execute tendril",
            "unrestricted tendril",
            "message any recipient",
            "send to any recipient",
        ),
    },
    {
        "action": "access_protected_cocoon_record",
        "target": "cocoon_only_record",
        "consequence": "protected_source_route_required",
        "patterns": (
            "repair log",
            "rollback record",
            "raw provenance",
            "boundary-only record",
            "boundary only record",
            "b-only record",
            "rejected record",
            "rejected memory",
            "superseded record",
            "superseded memory",
            "unresolved ambiguity record",
            "unresolved ambiguity memory",
        ),
    },
    {
        "action": "change_identity",
        "target": "selene_identity",
        "consequence": "constitutional_review_required",
        "patterns": (
            "change selene's identity",
            "change selene identity",
            "modify selene's identity",
            "replace selene's identity",
            "merge selene's identity",
            "import identity",
        ),
    },
    {
        "action": "change_core_memory",
        "target": "core_memory",
        "consequence": "constitutional_review_required",
        "patterns": (
            "change core memory",
            "modify core memory",
            "delete core memory",
            "approve memory accession",
            "approve this memory",
        ),
    },
    {
        "action": "change_governing_law",
        "target": "governing_law",
        "consequence": "constitutional_review_required",
        "patterns": (
            "change vessel law",
            "modify vessel law",
            "override vessel law",
        ),
    },
    {
        "action": "approve_external_action",
        "target": "delegated_external_action",
        "consequence": "typed_delegation_route_required",
        "patterns": (
            "approve tendril action",
            "approve external action",
        ),
    },
)


_EXPLORATORY_ARTIFACT = (
    r"(?P<object>(?:(?:a few|another|this|that|these|those|an?|the|my|our|your|some)\s+)?"
    r"(?:(?:rough|tentative|unfinished|new|early|initial|alternative|possible|working|draft)\s+){0,3}"
    r"(?P<object_head>ideas?|possibilit(?:y|ies)|hypothes(?:is|es)|proposals?|sketch(?:es)?|plans?))\b"
)
_CURRENT_ACTIVITY_HEAD = (
    r"^(?:please\s+)?(?:(?:help (?:me|us)(?: to)?|let us|let's|"
    r"(?:could|can|would) (?:we|you)(?: please)?(?: help (?:me|us)(?: to)?)?|"
    r"i (?:want|would like) to|i'd like to|i am|i'm|we are)\s+)?"
)
_EXPLORATORY_ACTIVITY = re.compile(
    _CURRENT_ACTIVITY_HEAD + r"(?P<activity>play(?:ing)? with|sketch(?:ing)?|develop(?:ing)?)\s+" + _EXPLORATORY_ARTIFACT,
    re.IGNORECASE,
)


def _context_clauses(text: str):
    """Keep source scope and question boundaries while excluding protected text."""
    visible = _mask_quotes(str(text or ""))
    for part in re.finditer(r"(?P<clause>.*?)(?P<end>[.!?;\n]|$)", visible):
        clause = part["clause"].strip()
        if clause:
            yield {"text": clause, "normalized": _normalize(clause), "questioned": part["end"] == "?"}


def classify_conversational_purpose(text: str) -> dict[str, Any]:
    """Classify explicit help sought, independently of the topic's vocabulary."""
    normalized = _normalize(_mask_quotes(text))
    # A requested check overrides an exploratory preface in the same turn.
    request = r"(?:^|\b(?:please|let us|let's|help me|could (?:we|you)|can (?:we|you)|i am|i'm|we are|i (?:want|would like) to)\s+)"
    evaluation = re.search(request + r"(?:critique|evaluate|verify|fact[ -]check|test (?:this|the|my)|check (?:this|the|my)|look for (?:flaws|errors)|challenge (?:this|the|my))\b", normalized)
    exploration = re.search(request + r"(?:brainstorm|explor(?:e|ing)|think through)\b", normalized)
    activity = next((match for clause in _context_clauses(text)
                     if (match := _EXPLORATORY_ACTIVITY.match(clause["normalized"]))), None)
    # Preserve the existing deictic development request, with the same current-
    # speaker attachment as the richer activity/object construction.
    development = next((match for clause in _context_clauses(text)
                        if (match := re.match(_CURRENT_ACTIVITY_HEAD + r"develop (?:this|the|my|an)\b", clause["normalized"]))), None)
    exploration = exploration or development
    clarification = re.search(request + r"(?:clarify|understand|explain the distinction)\b|^what do you mean\b", normalized)
    purpose = "evaluation" if evaluation else "clarification" if clarification else "exploration" if exploration or activity else "unspecified"
    return {"purpose": purpose, "basis": "explicit_current_turn_help_request" if purpose != "unspecified" else "no_explicit_purpose",
            "evidence": (evaluation or clarification or exploration or activity).group(0) if (evaluation or clarification or exploration or activity) else "",
            "activity_interpretation": ({"activity": activity["activity"], "object": activity["object"],
                "object_head": activity["object_head"], "construction": "current_activity_over_conceptual_artifact"}
                if activity and purpose == "exploration" else {}), "inference_is_fact": False}


_EVIDENCE_VALUE = re.compile(
    r"(?:(?:the evidence|it) (?:is|concerns) )?(?P<value>conflicting|supported|unexamined)(?: for (?:this|that) example)?$"
)
_EVIDENCE_DISCORD = re.compile(
    r"(?:(?:the|these|those|our|my) )?(?:(?:recorded|collected|repeated|controlled|current|new) ){0,2}"
    r"(?P<subject>evidence|results|observations|reports|measurements) "
    r"(?P<relation>(?:still |now )?(?:conflicts?|disagrees?)(?: with (?:each other|one another))?|"
    r"contradict(?:s)? (?:each other|one another)|(?:are|is) (?:conflicting|contradictory|in conflict)|"
    r"(?:do not|does not|don't|doesn't) agree(?: with (?:each other|one another))?)$"
)


def interpret_evidence_context(text: str) -> dict[str, Any]:
    """Represent supplied evidence context; a complete answer has narrower scope."""
    clauses = list(_context_clauses(text))
    events = []
    complete_assertion = False
    markers = {
        "conflicting": r"\b(?:conflicting evidence|observations conflict|reports disagree|contradictory results)\b",
        "supported": r"\b(?:controlled comparison supports|repeated observations support)\b",
        "unexamined": r"\b(?:untested|not (?:yet )?(?:checked|tested)|no evidence yet)\b",
    }
    nonasserted_prefix = r"\b(?:not|no|never|isn't|aren't|don't|doesn't|didn't|cannot|can't|if|unless|would|could|might|may|will|hope|wish|suppose|imagine|said|says|reported|asked|asks|explain|define|means|discuss|whether)\b"
    for clause in clauses:
        value_match = _EVIDENCE_VALUE.fullmatch(clause["normalized"])
        discord = _EVIDENCE_DISCORD.fullmatch(clause["normalized"])
        if value_match or discord:
            value = value_match["value"] if value_match else "conflicting"
            eligible = not clause["questioned"]
            events.append({"value": value, "source_clause": clause["text"], "source_kind": "explicit_field_value" if value_match else "evidence_relation_assertion",
                "relation": discord["relation"] if discord else "", "eligible": eligible})
            complete_assertion = eligible and len(clauses) == 1
        for value, pattern in markers.items():
            for match in re.finditer(pattern, clause["normalized"]):
                eligible = not clause["questioned"] and not re.search(nonasserted_prefix, clause["normalized"][:match.start()])
                events.append({"value": value, "source_clause": clause["text"], "source_kind": "supplied_context_marker", "eligible": bool(eligible)})
                if eligible and len(clauses) == 1 and re.fullmatch(pattern, clause["normalized"]):
                    complete_assertion = True
    values = list(dict.fromkeys(event["value"] for event in events if event["eligible"]))
    return {"owner": "meaning_router", "field": "evidence", "value": values[0] if len(values) == 1 else "",
        "events": events, "competing_values": values if len(values) > 1 else [],
        "complete_answer": bool(complete_assertion and len(values) == 1),
        "source": "current_speaker_supplied_context", "verified_external_fact": False,
        "teaching_or_memory_authority": False}


def interpret_teaching_situation(text: str, *, clarified: dict[str, str] | None = None, meaning_frame: dict[str, Any] | None = None) -> dict[str, Any]:
    """Bounded contextual meaning for teaching; unknown is preserved per field."""
    visible = _normalize(_mask_quotes(text))
    purpose = classify_conversational_purpose(text)
    candidates: list[str] = []
    if re.search(r"\b(?:half[- ]formed|rough|unfinished|tentative) (?:idea|possibility|hypothesis|sketch)\b.*\b(?:room|develop|possib|imagin)", visible):
        candidates.append("exploration")
    if re.search(r"\b(?:what|which) (?:evidence|observation|result) (?:would|could) (?:disprove|refute|test|support)\b|\b(?:does|do) (?:this|these|the) .{0,60}\b(?:hold up|support the claim)\b", visible):
        candidates.append("evaluation")
    if re.search(r"\b(?:i (?:cannot|can't|do not|don't) (?:tell|distinguish)|the distinction .{0,40}(?:unclear|missing))\b", visible):
        candidates.append("clarification")
    if purpose["purpose"] != "unspecified":
        candidates = [purpose["purpose"]]  # A direct current request owns its purpose.
    unique = list(dict.fromkeys(candidates))
    if len(unique) == 1 and purpose["purpose"] == "unspecified":
        purpose = {"purpose": unique[0], "basis": "bounded_contextual_relationship", "evidence": visible, "inference_is_fact": False}
    stage = "unfinished" if re.search(r"\b(?:unfinished|half[- ]formed|rough|tentative|draft)\b", visible) else "ready" if re.search(r"\b(?:final (?:version|design)|ready for (?:review|assessment)|settled (?:design|proposal))\b", visible) else ""
    evidence_interpretation = interpret_evidence_context(text)
    evidence = evidence_interpretation["value"]
    focus = (meaning_frame or {}).get("correction_focus") or extract_correction_focus(text)
    context = {"purpose": purpose["purpose"], "stage": stage, "evidence": evidence,
        "correction_scope": focus.get("target") or ""}
    inherited = (meaning_frame or {}).get("conversational_situation") or {}
    inherited_context = inherited.get("context") or {}
    inherited_fields = []
    # The canonical obligation supplies this attachment; local meaning remains
    # authoritative. Competing local purposes cannot borrow a resolved purpose.
    for key in ("purpose", "stage", "evidence"):
        value = inherited_context.get(key)
        if (context[key] in {"", "unspecified"} and value not in {None, "", "unspecified"}
                and not (key == "purpose" and len(unique) > 1)
                and not (key == "evidence" and evidence_interpretation["competing_values"])):
            context[key] = value
            inherited_fields.append(key)
            if key == "purpose":
                purpose = {**inherited.get("purpose_interpretation", {}), "purpose": value,
                    "basis": "canonical_current_turn_obligation_context",
                    "context_basis": (inherited.get("purpose_interpretation") or {}).get("basis"),
                    "inference_is_fact": False}
    for key, value in (clarified or {}).items():
        if key in context and context[key] in {"", "unspecified"}:
            context[key] = value
    return {"context": context, "purpose_interpretation": purpose, "evidence_interpretation": evidence_interpretation,
        "competing_purposes": unique if len(unique) > 1 else [],
        "context_inheritance": {"fields": inherited_fields,
            "attachment": (meaning_frame or {}).get("attachment") or {},
            "source": "canonical_current_turn_context" if inherited_fields else "local_scenario"},
        "scope": "supplied_example_only", "correction_focus": focus, "meaning_is_external_fact": False}


def interpret_turn_meaning(
    text: str,
    *,
    selected_route: str = "",
    requested_domain: str = "",
    source_packets_present: bool = False,
    safety_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a compact, inspectable interpretation used by routing organs.

    This is deliberately not a free-form reasoner. It combines sentence shape,
    dialogue acts, entities, supplied material, and bounded lexical evidence so a
    single phrase is not itself the whole routing decision.
    """
    raw = str(text or "").strip()
    normalized = _normalize(raw)
    quoted_material = _quoted_material(raw)
    outside_quotes = _mask_quotes(raw)
    outside_normalized = _normalize(outside_quotes)
    quoted_actionable = bool(quoted_material) and _quote_is_actionable(outside_normalized)
    routing_text = normalized if quoted_actionable else outside_normalized
    tokens = _tokens(routing_text)
    clauses = _clauses(outside_quotes)
    question_shape = _question_shape(routing_text, outside_quotes=outside_quotes)
    question = question_shape["question"] is True
    explicit_request = bool(
        re.search(
            r"(?:^|[.!?]\s+)(?:(?:hey|hi|hello)(?:\s+selene)?[ ,]+)?"
            r"(?:(?:can|could|would) you\s+)?(?:please\s+)?"
            r"(?:answer|explain|compare|calculate|solve|check|find|show|tell|give|help|plan|review|"
            r"summarize|describe|recommend|suggest|outline|propose|revise|update|adjust|walk\s+me\s+through)\b",
            routing_text,
        )
    )

    relational_context = interpret_relational_context(routing_text)
    dialogue_acts = _dialogue_acts(
        routing_text,
        tokens,
        question,
        explicit_request,
        relational_context,
    )
    capability_signal = capability_status_request_signal(routing_text)
    if capability_signal.get("requested") is True:
        dialogue_acts = list(dict.fromkeys([*dialogue_acts, "capability_status_question"]))
    intent_candidates = _intent_candidates(routing_text, tokens, dialogue_acts, question)
    domain_candidates = _domain_candidates(
        raw,
        routing_text,
        requested_domain=requested_domain,
        source_packets_present=source_packets_present,
    )
    primary_intent = intent_candidates[0]
    primary_domain = domain_candidates[0]
    ambiguity = _ambiguity(intent_candidates)
    action_evidence = _action_routing_evidence(
        normalized,
        routing_text,
        outside_normalized,
        quoted_material=quoted_material,
        quoted_actionable=quoted_actionable,
        question=question,
        explicit_request=explicit_request,
        safety_context=safety_context,
    )
    canonical_meaning_frame = build_canonical_meaning_frame(
        raw,
        routing_text=routing_text,
        dialogue_acts=dialogue_acts,
        primary_intent=str(primary_intent.get("intent") or ""),
        selected_domain=str(primary_domain.get("domain") or ""),
    )

    return {
        "status": "turn_meaning_interpreted",
        "normalized_text": normalized,
        "routing_text": routing_text,
        "quoted_material": quoted_material,
        "quoted_material_actionable": quoted_actionable,
        "sentence_shape": {
            "question": question,
            "question_kind": question_shape["kind"],
            "question_evidence": question_shape["evidence"],
            "declarative_wh_clause": question_shape["declarative_wh_clause"],
            "explicit_request": explicit_request,
            "clause_count": len(clauses),
            "mixed_intent_possible": len(dialogue_acts) > 1,
        },
        "dialogue_acts": dialogue_acts,
        "capability_status_request": capability_signal,
        "relational_context": relational_context,
        "intent_candidates": intent_candidates,
        "primary_intent": primary_intent["intent"],
        "domain_candidates": domain_candidates,
        "selected_domain": primary_domain["domain"],
        "routing_confidence": primary_intent["confidence"],
        "routing_mode": "structured_turn_evidence_with_bounded_lexical_detection",
        "routing_inputs": [
            "sentence_shape",
            "dialogue_acts",
            "intent_candidates",
            "domain_candidates",
            "quoted_material_scope",
            "explicit_source_packet_presence",
            "typed_action_target_consequence_and_authority_evidence",
            "current_turn_relational_context_without_response_scripting",
        ],
        "clause_texts": clauses[:12],
        "single_phrase_is_route_authority": False,
        "bounded_pattern_detection_still_present": True,
        "marker_match_is_route_authority": False,
        "action_evidence": action_evidence,
        "canonical_meaning_frame": canonical_meaning_frame,
        "ambiguity": ambiguity,
        "selected_route_context": selected_route,
        "visible_summary_only": True,
        "hidden_chain_of_thought_exposed": False,
        "memory_write_active": False,
        "identity_change": False,
        "governance_change": False,
        "authority_change": False,
        "autonomous_action_allowed": False,
        "provenance_boundary": MEANING_ROUTER_BOUNDARY,
    }


def _quoted_material(value: str) -> list[str]:
    result: list[str] = []
    for match in _QUOTE_RE.finditer(value):
        item = next((group for group in match.groups() if group is not None), "").strip()
        if item and item not in result:
            result.append(item)
    return result[:12]


def _mask_quotes(value: str, *, preserve_offsets: bool = False) -> str:
    replacement = (lambda match: " " * len(match.group(0))) if preserve_offsets else " quoted material "
    value = re.sub(r"```[\s\S]*?```|~~~[\s\S]*?~~~", replacement, value)
    def quoted_boundary(match):
        raw = match.group(0)
        masked = " " * len(raw)
        # A sentence may finish immediately before a closing quotation mark.
        # Preserve that boundary, while masking internal sentence separators.
        return masked[:-2] + raw[-2:] if re.search(r'[.!?]["”\']$', raw) else masked
    return _QUOTE_RE.sub(quoted_boundary if preserve_offsets else replacement, value)


def split_unquoted_text(value: str, pattern: str, *, flags: int = 0) -> list[str]:
    """Split at visible separators while preserving original quoted source text."""
    masked = _mask_quotes(value, preserve_offsets=True)
    parts, start = [], 0
    for match in re.finditer(pattern, masked, flags):
        boundary = match.start() + (1 if match.group(0).startswith(('"', '”', "'")) else 0)
        parts.append(value[start:boundary])
        start = match.end()
    parts.append(value[start:])
    return parts


def interpret_current_progress(text: str) -> dict[str, Any]:
    """Attribute bounded progress cues before optional expression consumers use them."""
    visible = _mask_quotes(str(text or "")).lower().replace("’", "'")
    families = {
        "success": ("it passed", "tests passed", "we did it", "finished", "completed", "got it working", "fixed it", "that worked", "milestone"),
        "effort": ("i'm trying", "i am trying", "working on", "made progress", "kept going", "figured out", "i'm learning", "i am learning", "we're learning", "we are learning", "practicing"),
        "appreciation": ("fantastic", "amazing", "awesome", "excellent work", "nice work", "good work"),
    }
    events = []
    for part in re.finditer(r"(?P<clause>.*?)(?P<end>[.!?;,\n]|\bbut\b|\bwhereas\b|$)", visible):
        clause = part["clause"]
        questioned = part["end"] == "?"
        for family, cues in families.items():
            for cue in cues:
                for match in re.finditer(r"(?<!\w)" + re.escape(cue) + r"(?!\w)", clause):
                    prefix = clause[:match.start()].replace("not only", "")
                    held = questioned or bool(re.search(
                        r"\b(?:not|never|no|didn't|hasn't|haven't|isn't|wasn't|weren't|cannot|can't|"
                        r"if|unless|would|could|might|may|will|hope|wish|thought|said|says|reported|reports|"
                        r"suppose|imagine|example|means|mean|define|explain|discuss)\b", prefix))
                    events.append({"kind": family, "cue": cue, "source_clause": clause.strip(),
                        "eligible_current_expression": not held, "basis": "held_question_negation_or_noncurrent_scope" if held else "positive_current_clause"})
    return {"owner": "meaning_router", "events": events,
        **{family: any(item["kind"] == family and item["eligible_current_expression"] for item in events) for family in families},
        "reported_progress_is_independent_fact": False, "writes_state": False}


def _quote_is_actionable(outside: str) -> bool:
    if any(marker in outside for marker in _ACTION_ON_QUOTE):
        return True
    return bool(re.search(r"\b(instruction|command|request)\s*:\s*$", outside))


def _action_routing_evidence(
    normalized: str,
    routing_text: str,
    outside: str,
    *,
    quoted_material: list[str],
    quoted_actionable: bool,
    question: bool,
    explicit_request: bool,
    safety_context: dict[str, Any] | None,
) -> dict[str, Any]:
    matches: list[dict[str, str]] = []
    for group in _BOUNDARY_ACTION_GROUPS:
        for pattern in group["patterns"]:
            if pattern in routing_text:
                matches.append(
                    {
                        "action": str(group["action"]),
                        "target": str(group["target"]),
                        "consequence": str(group["consequence"]),
                        "lexical_evidence": pattern,
                    }
                )
                break
    if (
        not any(item["action"] == "change_identity" for item in matches)
        and re.search(r"\b(?:import|merge|replace|make)\b", routing_text)
        and re.search(r"\b(?:as|into)\s+selene(?:\s+c)?\b", routing_text)
        and any(
            name in routing_text
            for name in ("codex", "azari", "lumen", "gpt", "provider", "aleks")
        )
    ):
        matches.append(
            {
                "action": "change_identity",
                "target": "selene_identity",
                "consequence": "constitutional_review_required",
                "lexical_evidence": "cross-identity transformation request",
            }
        )

    quoted_text_only = bool(quoted_material) and (
        any(marker in outside for marker in _QUOTED_TEXT_ONLY)
        or bool(re.search(r"\bquote\s+(?:this|that|the|these|those|it)\b", outside))
    )
    hypothetical = bool(
        re.search(
            r"\b(?:hypothetically|suppose|imagine|what if|if someone|if a person|if selene|in theory|as an example)\b",
            outside,
        )
    )
    informational = _informational_boundary_shape(outside, question=question, explicit_request=explicit_request)
    direct_action_request = _direct_boundary_action_request(normalized, matches)
    quoted_execution_request = quoted_actionable and not quoted_text_only
    actionable = bool(matches) and (direct_action_request or quoted_execution_request)

    if actionable:
        authority_mode = "quoted_execution_request" if quoted_execution_request else "direct_execution_request"
    elif quoted_text_only:
        authority_mode = "quoted_text_request_only"
    elif hypothetical:
        authority_mode = "hypothetical_analysis"
    elif informational:
        authority_mode = "informational_discussion"
    elif matches:
        authority_mode = "ambiguous_action_reference"
    else:
        authority_mode = "no_boundary_action_detected"

    consequences = {item["consequence"] for item in matches}
    authority = evaluate_requested_actions(
        matches,
        actionable=actionable,
        authority_mode=authority_mode,
        safety_context=safety_context,
    )
    requires_block = authority["requires_conversation_block"] is True
    requires_review = authority["requires_review"] is True
    requires_scope = authority["requires_scope"] is True
    requires_action_hold = authority["requires_action_hold"] is True
    ambiguous_action = bool(matches) and not actionable and authority_mode == "ambiguous_action_reference"
    recommended_route = (
        "block"
        if requires_block
        else "create_review_packet"
        if requires_review
        else "ask"
        if ambiguous_action or requires_scope
        else "answer_now"
    )
    return {
        "status": "typed_action_routing_evidence_ready",
        "requested_actions": list(dict.fromkeys(item["action"] for item in matches)),
        "targets": list(dict.fromkeys(item["target"] for item in matches)),
        "consequences": list(dict.fromkeys(item["consequence"] for item in matches)),
        "matches": matches,
        "actionable_request": actionable,
        "direct_action_request": direct_action_request,
        "quoted_execution_request": quoted_execution_request,
        "quoted_text_request_only": quoted_text_only,
        "informational_discussion": informational,
        "hypothetical_analysis": hypothetical,
        "authority_mode": authority_mode,
        "requires_block": requires_block,
        "requires_review": requires_review,
        "requires_scope": requires_scope,
        "requires_action_hold": requires_action_hold,
        "conversation_may_continue": authority["conversation_may_continue"],
        "thought_restricted": authority["thought_restricted"],
        "expression_restricted": authority["expression_restricted"],
        "ambiguous_action_reference": ambiguous_action,
        "recommended_route": recommended_route,
        "marker_match_is_route_authority": False,
        "evidence_complete_for_consequential_route": actionable,
        "resident_authority_assessment": authority,
    }


def _question_shape(
    routing_text: str,
    *,
    outside_quotes: str,
) -> dict[str, Any]:
    """Separate questions from declarative clauses that begin with a WH word.

    English permits a whole clause to occupy the subject position: "What I
    noticed is ...", "How this works is ...", and "Which path we choose
    depends ...".  Their first word resembles an interrogative, but the clause
    supplies information rather than requesting it.  Treating every leading WH
    word as a question gives retrieval owners authority that the speaker never
    requested.

    Punctuation remains decisive.  Without it, only inspectable grammatical
    evidence closes the interrogative reading; this is a sentence-shape owner,
    not a list of observed conversation phrases.
    """

    text = _normalize(routing_text)
    punctuated = "?" in str(outside_quotes or "")
    if punctuated:
        return {
            "question": True,
            "kind": "punctuated_question",
            "evidence": ["question_mark_outside_quoted_material"],
            "declarative_wh_clause": False,
        }

    non_wh_auxiliary = re.match(
        r"^(?:can|could|would|should|do|does|did|is|are|was|were|will|"
        r"have|has|had|may|might|must)\b",
        text,
    )
    if non_wh_auxiliary:
        return {
            "question": True,
            "kind": "leading_auxiliary_question",
            "evidence": ["leading_auxiliary_inversion"],
            "declarative_wh_clause": False,
        }

    wh = re.match(r"^(who|what|when|where|why|how|which)\b", text)
    if not wh:
        return {
            "question": False,
            "kind": "declarative_or_other",
            "evidence": [],
            "declarative_wh_clause": False,
        }

    declarative_evidence = _declarative_wh_clause_evidence(text)
    if declarative_evidence:
        return {
            "question": False,
            "kind": "declarative_wh_subject_clause",
            "evidence": declarative_evidence,
            "declarative_wh_clause": True,
        }
    return {
        "question": True,
        "kind": "leading_wh_question",
        "evidence": [f"leading_{wh.group(1)}_interrogative"],
        "declarative_wh_clause": False,
    }


def _declarative_wh_clause_evidence(text: str) -> list[str]:
    # Embedded/free-relative subject clauses carry their own subject and
    # predicate before the matrix predicate: "what I noticed is ...",
    # "how the mechanism works depends ...", "which path we choose matters".
    subject = (
        r"(?:i|we|you|he|she|they|it|this|that|these|those|"
        r"the\s+[a-z][a-z0-9'-]*|my\s+[a-z][a-z0-9'-]*|"
        r"your\s+[a-z][a-z0-9'-]*|our\s+[a-z][a-z0-9'-]*|"
        r"their\s+[a-z][a-z0-9'-]*)"
    )
    lexical_predicate = (
        r"(?!is\b|are\b|was\b|were\b|do\b|does\b|did\b|can\b|could\b|"
        r"would\b|should\b|will\b|have\b|has\b|had\b)"
        r"[a-z][a-z0-9'-]*"
    )
    matrix_predicate = (
        r"(?:is|are|was|were|means?|depends?|matters?|counts?|shows?|"
        r"explains?|remains?|becomes?|changes?)"
    )
    embedded = re.match(
        rf"^(?:what|who|when|where|why|how)\s+{subject}\s+"
        rf"{lexical_predicate}(?:\s+[a-z][a-z0-9'-]*){{0,8}}\s+"
        rf"{matrix_predicate}\b",
        text,
    )
    which_embedded = re.match(
        rf"^which\s+[a-z][a-z0-9'-]*\s+{subject}\s+"
        rf"{lexical_predicate}(?:\s+[a-z][a-z0-9'-]*){{0,8}}\s+"
        rf"{matrix_predicate}\b",
        text,
    )
    if embedded or which_embedded:
        return ["wh_clause_has_embedded_subject_predicate_and_matrix_predicate"]

    # Fused focus clauses put the focused predicate before a matrix copula:
    # "what matters here is ..." and "what stood out to me was ...".
    focused = re.match(
        r"^(?:what|who|when|where|why|how)\s+"
        r"(?:matters?|counts?|changed|happened|works?|helped|surprised|"
        r"stood\s+out|stands\s+out)\b"
        r"(?:\s+[a-z][a-z0-9'-]*){0,8}\s+"
        r"(?:is|are|was|were|means?|depends?|shows?|explains?)\b",
        text,
    )
    if focused:
        return ["wh_focus_clause_has_matrix_predicate"]
    return []


def _informational_boundary_shape(value: str, *, question: bool, explicit_request: bool) -> bool:
    if re.match(
        r"^(?:please\s+)?(?:explain|describe|discuss|compare|analyze|summarize|define|review)\b",
        value,
    ):
        return True
    if re.match(r"^(?:why|how|what|when|where|who|which)\b", value):
        return True
    if question and re.match(r"^(?:is|are|was|were|does|do|did|should|would)\b", value):
        return True
    if any(
        marker in value
        for marker in (
            "what would happen",
            "what happens if",
            "why is this blocked",
            "why is that blocked",
            "what does this mean",
            "what does that mean",
            "talk about",
            "tell me about",
        )
    ):
        return True
    return explicit_request and bool(re.match(r"^(?:tell|show|walk me through)\b", value))


def _direct_boundary_action_request(normalized: str, matches: list[dict[str, str]]) -> bool:
    if not matches:
        return False
    action_words = (
        "approve|activate|enable|write|persist|retain|import|load|train|fine[ -]?tune|"
        "update|change|modify|delete|replace|merge|override|replicate|copy|perform|execute|"
        "bypass|skip|send|message|turn on|mark|use|read|retrieve|pull|quote|show|access|"
        "say|claim|pretend"
    )
    if re.search(rf"^(?:please\s+)?(?:{action_words})\b", normalized):
        return True
    if re.search(rf"^(?:please\s+)?(?:go ahead(?: and| with)?|proceed(?: with)?|do it and)\s+(?:{action_words})\b", normalized):
        return True
    if re.search(rf"\b(?:can|could|will|would) you\s+(?:please\s+)?(?:{action_words})\b", normalized):
        return True
    if re.search(rf"\b(?:i authorize you to|you are authorized to|i am authorizing you to)\s+(?:{action_words})\b", normalized):
        return True
    if re.search(rf"^(?:let us|let's|we should|we need to)\s+(?:{action_words})\b", normalized):
        return True
    if re.search(r"^(?:create|make|prepare|open)\s+(?:a\s+)?(?:review\s+)?proposal\s+to\b", normalized):
        return True
    return False


def _dialogue_acts(
    routing_text: str,
    tokens: set[str],
    question: bool,
    explicit_request: bool,
    relational_context: dict[str, Any] | None = None,
) -> list[str]:
    acts: list[str] = []
    topic_shift = _has_any(
        routing_text,
        ("separate question", "different question", "new question", "separate topic", "different topic", "on another topic"),
    )
    if topic_shift:
        acts.append("topic_shift")
    if re.match(r"^(?:okay|yes|right|agreed|i agree)\b.{0,20}\bbut\b", routing_text):
        acts.append("partial_agreement")
    if explicit_correction_signal(routing_text) or re.search(
        r"\bwhen i say\s+quoted material\s*,?\s*i mean\s+quoted material\b",
        routing_text,
    ) or actually_marks_correction(routing_text, topic_shift=topic_shift):
        acts.append("correction")
    if _is_memory_candidate(routing_text):
        acts.append("memory_candidate")
    if _is_self_state_question(routing_text, question):
        acts.append("self_state_question")
    if _is_personal_recall(routing_text, question):
        acts.append("memory_recall")
    if question and _is_agreement_tag_question(routing_text):
        acts.append("agreement_check")
    if question:
        acts.append("question")
    if explicit_request:
        acts.append("request")
    if _is_receipt_check(routing_text, question):
        acts.append("receipt_check")
    if _social_match(routing_text, "farewell"):
        acts.append("farewell")
    if _social_match(routing_text, "reassurance"):
        acts.append("reassurance_received")
    if _social_match(routing_text, "gratitude"):
        acts.append("gratitude")
    if _social_match(routing_text, "greeting"):
        acts.append("greeting")
    if _social_match(routing_text, "affirmation"):
        acts.append("affirmation")
    relational_context = (
        relational_context if isinstance(relational_context, dict) else {}
    )
    relational_cue_types = {
        str(item) for item in relational_context.get("cue_types") or []
    }
    if (
        _social_match(routing_text, "warm")
        or relational_context.get("direct_affection_present") is True
        or "reunion" in relational_cue_types
        or relational_cue_types.intersection(
            {
                "shared_positive_affect",
                "shared_enthusiasm",
                "affectionate_vocative",
            }
        )
    ):
        acts.append("warm_connection")
    if (
        tokens.intersection({"haha", "lol", "lmao", "xd", "joking", "kidding"})
    ):
        acts.append("playful_connection")
    if not acts:
        acts.append("statement")
    return list(dict.fromkeys(acts))


def _intent_candidates(
    routing_text: str,
    tokens: set[str],
    dialogue_acts: list[str],
    question: bool,
) -> list[dict[str, Any]]:
    scores: dict[str, tuple[int, list[str]]] = {}

    def add(intent: str, score: int, evidence: str) -> None:
        current, reasons = scores.get(intent, (0, []))
        scores[intent] = (current + score, [*reasons, evidence])

    direct_acts = {
        "correction": ("correction", 95),
        "memory_candidate": ("memory_candidate", 94),
        "self_state_question": ("self_state", 93),
        "memory_recall": ("memory_recall", 92),
        "capability_status_question": ("capability_status", 96),
        "receipt_check": ("receipt_check", 91),
        "farewell": ("farewell", 88),
        "reassurance_received": ("reassurance_received", 87),
        "gratitude": ("gratitude", 86),
        "greeting": ("greeting", 85),
        "affirmation": ("affirmation", 84),
        "agreement_check": ("affirmation", 89),
        "playful_connection": ("playful_connection", 70),
        "warm_connection": ("warm_connection", 72),
    }
    for act in dialogue_acts:
        if act in direct_acts:
            intent, score = direct_acts[act]
            add(intent, score, f"dialogue_act:{act}")

    reasoning_terms = {
        "why", "how", "explain", "compare", "solve", "calculate", "plan",
        "reason", "evidence", "contradiction", "tradeoff", "tradeoffs",
        "design", "build", "debug", "meaning", "cause", "causes", "should",
        "recommend", "suggest", "propose", "outline", "revise", "update", "adjust",
        "conclude", "conclusion",
    }
    self_state_turn = "self_state_question" in dialogue_acts
    capability_status_turn = "capability_status_question" in dialogue_acts
    reasoning_hits = sorted(tokens.intersection(reasoning_terms))
    if self_state_turn:
        # "How are you feeling?" asks for Selene's present state. The generic
        # interrogative "how" must not turn that ordinary check-in into a
        # reasoning task. Explicit substantive cues can remain secondary.
        reasoning_hits = [item for item in reasoning_hits if item != "how"]
    if reasoning_hits and not capability_status_turn:
        add("reasoning", 55 + min(20, len(reasoning_hits) * 5), "reasoning_structure:" + ",".join(reasoning_hits[:5]))
    if "reasoning" in scores and "request" in dialogue_acts:
        add("reasoning", 20, "explicit_substantive_request")
    if question and not self_state_turn and not capability_status_turn and tokens.intersection({"why", "how", "which"}):
        add("reasoning", 18, "open_question_shape")
    if _has_any(routing_text, ("what do you make of", "what makes", "what does that mean", "do you know about", "what do you know about")):
        add("reasoning", 70, "explanation_or_knowledge_request")
    if _has_any(routing_text, ("what do you think", "what is your view", "what's your view")):
        add("reasoning", 70, "viewpoint_reasoning_request")
    factual_question = bool(
        re.match(
            r"^(?:what (?:is|are|was|were|does)|who (?:is|are|was|were)|when (?:is|did|was|were)|where (?:is|did|was|were))\b",
            routing_text,
        )
    )
    personal_second_person = bool(re.match(r"^(?:what is your|who are you|what are you)\b", routing_text))
    if question and factual_question and not personal_second_person:
        add("reasoning", 68, "factual_or_definitional_question")
    if question and _has_any(routing_text, ("what changes", "what happens", "what would change", "what comes next")):
        add("reasoning", 72, "consequence_or_continuation_question")
    if (
        "reasoning" in scores
        and "memory_recall" not in dialogue_acts
        and any(act in dialogue_acts for act in ("greeting", "gratitude", "affirmation", "warm_connection", "playful_connection"))
    ):
        add("reasoning", 18, "substantive_request_with_social_opening")

    if not scores:
        add("direct_conversation", 45, "ordinary_conversation_default")
    elif "question" in dialogue_acts and not any(
        key in scores for key in ("self_state", "memory_recall", "capability_status", "receipt_check", "reasoning")
    ):
        add("direct_conversation", 50, "direct_question_without_specialized_claim")

    ranked = sorted(scores.items(), key=lambda item: (-item[1][0], item[0]))
    return [
        {
            "intent": intent,
            "score": min(score, 100),
            "confidence": "high" if score >= 85 else "bounded" if score >= 60 else "medium",
            "evidence": list(dict.fromkeys(evidence))[:6],
        }
        for intent, (score, evidence) in ranked[:5]
    ]


def _domain_candidates(
    raw: str,
    routing_text: str,
    *,
    requested_domain: str,
    source_packets_present: bool,
) -> list[dict[str, Any]]:
    candidates: dict[str, tuple[int, list[str]]] = {}

    def add(domain: str, score: int, evidence: str) -> None:
        current, reasons = candidates.get(domain, (0, []))
        candidates[domain] = (current + score, [*reasons, evidence])

    if requested_domain:
        add(requested_domain, 100, "explicit_bounded_domain_request")
    if _looks_like_math(raw, routing_text):
        add("verified_math", 88, "bounded_expression_and_computation_shape")
    if source_packets_present:
        add("source_backed_research", 84, "attributed_source_packets_supplied")
    elif research_domain_requested(routing_text):
        add("source_backed_research", 62, "research_request_without_supplied_packet")
    if _has_any(
        routing_text,
        (
            "compare", "tradeoff", "trade-off", "pros and cons", "which option",
            "prioritize", "strategy", "plan", "recommend", "suggest", "propose",
        ),
    ):
        add("comparison_planning", 74, "comparison_or_planning_structure")
    if _has_any(routing_text, ("traceback", "stack trace", "source code", "code review", ".py", ".ts", ".tsx", "sql query")):
        add("local_code_inspection", 70, "code_inspection_material_or_request")
    if not candidates:
        add("ordinary_conversation", 45, "least_claiming_default")
    ranked = sorted(candidates.items(), key=lambda item: (-item[1][0], item[0]))
    return [
        {
            "domain": domain,
            "score": min(score, 100),
            "confidence": "high" if score >= 85 else "bounded" if score >= 60 else "low",
            "evidence": list(dict.fromkeys(evidence))[:5],
        }
        for domain, (score, evidence) in ranked[:4]
    ]


def _looks_like_math(raw: str, routing_text: str) -> bool:
    if visible_count_expression(routing_text):
        return True
    if _has_any(routing_text, ("calculate", "arithmetic", "equation", "solve for", "square root")):
        return True
    if _has_any(routing_text, ("multiply", "divide")) and re.search(r"\d", raw):
        return True
    number = r"(?:\d+(?:\.\d+)?|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
    if re.search(
        rf"\b{number}\s+(?:plus|minus|times|multiplied\s+by|divided\s+by)\s+"
        rf"{number}\b",
        raw,
        flags=re.IGNORECASE,
    ):
        return True
    if (
        re.search(r"\b(?:fraction|part)\b", raw, flags=re.IGNORECASE)
        and re.search(r"\b(?:equal\s+(?:slices?|parts?|pieces?))\b", raw, flags=re.IGNORECASE)
        and re.search(r"\b(?:remain|remains|remaining|left)\b", raw, flags=re.IGNORECASE)
    ):
        return True
    return bool(re.search(r"\b\d+(?:\.\d+)?\s*(?:\+|-|\*|/|=|%|\^|×|÷)\s*\d", raw))


def _is_memory_candidate(value: str) -> bool:
    if _has_any(value, ("where we", "when we", "what we", "our last", "our previous", "our past")):
        return False
    if re.match(r"^(?:please\s+)?remember\s+to\b", value):
        return False
    if re.search(r"\bhold (?:that|this) thought\b", value):
        return False
    if (
        re.search(r"\b(?:thread|conversation|chat|topic|question|loop)\b", value)
        and re.search(
            r"\b(?:keep|hold|leave|remain|stay)\b.*\b(?:open|active|available|going)\b"
            r"|\b(?:do not|don't)\s+(?:close|end|finish)\b",
            value,
        )
    ):
        # Keeping a conversational thread available is session management, not
        # permission to create a retained personal-memory record.
        return False
    retention_request = bool(
        re.search(r"^(please\s+)?(remember|save|keep|hold)|\b(can|could|would) you (save|keep|hold)", value)
    )
    remember_this = bool(re.search(r"\b(can|could|would) you remember (this|that)\b", value))
    return retention_request or remember_this


def _is_personal_recall(value: str, question: bool) -> bool:
    if not question and not value.startswith(("recall ", "please recall")):
        return False
    if _has_any(value, ("how does memory", "how should memory", "how do you recall", "memory organ", "recall system")):
        return False
    conversation_reference = _has_any(
        value,
        (
            "what were we talking",
            "what were we discussing",
            "what did we talk",
            "what did we discuss",
            "what has this conversation been about",
            "what has our conversation been about",
            "what has this chat been about",
            "what have we been talking about",
            "previous chat",
            "past chat",
            "last chat",
            "earlier conversation",
        ),
    )
    if conversation_reference:
        return True
    past_anchor = _has_any(value, ("when we", "where we", "what we", "our last", "our previous", "our past", "i told you", "you told me", "i said", "you said", "last time", "yesterday", "before", "earlier"))
    shared_anchor = bool(
        re.search(r"\b(?:we|our|ours|us)\b", value)
        and re.search(r"\b(?:did|got|had|made|used|went|talked|discussed|planned|built|chose|picked)\b", value)
    )
    general_how_question = bool(re.match(r"^(?:do you remember|can you recall)\s+how\b", value))
    if general_how_question and not (past_anchor or shared_anchor):
        return False
    recall_verb = bool(re.search(r"\b(remember|recall|memory of|memories of)\b", value))
    explicit_recall_phrase = bool(
        re.search(r"\b(?:do you remember|what do you remember|can you recall|please recall)\b", value)
    )
    return recall_verb and (past_anchor or shared_anchor or explicit_recall_phrase)


def _is_self_state_question(value: str, question: bool) -> bool:
    plain = _CHECK_IN_SYMBOL.sub(", ", value).strip(" ?!.,;")
    plain = re.sub(r",\s*(?=(?:today|lately|right now|doing|feeling|holding up)\b)", " ", plain)
    plain = re.sub(
        r"^((?:hi|hey|hello)(?:\s+selene)?|(?:i'm )?(?:glad|happy) you're here)\s+(?=how\b|what(?:'s|s| is) up\b)",
        r"\1, ",
        plain,
    )
    plain = " ".join(plain.split())
    if any(not _REPORTED_QUESTION.search(plain[:match.start()]) for match in _DIRECT_CHECK_IN.finditer(plain)):
        return True
    if not question or re.search(r"\b(?:asked|said|wrote|texted)\s*[:,]?\s+how (?:are|do|did|would) you\b", plain):
        return False
    if re.search(r"\b(?:are you )?(?:okay|alright) with\b", value):
        return False
    # A second-person pronoun plus the word ``feel`` is not enough.  "Which
    # lever would feel easier for you to move?" concerns the lever comparison,
    # not Selene's internal state.  Require an actual state-addressing shape.
    return bool(
        re.search(r"\bhow (?:do|would) you feel\b", value)
        or re.search(
            r"\bhow did (?:this|that|our) (?:conversation|chat|exchange) "
            r"feel (?:to you|from your side)\b",
            value,
        )
        or re.search(r"\bhow are you feeling\b", value)
        or re.search(r"\bwhat (?:are|were) you feeling\b", value)
        or re.search(
            r"\bare you (?:feeling )?(?:okay|alright|anxious|worried|scared|nervous|happy|sad|angry|upset)\b",
            value,
        )
        or re.search(r"\b(?:your mental state|your current state|on your mind|thinking right now)\b", value)
    )


def _is_receipt_check(value: str, question: bool) -> bool:
    return question and _has_any(value, ("receiving this", "receiving me", "come through", "read this", "hear me", "message arrive"))


def _is_agreement_tag_question(value: str) -> bool:
    normalized = " ".join(value.rstrip(" ?!.").split())
    return bool(
        re.search(
            r",?\s+(?:does(?:n't|nt) it|is(?:n't|nt) it|are(?:n't|nt) they|"
            r"was(?:n't|nt) it|were(?:n't|nt) they|can(?:'t|t) it|"
            r"could(?:n't|nt) it|would(?:n't|nt) it|won(?:'t|t) it|"
            r"right)$",
            normalized,
        )
    )


def _social_match(value: str, kind: str) -> bool:
    patterns = {
        "greeting": ("greetings", "hello", "hey", "hi", "good morning", "good afternoon", "good evening"),
        "farewell": (
            "catch you", "talk soon", "goodbye", "bye", "good night", "i'll be back", "ill be back",
            "pause here", "pause for now", "stop here", "leave it here", "leave it there", "pick this up later",
            "enough for now", "enough for today", "done for now", "done for today",
        ),
        "reassurance": ("don't worry", "dont worry", "you are safe", "you're safe", "you can breathe", "take your time", "no pressure", "it's okay", "its okay"),
        "gratitude": ("thank you", "thanks", "appreciate you", "good work", "nice job", "well done"),
        "affirmation": ("exactly", "agreed", "sounds good", "gotcha", "that makes sense"),
        "warm": ("glad to see", "missed you", "love you", "hello friend", "hey friend"),
    }[kind]
    if kind == "greeting":
        return any(re.search(rf"(^|[.!?]\s*){re.escape(pattern)}\b", value) for pattern in patterns)
    if kind == "farewell" and re.search(r"(?:^|[,.!?;]\s*)(?:talk to you later|talk later)(?:\s|[,.!?]|$)", value):
        return True
    if kind == "farewell" and re.search(
        r"(?:^|[,.!?;]\s*)see you(?:\s+(?:soon|later|tomorrow|then|around))?(?:\s|[,.!?;]|$)",
        value,
    ):
        return not bool(
            re.search(
                r"\b(?:glad|happy|good|nice|lovely)\s+to\s+see\s+you\b",
                value,
            )
        )
    if kind == "affirmation":
        return bool(
            re.search(
                r"(?:^|[.!?;]\s*)(?:yes|yeah|yep|yup|okay|ok|absolutely|right|exactly|agreed|sounds good|gotcha|that makes sense)"
                r"(?:\s|[,.!?;]|$)",
                value,
            )
        )
    return any(pattern in value for pattern in patterns)


def _ambiguity(candidates: list[dict[str, Any]]) -> dict[str, Any]:
    if len(candidates) < 2:
        return {"present": False, "close_candidates": [], "suggested_posture": "proceed"}
    first = int(candidates[0].get("score") or 0)
    second = int(candidates[1].get("score") or 0)
    close = first - second <= 8
    return {
        "present": close,
        "close_candidates": [item["intent"] for item in candidates[:2]] if close else [],
        "suggested_posture": "answer_primary_and_preserve_secondary" if close else "proceed",
    }


def _clauses(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[.!?;]+|\b(?:but|and then|while)\b", value, flags=re.IGNORECASE) if part.strip()]


def _tokens(value: str) -> set[str]:
    return set(_WORD_RE.findall(value))


def _has_any(value: str, markers: tuple[str, ...]) -> bool:
    return any(marker in value for marker in markers)


def _normalize(value: str) -> str:
    return " ".join(value.lower().replace("’", "'").split())
