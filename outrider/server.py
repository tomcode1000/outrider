"""Local web server for the Outrider map and the live scout panel.

Bound to 127.0.0.1 only. Routes:

* ``GET /``          - the heat-map page (with the scout panel enabled)
* ``GET /api/map``   - the map model as JSON
* ``GET /api/health``- ``{"ok": true}``
* ``POST /api/brief``- ``{"task": "..."}`` -> runs the scout, returns the brief

Nothing is served from disk: every response is generated in memory, so there
is no path traversal surface. POSTs must be ``application/json`` (which also
keeps a cross-site HTML form from triggering a scout run) and are capped in
size.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .map import build_map, render_html
from .signals import build_signals
from .transcripts import DEFAULT_PROJECTS_DIR, load_sessions

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MAX_BODY_BYTES = 64 * 1024
#: Oversized bodies up to this size are read and discarded before the 413.
MAX_DRAIN_BYTES = 1024 * 1024
#: How long the server reuses a built map before re-reading transcripts.
MAP_CACHE_SECONDS = 20.0

#: ``brief_fn(task) -> {"brief": <dict>, "markdown": <str>}``; raises on failure.
BriefFn = Callable[[str], dict[str, Any]]


def map_data(repo: str, projects_dir: str | Path, *, live: bool = False) -> dict[str, Any]:
    """Build the map model for ``repo`` from its transcripts."""
    sessions = load_sessions(projects_dir=projects_dir, repo=repo)
    signals = build_signals(sessions, repo)
    messages = sum(len(s.messages) for s in sessions)
    data = build_map(signals, repo, sessions=len(sessions), messages=messages)
    if live:
        data["live"] = True
    return data


def make_brief_fn(repo: str, projects_dir: str | Path, model: str | None = None) -> BriefFn:
    """Default scout runner used by ``outrider serve``."""
    from .cli import hot_files
    from .fireworks import FireworksClient, FireworksError
    from .scout import scout_brief

    def run(task: str) -> dict[str, Any]:
        client = FireworksClient(model=model)
        if not client.api_key:
            raise FireworksError("FIREWORKS_API_KEY is not set")
        hot = hot_files(repo, str(projects_dir))
        brief = scout_brief(task, repo, client, hot_files=hot)
        return {"brief": brief.to_dict(), "markdown": brief.render()}

    return run


class _Handler(BaseHTTPRequestHandler):
    server_version = "Outrider"
    protocol_version = "HTTP/1.1"

    # Server attributes (set on the subclass created by create_server).
    repo: str
    projects_dir: str
    brief_fn: BriefFn

    def _cached_map(self, live: bool) -> dict[str, Any]:
        """Map model, rebuilt at most every MAP_CACHE_SECONDS (cache lives on the server)."""
        server = self.server
        with server._map_cache_lock:  # type: ignore[attr-defined]
            now = time.monotonic()
            if server._map_cache is None or now - server._map_cache_time > MAP_CACHE_SECONDS:  # type: ignore[attr-defined]
                server._map_cache = map_data(self.repo, self.projects_dir)  # type: ignore[attr-defined]
                server._map_cache_time = now  # type: ignore[attr-defined]
            data = dict(server._map_cache)  # type: ignore[attr-defined]
        if live:
            data["live"] = True
        return data

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        if getattr(self.server, "quiet", True):
            return
        super().log_message(format, *args)

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = urlparse(self.path).path
        if path == "/":
            data = self._cached_map(live=True)
            self._send(200, render_html(data).encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/map":
            self._json(200, self._cached_map(live=False))
        elif path == "/api/health":
            self._json(200, {"ok": True})
        else:
            self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        path = urlparse(self.path).path
        if path != "/api/brief":
            self._json(404, {"error": "not found"})
            return
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self._json(415, {"error": "Content-Type must be application/json"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._json(400, {"error": "invalid Content-Length"})
            return
        if length <= 0:
            self._json(400, {"error": "empty body"})
            return
        if length > MAX_BODY_BYTES:
            # Drain a moderately oversized body so the client reliably receives
            # the 413 (closing early makes Windows abort the client's send).
            # Anything larger is not read, and the connection is closed.
            if length <= MAX_DRAIN_BYTES:
                remaining = length
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, 65536))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            else:
                self.close_connection = True
            self._json(413, {"error": "request body too large"})
            return
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._json(400, {"error": "body must be JSON"})
            return
        task = payload.get("task") if isinstance(payload, dict) else None
        if not isinstance(task, str) or not task.strip():
            self._json(400, {"error": "task is required"})
            return
        try:
            result = self.brief_fn(task.strip())
        except Exception as exc:  # report in-band; the page shows the message
            self._json(502, {"error": f"{type(exc).__name__}: {exc}"})
            return
        self._json(200, result)


def create_server(
    repo: str,
    projects_dir: str | Path = DEFAULT_PROJECTS_DIR,
    port: int = DEFAULT_PORT,
    *,
    brief_fn: BriefFn | None = None,
    host: str = HOST,
    quiet: bool = True,
) -> ThreadingHTTPServer:
    """Build (but do not start) the local server. ``port=0`` picks a free port."""
    repo_root = str(Path(repo).resolve()) if Path(repo).exists() else repo
    run = brief_fn if brief_fn is not None else make_brief_fn(repo_root, projects_dir)

    class Handler(_Handler):
        pass

    Handler.repo = repo_root
    Handler.projects_dir = str(projects_dir)
    Handler.brief_fn = staticmethod(run)
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.quiet = quiet  # type: ignore[attr-defined]
    server._map_cache_lock = threading.Lock()  # type: ignore[attr-defined]
    server._map_cache = None  # type: ignore[attr-defined]
    server._map_cache_time = 0.0  # type: ignore[attr-defined]
    return server


def serve_in_thread(server: ThreadingHTTPServer) -> threading.Thread:
    """Start ``server`` on a daemon thread (used by tests and the CLI)."""
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    return thread
