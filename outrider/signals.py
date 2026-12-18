"""Turn parsed sessions into per-file difficulty signals.

Every rule here is deliberately simple and explainable:

* **edits** - Edit/Write/MultiEdit/NotebookEdit calls naming the file.
* **tool_errors** - calls naming the file whose tool result came back with
  ``is_error``.
* **test_failures** - a Bash/PowerShell test command that failed, charged to
  every file edited since the last passing test command in that session (an
  edit stays "unvalidated" until a test run passes).
* **touches** - assistant messages that named the file (one per message, even
  if the message touched it several times).
* **sessions** - distinct transcript files that touched it; more than one means
  the file keeps coming back across sessions.
* **strong_share** - of the messages that touched the file, the share served by
  a non-fast model (e.g. a Nexus Auto pick that needed a stronger model).

The score combines them into 0-100; see :func:`score_file`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .transcripts import Session, ToolResult, to_repo_relative

#: Substrings that mark an ultra-fast / small model. Matched case-insensitively.
FAST_MODEL_MARKERS = (
    "ultrafast",
    "flash",
    "mini",
    "nano",
    "small",
    "lite",
    "haiku",
    "turbo",
)

#: Models that are local markers, not a routing choice.
_SYNTHETIC_MODELS = frozenset({"<synthetic>"})


def is_fast_model(model: str | None) -> bool | None:
    """``True`` for an ultra-fast model, ``False`` for a stronger one, ``None``
    when the model is unknown or synthetic (excluded from the share)."""
    if not model or model in _SYNTHETIC_MODELS:
        return None
    lowered = model.lower()
    return any(marker in lowered for marker in FAST_MODEL_MARKERS)


#: Tools whose ``command`` input may run tests.
SHELL_TOOLS = frozenset({"Bash", "PowerShell"})

#: Commands that run a test suite.
TEST_COMMAND_RE = re.compile(
    r"""(?x)
      \b(?:pytest(?!\.)|py\.test|tox|nox|nosetests|jest|vitest|mocha|rspec|phpunit|ctest)\b
    | \bpython[0-9.]*\s+-m\s+(?:pytest|unittest)\b
    | \b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b
    | \bnpx\s+(?:jest|vitest|mocha)\b
    | \bcargo\s+test\b
    | \bgo\s+test\b
    | \bdotnet\s+test\b
    | \bmvn\b.*\btest\b
    | \bgradlew?\b.*\btest\b
    | \bmake\s+(?:test|check)\b
    """
)

#: Output of a test command that failed even though the tool did not flag
#: ``is_error`` (seen in real transcripts: "1 failed, 79 passed").
FAILURE_OUTPUT_RE = re.compile(
    r"""(?mx)
      \b[1-9]\d*\s+(?i:failed|failing)\b
    | \bFAILED\b
    | ^FAIL\b
    | \b(?i:exit\s+code)\s+[1-9]\d*\b
    """,
)

# Score weights (sum to 1.0) and the raw value at which each term saturates.
WEIGHT_TOOL_ERRORS = 0.35
WEIGHT_TEST_FAILURES = 0.25
WEIGHT_REEDITS = 0.15
WEIGHT_REVISIT_SESSIONS = 0.15
WEIGHT_STRONG_SHARE = 0.10

SATURATE_TOOL_ERRORS = 3.0
SATURATE_TEST_FAILURES = 2.0
SATURATE_REEDITS = 3.0
SATURATE_REVISIT_SESSIONS = 2.0

#: Score thresholds for the heat map.
HARD_THRESHOLD = 60.0
MEDIUM_THRESHOLD = 30.0

_ABS_PATH_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")


@dataclass
class FileSignals:
    """What the transcripts say about one file."""

    path: str
    edits: int = 0
    tool_calls: int = 0
    tool_errors: int = 0
    test_failures: int = 0
    touches: int = 0
    sessions: int = 0
    fast_messages: int = 0
    strong_messages: int = 0
    unknown_model_messages: int = 0

    @property
    def reedits(self) -> int:
        """Edits beyond the first one."""
        return max(self.edits - 1, 0)

    @property
    def revisit_sessions(self) -> int:
        """Sessions beyond the first that touched the file."""
        return max(self.sessions - 1, 0)

    @property
    def strong_share(self) -> float:
        known = self.fast_messages + self.strong_messages
        return self.strong_messages / known if known else 0.0

    @property
    def score(self) -> float:
        return score_file(self)

    @property
    def level(self) -> str:
        return level_for(self.score)


def is_test_command(command: str) -> bool:
    """True if a shell command looks like it runs a test suite."""
    return bool(TEST_COMMAND_RE.search(command or ""))


def test_result_failed(result: ToolResult | None) -> bool:
    """True if a test command's result reports failure.

    Uses the tool's ``is_error`` flag, and also reads the output because real
    transcripts contain failing test runs that came back with ``is_error``
    unset.
    """
    if result is None:
        return False
    return result.is_error or bool(FAILURE_OUTPUT_RE.search(result.content))


def resolve_in_repo(raw_path: str, cwd: str | None, repo: str) -> str | None:
    """Map a path as the model wrote it to a repo-relative POSIX path.

    Relative paths are resolved against the session ``cwd`` (or the repo root
    when the session has none). Paths outside the repo return ``None``.
    """
    raw = (raw_path or "").strip().strip('"').strip("'")
    if not raw:
        return None
    if not _ABS_PATH_RE.match(raw):
        base = (cwd or repo).rstrip("\\/")
        raw = f"{base}/{raw}"
    rel = to_repo_relative(raw, repo)
    return rel or None


def score_file(sig: FileSignals) -> float:
    """Combine signals into a 0-100 difficulty score.

    Each term is capped at its saturation point, so one bad file cannot run
    away with the score. A file nobody edited or had errors on scores 0.
    """
    if sig.edits == 0 and sig.tool_errors == 0 and sig.test_failures == 0:
        return 0.0
    terms = (
        WEIGHT_TOOL_ERRORS * min(sig.tool_errors / SATURATE_TOOL_ERRORS, 1.0),
        WEIGHT_TEST_FAILURES * min(sig.test_failures / SATURATE_TEST_FAILURES, 1.0),
        WEIGHT_REEDITS * min(sig.reedits / SATURATE_REEDITS, 1.0),
        WEIGHT_REVISIT_SESSIONS * min(sig.revisit_sessions / SATURATE_REVISIT_SESSIONS, 1.0),
        WEIGHT_STRONG_SHARE * sig.strong_share,
    )
    return round(100.0 * min(sum(terms), 1.0), 1)


def level_for(score: float) -> str:
    if score >= HARD_THRESHOLD:
        return "hard"
    if score >= MEDIUM_THRESHOLD:
        return "medium"
    return "easy"


def build_signals(sessions: Iterable[Session], repo: str) -> dict[str, FileSignals]:
    """Per-file signals for every file in ``repo`` that any session named."""
    files: dict[str, FileSignals] = {}
    session_files: dict[str, set[str]] = {}

    def get(rel: str) -> FileSignals:
        sig = files.get(rel)
        if sig is None:
            sig = files[rel] = FileSignals(path=rel)
        return sig

    for session in sessions:
        session_key = str(session.path)
        touched_this_session = session_files.setdefault(session_key, set())
        # Files edited since the previous test command in this session.
        pending_edits: set[str] = set()

        for message in session.messages:
            message_files: set[str] = set()
            for call in message.tool_calls:
                rels = []
                for raw in call.file_paths():
                    rel = resolve_in_repo(raw, session.cwd, repo)
                    if rel is not None:
                        rels.append(rel)

                result = session.result_for(call)
                failed = result is not None and result.is_error

                for rel in rels:
                    sig = get(rel)
                    sig.tool_calls += 1
                    if call.is_edit:
                        sig.edits += 1
                        pending_edits.add(rel)
                    if failed:
                        sig.tool_errors += 1
                    message_files.add(rel)
                    touched_this_session.add(rel)

                if call.name in SHELL_TOOLS:
                    command = call.input.get("command")
                    if isinstance(command, str) and is_test_command(command):
                        if test_result_failed(result):
                            # Pending edits stay pending until a test run passes,
                            # so re-running a failing suite keeps charging them.
                            for rel in pending_edits:
                                get(rel).test_failures += 1
                        else:
                            pending_edits.clear()

            for rel in message_files:
                sig = get(rel)
                sig.touches += 1
                if is_fast_model(message.model) is True:
                    sig.fast_messages += 1
                elif is_fast_model(message.model) is False:
                    sig.strong_messages += 1
                else:
                    sig.unknown_model_messages += 1

    for rels in session_files.values():
        for rel in rels:
            files[rel].sessions += 1

    return dict(sorted(files.items(), key=lambda item: (-item[1].score, item[0])))
