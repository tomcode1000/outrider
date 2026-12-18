"""Claude Code ``UserPromptSubmit`` hook: scout ahead when a prompt names a hot file.

Reads the hook payload (JSON on stdin: ``prompt``, ``cwd``, ``session_id`` ...).
If the prompt mentions a file that Outrider rates hard or medium, the scout
writes a checked briefing to stdout, which Claude Code adds as context. In
every other case - no hot file mentioned, no key, any error - it prints
nothing and exits 0, so it can never block a prompt.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any, TextIO

from .signals import FileSignals, build_signals
from .transcripts import DEFAULT_PROJECTS_DIR, load_sessions

#: Levels that count as "hot" for the hook.
HOT_LEVELS = frozenset({"hard", "medium"})
MAX_HOT_FILES = 10


def should_fire(prompt: str, hot_files: Iterable[FileSignals]) -> list[FileSignals]:
    """Hot files whose path or file name is mentioned in ``prompt``."""
    text = (prompt or "").lower()
    if not text.strip():
        return []
    hits: list[FileSignals] = []
    for sig in hot_files:
        path = sig.path.lower()
        base = path.rsplit("/", 1)[-1]
        if path in text or base in text:
            hits.append(sig)
    return hits


def _resolve_repo(repo: str) -> str:
    path = Path(repo)
    return str(path.resolve()) if path.exists() else repo


def run_hook(
    payload: Any,
    *,
    repo: str | None = None,
    projects_dir: str | Path = DEFAULT_PROJECTS_DIR,
    client: Any = None,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Run the hook for one payload. Always returns 0."""
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        if not isinstance(payload, dict):
            return 0
        prompt = payload.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            return 0
        repo_root = _resolve_repo(repo or (payload.get("cwd") if isinstance(payload.get("cwd"), str) else "."))
        sessions = load_sessions(projects_dir=projects_dir, repo=repo_root)
        signals = build_signals(sessions, repo_root)
        hot = [sig for sig in signals.values() if sig.level in HOT_LEVELS]
        hits = should_fire(prompt, hot)
        if not hits:
            return 0

        if client is None:
            from .fireworks import FireworksClient

            client = FireworksClient()
            if not client.api_key:
                print("outrider hook: FIREWORKS_API_KEY is not set; skipping scout", file=err)
                return 0

        from .scout import scout_brief

        brief = scout_brief(prompt, repo_root, client, hot_files=hot[:MAX_HOT_FILES])
        out.write(brief.render())
        out.flush()
    except Exception as exc:  # never block a prompt
        print(f"outrider hook: {type(exc).__name__}: {exc}", file=err)
    return 0


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except (OSError, json.JSONDecodeError) as exc:
        print(f"outrider hook: unreadable payload: {exc}", file=sys.stderr)
        return 0
    return run_hook(payload)
