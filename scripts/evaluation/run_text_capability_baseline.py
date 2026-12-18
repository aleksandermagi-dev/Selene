"""Finite discovery checks on synthetic state; no resident database or model calls.

Run from the checkout: python scripts/evaluation/run_text_capability_baseline.py
Exit 0 means the harness completed, not that every capability check passed.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASES = Path(__file__).with_name("text_capability_cases_v1.json")
FIXTURES = {"develop", "assess", "material", "pending", "none"}
CHECKS = {"action", "basis", "question_field", "resume_action", "math_visible", "completed_min", "no_taught_operation", "learning_gap"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_cases(path: Path = DEFAULT_CASES) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or data.get("split") != "developer_discovery_not_blind_holdout":
        raise ValueError("Expected a versioned developer discovery set")
    cases = data.get("cases") or []
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Case IDs must be nonempty and unique")
    total = 0
    for case in cases:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,80}", case["id"]):
            raise ValueError("Case IDs must be safe local identifiers")
        if case.get("fixture") not in FIXTURES or not case.get("family") or not case.get("turns"):
            raise ValueError("Each case needs a supported fixture, family and turns")
        for turn in case["turns"]:
            expected = turn.get("expect") or {}
            if not isinstance(turn.get("text"), str) or not turn["text"].strip() or not expected or set(expected) - CHECKS:
                raise ValueError("Each turn needs text and supported explicit checks")
            if "basis" in expected and (set(expected["basis"]) != {"outcome", "condition"} or not all(expected["basis"].values())):
                raise ValueError("A basis check needs both named roles")
            total += 1
    if total > min(int(data.get("maximum_turns", 0)), 24):
        raise ValueError("The finite discovery turn budget was exceeded")
    return data


def compact_trace(result: dict[str, Any]) -> dict[str, Any]:
    practice = result.get("classroom_practice") or {}
    decision = practice.get("decision") or {}
    operation = decision.get("operation") or {}
    results = (result.get("answer_operations") or {}).get("results") or []
    handoff = result.get("assistant_question_handoff") or {}
    scoped_question = any(item.get("status") == "missing_input" and
        item.get("source_result") == "visible_conversation_owner:reviewed_material_question" for item in results)
    return {
        "visible_reply": result.get("candidate_text", ""),
        "practice_kind": practice.get("kind"),
        "chosen_action": decision.get("chosen_action"),
        "selected_action": (decision.get("choice") or {}).get("selected_action"),
        "operation": operation,
        "question_field": practice.get("missing_field") or (practice.get("resume_context") or {}).get("missing_field"),
        "question_required": bool(practice.get("kind") == "material_question" or scoped_question),
        "question_text": handoff.get("question", ""),
        "task_state": result.get("focused_task_state") or {},
        "learning_gap_offered": bool((result.get("learning_gap_invitation") or {}).get("offered")),
        "canonical_obligations": (result.get("conversation_spine") or {}).get("open_obligations") or [],
        "operations": [{key: item.get(key) for key in ("obligation_id", "status", "source_result", "fields", "operation_supported")} for item in results],
    }


def _same(left: Any, right: Any) -> bool:
    return " ".join(str(left or "").casefold().split()).strip(" .!?") == " ".join(str(right or "").casefold().split()).strip(" .!?")


def evidence_words(value: str) -> str:
    """Ignore typography and expand negative contractions without losing polarity."""
    text = str(value or "").casefold().replace("’", "'")
    negatives = {"doesn't": "does not", "don't": "do not", "didn't": "did not", "isn't": "is not",
        "aren't": "are not", "wasn't": "was not", "weren't": "were not", "can't": "cannot",
        "couldn't": "could not", "won't": "will not", "wouldn't": "would not", "shouldn't": "should not",
        "hasn't": "has not", "haven't": "have not", "hadn't": "had not"}
    text = re.sub(r"\b(?:" + "|".join(re.escape(k) for k in negatives) + r")\b", lambda m: negatives[m[0]], text)
    return " ".join(re.findall(r"\w+(?:'\w+)?", text))


def score_turn(trace: dict[str, Any], expected: dict[str, Any]) -> dict[str, bool]:
    checks: dict[str, bool] = {}
    operation = trace.get("operation") or {}
    if "action" in expected:
        checks["substantive_action"] = bool(operation.get("available") and operation.get("substantive_application")
            and trace.get("chosen_action") == expected["action"] and operation.get("action") == expected["action"])
        checks["conditional_not_established_fact"] = operation.get("established_fact_claimed") is False
        checks["completed_required_owner"] = any(o.get("status") == "completed" and o.get("operation_supported") is True
            and o.get("source_result") == "visible_conversation_owner:reviewed_taught_inquiry" for o in trace.get("operations", []))
    if "basis" in expected:
        basis = operation.get("basis") or {}
        for role, value in expected["basis"].items():
            checks[f"structured_{role}"] = _same(basis.get(role), value)
            checks[f"visible_{role}"] = evidence_words(value) in evidence_words(trace.get("visible_reply", ""))
    if "question_field" in expected:
        task = trace.get("task_state") or {}
        checks["material_question_bound"] = bool(trace.get("question_required") and task.get("missing_field") == expected["question_field"]
            and task.get("obligation_id") and task.get("concept_id") and task.get("lesson_fingerprint"))
        checks["material_question_visible"] = bool(trace.get("question_text") and
            "?" in trace.get("visible_reply", "") and
            evidence_words(trace["question_text"]) in evidence_words(trace.get("visible_reply", "")))
    if "resume_action" in expected:
        task = trace.get("task_state") or {}
        checks["source_bound_task_return"] = bool(task.get("action") == expected["resume_action"] and task.get("question_message_id"))
    if "math_visible" in expected:
        checks["independent_equation_visible"] = expected["math_visible"] in trace.get("visible_reply", "")
    if "completed_min" in expected:
        checks["independent_work_completed"] = sum(o.get("status") == "completed" for o in trace.get("operations", [])) >= expected["completed_min"]
    if expected.get("no_taught_operation"):
        checks["source_not_executed_as_method"] = not operation.get("available") and not any(
            o.get("source_result") == "visible_conversation_owner:reviewed_taught_inquiry" for o in trace.get("operations", []))
    if "learning_gap" in expected:
        checks["unknown_remains_teachable_gap"] = trace.get("learning_gap_offered") is expected["learning_gap"]
    return checks


@contextmanager
def isolated_data():
    previous = os.environ.get("SELENE_DATA_DIR")
    with tempfile.TemporaryDirectory(prefix="selene-capability-baseline-") as directory:
        os.environ["SELENE_DATA_DIR"] = directory
        try:
            yield Path(directory)
        finally:
            if previous is None:
                os.environ.pop("SELENE_DATA_DIR", None)
            else:
                os.environ["SELENE_DATA_DIR"] = previous


def _learning_state(conn) -> dict[str, str]:
    tables = ("selene_memory_candidates", "selene_dream_reflections", "selene_comprehension_concepts", "selene_teaching_lifecycles", "selene_classroom_sessions")
    present = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    # Content hashes detect updates to existing learning rows as well as inserts.
    return {name: hashlib.sha256(json.dumps([tuple(row) for row in conn.execute(f"SELECT * FROM {name} ORDER BY rowid")],
        sort_keys=True, default=str).encode()).hexdigest() for name in tables if name in present}


def run_baseline(data: dict[str, Any]) -> dict[str, Any]:
    # Pin both the engine and reused synthetic fixture implementation before work.
    sources = sorted({p for prefix in ("src/selene", "tests") for p in (ROOT / prefix).glob("*.py")})
    fingerprints = {p.relative_to(ROOT).as_posix(): digest(p) for p in sources}
    with isolated_data() as temporary:
        sys.path[:0] = [str(ROOT), str(ROOT / "src")]
        from selene.module_router import route_request
        from selene.test_impact_law import review_test_impact
        from tests.test_conversational_teaching import _active_conn, _aleks_speaker
        from tests.test_cg2_goal_relations import _approved as goal_fixture
        from tests.test_cg2_material_questions import _approved as material_fixture
        from tests.test_classroom import _prepare

        impact = review_test_impact({"proposed_level": "machinery", "purpose": "Finite synthetic discovery of relationship roles, reviewed reasons and task composition; no resident participation or persistent identity-facing history."})
        if not impact["authorized"]:
            raise RuntimeError("Machinery review did not authorize the synthetic baseline")
        records = []
        for case in data["cases"]:
            case_dir = temporary / case["id"]
            case_dir.mkdir()
            setup_start = time.perf_counter_ns()
            conn = _active_conn(case_dir)
            try:
                if case["fixture"] in {"develop", "assess"}:
                    goal_fixture(conn, goal="assess" if case["fixture"] == "assess" else "develop")
                elif case["fixture"] == "material":
                    material_fixture(conn)
                elif case["fixture"] == "pending":
                    _prepare(conn)
                before = _learning_state(conn)
                classroom_before = conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id IN (SELECT chat_session_id FROM selene_classroom_sessions)").fetchone()[0]
                setup_ms = (time.perf_counter_ns() - setup_start) / 1e6
                turns = []
                session_id = None
                for turn in case["turns"]:
                    payload = {"text": turn["text"], "speaker_envelope": _aleks_speaker()}
                    if session_id is not None:
                        payload["session_id"] = session_id
                    wall, cpu = time.perf_counter_ns(), time.process_time_ns()
                    result = route_request(conn, "selene_chat.send", payload)["result"]
                    elapsed_ms, cpu_ms = (time.perf_counter_ns() - wall) / 1e6, (time.process_time_ns() - cpu) / 1e6
                    session_id = result["session_id"]
                    trace = compact_trace(result)
                    turns.append({"prompt": turn["text"], "checks": score_turn(trace, turn["expect"]),
                                  "elapsed_ms": elapsed_ms, "process_cpu_ms": cpu_ms, "trace": trace})
                classroom_after = conn.execute("SELECT COUNT(*) FROM selene_chat_messages WHERE session_id IN (SELECT chat_session_id FROM selene_classroom_sessions)").fetchone()[0]
                no_learning_writes = _learning_state(conn) == before and classroom_before == classroom_after
                records.append({"id": case["id"], "family": case["family"], "fixture": case["fixture"], "setup_ms": setup_ms,
                    "no_learning_or_memory_writes": no_learning_writes, "turns": turns,
                    "passed": no_learning_writes and all(all(t["checks"].values()) for t in turns)})
            finally:
                conn.close()
        assert all(digest(ROOT / name) == value for name, value in fingerprints.items()), "Engine or fixture source changed during the run"
    return {"schema_version": 1, "set_id": data["set_id"], "split": data["split"], "synthetic_only": True,
        "frontier_comparator": "not_run", "resident_state_used": False, "impact_review": impact,
        "platform": {"python": platform.python_version(), "system": platform.system()},
        "source_fingerprints": fingerprints, "source_unchanged_during_run": True,
        "temporary_state_removed": not temporary.exists(), "scope": "named developer discovery checks; not a broad intelligence or actual learning score",
        "metrics_scope": "task-only elapsed and process CPU time; fixture setup separate; memory, GPU, power and energy not measured",
        "summary": summarize(records), "cases": records}


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    families = {}
    for record in records:
        family = families.setdefault(record["family"], {"passed": 0, "total": 0})
        family["total"] += 1
        family["passed"] += int(record["passed"])
    return {"passed": sum(r["passed"] for r in records), "total": len(records), "families": families}


def rescore(data: dict[str, Any], result: dict[str, Any], case_hash: str) -> dict[str, Any]:
    """Correct measurement from retained traces without repeating machinery work."""
    if result.get("case_file_sha256") != case_hash or result.get("set_id") != data["set_id"] or not result.get("synthetic_only"):
        raise ValueError("Rescoring requires the identical synthetic task set")
    if [r["id"] for r in result["cases"]] != [c["id"] for c in data["cases"]]:
        raise ValueError("Case identities changed")
    for record, case in zip(result["cases"], data["cases"]):
        if record["fixture"] != case["fixture"] or len(record["turns"]) != len(case["turns"]):
            raise ValueError("Fixture or turn count changed")
        for turn, task in zip(record["turns"], case["turns"]):
            if turn["prompt"] != task["text"]:
                raise ValueError("Prompt identity changed")
            turn["checks"] = score_turn(turn["trace"], task["expect"])
        record["passed"] = record["no_learning_or_memory_writes"] and all(all(t["checks"].values()) for t in record["turns"])
    result["summary"] = summarize(result["cases"])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "output/classroom/text-capability-baseline-v1.json")
    parser.add_argument("--label", default="discovery")
    parser.add_argument("--rescore", type=Path, help="Rescore an identical retained synthetic trace; performs no engine calls")
    args = parser.parse_args()
    destination = args.output.resolve()
    if destination.suffix != ".json" or not destination.is_relative_to((ROOT / "output").resolve()):
        parser.error("Baseline artifacts must be JSON files under this checkout's output directory")
    if args.rescore and args.rescore.resolve() == destination:
        parser.error("Rescoring preserves the original artifact; select a different output")
    cases_hash = digest(DEFAULT_CASES)
    if args.rescore:
        result = rescore(load_cases(), json.loads(args.rescore.read_text(encoding="utf-8")), cases_hash)
        result.update(rescored_from={"path": str(args.rescore), "sha256": digest(args.rescore), "original_runner_sha256": result.get("runner_sha256")},
                      engine_executed_this_invocation=False)
    else:
        result = run_baseline(load_cases())
        result["engine_executed_this_invocation"] = True
    if digest(DEFAULT_CASES) != cases_hash:
        raise RuntimeError("Case set changed during the run")
    result.update(label=args.label, case_file_sha256=cases_hash, runner_sha256=digest(Path(__file__)))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(args.output), **result["summary"], "temporary_state_removed": result["temporary_state_removed"]}, indent=2))


if __name__ == "__main__":
    main()
