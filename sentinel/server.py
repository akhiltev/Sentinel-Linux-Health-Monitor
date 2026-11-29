"""Local dashboard server (standard library only).

Security: binds to 127.0.0.1, validates the Host header (DNS-rebinding),
and requires a per-run token on every state-changing request (CSRF).
"""

import json
import mimetypes
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .engine import Engine


def make_server(engine: Engine, port: int, web_root: Path) -> ThreadingHTTPServer:
    token = secrets.token_urlsafe(24)
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        server_version = "Sentinel"

        def log_message(self, *args):  # quiet
            pass

        def _host_ok(self) -> bool:
            return self.headers.get("Host", "") in allowed_hosts

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._host_ok():
                return self._json({"error": "bad host"}, 403)
            path = self.path.split("?")[0]
            if path == "/api/state":
                return self._json(engine.get_snapshot())
            if path == "/api/session":
                return self._json({"token": token})
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            f = (web_root / rel).resolve()
            if web_root.resolve() not in f.parents or not f.is_file():
                return self._json({"error": "not found"}, 404)
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type",
                             mimetypes.guess_type(str(f))[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if not self._host_ok():
                return self._json({"error": "bad host"}, 403)
            if not secrets.compare_digest(self.headers.get("X-Sentinel-Token", ""), token):
                return self._json({"error": "bad token"}, 403)
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._json({"error": "bad request"}, 400)
            if self.path == "/api/terminate":
                try:
                    pid = int(body["pid"])
                except (KeyError, TypeError, ValueError):
                    return self._json({"error": "pid required"}, 400)
                return self._json(engine.terminate(pid, bool(body.get("force"))))
            if self.path == "/api/close_tab":
                try:
                    port_ = int(body["port"])
                    tab = str(body["tab_id"])
                except (KeyError, TypeError, ValueError):
                    return self._json({"error": "port and tab_id required"}, 400)
                return self._json(engine.close_tab(port_, tab))
            return self._json({"error": "not found"}, 404)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
