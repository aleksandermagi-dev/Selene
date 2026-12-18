"""Explicit classroom sessions over Chat, Comprehension, teaching and Study.

Working lesson cards are not a second retained-knowledge store. Only the
existing reviewed concept lifecycle can make a principle available elsewhere.
"""
from __future__ import annotations

import json
import re
import sqlite3
from hashlib import sha256
from typing import Any

from .chat_intent import classify_chat_intent
from .comprehension_integration import (
    apply_conversational_principle, propose_comprehension_concept, decide_comprehension_concept,
    CONVERSATIONAL_PRACTICE_ACTIONS,
    interpret_working_teaching_statement, revise_pending_comprehension_concept,
)
from .education_expression_law import review_education_expression
from .focused_questioning import build_focused_question_decision
from .input_detangler import detangle_user_input
from .intelligence_os import validate_taught_choice_model, CAUSAL_CHOICE_FIELDS
from .meaning_router import split_unquoted_text
from .native_language_organ import realize_native_language
from .exploratory_reasoning import build_taught_inquiry_operation
from .registry import truncate
from .speaker_envelope import build_speaker_envelope, speaker_attribution
from .study_workspace import start_study_session, get_study_session, answer_study_question
from .teaching_lifecycle import (
    acquire_teaching_item, approve_teaching_lifecycle, express_teaching_item,
    get_teaching_lifecycle, integrate_teaching_item, invalidate_pending_teaching_item,
)

SOURCE_MODE = "selene_classroom_teaching"
CLASSIFICATIONS = {"unclear", "context", "conceptual", "knowledge", "judgment", "engineering", "ordinary_variation"}
LESSON_FIELDS = ("principle", "why", "scope", "limit", "example", "counterexample", "when_purpose", "preferred_action")
GUARDS = {"memory_write_active": False, "identity_change": False,
          "personality_change": False, "governance_change": False,
          "authority_change": False, "training_allowed": False,
          "autonomous_action_allowed": False}


def classroom_status(conn: sqlite3.Connection, payload=None) -> dict[str, Any]:
    items = [dict(row) for row in conn.execute(
        "SELECT id,title,status,classification,concept_id,updated_at FROM selene_classroom_sessions ORDER BY id DESC LIMIT 100"
    )]
    return {"status": "classroom_ready", "items": items,
            "supported_practice": "conversational_purpose", "writes_state": False, **GUARDS}


def classroom_detail(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    row = _row(conn, payload)
    item = dict(row)
    item["lesson"] = json.loads(item.pop("lesson_json"))
    item["lesson_fingerprint"] = _lesson_fingerprint(item["lesson"])
    item["evidence"] = json.loads(item.pop("evidence_json"))
    item.pop("turn_action")
    messages = []
    for raw in conn.execute(
        "SELECT id,role,content,payload_json FROM selene_chat_messages WHERE session_id=? ORDER BY id", (row["chat_session_id"],)
    ):
        message = dict(raw)
        trace = json.loads(message.pop("payload_json"))
        message["classroom"] = trace.get("classroom_handoff") or {}
        messages.append(message)
    lifecycle = (get_teaching_lifecycle(conn, {"concept_id": row["concept_id"]})
        if row["concept_id"] and conn.execute("SELECT 1 FROM selene_teaching_lifecycles WHERE concept_id=?", (row["concept_id"],)).fetchone() else None)
    link = conn.execute("SELECT * FROM selene_classroom_study_links WHERE classroom_id=?", (row["id"],)).fetchone()
    origin = None
    if link:
        question = conn.execute("SELECT status FROM selene_study_questions WHERE id=?", (link["question_id"],)).fetchone()
        origin = {**json.loads(link["source_snapshot_json"]), "question_status": question["status"],
            "returned_answer_message_id": link["returned_answer_message_id"], "teaching_candidate_id": link["teaching_candidate_id"]}
    chat_link = conn.execute("SELECT source_snapshot_json FROM selene_classroom_chat_links WHERE classroom_id=?", (row["id"],)).fetchone()
    return {"status": "classroom_session_ready", "item": item, "messages": messages,
            "chat_origin": json.loads(chat_link[0]) if chat_link else None,
            "lifecycle": lifecycle, "study_origin": origin, "writes_state": False, **GUARDS}


def start_classroom_from_study(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    question = conn.execute("SELECT * FROM selene_study_questions WHERE id=?", (int(payload.get("question_id") or 0),)).fetchone()
    if not question or question["status"] != "open":
        raise ValueError("Choose an open Study question; resolved ancestors remain history")
    existing = conn.execute("SELECT * FROM selene_classroom_study_links WHERE question_id=?", (question["id"],)).fetchone()
    if existing:
        if existing["question_fingerprint"] != _study_question_fingerprint(question):
            raise ValueError("The source question changed; reopen it through its existing Study lineage")
        return classroom_detail(conn, {"classroom_id": existing["classroom_id"]})
    session = get_study_session(conn, {"session_id": question["session_id"]})
    source = session["item"]
    ponderings = [{key: thread.get(key) for key in ("id", "current_fit", "missing_bridge", "source_refs", "state", "origin_kind", "origin_ref", "candidate_state")}
        for thread in session.get("pondering_threads", []) if thread.get("question_id") == question["id"]]
    snapshot = {"study_session_id": question["session_id"], "question_id": question["id"],
        "question_text": question["question_text"], "formation_state": question["formation_state"],
        "uncertainty_context": question["uncertainty_context"], "current_understanding": source.get("current_understanding") or "",
        "connections": source.get("connections") or [], "uncertainties": source.get("uncertainties") or [],
        "concept_ids": source.get("concept_ids") or [], "source_refs": [*source.get("source_refs", []),
            f"selene_study_session:{question['session_id']}", f"selene_study_question:{question['id']}",
            *[ref for thread in ponderings for ref in thread.get("source_refs") or []]],
        "approved_material_context": source.get("concepts") or [], "linked_ponderings": ponderings,
        "context_kind": "attributable_study_snapshot_not_new_learner_utterance"}
    created = start_classroom(conn, {**payload, "title": "Study: " + (question["question_text"] or "A question still finding its words")})
    cid = created["item"]["id"]
    conn.execute("INSERT INTO selene_classroom_study_links(classroom_id,question_id,question_fingerprint,source_snapshot_json) VALUES(?,?,?,?)",
        (cid, question["id"], _study_question_fingerprint(question), json.dumps(snapshot)))
    _event(conn, cid, "study_question_selected", {"question_id": question["id"], "source_refs": snapshot["source_refs"]})
    return _changed(conn, cid)


def return_classroom_answer_to_study(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    row = _row(conn, payload)
    if row["status"] != "active":
        raise ValueError("Resume this classroom before returning an answer")
    link = conn.execute("SELECT * FROM selene_classroom_study_links WHERE classroom_id=?", (row["id"],)).fetchone()
    message = conn.execute("SELECT * FROM selene_chat_messages WHERE id=? AND session_id=? AND role='user'", (int(payload.get("message_id") or 0), row["chat_session_id"])).fetchone()
    if not link or not message:
        raise ValueError("Select an actual Aleks answer from the linked classroom")
    trace = json.loads(message["payload_json"])
    _teacher({"speaker_envelope": trace.get("speaker_envelope")})
    question = conn.execute("SELECT * FROM selene_study_questions WHERE id=?", (link["question_id"],)).fetchone()
    if _study_question_fingerprint(question) != link["question_fingerprint"]:
        raise ValueError("The Study question changed; do not overwrite its newer work")
    if question["status"] == "open":
        result = answer_study_question(conn, {"question_id": question["id"], "answer": message["content"]},
            classroom_source={"classroom_id": row["id"], "message_id": message["id"]})
        candidate_id = result["teaching_update_candidate"]["id"]
    else:
        candidate_id = question["teaching_candidate_id"]
        candidate = conn.execute("SELECT payload_json FROM selene_comprehension_concepts WHERE id=?", (candidate_id,)).fetchone()
        metadata = json.loads(candidate[0]).get("source_metadata", {}) if candidate else {}
        if metadata.get("classroom_source") != {"classroom_id": row["id"], "message_id": message["id"]}:
            raise ValueError("Study already received another answer; preserve it and use its correction lineage")
        if link["returned_answer_message_id"] == message["id"]:
            return classroom_detail(conn, {"classroom_id": row["id"]})
    conn.execute("UPDATE selene_classroom_study_links SET returned_answer_message_id=?,teaching_candidate_id=? WHERE classroom_id=?", (message["id"], candidate_id, row["id"]))
    _event(conn, row["id"], "answer_returned_to_study", {"question_id": question["id"], "answer_message_id": message["id"], "teaching_candidate_id": candidate_id, "durable_chat_use": False})
    return _changed(conn, row["id"])


def _study_question_fingerprint(question):
    return sha256(json.dumps({key: question[key] for key in ("id", "session_id", "concept_id", "question_text", "formation_state", "uncertainty_context", "root_question_id", "parent_question_id")}, sort_keys=True).encode("utf-8")).hexdigest()


def _study_context_packets(conn, classroom_id):
    link = conn.execute("SELECT source_snapshot_json FROM selene_classroom_study_links WHERE classroom_id=?", (classroom_id,)).fetchone()
    if not link:
        return []
    source = json.loads(link[0])
    content = "\n".join([
        "Original Study question: " + _text(source["question_text"], 1200),
        "Visible working understanding, not a new established fact: " + _text(source["current_understanding"], 1200),
        "Recorded uncertainty: " + _text(source["uncertainty_context"], 1200),
        *["Approved source concept: " + _text(item.get("central_claim"), 600) for item in source.get("approved_material_context", [])[:4]],
    ])
    packets = [{"source_ref": f"selene_study_question:{source['question_id']}", "title": "Selected Study context",
        "content": content, "locator": f"selene_study_session:{source['study_session_id']}",
        "source_kind": "working_study_context", "confidence": "working_context_not_established_fact", "source_refs": source["source_refs"]}]
    for thread in source.get("linked_ponderings", []):
        packets.append({"source_ref": f"selene_study_pondering_thread:{thread['id']}", "title": "Provisional Study reflection",
            "content": "Provisional reflection, not evidence or established fact: " + _text(thread.get("current_fit"), 1200)
                + "\nMissing bridge: " + _text(thread.get("missing_bridge"), 600),
            "locator": "selected Study thread", "source_kind": "provisional_study_reflection", "confidence": "provisional_reflection_not_evidence", "source_refs": thread.get("source_refs") or []})
    return packets


def classroom_study_context_packets(conn, chat_session_id):
    row = conn.execute("SELECT id FROM selene_classroom_sessions WHERE chat_session_id=?", (chat_session_id,)).fetchone()
    if not row:
        return []
    packets = _study_context_packets(conn, row["id"])
    selected = conn.execute("SELECT source_snapshot_json FROM selene_classroom_chat_links WHERE classroom_id=?", (row["id"],)).fetchone()
    if selected:
        source = json.loads(selected[0])
        packets.append({"source_ref": f"classroom_chat_selection:{row['id']}",
            "content": "\n".join(f"{x['role']}: {x['content']}" for x in source["messages"]),
            "source_refs": source["source_refs"], "source_type": "selected_chat_working_context",
            "confidence": "attributed_working_context_not_general_truth"})
    return packets


def start_classroom(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    title = _text(payload.get("title"), 240)
    if not title:
        raise ValueError("Give this classroom conversation a topic")
    chat_id = conn.execute(
        "INSERT INTO selene_chat_sessions(title,status,source_mode) VALUES(?, 'selene_chat_active_supervised',?)",
        (title, SOURCE_MODE),
    ).lastrowid
    classroom_id = conn.execute(
        "INSERT INTO selene_classroom_sessions(title,chat_session_id) VALUES(?,?)", (title, chat_id)
    ).lastrowid
    _event(conn, classroom_id, "session_started", {"speaker": "Aleks", "title": title})
    return _changed(conn, classroom_id)


def update_classroom(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    row = _row(conn, payload)
    adoption = None
    if payload.get("interpretation_message_id"):
        lesson, adoption = _resolve_working_interpretation(conn, row, payload)
        payload = {**payload, "lesson": lesson}
    state = str(payload.get("session_state") or row["status"])
    if state not in {"active", "paused", "completed"}:
        raise ValueError("Choose active, paused or completed")
    classification = str(payload.get("classification") or row["classification"])
    if classification not in CLASSIFICATIONS:
        raise ValueError("Unsupported correction classification")
    lesson = json.loads(row["lesson_json"])
    evidence = json.loads(row["evidence_json"])
    if "lesson" in payload:
        if not isinstance(payload["lesson"], dict):
            raise ValueError("A lesson card must be an object")
        lesson = _lesson_card(payload["lesson"])
        if lesson["when_purpose"] and lesson["when_purpose"] not in {"exploration", "evaluation", "clarification"}:
            raise ValueError("This version supports exploration, evaluation or clarification")
        if lesson["preferred_action"] and lesson["preferred_action"] not in {"explore", "evaluate", "clarify"}:
            raise ValueError("Choose explore, evaluate or clarify")
        _law(lesson)
        if lesson != json.loads(row["lesson_json"]):
            if row["concept_id"]:
                reason = _text(payload.get("revision_reason"), 1200)
                if len(reason) < 12:
                    raise ValueError("Explain why the pending lesson is changing before invalidating its review")
                revise_pending_comprehension_concept(conn, row["concept_id"], {"material": lesson["principle"],
                    "reason": reason, "principles": [lesson["principle"]], "relationships": [lesson["why"]], "limits": [lesson["limit"]],
                    "instructional_why": {"why_kind": "purpose", "explanatory_relationship": lesson["why"], "why_it_matters": lesson["why"],
                        "scope": lesson["scope"], "failure_or_exception_condition": lesson["limit"],
                        "unresolved_uncertainty": "Fit in unexamined situations remains open."},
                    "examples": [lesson["example"]], "counterexamples": [lesson["counterexample"]],
                    "source_metadata": {"classroom_practice": lesson},
                    "source_refs": adoption["source_refs"] if adoption else []})
                invalidate_pending_teaching_item(conn, row["concept_id"], reason)
                conn.execute("UPDATE selene_classroom_sessions SET practice_enabled=0 WHERE id=?", (row["id"],))
            evidence = {"questions": evidence.get("questions") or []}
    conn.execute(
        "UPDATE selene_classroom_sessions SET status=?,classification=?,lesson_json=?,evidence_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
        (state, classification, json.dumps(lesson), json.dumps(evidence), row["id"]),
    )
    _event(conn, row["id"], "session_updated", {"classification": classification, "state": state, "lesson": lesson})
    if adoption:
        _event(conn, row["id"], "working_interpretation_adopted", {**adoption, "lesson_fingerprint": _lesson_fingerprint(lesson)})
    return _changed(conn, row["id"])


def _pending_lesson_question(conn, row, lesson):
    last = conn.execute(
        """SELECT payload_json FROM selene_chat_messages
        WHERE session_id=? AND role='selene'
          AND COALESCE(json_extract(payload_json, '$.classroom_handoff.kind'), '') <> 'lesson_interruption'
          AND (COALESCE(json_extract(payload_json, '$.self_state.used'), 0) = 0
            OR COALESCE(json_extract(payload_json, '$.classroom_handoff.kind'), '') <> '')
        ORDER BY id DESC LIMIT 1""",
        (row["chat_session_id"],),
    ).fetchone()
    handoff = (json.loads(last["payload_json"]).get("classroom_handoff") or {}) if last else {}
    if (handoff.get("question_context") or {}).get("kind") == "lesson_field" and (
        handoff.get("artifact_provenance") or {}
    ).get("lesson_fingerprint") == _lesson_fingerprint(lesson):
        return handoff
    return {}


def _lesson_reply(text, intent):
    # A mixed turn can volunteer a distinct answer without binding its check-in.
    for part in split_unquoted_text(text, r"[.!?;]\s+"):
        explicit = re.fullmatch(r"\s*(?:my answer is|the answer is|my answer\s*:)\s+(.+)", part, flags=re.I)
        if explicit:
            return explicit[1], ""
    plain = text.casefold().replace("’", "'").strip(" .!?")
    acts = set(intent.get("dialogue_acts") or [])
    if "topic_shift" in acts:
        return "", ""
    if re.fullmatch(r"(?:no|later|pause|not (?:right )?now|not yet|pass)", plain) or re.search(
        r"\b(?:give me|i need|can we (?:take|have)) (?:a |another )?(?:second|minute|moment|break)\b|"
        r"^i (?:don't know|(?:am|'m) not sure)\b|^i(?: am|'m) not (?:quite |yet )?(?:sure|ready)\b",
        plain,
    ):
        return "", "pause"
    if acts.intersection({"question", "request"}) and not intent["self_state_requested"]:
        return "", "clarify"
    if intent.get("social_turn") and re.fullmatch(
        r"(?:okay|ok|yes|right|sure|thanks|thank you|got it|sounds good)(?:[ ,]+(?:thanks|selene))?",
        plain,
    ):
        return "", "pause"
    return ("" if intent["self_state_requested"] else text), ""


def send_classroom_turn(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    envelope = _teacher(payload)
    row = _row(conn, payload)
    if row["status"] != "active":
        raise ValueError("Resume the classroom before continuing")
    action = str(payload.get("action") or "discuss")
    if action not in {"discuss", "reflect", "apply", "clarify_application", "defer_application"}:
        raise ValueError("Unsupported classroom action")
    text = str(payload.get("text") or "").strip()[:2400]
    if not text:
        raise ValueError("A message or application situation is required")
    pending = json.loads(row["evidence_json"]).get("pending_application") or {}
    stored_action = action
    if action == "discuss":
        interpreted = detangle_user_input(text).get("interpreted_text") or text
        intent = classify_chat_intent(interpreted)
        lesson = json.loads(row["lesson_json"])
        question = {} if row["concept_id"] else _pending_lesson_question(conn, row, lesson)
        field = question.get("missing_field")
        if field in LESSON_FIELDS and not lesson.get(field):
            answer, interruption = _lesson_reply(text, intent)
            choice_fields = {"when_purpose", "preferred_action"}
            options = {"exploration", "evaluation", "clarification", "explore", "evaluate", "clarify"}
            if answer and (field not in choice_fields or answer in options):
                lesson[field] = answer
                update_classroom(conn, {**payload, "lesson": lesson})
                row = _row(conn, payload)
                action = "reflect"
                stored_action = "reflect_with_check_in" if intent["self_state_requested"] else action
            elif interruption:
                stored_action = f"lesson_interruption:{interruption}"
        if stored_action == "discuss" and intent["self_state_requested"]:
            stored_action = "check_in"
    if action in {"clarify_application", "defer_application"}:
        if (not pending or int(payload.get("question_message_id") or 0) != pending.get("question_message_id")
                or pending.get("lesson_fingerprint") != _lesson_fingerprint(json.loads(row["lesson_json"]))):
            raise ValueError("Open the current application question before answering it")
        if action == "clarify_application":
            field = pending.get("missing_field") or "purpose"
            value = str(payload.get("clarification_value") or payload.get("clarification_purpose") or "")
            allowed = {**CAUSAL_CHOICE_FIELDS, "relation_interpretation": {"causal", "association"}}
            if field in allowed and value not in allowed[field]:
                raise ValueError("Choose the missing distinction for this example; uncertainty may remain open")
            if field not in {*allowed, "relational_basis"}:
                raise ValueError("Revisit the causal model to resolve competing reasons or scope")
            stored_action = f"clarify_application:{field}:{value if field in allowed else ''}"
    # Internal context is bound to the stored classroom, never supplied as an
    # arbitrary response seed to the public Chat route.
    conn.execute("UPDATE selene_classroom_sessions SET turn_action=? WHERE id=?", (stored_action, row["id"]))
    conn.commit()
    from .selene_chat import send_selene_chat
    try:
        result = send_selene_chat(conn, {"session_id": row["chat_session_id"], "text": text,
                                         "speaker_envelope": envelope})
    finally:
        conn.execute("UPDATE selene_classroom_sessions SET turn_action='discuss' WHERE id=?", (row["id"],))
        conn.commit()
    handoff = result.get("classroom_handoff") or {}
    evidence = json.loads(row["evidence_json"])
    if handoff.get("kind") == "reconstruction":
        evidence["reconstruction"] = {"text": result["candidate_text"], "message_id": result["assistant_message_id"]}
    elif handoff.get("kind") == "application":
        evidence.pop("pending_application", None)
        evidence["application" if handoff.get("decision", {}).get("applies") else "counterapplication"] = {"text": result["candidate_text"], "scenario": text,
                                    "message_id": result["assistant_message_id"], "decision": handoff.get("decision")}
        if handoff.get("clarification"):
            evidence_key = "application" if handoff["decision"].get("applies") else "counterapplication"
            evidence[evidence_key].update(scenario=handoff["decision"]["scenario"], clarification=handoff["clarification"])
    elif handoff.get("kind") == "question":
        evidence.setdefault("questions", []).append(handoff["question"])
        if handoff.get("question_context", {}).get("kind") in {"application_purpose", "application_gap"}:
            evidence["pending_application"] = {**handoff["question_context"], "state": "open",
                "question_message_id": result["assistant_message_id"],
                "lesson_fingerprint": _lesson_fingerprint(json.loads(row["lesson_json"]))}
    elif handoff.get("kind") == "deferred_application":
        evidence["pending_application"]["state"] = "deferred"
    if action == "apply" and handoff.get("kind") != "question":
        evidence.pop("pending_application", None)
    conn.execute("UPDATE selene_classroom_sessions SET evidence_json=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                 (json.dumps(evidence), row["id"]))
    _event(conn, row["id"], "classroom_turn", {"action": action, "learner_evidence": handoff})
    return _changed(conn, row["id"])


def classroom_handoff(conn: sqlite3.Connection, chat_session_id: int, prompt: str, *, teacher_text: str | None = None) -> dict[str, Any]:
    result = _build_classroom_handoff(conn, chat_session_id, prompt, teacher_text=teacher_text)
    if result:
        row = conn.execute("SELECT lesson_json,turn_action FROM selene_classroom_sessions WHERE chat_session_id=?", (chat_session_id,)).fetchone()
        lesson = json.loads(row["lesson_json"])
        if row["turn_action"] == "reflect_with_check_in":
            result["include_check_in"] = True
        result["artifact_provenance"] = {"producer": "existing_comprehension_question_and_reasoning_owners",
            "kind": result["kind"], "lesson_fingerprint": _lesson_fingerprint(lesson),
            "scaffolding_is_learner_evidence": False}
    return result


def _build_classroom_handoff(conn: sqlite3.Connection, chat_session_id: int, prompt: str, *, teacher_text: str | None = None) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM selene_classroom_sessions WHERE chat_session_id=?", (chat_session_id,)).fetchone()
    if not row or row["turn_action"] == "check_in":
        return {}
    lesson = json.loads(row["lesson_json"])
    source_refs = [f"selene_classroom:{row['id']}", "speaker:Aleks"]
    if row["turn_action"].startswith("lesson_interruption:"):
        question = _pending_lesson_question(conn, row, lesson).get("question_context") or {}
        if row["turn_action"] == "lesson_interruption:pause":
            reply = "Of course. We can leave this question open and come back when you’re ready."
        elif re.search(r"\bexample\b", (teacher_text or prompt).lower()) and lesson.get("example"):
            reply = f"An example from our working notes is: {lesson['example']}"
        elif question:
            detail = question["missing_detail"]
            if detail == "the distinction we are working on" and re.search(r"\bexample\b", (teacher_text or prompt).lower()):
                reply = "For example, a due date tells us when work is expected, while a completion date tells us when it finished. What two things are we trying to tell apart here?"
            else:
                reply = f"We're looking for {detail}. {question['why_it_matters']}"
        else:
            reply = "We can keep that open while we clarify the question."
        return {"kind": "lesson_interruption", "response_seed": reply, "source_refs": source_refs}
    if row["turn_action"] == "discuss":
        interpretation = interpret_working_teaching_statement(teacher_text or prompt, causal_model=lesson.get("causal_model"))
        if interpretation.get("status") in {"working_relationship_proposed", "working_relationship_needs_clarification"}:
            language = realize_native_language(conn, {"prompt": prompt, "source_refs": source_refs,
                "semantic_propositions": interpretation["semantic_propositions"]}, record_run=False) if interpretation["semantic_propositions"] else {}
            return {"kind": "working_interpretation", "response_seed": language.get("candidate_text") or interpretation.get("question") or "This proposed relationship remains open for review.",
                "decision": interpretation, "source_refs": source_refs}
        link = conn.execute("SELECT question_id FROM selene_classroom_study_links WHERE classroom_id=?", (row["id"],)).fetchone()
        if not link:
            return {}
        source_refs.append(f"selene_study_question:{link['question_id']}")
        interpretation = interpret_working_teaching_statement(teacher_text or prompt)
        language = realize_native_language(conn, {"prompt": prompt, "source_refs": source_refs,
            "semantic_propositions": interpretation["semantic_propositions"]}, record_run=False)
        return {"kind": "study_discussion", "response_seed": language["candidate_text"],
            "decision": interpretation, "source_refs": source_refs}
    pending = json.loads(row["evidence_json"]).get("pending_application") or {}
    if row["turn_action"] == "defer_application" and pending:
        language = realize_native_language(conn, {"prompt": prompt, "source_refs": source_refs,
            "semantic_propositions": [{"id": "open_example", "subject": "this example", "predicate": "remain", "object": "open for later with its missing distinction unresolved"}]}, record_run=False)
        return {"kind": "deferred_application", "response_seed": language["candidate_text"], "source_refs": source_refs}
    missing = [key for key in LESSON_FIELDS if not lesson.get(key)]
    if missing:
        field = missing[0]
        meanings = {"principle": "the distinction we are working on", "why": "why that distinction matters",
                    "scope": "when the distinction applies", "limit": "when another response would fit",
                    "example": "a situation where it applies", "counterexample": "a nearby situation where it does not apply",
                    "when_purpose": "the conversational purpose this lesson addresses", "preferred_action": "the action that serves that purpose"}
        reasons = {"principle": "A named distinction gives the examples something specific to test.",
            "why": "The reason distinguishes a useful choice from merely repeating a preferred action.",
            "scope": "The context determines when this distinction should guide a response.",
            "limit": "A boundary prevents applying a useful distinction where another choice fits.",
            "example": "A concrete case lets us examine how the distinction changes a choice.",
            "counterexample": "A nearby contrast lets us examine where the distinction stops applying.",
            "when_purpose": "The represented purpose determines which situations this practice can address.",
            "preferred_action": "The represented action makes the proposed choice explicit and reviewable."}
        question = f"For {row['title']}, could you explain {meanings[field]}?"
        decision = build_focused_question_decision({"missing_detail": meanings[field], "question": question,
            "why_it_matters": reasons[field], "materially_changes_answer": True})
        known = [{"id": "question_reason", "subject": "the missing detail", "predicate": "matter", "object": "because " + reasons[field][0].lower() + reasons[field][1:]}]
        if lesson.get("principle"):
            known.insert(0, {"id": "working_distinction", "subject": "your working distinction", "predicate": "be", "object": "that " + lesson["principle"]})
        language = realize_native_language(conn, {"prompt": prompt, "source_refs": source_refs, "semantic_propositions": known}, record_run=False)
        return {"kind": "question", "response_seed": language["candidate_text"] + "\n\n" + decision["question"], "question": decision["question"],
                "question_context": {"kind": "lesson_field", "current_understanding": lesson.get("principle") or "No distinction has been supplied yet.",
                    "missing_detail": meanings[field], "why_it_matters": reasons[field], "source_refs": source_refs},
                "question_decision": decision, "missing_field": field, "source_refs": source_refs}
    if lesson.get("causal_model"):
        try:
            validate_taught_choice_model(lesson["causal_model"])
        except ValueError as exc:
            question = "Which goal and contrasting consequences should the working causal comparison represent?"
            decision = build_focused_question_decision({"missing_detail": str(exc), "question": question,
                "why_it_matters": "A partly shaped comparison can be discussed, but cannot yet justify a learned choice.", "materially_changes_answer": True})
            return {"kind": "question", "response_seed": decision["question"], "question": decision["question"],
                "question_decision": decision, "missing_field": "causal_model", "source_refs": source_refs}
    clarification = {}
    scenario = (teacher_text if teacher_text is not None else prompt) if row["turn_action"] == "apply" else ""
    clarified_purpose = ""
    clarified_context = dict(pending.get("clarified_context") or {}) if row["turn_action"].startswith("clarify_application:") else {}
    relation = dict(pending.get("relation") or {}) if clarified_context or row["turn_action"].startswith("clarify_application:") else {}
    if row["turn_action"].startswith("clarify_application:") and pending:
        source_refs = list(dict.fromkeys([*source_refs, *pending.get("source_refs", [])]))
        scenario = pending["scenario"]
        _, field, value = row["turn_action"].split(":", 2)
        if field in CAUSAL_CHOICE_FIELDS:
            clarified_context[field] = value
        elif field == "relational_basis":
            relation = build_taught_inquiry_operation(teacher_text or prompt, "explore").get("basis") or {}
        elif field == "relation_interpretation":
            relation["interpretation"] = value
        clarification = {"purpose": clarified_context.get("purpose") or "", "field": field, "reason": teacher_text if teacher_text is not None else prompt,
            "question_message_id": pending["question_message_id"],
            "scope": "this_application_only", "speaker": "Aleks"}
        source_refs += [f"selene_chat_message:{pending['question_message_id']}"]
    reconstruct = row["turn_action"] in {"reflect", "reflect_with_check_in"}
    result = apply_conversational_principle(lesson, scenario, reconstruction=reconstruct, clarified_purpose=clarified_purpose,
        clarified_context=clarified_context, relation=relation)
    if not result.get("semantic_propositions"):
        if result.get("status") == "domain_owner_required":
            language = realize_native_language(conn, {"prompt": prompt, "source_refs": source_refs,
                "semantic_propositions": [{"id": "domain_scope", "subject": "this conversational method", "predicate": "leave", "object": "the domain-specific conclusion and any real-world procedure with their existing evidence and action owners"}]}, record_run=False)
            return {"kind": "scope_hold", "response_seed": language["candidate_text"], "decision": result, "source_refs": source_refs}
        if lesson.get("causal_model"):
            field = result.get("missing_field") or "purpose"
            decision = build_focused_question_decision({"missing_detail": field, "question": result["question"],
                "why_it_matters": result["why_it_matters"], "materially_changes_answer": True})
            return {"kind": "question", "response_seed": decision["question"], "question": decision["question"],
                "question_decision": decision, "decision": result, "source_refs": source_refs, "clarification": clarification,
                "question_context": {"kind": "application_gap", "scenario": scenario, "missing_field": field,
                    "current_understanding": f"The working goal is {lesson['causal_model']['goal']}.",
                    "why_it_matters": result["why_it_matters"], "clarified_context": clarified_context, "relation": relation,
                    "source_refs": source_refs}}
        if row["turn_action"] == "apply" and result.get("purpose", {}).get("purpose") == "unspecified":
            return _application_question(conn, row, lesson, scenario, source_refs)
        return {"kind": "question", "response_seed": result["question"], "question": result["question"],
                "decision": result, "source_refs": source_refs}
    if clarification:
        result["semantic_propositions"].insert(1, {"id": "clarification_basis", "subject": "your explanation for this example",
            "predicate": "be", "object": "that " + clarification["reason"]})
    realization = realize_native_language(conn, {"prompt": prompt, "semantic_propositions": result["semantic_propositions"],
        "source_refs": source_refs, "intent_decision": {"intent": "reasoning", "answer_shape": "best_current_answer"}}, record_run=False)
    return {"kind": "reconstruction" if reconstruct else "application",
            "response_seed": realization["candidate_text"], "decision": result, "source_refs": source_refs,
            "clarification": clarification,
            "structural_interpretation_only": True, "universal_understanding_claimed": False}


def _application_question(conn, row, lesson, scenario, source_refs):
    """Expose a represented decision gap without guessing the teacher's intent."""
    action_meaning = CONVERSATIONAL_PRACTICE_ACTIONS[lesson["preferred_action"]]
    understanding = f"The working lesson concerns {lesson['when_purpose']}; the proposed action is to {action_meaning}."
    why = "The purpose changes whether this lesson fits or a different conversational action is needed."
    question = f"For the example {_text(scenario, 220)!r} in {row['title']}, are we developing possibilities, examining evidence, or clarifying a distinction?"
    decision = build_focused_question_decision({"missing_detail": "the purpose of this particular example",
        "question": question, "why_it_matters": why, "materially_changes_answer": True})
    context = {"kind": "application_purpose", "scenario": scenario, "current_understanding": understanding,
        "missing_detail": decision["missing_detail"], "why_it_matters": why,
        "alternatives": ["exploration", "evaluation", "clarification"], "source_refs": source_refs}
    language = realize_native_language(conn, {"prompt": scenario, "source_refs": source_refs,
        "semantic_propositions": [
            {"id": "known_relation", "subject": "the working lesson", "predicate": "connect", "object": f"{lesson['when_purpose']} with choosing to {action_meaning}"},
            {"id": "missing_purpose", "subject": "the purpose of this example", "predicate": "be", "object": "still unspecified"},
            {"id": "question_reason", "subject": "that distinction", "predicate": "determine", "object": "whether this lesson fits or another conversational action is needed"},
        ]}, record_run=False)
    return {"kind": "question", "question": decision["question"], "question_decision": decision,
        "question_context": context, "response_seed": language["candidate_text"] + "\n\n" + decision["question"], "source_refs": source_refs}


def _lesson_fingerprint(lesson):
    return sha256(json.dumps(lesson, sort_keys=True).encode("utf-8")).hexdigest()


def _resolve_working_interpretation(conn, row, payload):
    """Adopt only a current, source-bound proposal through existing revision owners."""
    if row["status"] != "active" or "lesson" in payload:
        raise ValueError("Resume this classroom and keep unrelated card edits separately before adopting an interpretation")
    message = conn.execute("SELECT * FROM selene_chat_messages WHERE id=? AND session_id=? AND role='selene'",
        (int(payload["interpretation_message_id"]), row["chat_session_id"])).fetchone()
    if not message:
        raise ValueError("Choose an actual interpretation from this classroom")
    trace = json.loads(message["payload_json"]).get("classroom_handoff") or {}
    lesson = json.loads(row["lesson_json"])
    if trace.get("kind") != "working_interpretation" or (trace.get("artifact_provenance") or {}).get("lesson_fingerprint") != _lesson_fingerprint(lesson):
        raise ValueError("The interpretation is stale or belongs to a different lesson; discuss the current relationship again")
    source = conn.execute("SELECT * FROM selene_chat_messages WHERE session_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1",
        (row["chat_session_id"], message["id"])).fetchone()
    if not source:
        raise ValueError("The interpretation needs its actual teacher explanation")
    _teacher({"speaker_envelope": json.loads(source["payload_json"]).get("speaker_envelope")})
    interpreted = interpret_working_teaching_statement(source["content"], causal_model=lesson.get("causal_model"))
    proposal = interpreted.get("relationship_proposal")
    if not proposal or interpreted != trace.get("decision"):
        raise ValueError("The interpretation no longer matches its actual teacher explanation")
    network = lesson["causal_model"]["goal_relations"]
    goal = next(item for item in network["goals"] if item["id"] == proposal["goal_id"])
    if proposal["previous_link"] is None:
        goal["links"].append(proposal["proposed_link"])
    else:
        goal["links"][proposal["link_index"]] = proposal["proposed_link"]
    lesson["causal_model"] = validate_taught_choice_model(lesson["causal_model"])
    return lesson, {"source_refs": [f"selene_chat_message:{source['id']}", f"selene_chat_message:{message['id']}"],
        "teacher_message_id": source["id"], "interpretation_message_id": message["id"],
        "relationship_proposal": proposal, "retention_allowed": False}


def prepare_classroom_review(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    row = _row(conn, payload)
    if row["classification"] not in {"conceptual", "judgment", "knowledge"}:
        raise ValueError("Classify the teaching opportunity before durable review; engineering and ordinary variation are separate")
    lesson = json.loads(row["lesson_json"])
    validate_taught_choice_model(lesson.get("causal_model"))
    if any(not lesson.get(key) for key in LESSON_FIELDS):
        raise ValueError("The lesson needs its reason, scope, examples and limits before review")
    _law(lesson)
    evidence = json.loads(row["evidence_json"])
    reflection, application = evidence.get("reconstruction") or {}, evidence.get("application") or {}
    if not reflection or not application or not evidence.get("counterapplication"):
        raise ValueError("Reflect together, try a distinct applicable situation and examine a counterexample before review")
    if _text(application.get("scenario")).casefold() == lesson["example"].casefold():
        raise ValueError("Use a materially different application, not the original example")
    if payload.get("source_alignment") is not True:
        raise ValueError("Aleks must review source alignment; a generated explanation alone does not establish understanding")
    manifest = _verify_learner_evidence(conn, row, lesson, evidence)
    questions = [item["question"] for item in manifest["formed_questions"]]
    refs = [f"selene_classroom:{row['id']}", "speaker:Aleks"]
    for event in conn.execute("SELECT payload_json FROM selene_classroom_events WHERE classroom_id=? AND kind='working_interpretation_adopted'", (row["id"],)):
        adopted = json.loads(event[0])
        proposal = adopted["relationship_proposal"]
        goal = next((item for item in (lesson.get("causal_model", {}).get("goal_relations") or {}).get("goals", []) if item["id"] == proposal["goal_id"]), {})
        if proposal["proposed_link"] in goal.get("links", []):
            refs += adopted["source_refs"]
    selected_source = conn.execute("SELECT source_snapshot_json FROM selene_classroom_chat_links WHERE classroom_id=?", (row["id"],)).fetchone()
    if selected_source:
        refs += json.loads(selected_source[0])["source_refs"]
    if not row["concept_id"]:
        item = propose_comprehension_concept(conn, {
            "concept_key": f"classroom:{row['id']}", "title": row["title"], "domain": "communication.classroom_practice",
            "material": lesson["principle"], "principles": [lesson["principle"]], "relationships": [lesson["why"]],
            "examples": [lesson["example"]], "counterexamples": [lesson["counterexample"]], "limits": [lesson["limit"]],
            "source_refs": refs, "knowledge_class": "language_capability_guidance", "freshness_class": "source_bounded_requires_item_review",
            "teaching_source_type": "classroom_causal_teaching",
            "source_metadata": {"classroom_id": row["id"], "classroom_practice": lesson},
            "source_roles": [{"role": "source_statement", "content_fields": ["material", "principles", "relationships", "limits"], "source_refs": refs},
                             {"role": "example", "content_fields": ["examples", "counterexamples"], "source_refs": refs}],
            "instructional_why": {"why_kind": "purpose", "explanatory_relationship": lesson["why"], "why_it_matters": lesson["why"],
                "scope": lesson["scope"], "failure_or_exception_condition": lesson["limit"],
                "unresolved_uncertainty": "The lesson's fit in situations not yet examined remains open."},
        })["item"]
        conn.execute("UPDATE selene_classroom_sessions SET concept_id=? WHERE id=?", (item["id"], row["id"]))
        conn.commit()
        concept_id = item["id"]
    else:
        concept_id = row["concept_id"]
    acquire_teaching_item(conn, {"concept_id": concept_id, "vocabulary": ["purpose: the kind of help sought in this exchange"],
        "uncertainties": questions or ["Source boundary: " + lesson["limit"]], "near_concept_distinctions": [lesson["limit"]]})
    integrate_teaching_item(conn, {"concept_id": concept_id, "scope_of_application": lesson["scope"],
        "contradiction_classification": "none_identified", "integration_confidence": "bounded",
        "unresolved_questions": manifest["unresolved_questions"]})
    express_teaching_item(conn, {"concept_id": concept_id, "explanation": reflection["text"],
        "distinct_examples": [application["text"]], "analogies": [],
        "unobserved_forms": {"analogies": {"state": "not_observed", "reason": "No analogy was formed in the selected learner messages.", "source_refs": manifest["source_refs"]}},
        "learner_evidence_manifest": manifest,
        "questions": questions,
        "no_open_question_reason": "No question was formed in the recorded classroom turns; later uncertainty may reopen this lesson." if not questions else "",
        "comparisons": [evidence["counterapplication"]["text"]],
        "conversational_participation": application["text"], "limits": [lesson["limit"]], "counterexamples": [lesson["counterexample"]],
        "correction_response": evidence["counterapplication"]["text"],
        "source_alignment": True})
    _event(conn, row["id"], "review_prepared", {"concept_id": concept_id, "source_alignment_reviewed_by": "Aleks"})
    return _changed(conn, row["id"])


def approve_classroom(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    if payload.get("aleks_approved") is not True:
        raise ValueError("Retention requires explicit Aleks approval")
    row = _row(conn, payload)
    if not row["concept_id"]:
        raise ValueError("Prepare the existing teaching review first")
    evidence = json.loads(row["evidence_json"])
    manifest = _verify_learner_evidence(conn, row, json.loads(row["lesson_json"]), evidence)
    snapshot = get_teaching_lifecycle(conn, {"concept_id": row["concept_id"]})["item"].get("express") or {}
    if (snapshot.get("learner_evidence_manifest") != manifest or snapshot.get("explanation_in_original_language") != truncate(evidence["reconstruction"]["text"], 3000)
            or snapshot.get("distinct_examples") != [truncate(evidence["application"]["text"], 1200)] or snapshot.get("comparisons") != [truncate(evidence["counterapplication"]["text"], 1200)]):
        raise ValueError("The prepared review no longer matches its actual learner evidence")
    if snapshot.get("analogies") or snapshot.get("correction_response") != truncate(evidence["counterapplication"]["text"], 1800):
        raise ValueError("Classroom review cannot replace unobserved forms with invented learner evidence")
    concept = conn.execute("SELECT payload_json FROM selene_comprehension_concepts WHERE id=?", (row["concept_id"],)).fetchone()
    if json.loads(concept[0]).get("source_metadata", {}).get("classroom_practice") != json.loads(row["lesson_json"]):
        raise ValueError("The retained method differs from the reviewed classroom lesson")
    approve_teaching_lifecycle(conn, {"concept_id": row["concept_id"], "aleks_approved": payload.get("aleks_approved") is True, "approval_actor": "Aleks"})
    conn.execute("UPDATE selene_classroom_sessions SET practice_enabled=? WHERE id=?", (int(payload.get("use_in_chat") is True), row["id"]))
    _event(conn, row["id"], "retention_approved", {"concept_id": row["concept_id"], "actor": "Aleks", "use_in_chat": payload.get("use_in_chat") is True,
        "scope": "Aleks desktop conversation where the reviewed causal conditions fit"})
    return _changed(conn, row["id"])


def reopen_classroom(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    row = _row(conn, payload)
    adoption = None
    if payload.get("interpretation_message_id"):
        lesson, adoption = _resolve_working_interpretation(conn, row, payload)
        payload = {**payload, "lesson": lesson}
    reason = _text(payload.get("reason"), 1600)
    lesson = payload.get("lesson")
    if not row["concept_id"] or not reason or not isinstance(lesson, dict) or any(not lesson.get(key) for key in LESSON_FIELDS):
        raise ValueError("Reopening needs an existing reviewed lesson, a reason and a complete revised card")
    lesson = _lesson_card(lesson)
    _law(lesson)
    refs = [f"selene_classroom:{row['id']}:revision", "speaker:Aleks"]
    if adoption:
        refs += adoption["source_refs"]
    result = decide_comprehension_concept(conn, {"concept_id": row["concept_id"], "action": "reopen_for_revision",
        "correction_reason": reason, "revision_source_refs": refs, "revised_material": lesson["principle"],
        "revised_principles": [lesson["principle"]], "revised_relationships": [lesson["why"]],
        "revised_examples": [lesson["example"]], "revised_counterexamples": [lesson["counterexample"]], "revised_limits": [lesson["limit"]],
        "revised_instructional_why": {"why_kind": "purpose", "explanatory_relationship": lesson["why"], "why_it_matters": lesson["why"],
            "scope": lesson["scope"], "failure_or_exception_condition": lesson["limit"], "unresolved_uncertainty": "Revised scope still needs review."}})
    if result.get("created") is not True:
        raise ValueError("This lineage already has a revision or is not the active reviewed winner; continue the existing review")
    child = result["item"]
    # The correction owner creates ancestry; the existing proposal owner adds
    # the revised typed practice metadata while the descendant is inactive.
    propose_comprehension_concept(conn, {"concept_key": child["concept_key"], "title": child["title"], "material": lesson["principle"],
        "source_refs": child["source_refs"], "knowledge_class": "language_capability_guidance", "freshness_class": "source_bounded_requires_item_review",
        "source_metadata": {"classroom_id": row["id"], "classroom_practice": lesson}})
    conn.execute("UPDATE selene_classroom_sessions SET concept_id=?,lesson_json=?,evidence_json='{}',practice_enabled=0,study_session_id=NULL WHERE id=?",
                 (child["id"], json.dumps(lesson), row["id"]))
    _event(conn, row["id"], "lesson_reopened", {"parent_concept_id": row["concept_id"], "child_concept_id": child["id"], "reason": reason})
    if adoption:
        _event(conn, row["id"], "working_interpretation_adopted", {**adoption, "lesson_fingerprint": _lesson_fingerprint(lesson)})
    return _changed(conn, row["id"])


def continue_classroom_study(conn: sqlite3.Connection, payload: dict[str, Any]) -> dict[str, Any]:
    _teacher(payload)
    row = _row(conn, payload)
    result = start_study_session(conn, {"concept_ids": [row["concept_id"]] if row["concept_id"] else [],
        "title": row["title"], "focus": "Revisit the reason, limits and a new application of this reviewed distinction."})
    session_id = result["item"]["id"]
    conn.execute("UPDATE selene_classroom_sessions SET study_session_id=? WHERE id=?", (session_id, row["id"]))
    _event(conn, row["id"], "study_selected", {"study_session_id": session_id})
    return _changed(conn, row["id"])


def reviewed_classroom_practice(conn: sqlite3.Connection, prompt: str, speaker: dict[str, Any], *, hard_boundary=False, meaning_frame=None, include_question=False) -> dict[str, Any]:
    attribution = speaker_attribution(speaker)
    if (hard_boundary or attribution["speaker_key"] != "aleks" or attribution["diagnostic"]
        or attribution["channel"] != "desktop" or attribution["authentication_strength"] not in {
            "local_desktop_session", "os_authenticated_named_identity", "cryptographically_verified_authorship"}):
        return {}
    rows = conn.execute("""SELECT c.id,c.payload_json,c.source_refs FROM selene_comprehension_concepts c
        JOIN selene_teaching_lifecycles t ON t.concept_id=c.id
        JOIN selene_classroom_sessions s ON s.concept_id=c.id AND s.practice_enabled=1
        WHERE c.domain='communication.classroom_practice' AND c.state='approved_knowledge_resource'
          AND c.review_status='approved_for_knowledge_use' AND c.chat_use_permission='available_as_knowledge_resource'
          AND t.approval_status='approved_by_aleks' ORDER BY c.id DESC""")
    matches, questions = [], []
    for row in rows:
        lesson = json.loads(row["payload_json"]).get("source_metadata", {}).get("classroom_practice") or {}
        if not lesson.get("causal_model"):
            continue  # Historical structural receipts need a represented causal model.
        result = apply_conversational_principle(lesson, prompt, meaning_frame=meaning_frame)
        if not (result.get("operation") or {}).get("substantive_application"):
            field = result.get("missing_field")
            materiality = (result.get("choice") or {}).get("materiality") or {}
            if (include_question and field in materiality.get("material_fields", [])
                    and result["meaning"]["context"]["purpose"] == lesson["when_purpose"]
                    and build_taught_inquiry_operation(prompt, "explore").get("available")):
                decision = build_focused_question_decision({"missing_detail": field,
                    "question": result["question"], "why_it_matters": result["why_it_matters"],
                    "materially_changes_answer": True,
                    "already_available": result["meaning"]["context"].get(field) not in {None, "", "unspecified"}})
                if decision["question_required"]:
                    questions.append({"concept_id": row["id"], "kind": "material_question", "decision": result,
                        "question_decision": decision, "source_refs": json.loads(row["source_refs"]),
                        "text": result["why_it_matters"] + "\n\n" + decision["question"],
                        "resume_context": {"scenario": prompt, "missing_field": field,
                            "concept_id": row["id"], "lesson_fingerprint": _lesson_fingerprint(lesson),
                            "known_context": result["meaning"]["context"], "materiality": materiality,
                            "automatic_resumption_implemented": True,
                            "task_return_scope": "one_recorded_material_context_question_current_reviewed_source"}})
            continue
        matches.append((row, lesson, result))
    if not matches:
        return questions[0] if len(questions) == 1 else {}
    if len({result["chosen_action"] for _, _, result in matches}) != 1:
        return {}  # Conflicting reviewed choices require clarification, not recency wins.
    if matches:
        row, lesson, result = matches[0]
        language = realize_native_language(conn, {"prompt": prompt, "semantic_propositions": result["semantic_propositions"],
            "source_refs": json.loads(row["source_refs"]), "intent_decision": {"intent": "reasoning"}}, record_run=False)
        return {"concept_id": row["id"], "decision": result, "source_refs": json.loads(row["source_refs"]),
                "kind": "next_step", "text": language["candidate_text"], "why_it_matters": lesson["why"],
                "relevance": "material", "current_context_supported": True, "advances_current_task": True,
                "owner_id": "intelligence_os", "certainty": "conditional_reasoning_from_supplied_relationship",
                "supported_operations": ["direct_answer", "method", "hypothesis", "causal_explanation"],
                "operation_fields": {
                    "direct_answer": {"answer": language["candidate_text"], "basis": result["operation"]["basis"]},
                    "method": {"steps": [item["object"] for item in result["operation"]["semantic_propositions"]], "basis": result["operation"]["basis"], "limitations": [lesson["limit"]]},
                    "hypothesis": {"hypothesis": result["operation"]["semantic_propositions"][0]["object"], "basis": result["operation"]["basis"], "revision_conditions": [lesson["limit"]]},
                    "causal_explanation": {"conclusion": result["operation"]["semantic_propositions"][0]["object"], "mechanism_or_reason": result["choice"], "basis": result["operation"]["basis"]},
                }}
    return {}


def resume_reviewed_classroom_question(conn, session_id, text, speaker):
    """Continue a source-bound session question only while its reviewed owner is current."""
    try:
        _teacher({"speaker_envelope": speaker})
    except ValueError:
        return {}
    previous = conn.execute("SELECT id,payload_json FROM selene_chat_messages WHERE session_id=? AND role='selene' ORDER BY id DESC LIMIT 1", (session_id,)).fetchone()
    if not previous:
        return {}
    payload = json.loads(previous["payload_json"])
    task = payload.get("focused_task_state") or {}
    handoff = payload.get("assistant_question_handoff") or {}
    if handoff.get("clarification_basis") == "reviewed_consequence_comparison" and not task:
        task = {**handoff.get("resume_context", {}), "question_message_id": previous["id"], "remaining_turns": 8, "state": "open"}
    if not task:
        return {}
    if task.get("state") in {"resolved", "dismissed", "expired"}:
        return {}  # The terminal receipt remains in history, not every future turn.
    task.setdefault("question_message_id", previous["id"])
    row = conn.execute("""SELECT s.lesson_json FROM selene_classroom_sessions s
        JOIN selene_comprehension_concepts c ON c.id=s.concept_id
        JOIN selene_teaching_lifecycles t ON t.concept_id=c.id
        WHERE c.id=? AND s.practice_enabled=1 AND c.state='approved_knowledge_resource'
        AND c.review_status='approved_for_knowledge_use' AND c.chat_use_permission='available_as_knowledge_resource'
        AND t.approval_status='approved_by_aleks'""", (task.get("concept_id"),)).fetchone()
    if not row or _lesson_fingerprint(json.loads(row[0])) != task.get("lesson_fingerprint"):
        return {**task, "state": "expired", "action": "none", "reason": "reviewed_source_no_longer_current"}
    from .interaction_handoff import resolve_focused_task_reply
    return resolve_focused_task_reply(text, task)


def _teacher(payload):
    source = payload.get("speaker_envelope") or {}
    if not isinstance(source, dict):
        raise ValueError("A typed teacher context is required")
    envelope = build_speaker_envelope(source, diagnostic=source.get("diagnostic") is True)
    attribution = speaker_attribution(envelope)
    if not payload.get("speaker_envelope") or attribution["speaker_key"] != "aleks" or attribution["diagnostic"] or attribution["authentication_strength"] not in {
        "local_desktop_session", "os_authenticated_named_identity", "cryptographically_verified_authorship"
    } or attribution["channel"] != "desktop":
        raise ValueError("Classroom changes require Aleks's local desktop teaching context")
    return envelope


def _row(conn, payload):
    row = conn.execute("SELECT * FROM selene_classroom_sessions WHERE id=?", (int(payload.get("classroom_id") or 0),)).fetchone()
    if not row:
        raise ValueError("Classroom session not found")
    return row


def _law(lesson):
    if lesson.get("when_purpose") not in {"exploration", "evaluation", "clarification"} and lesson.get("when_purpose"):
        raise ValueError("Unsupported represented purpose")
    if lesson.get("preferred_action") not in {"explore", "evaluate", "clarify"} and lesson.get("preferred_action"):
        raise ValueError("Unsupported represented action")
    review = review_education_expression({"teaching_texts": [json.dumps(lesson)], "declared_effects": ["reasoning_method", "conversational_range"]})
    if not review["permitted"]:
        raise ValueError("This teaching needs review: " + ", ".join(review["blockers"]))


def _lesson_card(value):
    lesson = {key: _text(value.get(key), 1800) for key in LESSON_FIELDS}
    if value.get("causal_model"):
        lesson["causal_model"] = validate_taught_choice_model(value["causal_model"], allow_incomplete=True)
    return lesson


def _verify_learner_evidence(conn, row, lesson, evidence):
    refs, artifacts = [], {}
    for key, kind in (("reconstruction", "reconstruction"), ("application", "application"), ("counterapplication", "application")):
        entry = evidence.get(key) or {}
        message = conn.execute("SELECT role,session_id,content,payload_json FROM selene_chat_messages WHERE id=?", (entry.get("message_id"),)).fetchone()
        if not message or message["role"] != "selene" or message["session_id"] != row["chat_session_id"] or message["content"] != entry.get("text"):
            raise ValueError("Learning evidence must resolve to this classroom's actual learner messages")
        trace = json.loads(message["payload_json"]).get("classroom_handoff") or {}
        provenance = trace.get("artifact_provenance") or {}
        if trace.get("kind") != kind or provenance.get("lesson_fingerprint") != _lesson_fingerprint(lesson):
            raise ValueError("Learning evidence belongs to another lesson revision or operation")
        if kind == "application" and not (trace.get("decision", {}).get("operation") or {}).get("substantive_application"):
            raise ValueError("Review needs a substantive application, not a description of an action")
        if kind == "application" and entry.get("scenario") != trace.get("decision", {}).get("scenario"):
            raise ValueError("Application evidence must preserve its actual source example")
        ref = f"selene_chat_message:{entry['message_id']}"
        refs.append(ref)
        artifacts[key] = {"message_id": entry["message_id"], "producer": provenance["producer"], "operation": kind}
    formed = []
    for message in conn.execute("SELECT id,payload_json FROM selene_chat_messages WHERE session_id=? AND role='selene' ORDER BY id", (row["chat_session_id"],)):
        trace = json.loads(message["payload_json"]).get("classroom_handoff") or {}
        if trace.get("kind") == "question" and (trace.get("artifact_provenance") or {}).get("lesson_fingerprint") == _lesson_fingerprint(lesson):
            formed.append({"message_id": message["id"], "question": trace["question"]})
    pending = evidence.get("pending_application") or {}
    unresolved = [item["question"] for item in formed if item["message_id"] == pending.get("question_message_id")]
    return {"status": "message_bound_learner_evidence", "artifacts": artifacts, "source_refs": refs,
        "formed_questions": formed, "unresolved_questions": unresolved,
        "scaffolding": ["source-bound vocabulary definition", "teacher-supplied scope boundary"],
        "lesson_fingerprint": _lesson_fingerprint(lesson), "scaffolding_counted_as_learner_evidence": False}


def _event(conn, classroom_id, kind, payload):
    conn.execute("INSERT INTO selene_classroom_events(classroom_id,kind,payload_json) VALUES(?,?,?)", (classroom_id, kind, json.dumps(payload)))
    conn.commit()


def _text(value, limit=2400):
    return truncate(str(value or ""), limit).strip()


def _changed(conn, classroom_id):
    return {**classroom_detail(conn, {"classroom_id": classroom_id}), "writes_state": True, "classroom_record_write": True}


def preview_classroom_chat_source(conn, payload):
    _teacher(payload)
    snapshot = _chat_source_snapshot(conn, payload)
    return {"status": "classroom_chat_source_preview", "selection": snapshot,
        "fingerprint": _chat_source_fingerprint(snapshot), "writes_state": False, **GUARDS}


def start_classroom_from_chat(conn, payload):
    _teacher(payload)
    snapshot = _chat_source_snapshot(conn, payload)
    fingerprint = _chat_source_fingerprint(snapshot)
    if payload.get("preview_fingerprint") != fingerprint:
        raise ValueError("Preview the current selected messages before opening Classroom")
    existing = conn.execute("SELECT classroom_id FROM selene_classroom_chat_links WHERE source_session_id=? AND selection_fingerprint=?", (snapshot["session_id"], fingerprint)).fetchone()
    if existing:
        return classroom_detail(conn, {"classroom_id": existing[0]})
    created = start_classroom(conn, {**payload, "title": _text(payload.get("title"), 240) or "Chat: " + snapshot["messages"][0]["content"][:80]})
    cid = created["item"]["id"]
    conn.execute("INSERT INTO selene_classroom_chat_links(classroom_id,source_session_id,selection_fingerprint,source_snapshot_json) VALUES(?,?,?,?)",
        (cid, snapshot["session_id"], fingerprint, json.dumps(snapshot)))
    _event(conn, cid, "chat_example_selected", {"source_refs": snapshot["source_refs"], "selection_fingerprint": fingerprint})
    return _changed(conn, cid)


def _chat_source_snapshot(conn, payload):
    session_id = int(payload.get("session_id") or 0)
    ids = payload.get("message_ids")
    if not isinstance(ids, list) or not 1 <= len(ids) <= 4 or any(type(x) is not int or x <= 0 for x in ids) or len(set(ids)) != len(ids):
        raise ValueError("Choose one to four distinct actual messages")
    session = conn.execute("SELECT source_mode FROM selene_chat_sessions WHERE id=?", (session_id,)).fetchone()
    if not session or session["source_mode"] != "selene_supervised_speech":
        raise ValueError("Choose ordinary local Chat; diagnostic, synthetic and Classroom histories are excluded")
    messages = []
    for mid in sorted(ids):
        row = conn.execute("SELECT id,role,content,payload_json,created_at FROM selene_chat_messages WHERE id=? AND session_id=?", (mid, session_id)).fetchone()
        if not row or row["role"] not in {"user", "selene"}:
            raise ValueError("Every selected message must belong to the selected ordinary Chat")
        trace = json.loads(row["payload_json"])
        speaker = trace.get("speaker_envelope") or {}
        if trace.get("diagnostic_only") or trace.get("qa_probe") or speaker.get("diagnostic"):
            raise ValueError("Diagnostic material cannot become a lived teaching example")
        messages.append({"id": mid, "role": row["role"], "content": row["content"], "created_at": row["created_at"],
            "speaker": speaker_attribution(speaker) if speaker else {"speaker_kind": "historical_attribution_unspecified"}})
    if sum(len(x["content"]) for x in messages) > 8000:
        raise ValueError("Choose a smaller example, up to 8000 characters")
    return {"session_id": session_id, "messages": messages,
        "source_refs": [f"selene_chat_message:{x['id']}" for x in messages],
        "context_kind": "selected_source_context_not_new_learner_artifacts"}


def _chat_source_fingerprint(snapshot):
    return sha256(json.dumps(snapshot, sort_keys=True).encode("utf-8")).hexdigest()
