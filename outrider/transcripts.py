"""Read Claude Code session transcripts into structured turns, tool calls and results.

Transcript layout (checked against real files on this machine, 2026-12-18):

    ~/.claude/projects/<project-slug>/<session-id>.jsonl

Every line is one JSON object. The records Outrider uses:

* ``type == "assistant"`` - carries ``message.model`` (the model that served the
  turn, e.g. a Nexus Auto pick) and one content block per line. Blocks from the
  same API response (``thinking``, ``text``, ``tool_use``) share ``message.id``,
  so they are grouped back into a single :class:`AssistantMessage`.
* ``type == "user"`` with a ``tool_result`` block - pairs with a ``tool_use``
  by ``tool_use_id``; ``is_error`` marks a failed call.
* Top-level ``cwd``, ``gitBranch``, ``sessionId`` and ``timestamp``.

Other record types (``summary``, ``attachment``, ``api-request`` ...) are
ignored. Malformed lines never abort a parse; they are counted on the session.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PROJECTS_DIR = Path.home() / ".claude" / "projects"

#: Tools that change a file on disk.
EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
#: Tools that read a file without changing it.
READ_TOOLS = frozenset({"Read", "NotebookRead"})
#: Input keys that name a file path, in priority order.
PATH_INPUT_KEYS = ("file_path", "notebook_path", "path")
#: Input keys that name a file (not a directory).
FILE_PATH_KEYS = ("file_path", "notebook_path")


@dataclass(frozen=True)
class ToolCall:
    """One ``tool_use`` block, with the model that issued it."""

    id: str
    name: str
    input: Mapping[str, Any]
    timestamp: str | None = None
    message_id: str | None = None
    model: str | None = None
    is_sidechain: bool = False

    @property
    def is_edit(self) -> bool:
        return self.name in EDIT_TOOLS

    @property
    def is_read(self) -> bool:
        return self.name in READ_TOOLS

    def paths(self) -> list[str]:
        """Path arguments named by this call, exactly as the model wrote them."""
        found: list[str] = []
        for key in PATH_INPUT_KEYS:
            value = self.input.get(key)
            if isinstance(value, str) and value.strip():
                found.append(value)
        return found

    def file_paths(self) -> list[str]:
        """Path arguments that name a file (``file_path`` / ``notebook_path``).

        The generic ``path`` key is left out: on search tools it is usually a
        directory, not a file the agent worked on.
        """
        found: list[str] = []
        for key in FILE_PATH_KEYS:
            value = self.input.get(key)
            if isinstance(value, str) and value.strip():
                found.append(value)
        return found


@dataclass(frozen=True)
class ToolResult:
    """One ``tool_result`` block, paired to its call by ``tool_use_id``."""

    tool_use_id: str
    content: str
    is_error: bool
    timestamp: str | None = None


@dataclass(frozen=True)
class AssistantMessage:
    """One API response: a model, a timestamp and its tool calls."""

    id: str
    model: str | None
    timestamp: str | None
    tool_calls: tuple[ToolCall, ...] = ()
    has_text: bool = False
    is_sidechain: bool = False


@dataclass
class Session:
    """A parsed transcript file."""

    path: Path
    session_id: str | None
    cwd: str | None
    git_branch: str | None
    messages: list[AssistantMessage] = field(default_factory=list)
    results: dict[str, ToolResult] = field(default_factory=dict)
    malformed_lines: int = 0

    @property
    def tool_calls(self) -> list[ToolCall]:
        return [call for msg in self.messages for call in msg.tool_calls]

    def model_counts(self) -> Counter[str]:
        """Number of assistant messages served by each model."""
        return Counter(msg.model or "<unknown>" for msg in self.messages)

    def result_for(self, call: ToolCall) -> ToolResult | None:
        """The result paired with ``call``, or ``None`` if it never arrived."""
        return self.results.get(call.id) if call.id else None


def _flatten_content(content: Any) -> str:
    """Turn a tool_result ``content`` (string, block list or dict) into text."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, Mapping):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
                elif item.get("type") == "image":
                    parts.append("[image]")
        return "\n".join(parts)
    if isinstance(content, Mapping):
        text = content.get("text")
        return text if isinstance(text, str) else json.dumps(content, ensure_ascii=False)
    return str(content)


def _as_dict(value: Any) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def parse_session(path: str | Path) -> Session:
    """Parse one ``.jsonl`` transcript. Raises ``OSError`` if it cannot be read."""
    path = Path(path)
    cwd: str | None = None
    session_id: str | None = None
    git_branch: str | None = None
    malformed = 0

    messages: list[AssistantMessage] = []
    message_index: dict[str, int] = {}
    results: dict[str, ToolResult] = {}

    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for lineno, raw in enumerate(handle, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if not isinstance(record, dict):
                malformed += 1
                continue

            if cwd is None and isinstance(record.get("cwd"), str):
                cwd = record["cwd"]
            if session_id is None and isinstance(record.get("sessionId"), str):
                session_id = record["sessionId"]
            if git_branch is None and isinstance(record.get("gitBranch"), str):
                git_branch = record["gitBranch"]

            kind = record.get("type")
            if kind == "assistant":
                _ingest_assistant(record, lineno, messages, message_index)
            elif kind == "user":
                _ingest_user(record, results)

    return Session(
        path=path,
        session_id=session_id,
        cwd=cwd,
        git_branch=git_branch,
        messages=messages,
        results=results,
        malformed_lines=malformed,
    )


def _ingest_assistant(
    record: dict[str, Any],
    lineno: int,
    messages: list[AssistantMessage],
    message_index: dict[str, int],
) -> None:
    message = _as_dict(record.get("message"))
    if message is None:
        return

    timestamp = record.get("timestamp") if isinstance(record.get("timestamp"), str) else None
    model = message.get("model") if isinstance(message.get("model"), str) else None
    sidechain = bool(record.get("isSidechain"))
    message_id = message.get("id")
    if not isinstance(message_id, str) or not message_id:
        # No API id to group by: this line stands alone.
        message_id = f"{record.get('uuid') or 'line'}:{lineno}"

    content = message.get("content")
    calls: list[ToolCall] = []
    has_text = False
    if isinstance(content, str):
        has_text = bool(content.strip())
    elif isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                if isinstance(block.get("text"), str) and block["text"].strip():
                    has_text = True
            elif btype == "tool_use":
                call_id = block.get("id")
                call_input = _as_dict(block.get("input")) or {}
                calls.append(
                    ToolCall(
                        id=call_id if isinstance(call_id, str) else "",
                        name=block.get("name") if isinstance(block.get("name"), str) else "",
                        input=call_input,
                        timestamp=timestamp,
                        message_id=message_id,
                        model=model,
                        is_sidechain=sidechain,
                    )
                )

    if message_id in message_index:
        idx = message_index[message_id]
        existing = messages[idx]
        messages[idx] = AssistantMessage(
            id=existing.id,
            model=existing.model or model,
            timestamp=existing.timestamp or timestamp,
            tool_calls=existing.tool_calls + tuple(calls),
            has_text=existing.has_text or has_text,
            is_sidechain=existing.is_sidechain or sidechain,
        )
    else:
        message_index[message_id] = len(messages)
        messages.append(
            AssistantMessage(
                id=message_id,
                model=model,
                timestamp=timestamp,
                tool_calls=tuple(calls),
                has_text=has_text,
                is_sidechain=sidechain,
            )
        )


def _ingest_user(record: dict[str, Any], results: dict[str, ToolResult]) -> None:
    message = _as_dict(record.get("message"))
    if message is None:
        return
    content = message.get("content")
    if not isinstance(content, list):
        return  # a human prompt, not a tool result
    timestamp = record.get("timestamp") if isinstance(record.get("timestamp"), str) else None
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "tool_result":
            continue
        call_id = block.get("tool_use_id")
        if not isinstance(call_id, str) or not call_id or call_id in results:
            continue
        results[call_id] = ToolResult(
            tool_use_id=call_id,
            content=_flatten_content(block.get("content")),
            is_error=bool(block.get("is_error", False)),
            timestamp=timestamp,
        )


# --- paths and repos ---------------------------------------------------------

_GIT_BASH_DRIVE = re.compile(r"^/([A-Za-z])/(.*)$")


def normalize_path(value: str | Path) -> str:
    """Normalise a path so two spellings of the same place compare equal.

    Handles mixed separators, ``/c/Users/...`` git-bash spellings and (on
    Windows) letter case. Comparison only ever happens on one machine.
    """
    text = str(value).strip().strip('"').strip("'")
    if not text:
        return ""
    match = _GIT_BASH_DRIVE.match(text)
    if match:
        text = f"{match.group(1)}:/{match.group(2)}"
    text = text.replace("\\", "/")
    normalized = os.path.normcase(os.path.normpath(text))
    # Fold the drive letter on every platform: a Windows transcript read on
    # Linux still has to match "C:/repo" against "c:/repo".
    if len(normalized) >= 2 and normalized[1] == ":" and normalized[0].isalpha():
        normalized = normalized[0].lower() + normalized[1:]
    return normalized


def is_within(path: str | Path, root: str | Path) -> bool:
    """True if ``path`` is ``root`` itself or somewhere below it."""
    p = normalize_path(path)
    r = normalize_path(root)
    if not p or not r:
        return False
    return p == r or p.startswith(r + os.sep)


def to_repo_relative(path: str | Path, repo: str | Path) -> str | None:
    """Return ``path`` relative to ``repo`` in POSIX style, or ``None`` if outside."""
    p = normalize_path(path)
    r = normalize_path(repo)
    if not p or not r:
        return None
    if p == r:
        return ""
    prefix = r + os.sep
    if not p.startswith(prefix):
        return None
    return p[len(prefix) :].replace(os.sep, "/")


def find_transcript_files(projects_dir: str | Path | None = None) -> list[Path]:
    """All ``*.jsonl`` transcript files under the projects directory, sorted."""
    root = Path(projects_dir) if projects_dir is not None else DEFAULT_PROJECTS_DIR
    if not root.is_dir():
        return []
    return sorted(p for p in root.glob("*/*.jsonl") if p.is_file())


def session_matches_repo(session: Session, repo: str | Path) -> bool:
    """True when the session was started inside ``repo`` (or a subdirectory)."""
    return session.cwd is not None and is_within(session.cwd, repo)


def session_touches_repo(session: Session, repo: str | Path) -> bool:
    """True when any tool call in the session names a file inside ``repo``.

    Covers the common case of starting Claude Code in one folder and working
    on a project in another.
    """
    for call in session.tool_calls:
        for raw in call.file_paths():
            text = raw.strip().strip('"').strip("'")
            if is_within(text, repo):
                return True
    return False


def _mentions_repo(path: str | Path, repo: str | Path) -> bool:
    """Cheap pre-check: does the transcript text mention the repo folder name at all?"""
    name = Path(normalize_path(repo)).name
    if not name:
        return True
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    return name.lower().encode("utf-8") in data.lower()


_QUICK_CWD_RE = re.compile(r'"cwd"\s*:\s*"((?:[^"\\]|\\.)*)"')


def quick_cwd(path: str | Path) -> str | None:
    """Peek at the start of a transcript for its first ``cwd``.

    Returns ``None`` when the file cannot be read or no ``cwd`` appears in the
    first 64 KiB (callers then fall back to a full parse).
    """
    try:
        with Path(path).open("r", encoding="utf-8", errors="replace") as handle:
            chunk = handle.read(65536)
    except OSError:
        return None
    match = _QUICK_CWD_RE.search(chunk)
    if not match:
        return None
    try:
        value = json.loads('"' + match.group(1) + '"')
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, str) else None


def load_sessions(
    projects_dir: str | Path | None = None, repo: str | Path | None = None
) -> list[Session]:
    """Parse every transcript, optionally keeping only sessions from ``repo``.

    With ``repo`` set, a session counts if it started inside the repo or if
    any of its tool calls edited or read a file inside it. Transcripts that
    started elsewhere and never mention the repo folder are skipped without a
    full parse. Files that cannot be opened are skipped;
    malformed lines inside a file are counted on the returned session.
    """
    sessions: list[Session] = []
    for path in find_transcript_files(projects_dir):
        if repo is not None:
            peeked = quick_cwd(path)
            started_elsewhere = peeked is not None and not is_within(peeked, repo)
            if started_elsewhere and not _mentions_repo(path, repo):
                continue
        try:
            session = parse_session(path)
        except OSError:
            continue
        if repo is not None and not (session_matches_repo(session, repo) or session_touches_repo(session, repo)):
            continue
        sessions.append(session)
    return sessions


def iter_sessions_with_errors(
    projects_dir: str | Path | None = None,
) -> Iterator[tuple[Path, Session | None]]:
    """Like :func:`load_sessions` without the filter, but reports failures."""
    for path in find_transcript_files(projects_dir):
        try:
            yield path, parse_session(path)
        except OSError:
            yield path, None
