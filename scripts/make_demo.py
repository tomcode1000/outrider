"""Build the public demo assets from this repository's own Claude Code sessions.

Writes:
  docs/demo/map.html       - the static Outrider map (scout panel hidden)
  docs/assets/treemap.svg  - the same treemap as an image for the landing page

Only files that git tracks are kept, so gitignored or private files (for
example a local plan or .env) never appear in the public assets. The page
header carries a note that this is a snapshot of Outrider's own build.

Usage: python scripts/make_demo.py [--projects-dir DIR] [--repo DIR]
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from outrider.map import build_map, render_html, render_svg  # noqa: E402
from outrider.signals import FileSignals, build_signals  # noqa: E402
from outrider.transcripts import DEFAULT_PROJECTS_DIR, load_sessions  # noqa: E402

DISPLAY_NAME = "outrider"


def tracked_files(repo: Path) -> set[str]:
    """Repo-relative POSIX paths that git tracks."""
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo,
        capture_output=True,
        check=True,
    )
    return {p for p in result.stdout.decode("utf-8", errors="replace").split("\0") if p}


def keep_tracked(signals: dict[str, FileSignals], tracked: set[str]) -> dict[str, FileSignals]:
    """Drop every file git does not track (private, ignored or deleted files)."""
    return {path: sig for path, sig in signals.items() if path in tracked}


def build_demo(repo: Path, projects_dir: Path, tracked: set[str], generated_at: str) -> dict:
    sessions = load_sessions(projects_dir=projects_dir, repo=repo)
    signals = keep_tracked(build_signals(sessions, str(repo)), tracked)
    messages = sum(len(s.messages) for s in sessions)
    data = build_map(signals, str(repo), sessions=len(sessions), messages=messages, generated_at=generated_at)
    data["repo"] = DISPLAY_NAME
    data["note"] = f"snapshot of Outrider's own build sessions, {generated_at[:10]}"
    return data


LEVEL_COLOURS_HEX = {"hard": "#d64545", "medium": "#d99a2b", "easy": "#2f9e6b"}


def update_hero(index_html: str, data: dict) -> str:
    """Rewrite the landing page's hero preview numbers and donut from the demo map data."""
    import re

    total = len(data["files"])
    counts = {lvl: sum(f["level"] == lvl for f in data["files"]) for lvl in ("hard", "medium", "easy")}
    out = re.sub(r'(data-stat="files">)\d+(<)', rf"\g<1>{total}\2", index_html)
    for lvl in ("hard", "medium"):
        out = re.sub(rf'(data-stat="{lvl}">)\d+(<)', rf"\g<1>{counts[lvl]}\2", out)
    stops, start = [], 0.0
    for lvl in ("hard", "medium", "easy"):
        pct = round(counts[lvl] / total * 100) if total else 0
        out = re.sub(rf'(data-pct="{lvl}">)\d+%(<)', rf"\g<1>{pct}%\2", out)
        end = start + (counts[lvl] / total * 360 if total else 0)
        if counts[lvl]:
            stops.append(f"{LEVEL_COLOURS_HEX[lvl]} {round(start, 1)}deg {round(end, 1)}deg")
        start = end
    return re.sub(r"conic-gradient\([^)]*\)", "conic-gradient(" + ", ".join(stops) + ")", out, count=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--projects-dir", default=str(DEFAULT_PROJECTS_DIR))
    parser.add_argument("--repo", default=str(ROOT))
    parser.add_argument("--out-dir", default=str(ROOT / "docs"))
    args = parser.parse_args(argv)

    repo = Path(args.repo)
    if repo.exists():
        repo = repo.resolve()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = build_demo(repo, Path(args.projects_dir), tracked_files(repo), stamp)
    if not data["files"]:
        print("make_demo: no tracked files found in the transcripts; nothing written", file=sys.stderr)
        return 1

    out = Path(args.out_dir)
    (out / "demo").mkdir(parents=True, exist_ok=True)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    (out / "demo" / "map.html").write_text(render_html(data), encoding="utf-8")
    (out / "assets" / "treemap.svg").write_text(render_svg(data), encoding="utf-8")
    index = out / "index.html"
    if index.is_file():
        index.write_text(update_hero(index.read_text(encoding="utf-8"), data), encoding="utf-8")
    levels = {lvl: sum(f["level"] == lvl for f in data["files"]) for lvl in ("hard", "medium", "easy")}
    print(f"demo map: {len(data['files'])} files, {data['sessions']} sessions, levels {levels}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
