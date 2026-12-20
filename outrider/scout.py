"""The scout: a fast model explores the repo for a task, drafts claims, and
Outrider keeps only the claims that check out mechanically.

Claim kinds and how each is verified:

* ``fact``   - ``path`` + ``line`` (1-based) + ``quote``: the line at that
  number must match the quote (compared after stripping surrounding space).
* ``symbol`` - ``name`` in ``path``: the identifier must appear in the file.
* ``repro``  - ``command``: must be a test command, contain no shell
  operators, and actually fail (non-zero exit) when run in the repo.

Anything that does not verify is dropped from the briefing and listed as
dropped, with the reason.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .signals import FileSignals, is_test_command, resolve_in_repo
from .transcripts import normalize_path

MAX_CLAIMS = 25
#: Room for one scout reply; a ten-claim submission with notes needs well over 1,500 tokens.
SCOUT_MAX_TOKENS = 4096
MAX_READ_LINES = 200
MAX_TOOL_OUTPUT = 8000
MAX_GREP_MATCHES = 40
MAX_FILE_BYTES = 512_000
COMMAND_TIMEOUT = 120

SKIP_DIRS = frozenset({".git", ".outrider", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", "dist", "build"})

#: Shell metacharacters a repro command may not contain (no chaining, piping, redirects, substitution).
UNSAFE_COMMAND_RE = re.compile(r"[;&|<>`$\n\r]")
#: Identifiers, optionally dotted (``Class.method``).
SYMBOL_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")

SYSTEM_PROMPT = """You are Outrider's scout. You explore a codebase before a coding agent starts a task, and hand it a short, checked briefing.

Use the tools to look at real files and search the code. Do not guess. Be economical: a few targeted reads and greps are enough (aim for 3-4 rounds), then call submit_brief with a small list of claims (at most 10). The last round is forced to be submit_brief, so submit what you have checked rather than running out of rounds. Every claim is checked mechanically and unverified claims are dropped:
- {"kind": "fact", "path": "relative/path.py", "line": 12, "quote": "exact text of line 12", "note": "why it matters"}
- {"kind": "symbol", "path": "relative/path.py", "name": "function_or_class_name", "note": "why it matters"}
- {"kind": "repro", "command": "pytest tests/test_x.py::test_y -q", "note": "what fails and why"}

For "repro", only use a test command (pytest, npm test, go test, ...), with no shell operators like &&, ; or |. It must actually fail when run from the repo root.
Prefer few, specific claims over many vague ones. Paths must be relative to the repo root."""


@dataclass
class CommandResult:
    exit_code: int | None
    output: str
    error: str = ""


#: ``runner(command_argv, cwd, timeout) -> CommandResult``
Runner = Callable[[list[str], str, float], CommandResult]


def run_command(argv: list[str], cwd: str, timeout: float = COMMAND_TIMEOUT) -> CommandResult:
    """Run a repro command without a shell, capturing output."""
    try:
        proc = subprocess.run(
            argv,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return CommandResult(None, "", f"timed out after {timeout:.0f}s")
    except FileNotFoundError:
        return CommandResult(None, "", f"command not found: {argv[0] if argv else ''}")
    except OSError as exc:
        return CommandResult(None, "", f"could not run command: {exc}")
    output = (proc.stdout or "") + (proc.stderr or "")
    return CommandResult(proc.returncode, output[-4000:])


@dataclass
class Claim:
    kind: str
    path: str | None = None
    line: int | None = None
    quote: str | None = None
    name: str | None = None
    command: str | None = None
    note: str | None = None
    verified: bool = False
    reason: str = ""

    def summary(self) -> str:
        """One-line description used in the briefing."""
        if self.kind == "fact":
            text = f"`{self.path}:{self.line}` - `{self.quote}`"
        elif self.kind == "symbol":
            text = f"`{self.name}` in `{self.path}`"
        elif self.kind == "repro":
            text = f"`{self.command}` fails"
        else:
            text = f"{self.kind}: {self.reason}"
        if self.note:
            text += f" - {self.note}"
        return text


@dataclass
class Brief:
    task: str
    repo: str
    model: str | None
    steps: int = 0
    claims: list[Claim] = field(default_factory=list)
    hot_files: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None

    @property
    def verified(self) -> list[Claim]:
        return [c for c in self.claims if c.verified]

    @property
    def dropped(self) -> list[Claim]:
        return [c for c in self.claims if not c.verified]

    def to_dict(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "repo": self.repo,
            "model": self.model,
            "steps": self.steps,
            "verified": len(self.verified),
            "dropped": len(self.dropped),
            "claims": [asdict(c) for c in self.claims],
            "hot_files": self.hot_files,
            "error": self.error,
        }

    def render(self) -> str:
        return render_brief(self)


# --- safe repo file access ---------------------------------------------------


def _safe_repo_path(repo: str, raw_path: Any) -> tuple[Path | None, str | None]:
    """Resolve ``raw_path`` inside ``repo``; returns (path, error)."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, "path is required"
    rel = resolve_in_repo(raw_path, None, repo)
    if rel is None:
        return None, f"path is outside the repo or not a file: {raw_path}"
    target = (Path(repo) / rel).resolve()
    root = Path(repo).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return None, f"path is outside the repo: {raw_path}"
    if not target.is_file():
        return None, f"file not found: {rel}"
    return target, None


def _read_lines(target: Path) -> list[str]:
    with target.open("r", encoding="utf-8", errors="replace") as handle:
        return handle.read().splitlines()


def tool_read_file(repo: str, args: dict[str, Any]) -> str:
    target, error = _safe_repo_path(repo, args.get("path"))
    if error or target is None:
        return f"error: {error}"
    try:
        lines = _read_lines(target)
    except OSError as exc:
        return f"error: could not read file: {exc}"
    if not lines:
        return "(empty file)"
    start = args.get("start_line", 1)
    end = args.get("end_line", len(lines))
    if not isinstance(start, int) or not isinstance(end, int):
        return "error: start_line and end_line must be integers"
    start = max(1, start)
    end = min(len(lines), end, start + MAX_READ_LINES - 1)
    if start > len(lines):
        return f"error: file has only {len(lines)} lines"
    numbered = [f"{i}\t{lines[i - 1]}" for i in range(start, end + 1)]
    body = "\n".join(numbered)
    if len(body) > MAX_TOOL_OUTPUT:
        body = body[:MAX_TOOL_OUTPUT] + "\n... (truncated)"
    return body or "(empty file)"


def _iter_repo_files(repo: str) -> Iterable[Path]:
    root = Path(repo)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for filename in sorted(filenames):
            yield Path(dirpath) / filename


def tool_grep(repo: str, args: dict[str, Any]) -> str:
    pattern = args.get("pattern")
    if not isinstance(pattern, str) or not pattern:
        return "error: pattern is required"
    try:
        regex = re.compile(pattern)
    except re.error as exc:
        return f"error: invalid regex: {exc}"

    root = Path(repo)
    sub = args.get("path")
    search_root = root
    if isinstance(sub, str) and sub.strip():
        rel = resolve_in_repo(sub, None, repo)
        if rel is None:
            if normalize_path(sub) != normalize_path(repo) and sub.strip() not in (".", "./", ".\\"):
                return f"error: path is outside the repo: {sub}"
        else:
            search_root = root / rel

    matches: list[str] = []
    files = [search_root] if search_root.is_file() else list(_iter_repo_files(str(search_root)))
    for path in files:
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in data[:4096]:
            continue  # binary
        text = data.decode("utf-8", errors="replace")
        try:
            rel_path = path.relative_to(root).as_posix()
        except ValueError:
            rel_path = path.as_posix()
        for lineno, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                matches.append(f"{rel_path}:{lineno}: {line.strip()[:200]}")
                if len(matches) >= MAX_GREP_MATCHES:
                    return "\n".join(matches) + f"\n... (stopped at {MAX_GREP_MATCHES} matches)"
    return "\n".join(matches) or "no matches"


# --- verification ------------------------------------------------------------


def verify_claim(claim: Claim, repo: str, runner: Runner = run_command) -> Claim:
    """Check one claim mechanically; sets ``verified`` and ``reason``."""
    if claim.kind == "fact":
        target, error = _safe_repo_path(repo, claim.path)
        if error or target is None:
            claim.reason = error or "file not found"
            return claim
        if not isinstance(claim.line, int) or isinstance(claim.line, bool) or claim.line < 1:
            claim.reason = "line must be a positive integer"
            return claim
        if not isinstance(claim.quote, str) or not claim.quote.strip():
            claim.reason = "quote is required"
            return claim
        try:
            lines = _read_lines(target)
        except OSError as exc:
            claim.reason = f"could not read file: {exc}"
            return claim
        if claim.line > len(lines):
            claim.reason = f"file has only {len(lines)} lines"
            return claim
        actual = lines[claim.line - 1].strip()
        if actual != claim.quote.strip():
            shown = actual[:80] if actual else "(blank line)"
            claim.reason = f"line {claim.line} does not match the quote; it is: {shown}"
            return claim
        claim.verified = True
        claim.reason = f"line {claim.line} matches"
        return claim

    if claim.kind == "symbol":
        target, error = _safe_repo_path(repo, claim.path)
        if error or target is None:
            claim.reason = error or "file not found"
            return claim
        if not isinstance(claim.name, str) or not SYMBOL_RE.match(claim.name):
            claim.reason = "name must be a plain identifier"
            return claim
        try:
            lines = _read_lines(target)
        except OSError as exc:
            claim.reason = f"could not read file: {exc}"
            return claim
        parts = [re.escape(part) for part in claim.name.split(".")]
        symbol_re = re.compile(r"\b" + r"\s*\.\s*".join(parts) + r"\b")
        for lineno, line in enumerate(lines, start=1):
            if symbol_re.search(line):
                claim.verified = True
                claim.reason = f"found at line {lineno}"
                return claim
        claim.reason = f"{claim.name} not found in {claim.path}"
        return claim

    if claim.kind == "repro":
        command = claim.command
        if not isinstance(command, str) or not command.strip():
            claim.reason = "command is required"
            return claim
        command = command.strip()
        if UNSAFE_COMMAND_RE.search(command):
            claim.reason = "command rejected: shell operators are not allowed"
            return claim
        if not is_test_command(command):
            claim.reason = "command rejected: only test commands can be run"
            return claim
        try:
            argv = shlex.split(command, posix=(os.name != "nt"))
        except ValueError as exc:
            claim.reason = f"command rejected: {exc}"
            return claim
        if not argv:
            claim.reason = "command is required"
            return claim
        result = runner(argv, repo, COMMAND_TIMEOUT)
        if result.error:
            claim.reason = f"could not verify: {result.error}"
            return claim
        if result.exit_code == 0:
            claim.reason = "command passed (exit code 0), so it is not a failing repro"
            return claim
        claim.verified = True
        claim.reason = f"fails with exit code {result.exit_code}"
        return claim

    claim.reason = f"unknown claim kind: {claim.kind!r}"
    return claim


def claims_from_dicts(raw_claims: Any) -> list[Claim]:
    """Build Claim objects from whatever the model submitted."""
    claims: list[Claim] = []
    if not isinstance(raw_claims, list):
        return claims
    for item in raw_claims[:MAX_CLAIMS]:
        if not isinstance(item, dict):
            continue
        claims.append(
            Claim(
                kind=str(item.get("kind") or ""),
                path=item.get("path") if isinstance(item.get("path"), str) else None,
                line=item.get("line") if isinstance(item.get("line"), int) and not isinstance(item.get("line"), bool) else None,
                quote=item.get("quote") if isinstance(item.get("quote"), str) else None,
                name=item.get("name") if isinstance(item.get("name"), str) else None,
                command=item.get("command") if isinstance(item.get("command"), str) else None,
                note=item.get("note") if isinstance(item.get("note"), str) and item.get("note").strip() else None,
            )
        )
    return claims


# --- tool schema handed to the model ----------------------------------------


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


SCOUT_TOOLS: list[dict[str, Any]] = [
    _tool(
        "read_file",
        "Read a file in the repo, with line numbers. Paths are relative to the repo root.",
        {
            "path": {"type": "string"},
            "start_line": {"type": "integer"},
            "end_line": {"type": "integer"},
        },
        ["path"],
    ),
    _tool(
        "grep",
        "Search repo files with a regular expression. Returns path:line: text.",
        {"pattern": {"type": "string"}, "path": {"type": "string"}},
        ["pattern"],
    ),
    _tool(
        "submit_brief",
        "Submit the final list of claims for mechanical verification. Ends the exploration.",
        {
            "claims": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": ["fact", "symbol", "repro"]},
                        "path": {"type": "string"},
                        "line": {"type": "integer"},
                        "quote": {"type": "string"},
                        "name": {"type": "string"},
                        "command": {"type": "string"},
                        "note": {"type": "string"},
                    },
                    "required": ["kind"],
                },
            }
        },
        ["claims"],
    ),
]


def _user_prompt(task: str, hot_files: list[dict[str, Any]], max_steps: int = 10) -> str:
    parts = [f"Task the coding agent is about to start:\n{task.strip()}"]
    if hot_files:
        lines = []
        for item in hot_files:
            lines.append(
                f"- {item['path']} ({item['level']}, score {item['score']}: "
                f"edits {item['edits']}, tool errors {item['tool_errors']}, test failures {item['test_failures']})"
            )
        parts.append(
            "Files where coding agents have struggled in this repo, from earlier sessions. "
            "Look at these first if they are relevant to the task:\n" + "\n".join(lines)
        )
    parts.append(
        f"You have at most {max_steps} rounds. Explore briefly, then call submit_brief with your checked claims; "
        f"the final round is forced to submit_brief."
    )
    return "\n\n".join(parts)


def _arguments_broken(raw: Any) -> bool:
    """True when the model sent arguments as text that is not a JSON object (for example cut off mid-way)."""
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        return not isinstance(json.loads(raw), dict)
    except json.JSONDecodeError:
        return True


def _parse_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def scout_brief(
    task: str,
    repo: str,
    client: Any,
    *,
    hot_files: Iterable[FileSignals] | None = None,
    max_steps: int = 10,
    runner: Runner = run_command,
) -> Brief:
    """Run the scout loop for ``task`` and return the checked briefing."""
    repo = str(Path(repo).resolve()) if Path(repo).exists() else repo
    hot = [
        {
            "path": sig.path,
            "score": sig.score,
            "level": sig.level,
            "edits": sig.edits,
            "tool_errors": sig.tool_errors,
            "test_failures": sig.test_failures,
        }
        for sig in (hot_files or [])
    ]
    brief = Brief(task=task, repo=repo, model=None, hot_files=hot)

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _user_prompt(task, hot, max_steps)},
    ]
    submitted: list[dict[str, Any]] | None = None

    force_submit = {"type": "function", "function": {"name": "submit_brief"}}
    last_step = max_steps
    step = 0
    while step < last_step:
        step += 1
        tool_choice: Any = force_submit if step == last_step else "auto"
        response = client.chat(messages, tools=SCOUT_TOOLS, tool_choice=tool_choice, max_tokens=SCOUT_MAX_TOKENS)
        brief.steps = step
        brief.model = response.model or brief.model
        assistant_message: dict[str, Any] = {"role": "assistant", "content": response.content or ""}
        if response.tool_calls:
            assistant_message["tool_calls"] = response.tool_calls
        messages.append(assistant_message)
        if not response.tool_calls:
            break

        for call in response.tool_calls:
            function = call.get("function") or {}
            name = function.get("name") or ""
            args = _parse_arguments(function.get("arguments"))
            if name == "submit_brief" and _arguments_broken(function.get("arguments")):
                output = ("error: your submit_brief arguments were cut off or were not valid JSON, so nothing was received. "
                          "Call submit_brief again with fewer, shorter claims.")
                if step == last_step and last_step == max_steps:
                    last_step += 1  # one extra forced round to resubmit
            elif name == "submit_brief":
                submitted = args.get("claims") if isinstance(args.get("claims"), list) else []
                output = "Brief received."
            elif name == "read_file":
                output = tool_read_file(repo, args)
            elif name == "grep":
                output = tool_grep(repo, args)
            else:
                output = f"error: unknown tool {name!r}"
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "name": name,
                    "content": output[:MAX_TOOL_OUTPUT],
                }
            )
        if submitted is not None:
            break

    if submitted is None:
        brief.error = "scout did not submit a brief"
        return brief

    claims = claims_from_dicts(submitted)
    for claim in claims:
        verify_claim(claim, repo, runner=runner)
    brief.claims = claims
    return brief


def render_brief(brief: Brief) -> str:
    """Render the checked briefing as markdown for a coding agent to read."""
    lines: list[str] = [f"# Outrider briefing: {brief.task.strip()}", ""]
    meta = f"Scout model: {brief.model or 'unknown'} | steps: {brief.steps}"
    if brief.claims:
        meta += f" | claims: {len(brief.claims)} submitted, {len(brief.verified)} verified, {len(brief.dropped)} dropped"
    lines.append(meta)
    if brief.error:
        lines.append(f"Note: {brief.error}")
    if brief.hot_files:
        lines.append("")
        lines.append("Hot files (from your transcripts):")
        for item in brief.hot_files:
            lines.append(f"- {item['path']} - {item['level']} ({item['score']})")
    lines.append("")
    if brief.verified:
        lines.append("## Checked facts (verified mechanically)")
        for claim in brief.verified:
            lines.append(f"- {claim.summary()}")
    else:
        lines.append("## Checked facts")
        lines.append("- none verified")
    if brief.dropped:
        lines.append("")
        lines.append("## Dropped (did not verify)")
        for claim in brief.dropped:
            lines.append(f"- [{claim.kind or '?'}] {claim.reason}")
    return "\n".join(lines) + "\n"
