"""A tiny MCP server (stdio, newline-delimited JSON-RPC 2.0) exposing ``outrider_brief``.

No third-party SDK: the protocol surface used here is small - initialize,
ping, tools/list and tools/call. Logs go to stderr; stdout carries only
JSON-RPC messages.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterable, Iterator
from typing import Any, TextIO

from . import __version__

PROTOCOL_VERSION = "2024-11-05"

OUTRIDER_BRIEF_TOOL: dict[str, Any] = {
    "name": "outrider_brief",
    "description": (
        "Get a short, checked briefing before starting a coding task in an area where agents "
        "have struggled. An ultra-fast scout explores the repo and every claim it makes is "
        "verified mechanically (file lines, symbols, failing test commands); unverified claims "
        "are dropped. Returns markdown."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "task": {"type": "string", "description": "The task the coding agent is about to start."},
            "repo": {"type": "string", "description": "Repo root. Defaults to the server's working directory."},
        },
        "required": ["task"],
    },
}

TOOLS = [OUTRIDER_BRIEF_TOOL]

#: ``run_brief(task, repo_or_none) -> brief markdown``; raises on failure.
BriefRunner = Callable[[str, str | None], str]


def _error(message_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}}


def handle_message(message: Any, run_brief: BriefRunner) -> dict[str, Any] | None:
    """Handle one JSON-RPC message. Returns the response, or ``None`` for notifications."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request")
    message_id = message.get("id")
    is_notification = "id" not in message
    method = message.get("method")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    if method == "initialize":
        result: Any = {
            "protocolVersion": params.get("protocolVersion") if isinstance(params.get("protocolVersion"), str) else PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "outrider", "version": __version__},
        }
    elif method in ("notifications/initialized", "notifications/cancelled"):
        return None
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        if name != "outrider_brief":
            return _error(message_id, -32602, f"Unknown tool: {name}")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        task = arguments.get("task")
        if not isinstance(task, str) or not task.strip():
            return _error(message_id, -32602, "task is required")
        repo = arguments.get("repo") if isinstance(arguments.get("repo"), str) and arguments.get("repo").strip() else None
        try:
            text = run_brief(task, repo)
        except Exception as exc:  # the tool reports failures in-band
            result = {"content": [{"type": "text", "text": f"Outrider error: {exc}"}], "isError": True}
        else:
            result = {"content": [{"type": "text", "text": text}], "isError": False}
    else:
        if is_notification:
            return None  # JSON-RPC: never answer a notification
        return _error(message_id, -32601, f"Method not found: {method}")

    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def _write(stream: TextIO, payload: dict[str, Any]) -> None:
    stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
    stream.flush()


def serve(lines: Iterable[str], out: TextIO, run_brief: BriefRunner, log: TextIO | None = None) -> int:
    """Serve JSON-RPC messages from ``lines`` until EOF."""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            _write(out, _error(None, -32700, "Parse error"))
            continue
        try:
            response = handle_message(message, run_brief)
        except Exception as exc:  # pragma: no cover - defensive
            if log is not None:
                print(f"outrider mcp: internal error: {exc}", file=log)
            response = _error(message.get("id") if isinstance(message, dict) else None, -32603, "Internal error")
        if response is not None:
            _write(out, response)
    return 0


def main(run_brief: BriefRunner | None = None) -> int:
    if run_brief is None:
        from .cli import default_brief_runner

        run_brief = default_brief_runner()
    return serve(sys.stdin, sys.stdout, run_brief, log=sys.stderr)
