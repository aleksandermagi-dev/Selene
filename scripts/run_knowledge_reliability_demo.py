"""Run the real synthetic workflow; optionally display a loopback-only screen."""
from __future__ import annotations

import argparse
import json
import secrets
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from selene.knowledge_reliability_demo import run_knowledge_reliability_demo  # noqa: E402


def render_page(report: dict, token: str = "") -> bytes:
    template = (PROJECT_ROOT / "scripts" / "demo" / "knowledge_reliability.html").read_text(encoding="utf-8")
    # Escape script boundaries even if future synthetic fixtures contain markup.
    data = json.dumps(report, ensure_ascii=True).replace("<", "\\u003c")
    return template.replace("__DEMO_REPORT__", data).replace("__RUN_TOKEN__", json.dumps(token)).encode("utf-8")


def build_server(port: int = 8878) -> HTTPServer:
    """No general API, filesystem routes, credentials, or caller-supplied data."""
    token = secrets.token_urlsafe(32)
    report = run_knowledge_reliability_demo()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass  # No request bodies, tokens, or records in logs.

        def _send(self, status: int, body: bytes, content_type: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _expected_host(self):
            return f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if self.headers.get("Host") != self._expected_host():
                self._send(403, b"Local demo origin required", "text/plain")
            elif self.path == "/":
                self._send(200, render_page(report, token), "text/html; charset=utf-8")
            else:
                self._send(404, b"Not found", "text/plain")

        def do_POST(self):
            nonlocal report
            if self.path != "/run":
                self._send(404, b"Not found", "text/plain")
                return
            if (self.headers.get("Host") != self._expected_host()
                    or self.headers.get("Origin") != f"http://{self._expected_host()}"
                    or not secrets.compare_digest(self.headers.get("X-Demo-Token", ""), token)
                    or self.headers.get("Content-Length", "0") != "0"
                    or self.headers.get("Transfer-Encoding")):
                self._send(403, b"Only an empty same-origin demo run is allowed", "text/plain")
                return
            try:
                report = run_knowledge_reliability_demo()
            except Exception:
                self._send(500, b"Synthetic workflow did not complete; inspect with the local CLI.", "text/plain")
                return
            self._send(200, json.dumps(report).encode("utf-8"), "application/json")

    return HTTPServer(("127.0.0.1", port), Handler)


def main() -> int:
    parser = argparse.ArgumentParser(description="Disposable reviewed-knowledge demo; never connects to resident Selene.")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--serve", action="store_true", help="Open the recording screen on loopback; supports fresh one-click runs.")
    output.add_argument("--html", type=Path, help="Save a portable synthetic HTML report (replay only, no server).")
    parser.add_argument("--port", type=int, default=8878)
    args = parser.parse_args()
    if args.serve:
        server = build_server(args.port)
        print(f"Synthetic demo: http://127.0.0.1:{server.server_port} · Ctrl+C to close", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    report = run_knowledge_reliability_demo()
    if args.html:
        args.html.write_bytes(render_page(report))
        print(f"Saved synthetic replay: {args.html.resolve()}")
    else:
        print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
