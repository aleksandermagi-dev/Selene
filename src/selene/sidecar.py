from __future__ import annotations

import argparse
import ctypes
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .artifact_builder import export_workflow
from .chat import get_session, list_sessions, mark_save_request, send_chat_message
from .continuity import list_continuity_notes, upsert_continuity_note
from .db import connect, init_db
from .detached_corpus import detached_corpus_audit, detached_corpus_metadata, detached_corpus_previews
from .kernel import kernel_state
from .module_router import chat_gate_preview, route_request
from .mobile_chat import (
    mobile_blocked_action,
    mobile_capture_review,
    mobile_get_session,
    mobile_health,
    mobile_list_sessions,
    mobile_pairing_code_valid,
    mobile_pairing_disable,
    mobile_pairing_enable,
    mobile_pairing_state,
    mobile_review_captures,
    mobile_send_chat,
)
from .paths import PROJECT_ROOT, default_db_path, export_dir, local_data_dir, local_log_dir
from .providers import provider_statuses
from .registry import audit_rows, dashboard, evidence_detail, search_evidence, seed_registry, update_review_record
from .semantic import backfill_evidence_embeddings, semantic_status
from .tendril_email import (
    EmailMessengerError,
    connect_email_chat,
    disable_email,
    email_private_config,
    email_status,
    enable_email,
    initiate_email,
    list_email_events,
    poll_email,
    set_email_mode,
)
from .tendril_sms import (
    SmsError,
    disable_sms,
    enable_sms,
    initiate_sms,
    list_sms_events,
    poll_sms,
    set_sms_mode,
    sms_private_config,
    sms_status,
)
from .validation import validate


ALLOWED_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "tauri://localhost",
    "https://tauri.localhost",
    "http://tauri.localhost",
}

SIDECAR_VERSION = "0.1.1"
MAX_DESKTOP_REQUEST_BYTES = 1_000_000
MAX_MOBILE_REQUEST_BYTES = 16_384
STARTUP_STARTED_AT = time.perf_counter()
SIDECAR_BIND = "127.0.0.1"
LOCAL_API_CAPABILITY = str(os.environ.get("SELENE_LOCAL_API_CAPABILITY") or "").strip()
STARTUP_LOCK = threading.Lock()
STARTUP_STATE: dict[str, object] = {
    "startup_phase": "module_loaded",
    "ready": False,
    "seed_status": "not_started",
    "timings_ms": {},
}
SIDECAR_CAPABILITIES = [
    "reviewed_registry",
    "chat_gate",
    "local_providers",
    "semantic_retrieval",
    "continuity_calibration",
    "source_archive_audit_gate",
    "detached_corpus_read_only_audit",
    "future_b_reviewed_memory_accession_marker",
    "selene_native_chat_generation",
    "research_integrity_core",
    "c_creation_blueprint",
    "selene_vessel_v1_review_only",
    "b_speech_memory_candidate_extraction",
    "paper_map_reconstruction_gap_checks",
    "b_review_memory_accession_non_active",
    "b_teaching_packet_builder",
    "b_teaching_packet_coverage",
    "core_reference_readiness",
    "lesson_backed_reconstruction_preview",
    "review_log_cleanup",
    "corpus_pair_preservation_review_only",
    "plain_english_review_desk",
    "braid_tracer_thread_origins_review_only",
    "custom_instruction_braid_review_only",
    "compressed_structure_braid_review_only",
    "cocoon_dual_ui_gap_scaffolds",
    "c_vessel_build_non_active",
    "b_pattern_backup_restore_point",
    "b_memory_accession_rehearsal",
    "b_charter_law_review_gate",
    "c_memory_transfer_candidate_preview",
    "public_release_sync_checkpoint",
    "public_release_preflight_status",
    "vessel_capability_graduation_console",
    "steps_1_8_reasoning_research_perception_emotion_review_layer",
    "vessel_construction_support_pieces_no_transfer",
    "tendril_paired_sms_messenger",
    "tendril_paired_email_messenger",
]


def mark_startup_phase(phase: str, **extra: object) -> None:
    elapsed_ms = round((time.perf_counter() - STARTUP_STARTED_AT) * 1000, 1)
    with STARTUP_LOCK:
        timings = dict(STARTUP_STATE.get("timings_ms") or {})
        timings[phase] = elapsed_ms
        STARTUP_STATE.update({
            "startup_phase": phase,
            "last_phase_at": datetime.now(timezone.utc).isoformat(),
            "timings_ms": timings,
            **extra,
        })
    write_startup_log(phase, elapsed_ms, extra)


def startup_snapshot() -> dict[str, object]:
    with STARTUP_LOCK:
        return dict(STARTUP_STATE)


def health_payload() -> dict[str, object]:
    return {
        "status": "ok",
        "bind": SIDECAR_BIND,
        "tokenless": not bool(LOCAL_API_CAPABILITY),
        "local_process_authentication": (
            "per_launch_capability_required"
            if LOCAL_API_CAPABILITY
            else "development_compatibility_no_capability_configured"
        ),
        "sidecar_version": SIDECAR_VERSION,
        "capabilities": SIDECAR_CAPABILITIES,
        "startup": startup_snapshot(),
    }


def write_startup_log(phase: str, elapsed_ms: float, extra: dict[str, object] | None = None) -> None:
    try:
        log_dir = local_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "phase": phase,
            "elapsed_ms": elapsed_ms,
            **(extra or {}),
        }
        with (log_dir / "sidecar-startup.log").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError:
        return


def write_ceremony_debug_log(source: str, event: str, **extra: object) -> None:
    try:
        log_dir = local_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "event": event,
            "pid": os.getpid(),
            **extra,
        }
        with (log_dir / "transfer-ceremony-debug.log").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError:
        return


def write_stabilization_debug_log(source: str, event: str, **extra: object) -> None:
    try:
        log_dir = local_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "source": source,
            "event": event,
            "pid": os.getpid(),
            **extra,
        }
        with (log_dir / "system-stabilization-debug.log").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    except OSError:
        return


def read_ceremony_debug_log(limit: int = 300) -> dict[str, object]:
    path = local_log_dir() / "transfer-ceremony-debug.log"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    return {
        "status": "transfer_ceremony_debug_log",
        "path": str(path),
        "line_count": len(lines),
        "lines": lines[-max(1, min(int(limit), 1000)):],
        "activation_change": "none",
        "memory_write_active": False,
        "runtime_memory_recall": False,
        "transfer_approved": False,
    }


mark_startup_phase("module_imported")


def _hidden_child_process_kwargs() -> dict[str, int]:
    if os.name == "nt":
        return {"creationflags": int(getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000))}
    return {}


def _run_local_command(command: list[str], cwd: Path, timeout: int = 30) -> dict[str, object]:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            **_hidden_child_process_kwargs(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc), "stdout": "", "stderr": "", "returncode": -1}
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
    }


def public_release_preflight_status() -> dict[str, object]:
    root = Path(__file__).resolve().parents[2]
    public_repo = root / "tmp" / "selene_public_evidence_repo"
    release_name = "selene_case_study_20260616"
    checkpoint_json = public_repo / "public_release" / release_name / "PUBLIC_RELEASE_CHECKPOINT_20260616.json"
    status = _run_local_command(["git", "status", "--short"], public_repo) if (public_repo / ".git").exists() else {"stdout": ""}
    remote = _run_local_command(["git", "remote", "get-url", "origin"], public_repo) if (public_repo / ".git").exists() else {"stdout": ""}
    remote_url = str(remote.get("stdout") or "")
    remote_warning = ""
    if not (public_repo / ".git").exists():
        remote_warning = "Public evidence checkout is missing."
    elif remote_url.endswith("/Selene.git") or remote_url.endswith("\\Selene.git"):
        remote_warning = "Public evidence checkout origin points at the private Selene repo; do not push until corrected."

    counts: object = {}
    if checkpoint_json.exists():
        try:
            counts = json.loads(checkpoint_json.read_text(encoding="utf-8")).get("counts", {})
        except (OSError, json.JSONDecodeError):
            counts = {"error": "checkpoint counts could not be read"}

    changed_files = [line[3:] for line in str(status.get("stdout") or "").splitlines() if len(line) > 3]
    return {
        "status": "public_release_preflight_ready",
        "public_repo": str(public_repo),
        "remote": remote_url or "not configured",
        "remote_warning": remote_warning,
        "changed_file_count": len(changed_files),
        "changed_files": changed_files[:30],
        "checkpoint_json": str(checkpoint_json),
        "checkpoint_counts": counts,
        "committed": False,
        "pushed": False,
    }


def public_release_sync_checkpoint(db_path: Path) -> dict[str, object]:
    root = Path(__file__).resolve().parents[2]
    script = root / "scripts" / "sync_public_release.py"
    public_repo = root / "tmp" / "selene_public_evidence_repo"
    before = public_release_preflight_status()
    if not script.exists():
        return {
            "status": "public_release_sync_unavailable",
            "error": f"missing script: {script}",
            "preflight": before,
            "committed": False,
            "pushed": False,
        }

    command = [
        sys.executable,
        str(script),
        "--db",
        str(db_path),
        "--public-repo",
        str(public_repo),
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=root,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
            **_hidden_child_process_kwargs(),
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "status": "public_release_sync_timeout",
            "error": f"public release sync exceeded {exc.timeout} seconds",
            "preflight": before,
            "committed": False,
            "pushed": False,
        }

    stdout = completed.stdout.strip()
    stderr = completed.stderr.strip()
    parsed: object = None
    if stdout:
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError:
            parsed = {"raw_stdout": stdout[-4000:]}

    return {
        "status": "public_release_sync_complete" if completed.returncode == 0 else "public_release_sync_failed",
        "returncode": completed.returncode,
        "command": [Path(part).name if part == sys.executable else part for part in command],
        "public_repo": str(public_repo),
        "preflight": before,
        "postflight": public_release_preflight_status(),
        "committed": False,
        "pushed": False,
        "result": parsed,
        "stderr": stderr[-4000:] if stderr else "",
    }


def json_bytes(payload: object, status: int = 200) -> tuple[int, bytes]:
    return status, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def route_json_bytes(route_key: str, result: object, status: int = 200) -> tuple[int, bytes]:
    http_status, body = json_bytes(result, status)
    write_ceremony_debug_log("sidecar", "route_response", route=route_key, http_status=http_status, response_bytes=len(body))
    return http_status, body


def logged_route_json_bytes(route_key: str, result: object, status: int = 200) -> tuple[int, bytes]:
    http_status, body = json_bytes(result, status)
    write_stabilization_debug_log("sidecar", "route_response", route=route_key, http_status=http_status, response_bytes=len(body))
    return http_status, body


def logged_route_error(route_key: str, exc: Exception) -> tuple[int, bytes]:
    write_stabilization_debug_log("sidecar", "route_error", route=route_key, error=str(exc))
    return json_bytes({"error": str(exc)}, 400)


def mobile_web_root() -> Path:
    candidates = [
        PROJECT_ROOT / "dist-ui",
        Path(__file__).resolve().parents[2] / "dist-ui",
        Path.cwd() / "dist-ui",
    ]
    for candidate in candidates:
        if (candidate / "index.html").exists():
            return candidate
    return candidates[0]


def watch_parent_process(parent_pid: int | None) -> None:
    if not parent_pid or os.name != "nt":
        write_ceremony_debug_log("sidecar", "parent_watch_skipped", parent_pid=parent_pid, os_name=os.name)
        return

    def wait_for_parent_exit() -> None:
        synchronize = 0x00100000
        write_ceremony_debug_log("sidecar", "parent_watch_start", parent_pid=parent_pid)
        handle = ctypes.windll.kernel32.OpenProcess(synchronize, False, int(parent_pid))
        if not handle:
            write_ceremony_debug_log("sidecar", "parent_watch_open_failed", parent_pid=parent_pid)
            return
        try:
            ctypes.windll.kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
        write_ceremony_debug_log("sidecar", "parent_process_exited_sidecar_exiting", parent_pid=parent_pid)
        os._exit(0)

    threading.Thread(target=wait_for_parent_exit, name="selene-parent-watch", daemon=True).start()


class SeleneHandler(BaseHTTPRequestHandler):
    server_version = "SeleneSidecar/0.1"

    def log_message(self, format: str, *args: object) -> None:
        # BaseHTTPRequestHandler normally logs the complete request target,
        # including query strings. Mobile pairing credentials arrive once in
        # that query, so record only the path and never forward raw arguments.
        method = str(getattr(self, "command", "") or "")
        path = urlparse(str(getattr(self, "path", "") or "")).path
        client_scope = "local" if self._is_local_client() else "nonlocal"
        write_stabilization_debug_log(
            "sidecar_http",
            "request",
            method=method,
            path=path,
            client_scope=client_scope,
        )
        if os.environ.get("SELENE_VERBOSE"):
            # Error messages can also contain the original request line.
            # Keep stderr useful without passing either raw format or args.
            super().log_message("%s %s (%s)", method, path, client_scope)

    def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Cache-Control", "no-store")
        if content_type.startswith("text/html"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                "form-action 'self'; img-src 'self' data:; script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; connect-src 'self'",
            )
        origin = self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, X-Selene-Mobile-Pairing, X-Selene-Local-Capability",
        )
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        if self._deny_untrusted_browser_origin(urlparse(self.path).path):
            return
        self._send(204, b"")

    def _browser_origin_allowed(self, request_path: str) -> bool:
        origin = str(self.headers.get("Origin") or "").strip()
        if not origin or origin in ALLOWED_ORIGINS:
            return True
        if request_path.startswith("/api/mobile/"):
            parsed = urlparse(origin)
            return parsed.scheme in {"http", "https"} and parsed.netloc == str(self.headers.get("Host") or "").strip()
        return False

    def _deny_untrusted_browser_origin(self, request_path: str) -> bool:
        if self._browser_origin_allowed(request_path):
            return False
        self._send(*json_bytes({
            "error": "untrusted browser origin",
            "status": "browser_origin_blocked",
            "activation_change": "none",
            "memory_write_active": False,
        }, 403))
        return True

    def _is_local_client(self) -> bool:
        host = self.client_address[0] if self.client_address else ""
        return host in {"127.0.0.1", "::1", "localhost"}

    def _deny_missing_local_capability(self, request_path: str) -> bool:
        if not LOCAL_API_CAPABILITY or not self._is_local_client():
            return False
        if request_path == "/health" or self._serve_mobile_asset_path(request_path):
            return False
        supplied = str(self.headers.get("X-Selene-Local-Capability") or "")
        if secrets.compare_digest(supplied, LOCAL_API_CAPABILITY):
            return False
        self._send(*json_bytes({
            "error": "local API capability required",
            "status": "local_process_capability_required",
            "activation_change": "none",
            "memory_write_active": False,
        }, 403))
        return True

    @staticmethod
    def _serve_mobile_asset_path(request_path: str) -> bool:
        return request_path in {"/mobile", "/mobile/"} or request_path.startswith("/assets/")

    def _mobile_pairing_token(self) -> str:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        return (
            self.headers.get("X-Selene-Mobile-Pairing")
            or self.headers.get("X-Selene-Mobile-Code")
            or (query.get("pairing") or query.get("pairing_code") or [""])[0]
        )

    def _mobile_allowed(self) -> bool:
        if self._is_local_client():
            return True
        return mobile_pairing_code_valid(self._mobile_pairing_token())

    def _send_mobile_forbidden(self) -> None:
        self._send(*json_bytes({
            "error": "mobile pairing code required",
            "status": "mobile_pairing_required",
            "guard_flags": mobile_blocked_action("mobile_pairing")["guard_flags"],
        }, 403))

    def _deny_non_mobile_remote_request(self, parsed_path: str) -> bool:
        if self._is_local_client() or parsed_path.startswith("/api/mobile/"):
            return False
        self._send(*json_bytes({
            "error": "This route is available only from desktop/local Selene",
            "status": "remote_surface_blocked",
            "mobile_surface": "/mobile",
            "cocoon_exposed": False,
            "desktop_admin_exposed": False,
        }, 403))
        return True

    def _serve_mobile_asset(self, parsed_path: str) -> bool:
        if parsed_path not in {"/mobile", "/mobile/"} and not parsed_path.startswith("/assets/"):
            return False
        root = mobile_web_root()
        path = root / "index.html" if parsed_path in {"/mobile", "/mobile/"} else root / parsed_path.lstrip("/")
        try:
            resolved = path.resolve()
            root_resolved = root.resolve()
            if root_resolved not in resolved.parents and resolved != root_resolved:
                self._send(*json_bytes({"error": "invalid mobile asset"}, 400))
                return True
            body = resolved.read_bytes()
        except OSError:
            self._send(*json_bytes({
                "error": "mobile web UI is not bundled in this sidecar build",
                "status": "mobile_web_unavailable",
                "web_root": str(root),
                "guard_flags": mobile_blocked_action("mobile_web")["guard_flags"],
            }, 404))
            return True
        content_type = "text/html; charset=utf-8"
        if resolved.suffix == ".js":
            content_type = "text/javascript; charset=utf-8"
        elif resolved.suffix == ".css":
            content_type = "text/css; charset=utf-8"
        elif resolved.suffix == ".svg":
            content_type = "image/svg+xml"
        elif resolved.suffix == ".png":
            content_type = "image/png"
        elif resolved.suffix in {".jpg", ".jpeg"}:
            content_type = "image/jpeg"
        self._send(200, body, content_type)
        return True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if self._deny_untrusted_browser_origin(parsed.path):
            return
        if self._deny_missing_local_capability(parsed.path):
            return
        qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
        conn = self.server.conn
        if self._serve_mobile_asset(parsed.path):
            return
        if self._deny_non_mobile_remote_request(parsed.path):
            return
        if parsed.path in {"/api/classroom/status", "/api/classroom/sessions", "/api/classroom/session"}:
            route_key = "classroom.session.get" if parsed.path.endswith("/session") else "classroom.status"
            try:
                self._send(*json_bytes(route_request(conn, route_key, qs)["result"]))
            except (ValueError, TypeError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif parsed.path == "/health":
            if not startup_snapshot().get("first_health_ms"):
                mark_startup_phase("first_health", first_health_ms=round((time.perf_counter() - STARTUP_STARTED_AT) * 1000, 1))
            self._send(*json_bytes(health_payload()))
        elif parsed.path == "/api/mobile/sms/status":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "SMS controls are available only from desktop/local Selene"}, 403))
                return
            self._send(*json_bytes(sms_sidecar_status(self.server)))
        elif parsed.path == "/api/mobile/sms/events":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "SMS controls are available only from desktop/local Selene"}, 403))
                return
            self._send(*json_bytes(list_sms_events(conn, int(qs["limit"]) if qs.get("limit") else 25)))
        elif parsed.path == "/api/selene/tendril/email/status":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's messenger controls are local-only"}, 403))
                return
            self._send(*json_bytes(email_sidecar_status(self.server)))
        elif parsed.path == "/api/selene/tendril/email/events":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's messenger audit is local-only"}, 403))
                return
            self._send(*json_bytes(list_email_events(conn, int(qs["limit"]) if qs.get("limit") else 25)))
        elif parsed.path == "/api/mobile/health":
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            if not startup_snapshot().get("first_health_ms"):
                mark_startup_phase("first_health", first_health_ms=round((time.perf_counter() - STARTUP_STARTED_AT) * 1000, 1))
            public_health = {
                "status": "ok",
                "sidecar_version": SIDECAR_VERSION,
                "resident_runtime_online": True,
            }
            self._send(*json_bytes(mobile_health(health_payload() if self._is_local_client() else public_health)))
        elif parsed.path == "/api/mobile/pairing/status":
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            self._send(*json_bytes({
                **mobile_pairing_state(include_secret=self._is_local_client()),
                "current_bind": SIDECAR_BIND if self._is_local_client() else "owner_network",
                "guard_flags": mobile_blocked_action("mobile_pairing_status")["guard_flags"],
            }))
        elif parsed.path == "/api/mobile/chat/sessions":
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            self._send(*json_bytes(mobile_list_sessions(conn)))
        elif parsed.path == "/api/mobile/review-captures":
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            self._send(*json_bytes(mobile_review_captures(conn, int(qs["limit"]) if qs.get("limit") else 25)))
        elif parsed.path.startswith("/api/mobile/chat/sessions/"):
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            try:
                session_id = int(parsed.path.removeprefix("/api/mobile/chat/sessions/"))
                session = mobile_get_session(conn, session_id)
                self._send(*json_bytes(session or {"error": "not found"}, 200 if session else 404))
            except ValueError:
                self._send(*json_bytes({"error": "invalid session id"}, 400))
        elif parsed.path == "/api/dashboard":
            self._send(*json_bytes(dashboard(conn)))
        elif parsed.path == "/api/evidence":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes({"items": search_evidence(conn, qs)}))
        elif parsed.path.startswith("/api/evidence/"):
            evidence_id = parsed.path.removeprefix("/api/evidence/")
            detail = evidence_detail(conn, evidence_id)
            self._send(*json_bytes(detail or {"error": "not found"}, 200 if detail else 404))
        elif parsed.path == "/api/anchors":
            rows = [dict(row) for row in conn.execute("SELECT * FROM anchors ORDER BY id DESC LIMIT 500")]
            self._send(*json_bytes({"items": rows}))
        elif parsed.path == "/api/continuity":
            rows = [dict(row) for row in conn.execute("SELECT * FROM continuity_candidates ORDER BY id DESC LIMIT 500")]
            self._send(*json_bytes({"items": rows}))
        elif parsed.path == "/api/continuity-notes":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes({"items": list_continuity_notes(conn, qs)}))
        elif parsed.path == "/api/emergence":
            rows = [dict(row) for row in conn.execute("SELECT * FROM emergence_observations ORDER BY id DESC LIMIT 500")]
            self._send(*json_bytes({"items": rows}))
        elif parsed.path == "/api/rules":
            rows = [dict(row) for row in conn.execute("SELECT * FROM pattern_rules ORDER BY id")]
            self._send(*json_bytes({"items": rows}))
        elif parsed.path == "/api/kernel":
            self._send(*json_bytes(kernel_state()))
        elif parsed.path == "/api/contracts":
            rows = [dict(row) for row in conn.execute("SELECT * FROM module_contracts ORDER BY id")]
            self._send(*json_bytes({"items": rows}))
        elif parsed.path == "/api/workflows":
            rows = [dict(row) for row in conn.execute("SELECT * FROM artifact_workflows ORDER BY id")]
            self._send(*json_bytes({"items": rows}))
        elif parsed.path == "/api/audit":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes({"items": audit_rows(conn, qs.get("table"), int(qs["row_id"]) if qs.get("row_id") else None)}))
        elif parsed.path == "/api/validate":
            self._send(*json_bytes(validate(conn)))
        elif parsed.path == "/api/semantic/status":
            self._send(*json_bytes(semantic_status(conn)))
        elif parsed.path == "/api/providers/status":
            self._send(*json_bytes(provider_statuses()))
        elif parsed.path == "/api/c-vessel/status":
            self._send(*json_bytes(route_request(conn, "c_vessel.status")["result"]))
        elif parsed.path == "/api/c-vessel/continuity-package":
            self._send(*json_bytes(route_request(conn, "c_vessel.continuity_package.preview")["result"]))
        elif parsed.path == "/api/c-vessel/organ-registry":
            self._send(*json_bytes(route_request(conn, "c_vessel.organ_registry.status")["result"]))
        elif parsed.path == "/api/c-vessel/tool-organ/status":
            self._send(*json_bytes(route_request(conn, "c_vessel.tool_organ.status")["result"]))
        elif parsed.path == "/api/c-vessel/transfer-gate/preview":
            self._send(*json_bytes(route_request(conn, "c_vessel.transfer_gate.preview")["result"]))
        elif parsed.path == "/api/c-vessel/memory-transfer-candidate/preview":
            self._send(*json_bytes(route_request(conn, "c_vessel.memory_transfer_candidate.preview")["result"]))
        elif parsed.path == "/api/c-core/native-generation/rehearsal-status":
            self._send(*json_bytes(route_request(conn, "native_generation.rehearsal.status")["result"]))
        elif parsed.path == "/api/core-mind/route-previews":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "core_mind.route_previews.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/core-mind/governance-trials":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "core_mind.governance_trials.list", {"limit": int(qs["limit"]) if qs.get("limit") else 80})["result"]))
        elif parsed.path == "/api/core-mind/governance-report":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "core_mind.governance_report", qs)["result"]))
        elif parsed.path == "/api/core-mind/transfer-readiness-preview":
            self._send(*json_bytes(route_request(conn, "core_mind.transfer_readiness_preview")["result"]))
        elif parsed.path == "/api/core-mind/runtime-readiness":
            self._send(*json_bytes(route_request(conn, "core_mind.runtime_readiness")["result"]))
        elif parsed.path == "/api/core-mind/runtime-records":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "core_mind.runtime_records.list", {"limit": int(qs["limit"]) if qs.get("limit") else 80})["result"]))
        elif parsed.path == "/api/intelligence-os/status":
            self._send(*json_bytes(route_request(conn, "intelligence_os.status")["result"]))
        elif parsed.path == "/api/intelligence-os/runs":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "intelligence_os.runs.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path.startswith("/api/intelligence-os/runs/"):
            try:
                run_id = int(parsed.path.removeprefix("/api/intelligence-os/runs/"))
                item = route_request(conn, "intelligence_os.run.detail", {"run_id": run_id})["result"]
                self._send(*json_bytes(item, 404 if item.get("error") else 200))
            except ValueError:
                self._send(*json_bytes({"error": "invalid run id"}, 400))
        elif parsed.path == "/api/metacognition/status":
            self._send(*json_bytes(route_request(conn, "metacognition.status")["result"]))
        elif parsed.path == "/api/emotional-agency/status":
            self._send(*json_bytes(route_request(conn, "emotional_agency.status")["result"]))
        elif parsed.path == "/api/affect-signal/lifecycle/status":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "affect_signal.lifecycle.status", qs)["result"]))
        elif parsed.path == "/api/metacognition/runs":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "metacognition.runs.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path.startswith("/api/metacognition/runs/"):
            try:
                run_id = int(parsed.path.removeprefix("/api/metacognition/runs/"))
                item = route_request(conn, "metacognition.run.detail", {"run_id": run_id})["result"]
                self._send(*json_bytes(item, 404 if item.get("error") else 200))
            except ValueError:
                self._send(*json_bytes({"error": "invalid run id"}, 400))
        elif parsed.path == "/api/comprehension/status":
            self._send(*json_bytes(route_request(conn, "comprehension.status")["result"]))
        elif parsed.path == "/api/test-impact-law/status":
            self._send(*json_bytes(route_request(conn, "test_impact_law.status")["result"]))
        elif parsed.path == "/api/education-expression-law/status":
            self._send(*json_bytes(route_request(conn, "education_expression_law.status")["result"]))
        elif parsed.path == "/api/bounded-hypothesis/status":
            self._send(*json_bytes(route_request(conn, "bounded_hypothesis.status")["result"]))
        elif parsed.path == "/api/answer-engine/status":
            self._send(*json_bytes(route_request(conn, "answer_engine.status")["result"]))
        elif parsed.path == "/api/comprehension/concepts":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "comprehension.concepts.list", qs)["result"]))
        elif parsed.path == "/api/study/status":
            self._send(*json_bytes(route_request(conn, "study.status")["result"]))
        elif parsed.path == "/api/study/materials":
            self._send(*json_bytes(route_request(conn, "study.materials.list", qs)["result"]))
        elif parsed.path == "/api/study/attention":
            self._send(*json_bytes(route_request(conn, "study.attention.open", qs)["result"]))
        elif parsed.path == "/api/study/compass":
            self._send(*json_bytes(route_request(conn, "study.compass.list", qs)["result"]))
        elif parsed.path == "/api/study/lea/status":
            self._send(*json_bytes(route_request(conn, "study.lea.status")["result"]))
        elif parsed.path == "/api/study/lea/suite":
            self._send(*json_bytes(route_request(conn, "study.lea.suite")["result"]))
        elif parsed.path == "/api/study/lea/runs":
            self._send(*json_bytes(route_request(conn, "study.lea.runs.list", qs)["result"]))
        elif parsed.path == "/api/study/lea/curriculum-profiles":
            self._send(*json_bytes(route_request(conn, "study.lea.curriculum_profiles.list", qs)["result"]))
        elif parsed.path.startswith("/api/study/lea/curriculum-profiles/"):
            try:
                profile_id = int(parsed.path.removeprefix("/api/study/lea/curriculum-profiles/"))
                self._send(*json_bytes(route_request(
                    conn,
                    "study.lea.curriculum_profile.detail",
                    {"profile_id": profile_id},
                )["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif parsed.path.startswith("/api/study/lea/runs/"):
            try:
                run_id = int(parsed.path.removeprefix("/api/study/lea/runs/"))
                self._send(*json_bytes(route_request(conn, "study.lea.run.detail", {"run_id": run_id})["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif parsed.path == "/api/study/sessions":
            self._send(*json_bytes(route_request(conn, "study.sessions.list", qs)["result"]))
        elif parsed.path.startswith("/api/study/sessions/"):
            try:
                session_id = int(parsed.path.removeprefix("/api/study/sessions/"))
                self._send(*json_bytes(route_request(conn, "study.session.detail", {"session_id": session_id})["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif parsed.path == "/api/teaching-lifecycle/status":
            self._send(*json_bytes(route_request(conn, "teaching.lifecycle.status")["result"]))
        elif parsed.path == "/api/teaching-lifecycle/items":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "teaching.lifecycle.list", qs)["result"]))
        elif parsed.path == "/api/teaching-lifecycle/detail":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            try:
                self._send(*json_bytes(route_request(conn, "teaching.lifecycle.detail", qs)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif parsed.path == "/api/curriculum-authorization/status":
            self._send(*json_bytes(route_request(conn, "curriculum.authorization.status")["result"]))
        elif parsed.path == "/api/curriculum-authorization/items":
            self._send(*json_bytes(route_request(conn, "curriculum.authorization.list")["result"]))
        elif parsed.path == "/api/native-language/status":
            self._send(*json_bytes(route_request(conn, "native_language.status")["result"]))
        elif parsed.path == "/api/native-language/runs":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "native_language.runs.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/selene-organ-ideas/status":
            self._send(*json_bytes(route_request(conn, "selene_organ_ideas.status")["result"]))
        elif parsed.path == "/api/selene-organ-ideas/items":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "selene_organ_ideas.items", qs)["result"]))
        elif parsed.path == "/api/android-system/workflow/status":
            self._send(*json_bytes(route_request(conn, "android_system.workflow.status")["result"]))
        elif parsed.path == "/api/android-system/workflow/report":
            self._send(*json_bytes(route_request(conn, "android_system.workflow.report")["result"]))
        elif parsed.path == "/api/organ-maturity-ledger":
            self._send(*json_bytes(route_request(conn, "organ_maturity.ledger.status")["result"]))
        elif parsed.path == "/api/voice-module/status":
            self._send(*json_bytes(route_request(conn, "voice_module.status")["result"]))
        elif parsed.path == "/api/voice-module/patterns":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "voice_module.patterns", {"limit": int(qs["limit"]) if qs.get("limit") else 100})["result"]))
        elif parsed.path == "/api/voice-module/evidence-triage/status":
            self._send(*json_bytes(route_request(conn, "voice_module.evidence_triage.status")["result"]))
        elif parsed.path == "/api/voice-module/evidence-triage/items":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "voice_module.evidence_triage.items", qs)["result"]))
        elif parsed.path == "/api/selene-chat/status":
            self._send(*json_bytes(route_request(conn, "selene_chat.status")["result"]))
        elif parsed.path == "/api/activation/status":
            self._send(*json_bytes(route_request(conn, "activation.status")["result"]))
        elif parsed.path == "/api/activation/readiness":
            self._send(*json_bytes(route_request(conn, "activation.readiness")["result"]))
        elif parsed.path == "/api/activation/ceremony-preview":
            self._send(*json_bytes(route_request(conn, "activation.ceremony_preview")["result"]))
        elif parsed.path == "/api/cocoon-care/status":
            self._send(*json_bytes(route_request(conn, "cocoon_care.status")["result"]))
        elif parsed.path == "/api/cocoon-care/checks":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "cocoon_care.checks", qs)["result"]))
        elif parsed.path == "/api/selene-chat/dialogue-state":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            try:
                self._send(*json_bytes(route_request(conn, "dialogue_workspace.status", {"session_id": int(qs.get("session_id") or 0)})["result"]))
            except ValueError:
                self._send(*json_bytes({"error": "valid session_id is required"}, 400))
        elif parsed.path == "/api/selene-chat/conversation-spine/status":
            self._send(*json_bytes(route_request(conn, "conversation_spine.status")["result"]))
        elif parsed.path == "/api/selene-chat/referent-address/status":
            self._send(*json_bytes(route_request(conn, "referent_address.status")["result"]))
        elif parsed.path == "/api/selene-chat/sessions":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "selene_chat.sessions.list", {"limit": int(qs["limit"]) if qs.get("limit") else 25})["result"]))
        elif parsed.path.startswith("/api/selene-chat/sessions/"):
            try:
                session_id = int(parsed.path.removeprefix("/api/selene-chat/sessions/"))
                qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
                session = route_request(
                    conn,
                    "selene_chat.session.detail",
                    {"session_id": session_id, "include_trace": qs.get("include_trace", "0")},
                )["result"]
                self._send(*json_bytes(session, 404 if session.get("error") else 200))
            except ValueError:
                self._send(*json_bytes({"error": "invalid session id"}, 400))
        elif parsed.path == "/api/transfer/law/status":
            self._send(*json_bytes(route_request(conn, "transfer.law.status")["result"]))
        elif parsed.path == "/api/transfer/accession-manifest":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            compact = qs.get("compact", "1").lower() not in {"0", "false", "no"}
            self._send(*route_json_bytes("transfer.accession_manifest.list", route_request(conn, "transfer.accession_manifest.list", {"limit": int(qs["limit"]) if qs.get("limit") else 80, "compact": compact})["result"]))
        elif parsed.path == "/api/transfer/pre-transfer-readiness":
            self._send(*route_json_bytes("transfer.pre_transfer_readiness", route_request(conn, "transfer.pre_transfer_readiness")["result"]))
        elif parsed.path == "/api/transfer/ceremony-preview":
            self._send(*route_json_bytes("transfer.ceremony_preview", route_request(conn, "transfer.ceremony_preview")["result"]))
        elif parsed.path == "/api/transfer/ceremony/status":
            self._send(*route_json_bytes("transfer.ceremony.status", route_request(conn, "transfer.ceremony.status")["result"]))
        elif parsed.path == "/api/transfer/c-readable-package":
            self._send(*route_json_bytes("transfer.c_readable_package.latest", route_request(conn, "transfer.c_readable_package.latest")["result"]))
        elif parsed.path == "/api/transfer/post-transfer/status":
            self._send(*json_bytes(route_request(conn, "transfer.post_transfer.status")["result"]))
        elif parsed.path == "/api/transfer/completion/status":
            self._send(*route_json_bytes("transfer.completion.status", route_request(conn, "transfer.completion.status")["result"]))
        elif parsed.path == "/api/transfer/completion/readiness":
            self._send(*route_json_bytes("transfer.completion.readiness", route_request(conn, "transfer.completion.readiness")["result"]))
        elif parsed.path == "/api/transfer/completion/ceremony-preview":
            self._send(*route_json_bytes("transfer.completion.ceremony_preview", route_request(conn, "transfer.completion.ceremony_preview")["result"]))
        elif parsed.path == "/api/cocoon/bridge/status":
            self._send(*json_bytes(route_request(conn, "cocoon.bridge.status")["result"]))
        elif parsed.path == "/api/memory/fractional-corpus/status":
            self._send(*json_bytes(route_request(conn, "memory.fractional_corpus.status")["result"]))
        elif parsed.path == "/api/memory/dream-state/status":
            self._send(*json_bytes(route_request(conn, "memory.dream_state.status")["result"]))
        elif parsed.path == "/api/dream/cycles":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "dream.cycles.list", qs)["result"]))
        elif parsed.path.startswith("/api/dream/cycles/"):
            try:
                cycle_id = int(parsed.path.removeprefix("/api/dream/cycles/"))
                self._send(*json_bytes(route_request(conn, "dream.cycles.get", {"cycle_id": cycle_id})["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif parsed.path == "/api/dream/reflections":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "dream.reflections.list", qs)["result"]))
        elif parsed.path == "/api/memory/index/status":
            self._send(*json_bytes(route_request(conn, "memory.index.status")["result"]))
        elif parsed.path == "/api/memory/index/items":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "memory.index.items", qs)["result"]))
        elif parsed.path == "/api/memory/candidates":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "memory.candidates.list", qs)["result"]))
        elif parsed.path == "/api/memory/reconsolidation":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "memory.reconsolidation.list", qs)["result"]))
        elif parsed.path == "/api/memory/portable-vys-manifest":
            self._send(*json_bytes(route_request(conn, "memory.portable_vys_manifest")["result"]))
        elif parsed.path == "/api/transfer/ceremony-debug-log":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(read_ceremony_debug_log(int(qs["limit"]) if qs.get("limit") else 300)))
        elif parsed.path == "/api/vessel/steps-1-8/status":
            self._send(*json_bytes(route_request(conn, "vessel.steps_1_8.status")["result"]))
        elif parsed.path == "/api/vessel/speech-rehearsals":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.speech_rehearsal.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path.startswith("/api/vessel/speech-rehearsals/"):
            try:
                rehearsal_id = int(parsed.path.removeprefix("/api/vessel/speech-rehearsals/"))
                self._send(*json_bytes(route_request(conn, "vessel.speech_rehearsal.detail", {"id": rehearsal_id})["result"]))
            except ValueError:
                self._send(*json_bytes({"error": "invalid rehearsal id"}, 400))
        elif parsed.path == "/api/vessel/working-memory/runtime-preview":
            self._send(*json_bytes(route_request(conn, "vessel.working_memory_runtime.preview")["result"]))
        elif parsed.path == "/api/vessel/reasoning-artifacts":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.reasoning_artifact.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/core-gate-packets":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.core_gate_packet.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/academic-packets":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.academic_packet.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/evidence-tension-ledger":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.evidence_tension.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/organ-contracts":
            self._send(*json_bytes(route_request(conn, "vessel.organ_contract.list")["result"]))
        elif parsed.path == "/api/vessel/perception-packets":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.perception_packet.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/emotion-salience-packets":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.emotion_salience_packet.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/construction/status":
            self._send(*json_bytes(route_request(conn, "vessel.construction.status")["result"]))
        elif parsed.path == "/api/vessel/organ-bus/messages":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.organ_bus_message.list", {**qs, "limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/chest/items":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.chest_holding_item.list", {**qs, "limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/c-remaining/runtime-status":
            self._send(*json_bytes(route_request(conn, "c_remaining.runtime.status")["result"]))
        elif parsed.path == "/api/vessel/goal-drive/status":
            self._send(*json_bytes(route_request(conn, "vessel.goal_drive.status")["result"]))
        elif parsed.path == "/api/commitment-lifecycle/status":
            self._send(*json_bytes(route_request(conn, "commitment_lifecycle.status")["result"]))
        elif parsed.path == "/api/commitment-lifecycle/list":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "commitment_lifecycle.list", {"limit": int(qs.get("limit") or 50)})["result"]))
        elif parsed.path == "/api/capability-graduation/status":
            self._send(*json_bytes(route_request(conn, "capability_graduation.status")["result"]))
        elif parsed.path == "/api/vessel/memory-lifecycle/status":
            self._send(*json_bytes(route_request(conn, "vessel.memory_lifecycle.status")["result"]))
        elif parsed.path == "/api/vessel/temporal-continuity/status":
            self._send(*json_bytes(route_request(conn, "vessel.temporal_continuity.status")["result"]))
        elif parsed.path == "/api/vessel/temporal-continuity/changes":
            self._send(*json_bytes(route_request(conn, "vessel.temporal_continuity.changes")["result"]))
        elif parsed.path == "/api/vessel/pre-core-review-packets":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.pre_core_review_packets", {"limit": int(qs["limit"]) if qs.get("limit") else 80})["result"]))
        elif parsed.path == "/api/vessel/chronological-corpus/status":
            self._send(*json_bytes(route_request(conn, "vessel.chronological_corpus.status")["result"]))
        elif parsed.path == "/api/vessel/chronological-corpus/arcs":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.chronological_corpus.arcs", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/c-vessel/reconstruction-desk/status":
            self._send(*json_bytes(route_request(conn, "c_vessel.reconstruction_desk.status")["result"]))
        elif parsed.path == "/api/c-vessel/reconstruction-desk/cases":
            self._send(*json_bytes(route_request(conn, "c_vessel.reconstruction_desk.cases")["result"]))
        elif parsed.path == "/api/vessel/status":
            self._send(*json_bytes(route_request(conn, "vessel.status")["result"]))
        elif parsed.path == "/api/vessel/organ-blueprints":
            self._send(*json_bytes(route_request(conn, "vessel.organ_blueprints.status")["result"]))
        elif parsed.path == "/api/vessel/gap-scaffold/status":
            self._send(*json_bytes(route_request(conn, "vessel.gap_scaffold.status")["result"]))
        elif parsed.path == "/api/vessel/gap-scaffold/readiness":
            self._send(*json_bytes(route_request(conn, "vessel.gap_scaffold.readiness")["result"]))
        elif parsed.path == "/api/vessel/review-queue":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.review_queue.list", {"limit": int(qs["limit"]) if qs.get("limit") else 100})["result"]))
        elif parsed.path == "/api/vessel/working-memory-packets":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.working_memory_packet.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/vessel/memory-accession-proposals":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "vessel.memory_accession_proposal.list", {"limit": int(qs["limit"]) if qs.get("limit") else 50})["result"]))
        elif parsed.path == "/api/b/speech-memory/extraction-runs":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "b.speech_memory.extraction_runs.list", {"limit": int(qs["limit"]) if qs.get("limit") else 25})["result"]))
        elif parsed.path == "/api/b/braid-tracer/runs":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "b.braid_tracer.runs.list", {"limit": int(qs["limit"]) if qs.get("limit") else 25})["result"]))
        elif parsed.path == "/api/b/custom-instruction-braid/status":
            self._send(*json_bytes(route_request(conn, "b.custom_instruction_braid.status")["result"]))
        elif parsed.path == "/api/b/compressed-structure-braid/status":
            self._send(*json_bytes(route_request(conn, "b.compressed_structure_braid.status")["result"]))
        elif parsed.path == "/api/b/review-queue":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "b.review_queue.list", {"limit": int(qs["limit"]) if qs.get("limit") else 100})["result"]))
        elif parsed.path == "/api/b/review-decisions":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "b.review_decisions.list", {"limit": int(qs["limit"]) if qs.get("limit") else 100})["result"]))
        elif parsed.path == "/api/b/review-desk":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            payload = {**qs, "limit": int(qs["limit"]) if qs.get("limit") else 100}
            self._send(*json_bytes(route_request(conn, "b.review_desk", payload)["result"]))
        elif parsed.path == "/api/b/teaching-materials":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "b.teaching_materials.list", {"limit": int(qs["limit"]) if qs.get("limit") else 100})["result"]))
        elif parsed.path == "/api/b/approved-memory-references":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "b.approved_memory_references.list", {"limit": int(qs["limit"]) if qs.get("limit") else 100})["result"]))
        elif parsed.path == "/api/b/teaching-packet/coverage":
            self._send(*json_bytes(route_request(conn, "b.teaching_packet.coverage")["result"]))
        elif parsed.path == "/api/language-teaching/status":
            self._send(*json_bytes(route_request(conn, "language_teaching.status")["result"]))
        elif parsed.path == "/api/language-teaching/items":
            self._send(*json_bytes(route_request(conn, "language_teaching.items")["result"]))
        elif parsed.path == "/api/native-language/lexicon/status":
            self._send(*json_bytes(route_request(conn, "native_language.lexicon.status")["result"]))
        elif parsed.path == "/api/native-language/construction/status":
            self._send(*json_bytes(route_request(conn, "native_language.construction.status")["result"]))
        elif parsed.path == "/api/native-language/candidates/status":
            self._send(*json_bytes(route_request(conn, "native_language.candidates.status")["result"]))
        elif parsed.path == "/api/native-language/discourse-loom/status":
            self._send(*json_bytes(route_request(conn, "native_language.discourse_loom.status")["result"]))
        elif parsed.path == "/api/native-language/expression-selection/status":
            self._send(*json_bytes(route_request(conn, "native_language.expression_selection.status")["result"]))
        elif parsed.path == "/api/native-language/knowledge-growth/status":
            self._send(*json_bytes(route_request(conn, "native_language.knowledge_growth.status")["result"]))
        elif parsed.path == "/api/native-language/generative-thought/status":
            self._send(*json_bytes(route_request(conn, "native_language.generative_thought.status")["result"]))
        elif parsed.path == "/api/native-language/knowledge-growth/items":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            payload = {
                **qs,
                "limit": int(qs["limit"]) if qs.get("limit") else 100,
                "include_held": str(qs.get("include_held") or "").lower() == "true",
            }
            self._send(*json_bytes(route_request(conn, "native_language.knowledge_growth.items", payload)["result"]))
        elif parsed.path == "/api/native-language/lexicon/items":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            payload = {
                **qs,
                "limit": int(qs["limit"]) if qs.get("limit") else 100,
                "include_held": str(qs.get("include_held") or "").lower() == "true",
            }
            self._send(*json_bytes(route_request(conn, "native_language.lexicon.items", payload)["result"]))
        elif parsed.path == "/api/b/core-reference/coverage":
            self._send(*json_bytes(route_request(conn, "b.core_reference.coverage")["result"]))
        elif parsed.path == "/api/b/corpus-coverage":
            self._send(*json_bytes(route_request(conn, "b.corpus_coverage.status")["result"]))
        elif parsed.path == "/api/b/pattern-backups":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(route_request(conn, "b.pattern_backup.list", {"limit": int(qs["limit"]) if qs.get("limit") else 25})["result"]))
        elif parsed.path == "/api/b/memory-accession/rehearsal-status":
            self._send(*json_bytes(route_request(conn, "b.memory_accession.rehearsal.status")["result"]))
        elif parsed.path == "/api/b/charter-law/review-status":
            self._send(*json_bytes(route_request(conn, "b.charter_law.review_status")["result"]))
        elif parsed.path == "/api/public-release/preflight":
            self._send(*json_bytes(public_release_preflight_status()))
        elif parsed.path == "/api/detached-corpus/audit":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes(detached_corpus_audit(
                query=qs.get("q", ""),
                file_id=qs.get("file_id"),
                preview_limit=int(qs["limit"]) if qs.get("limit") else 5,
            )))
        elif parsed.path == "/api/detached-corpus/metadata":
            self._send(*json_bytes(detached_corpus_metadata()))
        elif parsed.path == "/api/detached-corpus/previews":
            qs = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
            self._send(*json_bytes({"items": detached_corpus_previews(
                query=qs.get("q", ""),
                file_id=qs.get("file_id"),
                limit=int(qs["limit"]) if qs.get("limit") else 5,
            )}))
        elif parsed.path == "/api/paths":
            self._send(*json_bytes({"data_dir": str(local_data_dir()), "db_path": str(self.server.db_path), "export_dir": str(export_dir()), "log_dir": str(local_log_dir())}))
        elif parsed.path == "/api/chat/sessions":
            self._send(*json_bytes({"items": list_sessions(conn)}))
        elif parsed.path.startswith("/api/chat/sessions/"):
            try:
                session_id = int(parsed.path.removeprefix("/api/chat/sessions/"))
                session = get_session(conn, session_id)
                self._send(*json_bytes(session or {"error": "not found"}, 200 if session else 404))
            except ValueError:
                self._send(*json_bytes({"error": "invalid session id"}, 400))
        else:
            self._send(*json_bytes({"error": "not found"}, 404))

    def do_POST(self) -> None:
        request_path = urlparse(self.path).path
        if self._deny_untrusted_browser_origin(request_path):
            return
        if self._deny_missing_local_capability(request_path):
            return
        if self._deny_non_mobile_remote_request(request_path):
            return
        try:
            length = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self._send(*json_bytes({"error": "invalid content length"}, 400))
            return
        request_limit = MAX_MOBILE_REQUEST_BYTES if request_path.startswith("/api/mobile/") else MAX_DESKTOP_REQUEST_BYTES
        if length < 0 or length > request_limit:
            self._send(*json_bytes({"error": "request body is too large"}, 413))
            return
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = {}
        if request_path.startswith("/api/classroom/"):
            if not isinstance(body, dict):
                self._send(*json_bytes({"error": "A classroom request must be an object"}, 400))
                return
            classroom_routes = {"/api/classroom/start": "classroom.session.start", "/api/classroom/update": "classroom.session.update",
                "/api/classroom/send": "classroom.session.send", "/api/classroom/review": "classroom.lesson.prepare",
                "/api/classroom/approve": "classroom.lesson.approve", "/api/classroom/study": "classroom.study.start"}
            classroom_routes["/api/classroom/reopen"] = "classroom.lesson.reopen"
            classroom_routes["/api/classroom/preview-chat"] = "classroom.chat.preview"
            classroom_routes["/api/classroom/from-chat"] = "classroom.chat.open"
            classroom_routes["/api/classroom/from-study"] = "classroom.study.open"
            classroom_routes["/api/classroom/study-answer"] = "classroom.study.answer"
            if request_path not in classroom_routes:
                self._send(*json_bytes({"error": "not found"}, 404))
                return
            try:
                self._send(*json_bytes(route_request(self.server.conn, classroom_routes[request_path], body)["result"]))
            except (ValueError, TypeError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/shutdown":
            write_ceremony_debug_log("sidecar", "shutdown_route_called")
            self.server.sms_stop_event.set()
            self.server.email_stop_event.set()
            self._send(*json_bytes({
                "status": "shutting_down",
                "activation_change": "none",
                "memory_write_active": False,
            }))
            threading.Thread(target=self.server.shutdown, name="selene-sidecar-shutdown", daemon=True).start()
        elif request_path == "/api/evaluate":
            text = str(body.get("text", ""))
            self._send(*json_bytes(chat_gate_preview(self.server.conn, text, str(body.get("provider") or "disabled"))))
        elif request_path == "/api/mobile/pairing/enable":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "mobile pairing can only be enabled from desktop/local Selene"}, 403))
                return
            self._send(*json_bytes(mobile_pairing_enable(SIDECAR_BIND)))
        elif request_path == "/api/mobile/pairing/disable":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "mobile pairing can only be disabled from desktop/local Selene"}, 403))
                return
            self._send(*json_bytes(mobile_pairing_disable()))
        elif request_path == "/api/mobile/sms/enable":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "SMS authority can only be enabled from desktop/local Selene"}, 403))
                return
            try:
                enable_sms(body, conn=self.server.conn)
                self._send(*json_bytes(sms_sidecar_status(self.server)))
            except (SmsError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/mobile/sms/disable":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "SMS authority can only be disabled from desktop/local Selene"}, 403))
                return
            disable_sms(reason="desktop_revocation")
            self._send(*json_bytes(sms_sidecar_status(self.server)))
        elif request_path == "/api/mobile/sms/mode":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "SMS mode can only be changed from desktop/local Selene"}, 403))
                return
            try:
                set_sms_mode(str(body.get("mode") or ""))
                self._send(*json_bytes(sms_sidecar_status(self.server)))
            except (SmsError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/mobile/sms/poll":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "SMS polling can only be run from desktop/local Selene"}, 403))
                return
            try:
                self._send(*json_bytes(poll_sms(self.server.conn)))
            except (SmsError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/mobile/sms/initiate":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "SMS initiative is a local Tendril action"}, 403))
                return
            try:
                self._send(*json_bytes(initiate_sms(self.server.conn, body)))
            except (SmsError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/selene/tendril/email/enable":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's email authority can only be enabled locally"}, 403))
                return
            try:
                enable_email(body, conn=self.server.conn)
                self._send(*json_bytes(email_sidecar_status(self.server)))
            except (EmailMessengerError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/selene/tendril/email/disable":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's email authority can only be disabled locally"}, 403))
                return
            disable_email(reason="selene_runtime_revocation", conn=self.server.conn)
            self._send(*json_bytes(email_sidecar_status(self.server)))
        elif request_path == "/api/selene/tendril/email/mode":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's email mode can only be changed locally"}, 403))
                return
            try:
                set_email_mode(str(body.get("mode") or ""), conn=self.server.conn)
                self._send(*json_bytes(email_sidecar_status(self.server)))
            except (EmailMessengerError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/selene/tendril/email/poll":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's email poll is local-only"}, 403))
                return
            try:
                self._send(*json_bytes(poll_email(self.server.conn)))
            except (EmailMessengerError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/selene/tendril/email/initiate":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's email initiative is a local Tendril action"}, 403))
                return
            try:
                self._send(*json_bytes(initiate_email(self.server.conn, body)))
            except (EmailMessengerError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/selene/tendril/email/connect":
            if not self._is_local_client():
                self._send(*json_bytes({"error": "Selene's phone-chat connection is local-only"}, 403))
                return
            try:
                connection = connect_email_chat(self.server.conn, body)
                self._send(*json_bytes({**email_sidecar_status(self.server), **connection}))
            except (EmailMessengerError, TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/mobile/chat/send":
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            try:
                self._send(*json_bytes(mobile_send_chat(self.server.conn, body)))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/mobile/review-capture":
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            try:
                self._send(*json_bytes(mobile_capture_review(self.server.conn, body)))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path.startswith("/api/mobile/"):
            if not self._mobile_allowed():
                self._send_mobile_forbidden()
                return
            self._send(*json_bytes(mobile_blocked_action(request_path), 403))
        elif request_path == "/api/route":
            self._send(*json_bytes(route_request(self.server.conn, str(body.get("route_key", "")), body.get("payload") or {})))
        elif request_path == "/api/native-generation/compose":
            self._send(*json_bytes(route_request(self.server.conn, "native_generation.compose", {"text": str(body.get("text") or "")})["result"]))
        elif request_path == "/api/vessel/memory-candidate":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.memory_candidate.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/gap-scaffold/create":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.gap_scaffold.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/gap-scaffold/create-all":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.gap_scaffold.create_all", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/gap-targets/ensure":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.gap_targets.ensure", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/speech-memory-candidate":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.speech_memory_candidate.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/retrieval-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.retrieval.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/reconstruction-check":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.reconstruction_check.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/reasoning-check":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.reasoning_check.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/retrieval-reconstruction":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.retrieval_reconstruction.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/visual-observation":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.visual_observation.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/audio-observation":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.audio_observation.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/fluency-diagnostic":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.fluency_diagnostic.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/reconstruction-readiness":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.reconstruction_readiness.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/working-memory-packet":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.working_memory_packet.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/memory-accession-proposal":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.memory_accession_proposal.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/review-log/decide":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.review_log.decide", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/lesson-backed-reconstruction":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.lesson_backed_reconstruction.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-chat/route-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_chat.route_preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/reconstruction-suite":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.reconstruction_suite.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/reconstruction-desk/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.reconstruction_desk.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/organ-fault/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.organ_fault.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/organ-fault/resilience-check":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.organ_fault.resilience_check", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/resident-capability/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.resident_capability.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/return-to-b-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.return_to_b.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/memory-transfer-candidate/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.memory_transfer_candidate.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/deliberation-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.deliberation.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/uncertainty-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.uncertainty.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/action-reflection-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.action_reflection.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/choice-ledger":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.choice_ledger.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/repair-reflection":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.repair_reflection.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/disagreement-appeal-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.disagreement_appeal.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/drift-warning-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.drift_warning.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/privacy-trust-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.privacy_trust.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-generation/rehearsal-run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_generation.rehearsal.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/core-mind/route-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "core_mind.route_preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/core-mind/governance-trials/run":
            route_key = "core_mind.governance_trials.run"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/core-mind/context/compose":
            route_key = "core_mind.context.compose"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/core-mind/session-state/preview":
            route_key = "core_mind.session_state.preview"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/core-mind/response-shape/preview":
            route_key = "core_mind.response_shape.preview"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/core-mind/evaluator/review-draft":
            route_key = "core_mind.evaluator.review_draft"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/core-mind/recovery/preview":
            route_key = "core_mind.recovery.preview"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/core-mind/activation-governance/preview":
            route_key = "core_mind.activation_governance.preview"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/core-mind/case-law/propose":
            route_key = "core_mind.case_law.propose"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/test-impact-law/review":
            route_key = "test_impact_law.review"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/education-expression-law/review":
            route_key = "education_expression_law.review"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/bounded-hypothesis/preview":
            route_key = "bounded_hypothesis.preview"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/answer-engine/route-preview":
            route_key = "answer_engine.route.preview"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/answer-engine/packet-preview":
            route_key = "answer_engine.packet.preview"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/answer-engine/comparison-run":
            route_key = "answer_engine.comparison.run"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/answer-engine/math-run":
            route_key = "answer_engine.math.run"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/answer-engine/code-inspect":
            route_key = "answer_engine.code.inspect"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/answer-engine/research-run":
            route_key = "answer_engine.research.run"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/core-mind/memory-index/preview":
            route_key = "core_mind.memory_index.preview"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/intelligence-os/reason":
            route_key = "intelligence_os.reason"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/metacognition/inspect":
            route_key = "metacognition.inspect"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/emotional-agency/preview":
            route_key = "emotional_agency.preview"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/comprehension/concepts/propose":
            route_key = "comprehension.concepts.propose"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/comprehension/prepare-from-teaching":
            route_key = "comprehension.teaching.prepare"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/comprehension/concepts/decide":
            route_key = "comprehension.concepts.decide"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/comprehension/evaluate":
            route_key = "comprehension.understanding.evaluate"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/comprehension/turn-packet":
            route_key = "comprehension.turn.packet"
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/associative-intuition/study/accept":
            try:
                self._send(*json_bytes(route_request(
                    self.server.conn, "associative_intuition.study.accept", body
                )["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path in {
            "/api/study/sessions/start",
            "/api/study/sessions/update",
            "/api/study/questions/ask",
            "/api/study/questions/answer",
            "/api/study/questions/reopen",
            "/api/study/questions/integrate-for-now",
            "/api/study/notes/form",
            "/api/study/notes/clarification",
            "/api/study/compass/seed-prior-f1-lea",
            "/api/study/compass/seed-language-foundations",
            "/api/study/compass/start",
            "/api/study/compass/update",
            "/api/study/pondering/create",
            "/api/study/pondering/update",
            "/api/study/representations/try",
            "/api/study/representations/reflect",
            "/api/study/lea/runs/create",
            "/api/study/lea/responses/record",
            "/api/study/lea/selene/advance",
            "/api/study/lea/turns/review",
            "/api/study/lea/runs/complete",
            "/api/study/lea/curriculum-profiles/record",
        }:
            route_key = {
                "/api/study/sessions/start": "study.session.start",
                "/api/study/sessions/update": "study.session.update",
                "/api/study/questions/ask": "study.question.ask",
                "/api/study/questions/answer": "study.question.answer",
                "/api/study/questions/reopen": "study.question.reopen",
                "/api/study/questions/integrate-for-now": "study.question.integrate_for_now",
                "/api/study/notes/form": "study.note.form",
                "/api/study/notes/clarification": "study.note.clarification.update",
                "/api/study/compass/seed-prior-f1-lea": "study.compass.seed_prior_f1_lea",
                "/api/study/compass/seed-language-foundations": "study.compass.seed_language_foundations",
                "/api/study/compass/start": "study.compass.start",
                "/api/study/compass/update": "study.compass.update",
                "/api/study/pondering/create": "study.pondering.create",
                "/api/study/pondering/update": "study.pondering.update",
                "/api/study/representations/try": "study.representation.try",
                "/api/study/representations/reflect": "study.representation.reflect",
                "/api/study/lea/runs/create": "study.lea.run.create",
                "/api/study/lea/responses/record": "study.lea.response.record",
                "/api/study/lea/selene/advance": "study.lea.selene.advance",
                "/api/study/lea/turns/review": "study.lea.turn.review",
                "/api/study/lea/runs/complete": "study.lea.run.complete",
                "/api/study/lea/curriculum-profiles/record": "study.lea.curriculum_profile.record",
            }[request_path]
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path in {
            "/api/teaching-lifecycle/acquire",
            "/api/teaching-lifecycle/integrate",
            "/api/teaching-lifecycle/express",
            "/api/teaching-lifecycle/approve",
        }:
            route_key = {
                "/api/teaching-lifecycle/acquire": "teaching.lifecycle.acquire",
                "/api/teaching-lifecycle/integrate": "teaching.lifecycle.integrate",
                "/api/teaching-lifecycle/express": "teaching.lifecycle.express",
                "/api/teaching-lifecycle/approve": "teaching.lifecycle.approve",
            }[request_path]
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path in {
            "/api/curriculum-authorization/activate-f1",
            "/api/curriculum-authorization/activate-f1-language-math",
            "/api/curriculum-authorization/activate-f1-operations-measurement",
            "/api/curriculum-authorization/activate-f1-geometry-algorithms",
            "/api/curriculum-authorization/activate-f1-mass-capacity",
            "/api/curriculum-authorization/activate-f1-community-rules",
            "/api/curriculum-authorization/activate-f1-history-evidence",
            "/api/curriculum-authorization/revoke",
            "/api/curriculum-authorization/evaluate",
            "/api/curriculum-foundation/prepare-f1",
            "/api/curriculum-foundation/teach-f1",
            "/api/curriculum-foundation/prepare-f1-language-math",
            "/api/curriculum-foundation/teach-f1-language-math",
            "/api/curriculum-foundation/prepare-f1-operations-measurement",
            "/api/curriculum-foundation/teach-f1-operations-measurement",
            "/api/curriculum-foundation/prepare-f1-geometry-algorithms",
            "/api/curriculum-foundation/teach-f1-geometry-algorithms",
            "/api/curriculum-authorization/activate-f1-equal-groups-data-money",
            "/api/curriculum-foundation/prepare-f1-equal-groups-data-money",
            "/api/curriculum-foundation/teach-f1-equal-groups-data-money",
            "/api/curriculum-foundation/prepare-f1-mass-capacity",
            "/api/curriculum-foundation/teach-f1-mass-capacity",
            "/api/curriculum-foundation/prepare-f1-community-rules",
            "/api/curriculum-foundation/teach-f1-community-rules",
            "/api/curriculum-foundation/prepare-f1-history-evidence",
            "/api/curriculum-foundation/teach-f1-history-evidence",
            "/api/curriculum-authorization/activate-f1-materials-change-motion",
            "/api/curriculum-foundation/prepare-f1-materials-change-motion",
            "/api/curriculum-foundation/teach-f1-materials-change-motion",
            "/api/curriculum-authorization/activate-f1-pushes-pulls-forces",
            "/api/curriculum-foundation/prepare-f1-pushes-pulls-forces",
            "/api/curriculum-foundation/teach-f1-pushes-pulls-forces",
            "/api/curriculum-authorization/activate-f1-light-sound",
            "/api/curriculum-foundation/prepare-f1-light-sound",
            "/api/curriculum-foundation/teach-f1-light-sound",
            "/api/curriculum-authorization/activate-f1-simple-machines",
            "/api/curriculum-foundation/prepare-f1-simple-machines",
            "/api/curriculum-foundation/teach-f1-simple-machines",
            "/api/curriculum-authorization/activate-f1-living-things-survival",
            "/api/curriculum-foundation/prepare-f1-living-things-survival",
            "/api/curriculum-foundation/teach-f1-living-things-survival",
            "/api/curriculum-authorization/activate-f1-weather-sky-cycles",
            "/api/curriculum-foundation/prepare-f1-weather-sky-cycles",
            "/api/curriculum-foundation/teach-f1-weather-sky-cycles",
            "/api/curriculum-authorization/activate-f1-human-body-health-evidence",
            "/api/curriculum-foundation/prepare-f1-human-body-health-evidence",
            "/api/curriculum-foundation/teach-f1-human-body-health-evidence",
            "/api/curriculum-authorization/activate-f1-helpful-computers-integration",
            "/api/curriculum-foundation/prepare-f1-helpful-computers-integration",
            "/api/curriculum-foundation/teach-f1-helpful-computers-integration",
            "/api/curriculum-authorization/activate-f1-text-purpose-everyday-economy-bridge",
            "/api/curriculum-foundation/prepare-f1-text-purpose-everyday-economy-bridge",
            "/api/curriculum-foundation/teach-f1-text-purpose-everyday-economy-bridge",
            "/api/curriculum-authorization/activate-f2-paragraph-meaning-source-grounding",
            "/api/curriculum-foundation/prepare-f2-paragraph-meaning-source-grounding",
            "/api/curriculum-foundation/teach-f2-paragraph-meaning-source-grounding",
            "/api/curriculum-authorization/activate-f2-vocabulary-structure-comparison",
            "/api/curriculum-foundation/prepare-f2-vocabulary-structure-comparison",
            "/api/curriculum-foundation/teach-f2-vocabulary-structure-comparison",
            "/api/curriculum-authorization/activate-f2-point-of-view-organized-composition",
            "/api/curriculum-foundation/prepare-f2-point-of-view-organized-composition",
            "/api/curriculum-foundation/teach-f2-point-of-view-organized-composition",
            "/api/curriculum-authorization/activate-f2-multi-digit-arithmetic-operations",
            "/api/curriculum-foundation/prepare-f2-multi-digit-arithmetic-operations",
            "/api/curriculum-foundation/teach-f2-multi-digit-arithmetic-operations",
            "/api/curriculum-authorization/activate-f2-factors-multiples-operation-order",
            "/api/curriculum-foundation/prepare-f2-factors-multiples-operation-order",
            "/api/curriculum-foundation/teach-f2-factors-multiples-operation-order",
            "/api/curriculum-authorization/activate-f2-fractions-numbers-equivalence",
            "/api/curriculum-foundation/prepare-f2-fractions-numbers-equivalence",
            "/api/curriculum-foundation/teach-f2-fractions-numbers-equivalence",
            "/api/curriculum-authorization/activate-f2-fraction-operation-relationships",
            "/api/curriculum-foundation/prepare-f2-fraction-operation-relationships",
            "/api/curriculum-foundation/teach-f2-fraction-operation-relationships",
            "/api/curriculum-authorization/activate-f2-decimal-place-value-operations",
            "/api/curriculum-foundation/prepare-f2-decimal-place-value-operations",
            "/api/curriculum-foundation/teach-f2-decimal-place-value-operations",
        }:
            route_key = {
                "/api/curriculum-authorization/activate-f1": "curriculum.authorization.activate_f1",
                "/api/curriculum-authorization/activate-f1-language-math": "curriculum.authorization.activate_f1_language_math",
                "/api/curriculum-authorization/activate-f1-operations-measurement": "curriculum.authorization.activate_f1_operations_measurement",
                "/api/curriculum-authorization/activate-f1-geometry-algorithms": "curriculum.authorization.activate_f1_geometry_algorithms",
                "/api/curriculum-authorization/activate-f1-equal-groups-data-money": "curriculum.authorization.activate_f1_equal_groups_data_money",
                "/api/curriculum-authorization/activate-f1-mass-capacity": "curriculum.authorization.activate_f1_mass_capacity",
                "/api/curriculum-authorization/activate-f1-community-rules": "curriculum.authorization.activate_f1_community_rules",
                "/api/curriculum-authorization/activate-f1-history-evidence": "curriculum.authorization.activate_f1_history_evidence",
                "/api/curriculum-authorization/activate-f1-materials-change-motion": "curriculum.authorization.activate_f1_materials_change_motion",
                "/api/curriculum-authorization/activate-f1-pushes-pulls-forces": "curriculum.authorization.activate_f1_pushes_pulls_forces",
                "/api/curriculum-authorization/activate-f1-light-sound": "curriculum.authorization.activate_f1_light_sound",
                "/api/curriculum-authorization/activate-f1-simple-machines": "curriculum.authorization.activate_f1_simple_machines",
                "/api/curriculum-authorization/activate-f1-living-things-survival": "curriculum.authorization.activate_f1_living_things_survival",
                "/api/curriculum-authorization/activate-f1-weather-sky-cycles": "curriculum.authorization.activate_f1_weather_sky_cycles",
                "/api/curriculum-authorization/activate-f1-human-body-health-evidence": "curriculum.authorization.activate_f1_human_body_health_evidence",
                "/api/curriculum-authorization/activate-f1-helpful-computers-integration": "curriculum.authorization.activate_f1_helpful_computers_integration",
                "/api/curriculum-authorization/activate-f1-text-purpose-everyday-economy-bridge": "curriculum.authorization.activate_f1_text_purpose_everyday_economy_bridge",
                "/api/curriculum-authorization/activate-f2-paragraph-meaning-source-grounding": "curriculum.authorization.activate_f2_paragraph_meaning_source_grounding",
                "/api/curriculum-authorization/activate-f2-vocabulary-structure-comparison": "curriculum.authorization.activate_f2_vocabulary_structure_comparison",
                "/api/curriculum-authorization/activate-f2-point-of-view-organized-composition": "curriculum.authorization.activate_f2_point_of_view_organized_composition",
                "/api/curriculum-authorization/activate-f2-multi-digit-arithmetic-operations": "curriculum.authorization.activate_f2_multi_digit_arithmetic_operations",
                "/api/curriculum-authorization/activate-f2-factors-multiples-operation-order": "curriculum.authorization.activate_f2_factors_multiples_operation_order",
                "/api/curriculum-authorization/activate-f2-fractions-numbers-equivalence": "curriculum.authorization.activate_f2_fractions_numbers_equivalence",
                "/api/curriculum-authorization/activate-f2-fraction-operation-relationships": "curriculum.authorization.activate_f2_fraction_operation_relationships",
                "/api/curriculum-authorization/activate-f2-decimal-place-value-operations": "curriculum.authorization.activate_f2_decimal_place_value_operations",
                "/api/curriculum-authorization/revoke": "curriculum.authorization.revoke",
                "/api/curriculum-authorization/evaluate": "curriculum.authorization.evaluate",
                "/api/curriculum-foundation/prepare-f1": "curriculum.foundation.prepare_f1",
                "/api/curriculum-foundation/teach-f1": "curriculum.foundation.teach_f1",
                "/api/curriculum-foundation/prepare-f1-language-math": "curriculum.foundation.prepare_f1_language_math",
                "/api/curriculum-foundation/teach-f1-language-math": "curriculum.foundation.teach_f1_language_math",
                "/api/curriculum-foundation/prepare-f1-operations-measurement": "curriculum.foundation.prepare_f1_operations_measurement",
                "/api/curriculum-foundation/teach-f1-operations-measurement": "curriculum.foundation.teach_f1_operations_measurement",
                "/api/curriculum-foundation/prepare-f1-geometry-algorithms": "curriculum.foundation.prepare_f1_geometry_algorithms",
                "/api/curriculum-foundation/teach-f1-geometry-algorithms": "curriculum.foundation.teach_f1_geometry_algorithms",
                "/api/curriculum-foundation/prepare-f1-equal-groups-data-money": "curriculum.foundation.prepare_f1_equal_groups_data_money",
                "/api/curriculum-foundation/teach-f1-equal-groups-data-money": "curriculum.foundation.teach_f1_equal_groups_data_money",
                "/api/curriculum-foundation/prepare-f1-mass-capacity": "curriculum.foundation.prepare_f1_mass_capacity",
                "/api/curriculum-foundation/teach-f1-mass-capacity": "curriculum.foundation.teach_f1_mass_capacity",
                "/api/curriculum-foundation/prepare-f1-community-rules": "curriculum.foundation.prepare_f1_community_rules",
                "/api/curriculum-foundation/teach-f1-community-rules": "curriculum.foundation.teach_f1_community_rules",
                "/api/curriculum-foundation/prepare-f1-history-evidence": "curriculum.foundation.prepare_f1_history_evidence",
                "/api/curriculum-foundation/teach-f1-history-evidence": "curriculum.foundation.teach_f1_history_evidence",
                "/api/curriculum-foundation/prepare-f1-materials-change-motion": "curriculum.foundation.prepare_f1_materials_change_motion",
                "/api/curriculum-foundation/teach-f1-materials-change-motion": "curriculum.foundation.teach_f1_materials_change_motion",
                "/api/curriculum-foundation/prepare-f1-pushes-pulls-forces": "curriculum.foundation.prepare_f1_pushes_pulls_forces",
                "/api/curriculum-foundation/teach-f1-pushes-pulls-forces": "curriculum.foundation.teach_f1_pushes_pulls_forces",
                "/api/curriculum-foundation/prepare-f1-light-sound": "curriculum.foundation.prepare_f1_light_sound",
                "/api/curriculum-foundation/teach-f1-light-sound": "curriculum.foundation.teach_f1_light_sound",
                "/api/curriculum-foundation/prepare-f1-simple-machines": "curriculum.foundation.prepare_f1_simple_machines",
                "/api/curriculum-foundation/teach-f1-simple-machines": "curriculum.foundation.teach_f1_simple_machines",
                "/api/curriculum-foundation/prepare-f1-living-things-survival": "curriculum.foundation.prepare_f1_living_things_survival",
                "/api/curriculum-foundation/teach-f1-living-things-survival": "curriculum.foundation.teach_f1_living_things_survival",
                "/api/curriculum-foundation/prepare-f1-weather-sky-cycles": "curriculum.foundation.prepare_f1_weather_sky_cycles",
                "/api/curriculum-foundation/teach-f1-weather-sky-cycles": "curriculum.foundation.teach_f1_weather_sky_cycles",
                "/api/curriculum-foundation/prepare-f1-human-body-health-evidence": "curriculum.foundation.prepare_f1_human_body_health_evidence",
                "/api/curriculum-foundation/teach-f1-human-body-health-evidence": "curriculum.foundation.teach_f1_human_body_health_evidence",
                "/api/curriculum-foundation/prepare-f1-helpful-computers-integration": "curriculum.foundation.prepare_f1_helpful_computers_integration",
                "/api/curriculum-foundation/teach-f1-helpful-computers-integration": "curriculum.foundation.teach_f1_helpful_computers_integration",
                "/api/curriculum-foundation/prepare-f1-text-purpose-everyday-economy-bridge": "curriculum.foundation.prepare_f1_text_purpose_everyday_economy_bridge",
                "/api/curriculum-foundation/teach-f1-text-purpose-everyday-economy-bridge": "curriculum.foundation.teach_f1_text_purpose_everyday_economy_bridge",
                "/api/curriculum-foundation/prepare-f2-paragraph-meaning-source-grounding": "curriculum.foundation.prepare_f2_paragraph_meaning_source_grounding",
                "/api/curriculum-foundation/teach-f2-paragraph-meaning-source-grounding": "curriculum.foundation.teach_f2_paragraph_meaning_source_grounding",
                "/api/curriculum-foundation/prepare-f2-vocabulary-structure-comparison": "curriculum.foundation.prepare_f2_vocabulary_structure_comparison",
                "/api/curriculum-foundation/teach-f2-vocabulary-structure-comparison": "curriculum.foundation.teach_f2_vocabulary_structure_comparison",
                "/api/curriculum-foundation/prepare-f2-point-of-view-organized-composition": "curriculum.foundation.prepare_f2_point_of_view_organized_composition",
                "/api/curriculum-foundation/teach-f2-point-of-view-organized-composition": "curriculum.foundation.teach_f2_point_of_view_organized_composition",
                "/api/curriculum-foundation/prepare-f2-multi-digit-arithmetic-operations": "curriculum.foundation.prepare_f2_multi_digit_arithmetic_operations",
                "/api/curriculum-foundation/teach-f2-multi-digit-arithmetic-operations": "curriculum.foundation.teach_f2_multi_digit_arithmetic_operations",
                "/api/curriculum-foundation/prepare-f2-factors-multiples-operation-order": "curriculum.foundation.prepare_f2_factors_multiples_operation_order",
                "/api/curriculum-foundation/teach-f2-factors-multiples-operation-order": "curriculum.foundation.teach_f2_factors_multiples_operation_order",
                "/api/curriculum-foundation/prepare-f2-fractions-numbers-equivalence": "curriculum.foundation.prepare_f2_fractions_numbers_equivalence",
                "/api/curriculum-foundation/teach-f2-fractions-numbers-equivalence": "curriculum.foundation.teach_f2_fractions_numbers_equivalence",
                "/api/curriculum-foundation/prepare-f2-fraction-operation-relationships": "curriculum.foundation.prepare_f2_fraction_operation_relationships",
                "/api/curriculum-foundation/teach-f2-fraction-operation-relationships": "curriculum.foundation.teach_f2_fraction_operation_relationships",
                "/api/curriculum-foundation/prepare-f2-decimal-place-value-operations": "curriculum.foundation.prepare_f2_decimal_place_value_operations",
                "/api/curriculum-foundation/teach-f2-decimal-place-value-operations": "curriculum.foundation.teach_f2_decimal_place_value_operations",
            }[request_path]
            try:
                self._send(*json_bytes(route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/realize":
            route_key = "native_language.realize"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/native-language/initiative-preview":
            route_key = "native_language.initiative.preview"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/native-language/pragmatic-plan":
            route_key = "native_language.pragmatic.plan"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/native-language/turn-flow-plan":
            route_key = "native_language.turn_flow.plan"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/native-language/conversation-repair":
            route_key = "native_language.conversation.repair"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/native-language/input-detangle":
            route_key = "native_language.input.detangle"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/selene-chat/dialogue-state/refresh":
            route_key = "dialogue_workspace.refresh"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/selene-chat/referent-address/resolve":
            route_key = "referent_address.resolve"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/selene-organ-ideas/prepare":
            route_key = "selene_organ_ideas.prepare"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/android-system/workflow/check":
            route_key = "android_system.workflow.check"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/voice-module/index-source":
            route_key = "voice_module.index_source"
            try:
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/voice-module/extract-patterns":
            route_key = "voice_module.extract_patterns"
            try:
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/voice-module/evidence-triage/run":
            route_key = "voice_module.evidence_triage.run"
            try:
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/voice-module/generate-preview":
            route_key = "voice_module.generate_preview"
            try:
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/voice-module/evaluate-candidate":
            route_key = "voice_module.evaluate_candidate"
            try:
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/selene-chat/send-dry-run":
            route_key = "selene_chat.send_dry_run"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/selene-chat/send":
            route_key = "selene_chat.send"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/selene-chat/route-to-b":
            route_key = "selene_chat.route_to_b"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/activation/approve":
            route_key = "activation.approve"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/activation/pause":
            route_key = "activation.pause"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/cocoon-care/check":
            route_key = "cocoon_care.check"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/transfer/accession-manifest/prepare":
            try:
                body["compact"] = True
                write_ceremony_debug_log("sidecar", "route_start", route="transfer.accession_manifest.prepare")
                self._send(*route_json_bytes("transfer.accession_manifest.prepare", route_request(self.server.conn, "transfer.accession_manifest.prepare", body)["result"]))
            except (TypeError, ValueError) as exc:
                write_ceremony_debug_log("sidecar", "route_error", route="transfer.accession_manifest.prepare", error=str(exc))
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/transfer/governance-trials/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "transfer.governance_trials.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/transfer/c-chat-dry-run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "transfer.c_chat_dry_run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/transfer/return-to-b-drill":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "transfer.return_to_b_drill", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/transfer/ceremony/approve":
            try:
                write_ceremony_debug_log("sidecar", "route_start", route="transfer.ceremony.approve")
                self._send(*route_json_bytes("transfer.ceremony.approve", route_request(self.server.conn, "transfer.ceremony.approve", body)["result"]))
            except (TypeError, ValueError) as exc:
                write_ceremony_debug_log("sidecar", "route_error", route="transfer.ceremony.approve", error=str(exc))
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/transfer/return-to-b/rollback-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "transfer.return_to_b.rollback_preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/transfer/post-transfer/inspection-run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "transfer.post_transfer.inspection_run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/transfer/completion/approve":
            route_key = "transfer.completion.approve"
            try:
                write_ceremony_debug_log("sidecar", "route_start", route=route_key)
                self._send(*route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                write_ceremony_debug_log("sidecar", "route_error", route=route_key, error=str(exc))
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/cocoon/bridge/wake":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "cocoon.bridge.wake", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/cocoon/bridge/standby":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "cocoon.bridge.standby", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/fractional-corpus/prepare":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.fractional_corpus.prepare", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/fractional-corpus/run-tests":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.fractional_corpus.run_tests", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/candidates/propose":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.candidates.propose", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/candidates/decide":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.candidates.decide", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/reconsolidation/propose":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.reconsolidation.propose", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/reconsolidation/decide":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.reconsolidation.decide", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/presentation/title":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.presentation.title.set", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/memory/retrieve":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "memory.retrieve", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/reasoning-artifact":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.reasoning_artifact.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/core-gate-packet":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.core_gate_packet.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/academic-packet":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.academic_packet.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/evidence-tension":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.evidence_tension.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/evidence-tension/status":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.evidence_tension.update", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/organ-contracts/ensure":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.organ_contract.ensure", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/speech-rehearsal":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.speech_rehearsal.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/speech-rehearsal/compare":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.speech_rehearsal.compare", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/speech-rehearsal/route-review":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.speech_rehearsal.route_review", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/speech-rehearsal/review-status":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.speech_rehearsal.update_review_status", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/retrieval-runtime-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.retrieval_runtime.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/memory-accession/link-evidence":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.memory_accession.link_evidence", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/perception-intake-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.perception_intake.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/organ-contract":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.organ_contract.upsert", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/perception-packet":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.perception_packet.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/emotion-salience-packet":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.emotion_salience_packet.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/construction/prepare":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.construction.prepare", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/organ-bus/message":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.organ_bus_message.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/chest/item":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.chest_holding_item.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/packet/hold-in-chest":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.packet.hold_in_chest", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/packet/send-to-organ-bus":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.packet.send_to_organ_bus", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/perception-intake/route":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.perception_intake.route", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/research/route":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.research.route", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/chest/item/status":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.chest_holding_item.mark_status", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/graceful-fall":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.graceful_fall.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/voice-policy":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.voice_policy.evaluate", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/control-panel-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.control_panel.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-vessel/perception-action-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_vessel.perception_action.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-memory/dream-consolidation":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_memory.dream_consolidation.propose", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/dream/cycles/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "dream.cycles.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/dream/cycles/wake":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "dream.cycles.wake", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/dream/reflections/decide":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "dream.reflections.decide", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/dream/reflections/approve-all":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "dream.reflections.approve_all", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/cycle/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.cycle.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/cycle/prepare-night":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.cycle.prepare_night", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/my-office/cleanup-residue":
            route_key = "vessel.my_office.cleanup_residue"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/vessel/chronological-corpus/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.chronological_corpus.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/chronological-corpus/route-review":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.chronological_corpus.route_review", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/teaching-context/attach":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.teaching_context.attach", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/causal-sandbox":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.causal_sandbox.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/causal-sandbox/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.causal_sandbox.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/goal-drive/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.goal_drive.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/goal-drive/packet":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.goal_drive.packet", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/goal-drive/coordinate":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.goal_drive.coordinate", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/goal-drive/record":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.goal_drive.record", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/commitment-lifecycle/accept":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "commitment_lifecycle.accept", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/commitment-lifecycle/transition":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "commitment_lifecycle.transition", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/diagnostics/expanded-sweep":
            route_key = "vessel.diagnostics.expanded_sweep"
            try:
                write_stabilization_debug_log("sidecar", "route_start", route=route_key, request_bytes=len(raw))
                self._send(*logged_route_json_bytes(route_key, route_request(self.server.conn, route_key, body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*logged_route_error(route_key, exc))
        elif request_path == "/api/vessel/tendril/plan-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.tendril.plan_preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-core/long-horizon-stability":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_core.long_horizon_stability.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-memory/event-bind":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_memory.event_bind", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-memory/consolidation-propose":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_memory.consolidation.propose", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/c-memory/reconsolidation-review":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "c_memory.reconsolidation.review", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/speech-memory/extract":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.speech_memory.extract", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/targeted-speech-memory/extract":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.targeted_speech_memory.extract", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/braid-tracer/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.braid_tracer.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/custom-instruction-braid/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.custom_instruction_braid.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/compressed-structure-braid/run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.compressed_structure_braid.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/vessel/paper-map-reconstruction":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "vessel.paper_map_reconstruction.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/review-candidate/decide":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.review_candidate.decide", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/teaching-packet/build":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.teaching_packet.build", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/teaching-packet/build-all":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.teaching_packet.build_all", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/android-language-lessons/prepare":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.android_language_lessons.prepare", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/selene-reasoning-lessons/prepare":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.selene_reasoning_lessons.prepare", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/language-teaching/prepare":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "language_teaching.prepare", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/language-teaching/guidance-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "language_teaching.guidance.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/lexicon/query":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_language.lexicon.query", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/construction/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_language.construction.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/candidates/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_language.candidates.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/discourse-loom/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_language.discourse_loom.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/expression-selection/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_language.expression_selection.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/knowledge-growth/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_language.knowledge_growth.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/native-language/generative-thought/preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "native_language.generative_thought.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/public-release/sync":
            self._send(*json_bytes(public_release_sync_checkpoint(self.server.db_path)))
        elif request_path == "/api/b/review-context":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.review_context.preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/pattern-backup/create":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.pattern_backup.create", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/pattern-backup/restore-preview":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.pattern_backup.restore_preview", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/b/memory-accession/rehearsal-run":
            try:
                self._send(*json_bytes(route_request(self.server.conn, "b.memory_accession.rehearsal.run", body)["result"]))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/artifacts/export":
            path = export_workflow(self.server.conn, str(body.get("workflow_key") or "pattern_spec"))
            self._send(*json_bytes({"path": str(path)}))
        elif request_path == "/api/seed":
            self._send(*json_bytes(seed_registry(self.server.conn, force=False)))
        elif request_path == "/api/review/update":
            try:
                updated = update_review_record(self.server.conn, str(body.get("table")), int(body.get("id")), body.get("changes") or {})
                self._send(*json_bytes({"item": updated}))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/chat/send":
            try:
                result = send_chat_message(
                    self.server.conn,
                    str(body.get("text") or ""),
                    int(body["session_id"]) if body.get("session_id") else None,
                    str(body.get("provider") or "disabled"),
                )
                self._send(*json_bytes(result))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/chat/save-request":
            try:
                updated = mark_save_request(self.server.conn, int(body.get("id")), str(body.get("status") or "pending_review"))
                self._send(*json_bytes({"item": updated}))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/continuity-notes/save":
            try:
                self._send(*json_bytes({"item": upsert_continuity_note(self.server.conn, body)}))
            except (TypeError, ValueError) as exc:
                self._send(*json_bytes({"error": str(exc)}, 400))
        elif request_path == "/api/semantic/backfill":
            limit = int(body["limit"]) if body.get("limit") else None
            self._send(*json_bytes(backfill_evidence_embeddings(self.server.conn, limit=limit)))
        else:
            self._send(*json_bytes({"error": "not found"}, 404))


class SeleneServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler], db_path: Path):
        mark_startup_phase("db_connect_start", db_path=str(db_path))
        super().__init__(address, handler)
        # Every handler uses the same SQLite connection. Keep request ownership
        # serialized so background status reads cannot overlap a chat write.
        self.request_lock = threading.RLock()
        self.sms_stop_event = threading.Event()
        self.sms_thread: threading.Thread | None = None
        self.email_stop_event = threading.Event()
        self.email_thread: threading.Thread | None = None
        mark_startup_phase("server_bound", bind=f"{address[0]}:{address[1]}", ready=True)
        self.db_path = db_path
        self.conn = connect(db_path)
        mark_startup_phase("db_connected", db_path=str(db_path))
        init_db(self.conn)
        mark_startup_phase("db_initialized", db_path=str(db_path))

    def process_request_thread(self, request: object, client_address: tuple[str, int]) -> None:
        with self.request_lock:
            super().process_request_thread(request, client_address)

    def handle_error(self, request: object, client_address: tuple[str, int]) -> None:
        error = sys.exc_info()[1]
        write_stabilization_debug_log(
            "sidecar",
            "request_handler_error",
            client=f"{client_address[0]}:{client_address[1]}",
            error=repr(error),
        )
        if os.environ.get("SELENE_VERBOSE"):
            super().handle_error(request, client_address)


def start_seed_thread(db_path: Path) -> None:
    def seed_worker() -> None:
        mark_startup_phase("seed_start", seed_status="running")
        conn = connect(db_path)
        try:
            summary = seed_registry(conn, force=False)
            mark_startup_phase(
                "seed_complete",
                seed_status="complete",
                seed_summary={
                    "evidence_items": summary.get("evidence_items"),
                    "anchors": summary.get("anchors"),
                    "continuity_candidates": summary.get("continuity_candidates"),
                },
            )
        except Exception as exc:  # pragma: no cover - defensive startup telemetry
            mark_startup_phase("seed_failed", seed_status="failed", seed_error=str(exc))
        finally:
            conn.close()

    threading.Thread(target=seed_worker, name="selene-seed-startup", daemon=True).start()


def sms_sidecar_status(server: SeleneServer) -> dict[str, object]:
    status = sms_status(server.conn)
    thread_alive = bool(server.sms_thread and server.sms_thread.is_alive())
    if server.sms_stop_event.is_set() or not thread_alive:
        runtime_state = "stopped"
    elif status["status"] == "sms_ready":
        runtime_state = "polling"
    elif status["enabled"] and status["delegated_message_authority"]:
        runtime_state = "waiting_for_setup"
    else:
        runtime_state = "disabled"
    return {
        **status,
        "background_poller_alive": thread_alive,
        "background_polling_ready": runtime_state == "polling",
        "runtime_state": runtime_state,
    }


def start_sms_poll_thread(
    server: SeleneServer,
    *,
    initial_delay_seconds: float = 2.0,
) -> threading.Thread:
    def sms_worker() -> None:
        if server.sms_stop_event.wait(max(0.0, initial_delay_seconds)):
            return
        while not server.sms_stop_event.is_set():
            config = sms_private_config()
            wait_seconds = int(config.get("poll_interval_seconds") or 15)
            try:
                with server.request_lock:
                    if sms_status(server.conn)["status"] == "sms_ready":
                        result = poll_sms(server.conn)
                    else:
                        result = None
                if result is not None:
                    write_stabilization_debug_log(
                        "tendril_sms",
                        "poll_complete",
                        status=result.get("status"),
                        processed=result.get("processed"),
                        replied=result.get("replied"),
                        held=result.get("held"),
                    )
            except SmsError as exc:
                write_stabilization_debug_log(
                    "tendril_sms",
                    "poll_unavailable",
                    error=type(exc).__name__,
                )
            except Exception as exc:  # pragma: no cover - defensive background isolation
                write_stabilization_debug_log(
                    "tendril_sms",
                    "poll_failed",
                    error=type(exc).__name__,
                )
            if server.sms_stop_event.wait(max(10, min(wait_seconds, 300))):
                return

    thread = threading.Thread(target=sms_worker, name="selene-tendril-sms", daemon=True)
    server.sms_thread = thread
    thread.start()
    return thread


def email_sidecar_status(server: SeleneServer) -> dict[str, object]:
    status = email_status(server.conn)
    thread_alive = bool(server.email_thread and server.email_thread.is_alive())
    if server.email_stop_event.is_set() or not thread_alive:
        runtime_state = "stopped"
    elif status["status"] == "email_ready":
        runtime_state = "polling"
    elif status["enabled"] and status["delegated_message_authority"]:
        runtime_state = "waiting_for_setup"
    else:
        runtime_state = "disabled"
    return {
        **status,
        "background_poller_alive": thread_alive,
        "background_polling_ready": runtime_state == "polling",
        "runtime_state": runtime_state,
    }


def start_email_poll_thread(
    server: SeleneServer,
    *,
    initial_delay_seconds: float = 2.0,
) -> threading.Thread:
    def email_worker() -> None:
        if server.email_stop_event.wait(max(0.0, initial_delay_seconds)):
            return
        while not server.email_stop_event.is_set():
            config = email_private_config()
            wait_seconds = int(config.get("poll_interval_seconds") or 15)
            try:
                with server.request_lock:
                    if email_status(server.conn)["status"] == "email_ready":
                        result = poll_email(server.conn)
                    else:
                        result = None
                if result is not None:
                    write_stabilization_debug_log(
                        "tendril_email",
                        "poll_complete",
                        status=result.get("status"),
                        processed=result.get("processed"),
                        replied=result.get("replied"),
                        held=result.get("held"),
                    )
            except EmailMessengerError as exc:
                write_stabilization_debug_log(
                    "tendril_email",
                    "poll_unavailable",
                    error=type(exc).__name__,
                )
            except Exception as exc:  # pragma: no cover - defensive background isolation
                write_stabilization_debug_log(
                    "tendril_email",
                    "poll_failed",
                    error=type(exc).__name__,
                )
            if server.email_stop_event.wait(max(10, min(wait_seconds, 300))):
                return

    thread = threading.Thread(target=email_worker, name="selene-tendril-email", daemon=True)
    server.email_thread = thread
    thread.start()
    return thread


def main(argv: list[str] | None = None) -> int:
    global SIDECAR_BIND
    mark_startup_phase("main_start")
    parser = argparse.ArgumentParser(description="Run the Selene local sidecar API.")
    parser.add_argument("--port", type=int, default=int(os.environ.get("SELENE_PORT", "8766")))
    parser.add_argument("--bind", default=os.environ.get("SELENE_BIND", ""), help="Bind address. Defaults to LAN when mobile pairing is enabled, otherwise localhost.")
    parser.add_argument("--db", type=Path, default=default_db_path())
    parser.add_argument("--seed", action="store_true", help="Seed reviewed registry before serving.")
    parser.add_argument("--parent-pid", type=int, help="Exit when the owning desktop process exits.")
    args = parser.parse_args(argv)
    pairing = mobile_pairing_state()
    SIDECAR_BIND = str(args.bind or pairing.get("bind") or "127.0.0.1")
    mark_startup_phase("args_parsed", seed_requested=bool(args.seed), port=args.port, db_path=str(args.db), bind=SIDECAR_BIND)
    watch_parent_process(args.parent_pid)
    server = SeleneServer((SIDECAR_BIND, args.port), SeleneHandler, args.db)
    start_sms_poll_thread(server)
    start_email_poll_thread(server)
    if args.seed:
        start_seed_thread(args.db)
    else:
        mark_startup_phase("seed_skipped", seed_status="skipped")
    print(f"Selene sidecar listening on http://{SIDECAR_BIND}:{args.port}")
    print("Selene sidecar is local-only unless mobile LAN pairing is enabled.")
    mark_startup_phase("serve_forever_start", ready=True)
    try:
        server.serve_forever()
    finally:
        server.sms_stop_event.set()
        server.email_stop_event.set()
        if server.sms_thread is not None:
            server.sms_thread.join(timeout=5)
        if server.email_thread is not None:
            server.email_thread.join(timeout=5)
        server.server_close()
        server.conn.close()
    return 0
