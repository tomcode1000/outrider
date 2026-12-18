"""Command line entry point: ``outrider map`` and ``outrider brief``."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Sequence

from . import __version__
from .transcripts import (
    DEFAULT_PROJECTS_DIR,
    load_sessions,
    to_repo_relative,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="outrider",
        description="Shows where AI coding agents struggle in your codebase, "
        "and sends an ultra-fast scout ahead of them there.",
    )
    parser.add_argument("--version", action="version", version=f"outrider {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    map_cmd = sub.add_parser("map", help="Summarise agent activity in this repo from local transcripts")
    map_cmd.add_argument("--repo", default=".", help="Repository root (default: current directory)")
    map_cmd.add_argument(
        "--projects-dir",
        default=str(DEFAULT_PROJECTS_DIR),
        help="Claude Code projects directory (default: ~/.claude/projects)",
    )

    brief_cmd = sub.add_parser("brief", help="Write a checked briefing for a task (scout)")
    brief_cmd.add_argument("task", help="The task the coding agent is about to start")

    return parser


def _repo_root(repo: str) -> str:
    """Resolve ``repo`` against the current directory only if it exists here.

    A path in another platform's spelling (``c:/work/demo`` on Linux) is kept
    as written; ``Path.resolve()`` would otherwise glue it under the cwd.
    """
    path = Path(repo)
    return str(path.resolve()) if path.exists() else repo


def cmd_map(repo: str, projects_dir: str) -> int:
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
    files: Counter[str] = Counter()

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
            for raw_path in call.paths():
                rel = to_repo_relative(raw_path, session.cwd or repo_root)
                if rel:
                    files[rel] += 1

    print(f"repo:        {repo_root}")
    print(f"sessions:    {len(sessions)}")
    print(f"messages:    {messages}")
    print(f"tool calls:  {calls} ({edits} edits, {errors} errors)")
    print(f"files:       {len(files)}")
    if malformed:
        print(f"skipped:     {malformed} malformed lines")
    print("models:")
    for model, count in models.most_common():
        print(f"  {count:5d}  {model}")
    return 0


def cmd_brief(task: str) -> int:
    print("outrider brief: the scout is not built yet.", file=sys.stderr)
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "map":
        return cmd_map(args.repo, args.projects_dir)
    if args.command == "brief":
        return cmd_brief(args.task)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
