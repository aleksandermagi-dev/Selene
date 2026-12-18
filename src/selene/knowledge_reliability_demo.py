"""Synthetic, disposable orchestration of the existing reviewed-knowledge pathway.

This is a prepared-evidence demonstration, not a second learning implementation,
a resident Chat session, or a semantic truth benchmark. No database is accepted
from callers: every public run creates, closes, and deletes its own empty state.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from .db import connect, init_db
from .module_router import route_request
from .native_language_organ import realize_native_language


QUESTION = "What is the replacement period for Aurora Tools batteries?"


def _document(days: int, version: int) -> dict[str, Any]:
    text = (
        f"Aurora Tools battery replacement policy v{version}\n"
        f"Section 1: Aurora Tools batteries have a {days}-day replacement period "
        "from purchase. This policy covers Aurora Tools batteries only. "
        "It does not establish repair coverage or refund eligibility.\n"
        "Section 2: The period provides a defined window for requesting replacement. "
        "The policy does not explain how the company selected its length.\n"
    )
    return {
        "title": f"Aurora Tools policy v{version}", "version": version,
        "replacement_days": days, "text": text,
        "source_ref": f"demo:aurora-tools:replacement-policy:v{version}#sections-1-2",
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "synthetic": True,
    }


def _material(document: dict[str, Any]) -> dict[str, Any]:
    days = document["replacement_days"]
    ref = document["source_ref"]
    return {
        "material": f"Aurora Tools batteries have a {days}-day replacement period from purchase.",
        "principles": ["The replacement window starts at purchase."],
        "relationships": ["A request made earlier than the stated deadline falls within the time window; other eligibility still needs review."],
        "examples": ["A battery replacement request ten days after purchase is inside the policy window."],
        "counterexamples": ["A charger is not a battery and is not covered by this battery policy."],
        "limits": ["This document version covers Aurora Tools batteries, not repair coverage or refund eligibility."],
        "source_roles": [
            {"role": "source_statement", "content_fields": ["material", "principles", "limits"], "source_refs": [ref]},
            {"role": "inference", "content_fields": ["relationships"], "source_refs": [ref]},
            {"role": "example", "content_fields": ["examples", "counterexamples"], "source_refs": [ref]},
        ],
        "instructional_why": {
            "why_kind": "purpose",
            "explanatory_relationship": "The stated period defines when someone can request battery replacement.",
            "why_it_matters": "A customer can distinguish the time window from other eligibility conditions.",
            "scope": "The fictional, attributed document version and battery replacement only.",
            "failure_or_exception_condition": "Timing alone does not establish refunds, repairs, or non-battery coverage.",
            "unresolved_uncertainty": "The source does not explain why this particular number of days was selected.",
        },
    }


def _call(conn: sqlite3.Connection, route: str, payload: dict[str, Any]) -> dict[str, Any]:
    return route_request(conn, route, payload)["result"]


def _teach(conn: sqlite3.Connection, concept_id: int, document: dict[str, Any]) -> dict[str, Any]:
    acquire = _call(conn, "teaching.lifecycle.acquire", {
        "concept_id": concept_id,
        "vocabulary": ["replacement period: the stated time window for requesting a replacement"],
        "uncertainties": ["The source does not specify why the duration was chosen or how requests are processed."],
        "near_concept_distinctions": ["A replacement request is not a promise of a refund or repair."],
    })
    integrate = _call(conn, "teaching.lifecycle.integrate", {
        "concept_id": concept_id,
        "scope_of_application": "Answer battery replacement timing questions about this synthetic policy version.",
        "contradiction_classification": "compatible_scope_difference" if document["version"] == 2 else "none_identified",
        "unresolved_questions": ["Which other eligibility conditions would apply to an individual request?"],
        "correction_path": "Review a newer attributed policy through a correction descendant; do not overwrite the parent.",
        "integration_confidence": "bounded",
    })
    days = document["replacement_days"]
    express = _call(conn, "teaching.lifecycle.express", {
        "concept_id": concept_id,
        "explanation": f"For an Aurora Tools battery, the replacement window lasts {days} days after purchase. That timing rule does not promise a refund or repair.",
        "distinct_examples": [f"A customer asking about an Aurora Tools battery forty-five days after purchase is {'inside' if days >= 45 else 'outside'} the {days}-day replacement window. This timing comparison does not establish other eligibility."],
        "analogies": ["The time window is like an application deadline: being on time is different from meeting every other condition."],
        "questions": ["Is this a battery replacement request, or a different product or kind of service?"],
        "comparisons": ["Replacement timing concerns a deadline; refund eligibility concerns a different kind of entitlement."],
        "conversational_participation": f"You have a {days}-day window to request battery replacement under this policy. I would check separate conditions before promising a particular outcome.",
        "correction_response": "If a reviewed newer policy changes the deadline, I would use the approved correction and preserve this version as history.",
        "source_alignment": True,
    })
    for result in (acquire, integrate, express):
        if result.get("stage_complete") is not True:
            raise RuntimeError(f"Synthetic teaching stage did not complete: {result['status']}")
    return {"acquire": acquire["snapshot"], "integrate": integrate["snapshot"], "express": express["snapshot"]}


def _answer(conn: sqlite3.Connection) -> dict[str, Any]:
    intent = {"intent": "direct_conversation", "dialogue_acts": ["question"]}
    packet = _call(conn, "comprehension.turn.packet", {"prompt": QUESTION, "intent_decision": intent})
    seed = packet["knowledge_response_seed"]
    answer = ""
    if seed:
        realization = realize_native_language(conn, {
            "prompt": QUESTION, "content_seed": seed, "intent_decision": intent,
            "comprehension_context": packet,
            "visible_speech_seed": {"selected_source_id": "approved_comprehension", "selected_source_class": "approved_knowledge"},
            "selected_route": "answer_now",
        }, record_run=False)
        answer = realization["candidate_text"]
    items = packet["knowledge_context"].get("answer_eligible_items") or []
    return {
        "question": QUESTION, "text": answer,
        "status": "approved_knowledge_answer" if answer else "no_active_approved_answer",
        "active_concept_ids": [item["id"] for item in items],
        "source_refs": packet["knowledge_response_basis"].get("source_refs") or [],
        "basis": packet["knowledge_response_basis"],
        "claim_evidence": packet.get("claim_evidence_packet") or {},
        "understanding_state": packet["understanding_state"],
    }


def _history(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = [dict(row) for row in conn.execute(
        "SELECT id, central_claim, state, retention_state, chat_use_permission, "
        "parent_concept_id, root_concept_id, superseded_by_concept_id, source_refs, payload_json "
        "FROM selene_comprehension_concepts ORDER BY id"
    )]
    for row in rows:
        row["source_refs"] = json.loads(row["source_refs"])
        row["correction_reason"] = json.loads(row.pop("payload_json")).get("correction_lineage", {}).get("reason_for_review", "")
    return rows


def _run(conn: sqlite3.Connection) -> dict[str, Any]:
    """Private orchestrator; public entry always provides fresh disposable state."""
    documents = [_document(30, 1), _document(60, 2)]
    v1, v2 = documents
    frames: list[dict[str, Any]] = []
    receipts: dict[str, Any] = {}

    def capture(key: str, title: str, doc: dict[str, Any], teaching=None, approval=None):
        frames.append({
            "key": key, "title": title, "document": doc,
            "teaching": teaching or {}, "approval": approval or {},
            "answer": _answer(conn), "history": _history(conn),
            "lineage": receipts.get("final_lineage") or receipts.get("correction") or receipts.get("v1_lineage") or {},
        })

    material = _material(v1)
    proposed = _call(conn, "comprehension.concepts.propose", {
        **material, "concept_key": "demo_aurora_battery_replacement",
        "title": "Aurora Tools battery replacement period", "domain": "synthetic.company_policy",
        "source_refs": [v1["source_ref"]],
        "source_metadata": {"synthetic": True, "document_sha256": v1["sha256"]},
        "knowledge_class": "reviewed_general_knowledge_candidate",
        "freshness_class": "durable_source_bounded",
    })["item"]
    capture("source_v1", "1 · A source is not yet usable knowledge", v1)
    taught1 = _teach(conn, proposed["id"], v1)
    capture("review_v1", "2 · Acquire → Integrate → Express, then review", v1, taught1)
    approved1 = _call(conn, "teaching.lifecycle.approve", {
        "concept_id": proposed["id"], "aleks_approved": True, "approval_actor": "Aleks",
    })
    receipts["v1_approval"] = approved1["snapshot"]
    receipts["v1_lineage"] = approved1["decision"]["lineage_receipt"]
    capture("approved_v1", "3 · Approved knowledge answers: 30 days", v1, taught1, approved1["snapshot"])

    revised = _material(v2)
    correction = _call(conn, "comprehension.concepts.decide", {
        "concept_id": proposed["id"], "action": "reopen_for_revision",
        "correction_reason": "Synthetic policy v2 changes the battery replacement window from 30 days to 60 days.",
        "revised_material": revised["material"],
        **{f"revised_{key}": revised[key] for key in ("principles", "relationships", "examples", "counterexamples", "limits", "source_roles", "instructional_why")},
        "revision_source_refs": [v2["source_ref"]],
    })
    receipts["correction"] = correction["lineage_receipt"]
    child = correction["item"]
    capture("correction_open", "4 · Source changes: old answer is held, not overwritten", v2)
    taught2 = _teach(conn, child["id"], v2)
    capture("review_v2", "5 · The correction must earn its own review", v2, taught2)
    approved2 = _call(conn, "teaching.lifecycle.approve", {
        "concept_id": child["id"], "aleks_approved": True, "approval_actor": "Aleks",
    })
    receipts["v2_approval"] = approved2["snapshot"]
    receipts["final_lineage"] = approved2["decision"]["lineage_receipt"]
    capture("approved_v2", "6 · Approved correction answers: 60 days, with ancestry", v2, taught2, approved2["snapshot"])

    isolated_counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                       for table in ("selene_memory_candidates", "core_memory_candidates", "speech_memory_candidates",
                                     "evidence_items", "anchors", "continuity_candidates", "b_corpus_messages",
                                     "voice_corpus_messages", "selene_chat_messages", "selene_dream_reflections")}
    if any(isolated_counts.values()):
        raise RuntimeError("Demo unexpectedly created personal/evidence/continuity state")
    return {
        "scenario": "Aurora Tools · reviewed battery replacement policy",
        "schema_version": 1, "documents": documents, "frames": frames, "receipts": receipts,
        "state_boundary": {"synthetic_only": True, "resident_state_accessed": False,
                           "private_corpus_accessed": False, "personal_memory_counts": isolated_counts},
        "disclosures": [
            "Prepared original-language evidence is evaluated by the real teaching machinery; this is not spontaneous policy discovery.",
            "Checks establish structural learning-evidence sufficiency and source alignment confirmation, not automatic semantic truth.",
            "The runner simulates explicit Aleks approval in disposable state; it does not change the production approval actor or permissions.",
            "Document-version-bounded synthetic knowledge is not a claim that a real company policy remains current forever.",
            "Answers use the real approved-comprehension and NLO pathway, not resident Chat activation or a general-purpose model benchmark.",
        ],
    }


def _stable(value: Any) -> Any:
    """Omit wall-clock receipt metadata so fresh runs have identical output."""
    if isinstance(value, dict):
        return {key: _stable(item) for key, item in value.items()
                if key not in {"created_at", "updated_at", "evaluated_at", "approved_at", "timestamp"}}
    if isinstance(value, list):
        return [_stable(item) for item in value]
    return value


def run_knowledge_reliability_demo() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="selene-knowledge-demo-") as directory:
        conn = connect(Path(directory) / "synthetic.sqlite3")
        try:
            init_db(conn)
            result = _run(conn)
        finally:
            conn.close()
    result["state_boundary"]["temporary_database_deleted"] = True
    return _stable(result)
