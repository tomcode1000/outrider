"""Command line entry point: ``outrider map``, ``brief``, ``mcp`` and ``hook``."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from collections import Counter
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .map import build_map, write_map
from .signals import FileSignals, build_signals
from .transcripts import (
    DEFAULT_PROJECTS_DIR,
    load_sessions,
)

#: Levels shown to the scout as hot files.
HOT_LEVELS = ("hard", "medium")
MAX_HOT_FILES = 10


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="outrider",
        description="Shows where AI coding agents struggle in your codebase, "
        "and sends an ultra-fast scout ahead of them there.",
    )
    parser.add_argument("--version", action="version", version=f"outrider {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    map_cmd = sub.add_parser("map", help="Build the heat map of where agents struggle in this repo")
    map_cmd.add_argument("--repo", default=".", help="Repository root (default: current directory)")
    map_cmd.add_argument(
        "--projects-dir",
        default=str(DEFAULT_PROJECTS_DIR),
        help="Claude Code projects directory (default: ~/.claude/projects)",
    )
    map_cmd.add_argument(
        "--out",
        default=None,
        help="Where to write the map page (default: <repo>/.outrider/map.html)",
    )
    map_cmd.add_argument("--no-open", action="store_true", help="Do not open the map in a browser")

    brief_cmd = sub.add_parser("brief", help="Write a checked briefing for a task (scout)")
    brief_cmd.add_argument("task", help="The task the coding agent is about to start")
    brief_cmd.add_argument("--repo", default=".", help="Repository root (default: current directory)")
    brief_cmd.add_argument(
        "--projects-dir",
        default=str(DEFAULT_PROJECTS_DIR),
        help="Claude Code projects directory (default: ~/.claude/projects)",
    )
    brief_cmd.add_argument("--model", default=None, help="Fireworks model id (default: OUTRIDER_MODEL or 'auto')")
    brief_cmd.add_argument("--max-steps", type=int, default=6, help="Maximum scout tool-use rounds (default: 6)")
    brief_cmd.add_argument("--json", action="store_true", dest="as_json", help="Print the brief as JSON")

    sub.add_parser("mcp", help="Run the Outrider MCP server (stdio) exposing outrider_brief")
    sub.add_parser("hook", help="Claude Code UserPromptSubmit hook: scout ahead when a prompt names a hot file")

    return parser


def _repo_root(repo: str) -> str:
    """Resolve ``repo`` against the current directory only if it exists here.

    A path in another platform's spelling (``c:/work/demo`` on Linux) is kept
    as written; ``Path.resolve()`` would otherwise glue it under the cwd.
    """
    path = Path(repo)
    return str(path.resolve()) if path.exists() else repo


def cmd_map(
    repo: str,
    projects_dir: str,
    out: str | None = None,
    open_browser: bool = True,
) -> int:
    repo_root = _repo_root(repo)
    sessions = load_sessions(projects_dir=projects_dir, repo=repo_root)
    if not sessions:
        print(f"No transcripts found for {repo_root} under {projects_dir}")
        return 1

    messages = 0
    calls = 0
    edits = 0
    errors = 0
    malformed = 0
    models: Counter[str] = Counter()

    for session in sessions:
        messages += len(session.messages)
        malformed += session.malformed_lines
        models.update(session.model_counts())
        for call in session.tool_calls:
            calls += 1
            result = session.result_for(call)
            if result is not None and result.is_error:
                errors += 1
            if call.is_edit:
                edits += 1

    signals = build_signals(sessions, repo_root)

    print(f"repo:        {repo_root}")
    print(f"sessions:    {len(sessions)}")
    print(f"messages:    {messages}")
    print(f"tool calls:  {calls} ({edits} edits, {errors} errors)")
    print(f"files:       {len(signals)}")
    if malformed:
        print(f"skipped:     {malformed} malformed lines")
    print("models:")
    for model, count in models.most_common():
        print(f"  {count:5d}  {model}")

    data = build_map(signals, repo_root, sessions=len(sessions), messages=messages)
    out_path = Path(out) if out else Path(repo_root) / ".outrider" / "map.html"
    written = write_map(data, out_path)
    print(f"map:         {written}")
    if open_browser:
        webbrowser.open(written.resolve().as_uri())
    return 0


def hot_files(repo: str, projects_dir: str) -> list[FileSignals]:
    """Files in ``repo`` rated hard or medium by the transcripts, hottest first."""
    sessions = load_sessions(projects_dir=projects_dir, repo=repo)
    signals = build_signals(sessions, repo)
    return [sig for sig in signals.values() if sig.level in HOT_LEVELS][:MAX_HOT_FILES]


def default_brief_runner(model: str | None = None, projects_dir: str = str(DEFAULT_PROJECTS_DIR)):
    """Build the ``run_brief(task, repo)`` callable shared by MCP and CLI."""

    def run_brief(task: str, repo: str | None) -> str:
        from .fireworks import FireworksClient, FireworksError
        from .scout import scout_brief

        repo_root = _repo_root(repo or ".")
        client = FireworksClient(model=model)
        if not client.api_key:
            raise FireworksError("FIREWORKS_API_KEY is not set")
        hot = hot_files(repo_root, projects_dir)
        brief = scout_brief(task, repo_root, client, hot_files=hot)
        return brief.render()

    return run_brief


def cmd_brief(
    task: str,
    repo: str = ".",
    projects_dir: str = str(DEFAULT_PROJECTS_DIR),
    model: str | None = None,
    max_steps: int = 6,
    as_json: bool = False,
    client: Any = None,
) -> int:
    from .fireworks import FireworksClient, FireworksError
    from .scout import scout_brief

    repo_root = _repo_root(repo)
    if client is None:
        client = FireworksClient(model=model)
        if not client.api_key:
            print("outrider brief: FIREWORKS_API_KEY is not set", file=sys.stderr)
            return 2
    hot = hot_files(repo_root, projects_dir)
    try:
        brief = scout_brief(task, repo_root, client, hot_files=hot, max_steps=max_steps)
    except FireworksError as exc:
        print(f"outrider brief: {exc}", file=sys.stderr)
        return 1
    if as_json:
        print(json.dumps(brief.to_dict(), indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(brief.render())
    return 0


def cmd_mcp() -> int:
    from . import mcp_server

    return mcp_server.main()


def cmd_hook() -> int:
    from . import hook

    return hook.main()


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "map":
        return cmd_map(args.repo, args.projects_dir, out=args.out, open_browser=not args.no_open)
    if args.command == "brief":
        return cmd_brief(
            args.task,
            repo=args.repo,
            projects_dir=args.projects_dir,
            model=args.model,
            max_steps=args.max_steps,
            as_json=args.as_json,
        )
    if args.command == "mcp":
        return cmd_mcp()
    if args.command == "hook":
        return cmd_hook()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
