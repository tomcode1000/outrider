"""Tests for per-file difficulty signals: every rule and the score."""

from pathlib import Path

import pytest

from outrider.signals import (
    HARD_THRESHOLD,
    MEDIUM_THRESHOLD,
    SATURATE_REEDITS,
    SATURATE_REVISIT_SESSIONS,
    SATURATE_TEST_FAILURES,
    SATURATE_TOOL_ERRORS,
    WEIGHT_REEDITS,
    WEIGHT_REVISIT_SESSIONS,
    WEIGHT_STRONG_SHARE,
    WEIGHT_TEST_FAILURES,
    WEIGHT_TOOL_ERRORS,
    FileSignals,
    build_signals,
    is_fast_model,
    is_test_command,
    level_for,
    resolve_in_repo,
    score_file,
    test_result_failed as failure_detected,
)
from outrider.transcripts import AssistantMessage, Session, ToolCall, ToolResult

REPO = "c:/work/demo"
FAST = "deepseek-v4p1-flash-1214-ultrafast"
STRONG = "claude-opus-5-5"


def call(cid, name, **inp):
    return ToolCall(id=cid, name=name, input=inp)


def msg(mid, model, *calls):
    return AssistantMessage(id=mid, model=model, timestamp=None, tool_calls=tuple(calls))


def ok(cid):
    return ToolResult(tool_use_id=cid, content="ok", is_error=False)


def err(cid):
    return ToolResult(tool_use_id=cid, content="boom", is_error=True)


def session(messages, results=(), cwd=REPO, name="s1.jsonl"):
    return Session(
        path=Path(name),
        session_id=name,
        cwd=cwd,
        git_branch=None,
        messages=list(messages),
        results={r.tool_use_id: r for r in results},
    )


# --- model tiers -------------------------------------------------------------


@pytest.mark.parametrize(
    "model",
    [
        "deepseek-v4p1-flash-1214-ultrafast",
        "kimi-k3p1-pro-ultrafast",
        "gpt-4o-mini",
        "gemini-nano",
        "claude-haiku-5-5",
        "llama-small",
        "qwen-lite",
        "mistral-turbo",
        "ULTRAFAST-MODEL",
    ],
)
def test_fast_models(model):
    assert is_fast_model(model) is True


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-opus-4-8", "gpt-5", "deepseek-v4p1-pro"])
def test_strong_models(model):
    assert is_fast_model(model) is False


@pytest.mark.parametrize("model", [None, "", "<synthetic>"])
def test_unknown_models(model):
    assert is_fast_model(model) is None


# --- test command detection --------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "pytest",
        "pytest -q tests/",
        "py.test",
        "python -m pytest -x",
        "python3.12 -m unittest discover",
        "tox",
        "nox",
        "nosetests",
        "npm test",
        "npm run test",
        "pnpm test",
        "yarn test",
        "bun test",
        "npx jest",
        "npx vitest run",
        "jest --watch",
        "vitest",
        "mocha",
        "cargo test",
        "go test ./...",
        "dotnet test",
        "mvn test",
        "mvn -q verify test",
        "./gradlew test",
        "gradle test",
        "make test",
        "make check",
        "rspec",
        "phpunit",
        "ctest --output-on-failure",
        "cd app && pytest -q",
    ],
)
def test_test_commands(command):
    assert is_test_command(command) is True


@pytest.mark.parametrize(
    "command",
    [
        "",
        "ls -la",
        "git status",
        "git commit -m 'fix the test'",
        "python app.py",
        "npm install",
        "npm run build",
        "cargo build",
        "go build ./...",
        "make build",
        "mvn compile",
        "grep -r todo src",
        "cat pytest.ini",
    ],
)
def test_non_test_commands(command):
    assert is_test_command(command) is False


# --- path resolution ---------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "cwd", "expected"),
    [
        ("c:\\work\\demo\\app\\calc.py", REPO, "app/calc.py"),
        ("c:/work/demo/app/calc.py", REPO, "app/calc.py"),
        ('"c:/work/demo/app/calc.py"', REPO, "app/calc.py"),
        ("app/calc.py", "c:/work/demo", "app/calc.py"),
        ("calc.py", "c:/work/demo/app", "app/calc.py"),
        ("calc.py", None, "calc.py"),  # relative with no cwd resolves against the repo root
        ("app/calc.py", None, "app/calc.py"),
        ("/c/work/demo/app/calc.py", REPO, "app/calc.py"),
        ("c:/work/other/main.py", REPO, None),
        ("c:/work/demo2/app.py", REPO, None),
        ("../other/main.py", "c:/work/demo/app", "other/main.py"),  # stays inside the repo
        ("../../other/main.py", "c:/work/demo/app", None),  # escapes the repo
        ("", REPO, None),
        ("   ", REPO, None),
        ("c:/work/demo", REPO, None),  # the repo root is not a file
    ],
)
def test_resolve_in_repo(raw, cwd, expected):
    assert resolve_in_repo(raw, cwd, REPO) == expected


# --- build_signals: edits, errors, touches, sessions -------------------------


def test_edit_and_error_counts():
    s = session(
        [
            msg("m1", FAST, call("t1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("t2", "Edit", file_path="c:/work/demo/a.py")),
            msg("m3", FAST, call("t3", "Read", file_path="c:/work/demo/a.py")),
        ],
        [ok("t1"), err("t2"), ok("t3")],
    )
    sig = build_signals([s], REPO)["a.py"]
    assert sig.edits == 2
    assert sig.reedits == 1
    assert sig.tool_calls == 3
    assert sig.tool_errors == 1
    assert sig.touches == 3
    assert sig.sessions == 1


def test_touches_counted_once_per_message():
    s = session(
        [
            msg(
                "m1",
                FAST,
                call("t1", "Read", file_path="c:/work/demo/a.py"),
                call("t2", "Edit", file_path="c:/work/demo/a.py"),
                call("t3", "Write", file_path="c:/work/demo/a.py"),
            )
        ],
        [ok("t1"), ok("t2"), ok("t3")],
    )
    sig = build_signals([s], REPO)["a.py"]
    assert sig.touches == 1
    assert sig.tool_calls == 3
    assert sig.edits == 2
    assert sig.fast_messages == 1


def test_session_count_across_sessions():
    s1 = session([msg("m1", FAST, call("t1", "Edit", file_path="c:/work/demo/a.py"))], [ok("t1")], name="s1.jsonl")
    s2 = session([msg("m2", FAST, call("t2", "Read", file_path="c:/work/demo/a.py"))], [ok("t2")], name="s2.jsonl")
    sig = build_signals([s1, s2], REPO)["a.py"]
    assert sig.sessions == 2
    assert sig.revisit_sessions == 1
    assert sig.touches == 2


def test_model_share_counts_messages_touching_the_file():
    s = session(
        [
            msg("m1", FAST, call("t1", "Read", file_path="c:/work/demo/a.py")),
            msg("m2", STRONG, call("t2", "Edit", file_path="c:/work/demo/a.py")),
            msg("m3", STRONG, call("t3", "Read", file_path="c:/work/demo/a.py")),
            msg("m4", "<synthetic>", call("t4", "Read", file_path="c:/work/demo/a.py")),
        ],
        [ok("t1"), ok("t2"), ok("t3"), ok("t4")],
    )
    sig = build_signals([s], REPO)["a.py"]
    assert (sig.fast_messages, sig.strong_messages, sig.unknown_model_messages) == (1, 2, 1)
    assert sig.strong_share == pytest.approx(2 / 3)


def test_unknown_only_file_has_zero_strong_share():
    s = session([msg("m1", None, call("t1", "Read", file_path="c:/work/demo/a.py"))], [ok("t1")])
    sig = build_signals([s], REPO)["a.py"]
    assert sig.strong_share == 0.0
    assert sig.unknown_model_messages == 1


def test_files_outside_repo_are_ignored():
    s = session([msg("m1", FAST, call("t1", "Edit", file_path="c:/work/other/x.py"))], [ok("t1")])
    assert build_signals([s], REPO) == {}


def test_generic_path_key_is_not_a_file_target():
    # Grep's `path` is usually a directory; only file_path/notebook_path count.
    s = session([msg("m1", FAST, call("t1", "Grep", path="app"))], [ok("t1")])
    assert build_signals([s], REPO) == {}


def test_notebook_edit_counts_as_edit():
    s = session(
        [msg("m1", FAST, call("t1", "NotebookEdit", notebook_path="c:/work/demo/n.ipynb"))],
        [err("t1")],
    )
    sig = build_signals([s], REPO)["n.ipynb"]
    assert sig.edits == 1
    assert sig.tool_errors == 1


def test_relative_path_resolved_against_session_subdirectory():
    s = session(
        [msg("m1", FAST, call("t1", "Edit", file_path="calc.py"))],
        [ok("t1")],
        cwd="c:/work/demo/app",
    )
    assert list(build_signals([s], REPO)) == ["app/calc.py"]


def test_session_without_cwd_resolves_relative_to_repo():
    s = session([msg("m1", FAST, call("t1", "Edit", file_path="app/calc.py"))], [ok("t1")], cwd=None)
    assert list(build_signals([s], REPO)) == ["app/calc.py"]


def test_sidechain_calls_are_included():
    c = ToolCall(id="t1", name="Edit", input={"file_path": "c:/work/demo/a.py"}, is_sidechain=True)
    s = session([msg("m1", FAST, c)], [ok("t1")])
    assert build_signals([s], REPO)["a.py"].edits == 1


def test_call_without_result_is_not_an_error():
    s = session([msg("m1", FAST, call("t1", "Edit", file_path="c:/work/demo/a.py"))])
    sig = build_signals([s], REPO)["a.py"]
    assert sig.edits == 1
    assert sig.tool_errors == 0


# --- failure detection in test output ---------------------------------------


def result(cid, content, is_error=False):
    return ToolResult(tool_use_id=cid, content=content, is_error=is_error)


@pytest.mark.parametrize(
    "content",
    [
        "1 failed, 79 passed in 0.99s",  # seen in a real transcript with is_error unset
        "FAILED tests/test_x.py::test_a - AssertionError",
        "74 passing, 10 failing",
        "FAIL\tgithub.com/x/y\t0.3s",
        "Exit code 1\nsomething broke",
        "test result: FAILED. 1 passed; 1 failed; 0 ignored",
        "Tests:       1 failed, 2 total",
        "10 failed, 74 passed in 1.54s",
    ],
)
def test_failure_output_is_detected(content):
    assert failure_detected(result("t1", content)) is True


@pytest.mark.parametrize(
    "content",
    [
        "80 passed in 1.22s",
        "0 failed, 5 passed",
        "5 passed, 1 skipped",
        "OK",
        "",
        "exit code 0",
        "All 12 tests passed",
    ],
)
def test_passing_output_is_not_a_failure(content):
    assert failure_detected(result("t1", content)) is False


def test_is_error_flag_alone_counts_as_failure():
    assert failure_detected(result("t1", "", is_error=True)) is True


def test_missing_result_is_not_a_failure():
    assert failure_detected(None) is False


def test_failed_test_detected_from_output_without_is_error():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "Bash", command="pytest -q")),
        ],
        [ok("e1"), result("b1", "1 failed, 79 passed in 0.99s")],
    )
    assert build_signals_one(s)["a.py"].test_failures == 1


def build_signals_one(s):
    return build_signals([s], REPO)


def test_passing_output_clears_pending_edits():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "Bash", command="pytest -q")),
            msg("m3", FAST, call("e2", "Edit", file_path="c:/work/demo/b.py")),
            msg("m4", FAST, call("b2", "Bash", command="pytest -q")),
        ],
        [ok("e1"), result("b1", "80 passed in 1.2s"), ok("e2"), result("b2", "1 failed, 80 passed")],
    )
    signals = build_signals_one(s)
    assert signals["a.py"].test_failures == 0
    assert signals["b.py"].test_failures == 1


def test_tool_errors_still_require_the_is_error_flag():
    # Only test commands read output text; ordinary tool errors use is_error.
    s = session(
        [msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py"))],
        [result("e1", "Error: something went wrong")],
    )
    assert build_signals_one(s)["a.py"].tool_errors == 0


# --- test failure attribution ------------------------------------------------


def test_failed_test_charges_files_edited_before_it():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "Bash", command="pytest -q")),
        ],
        [ok("e1"), err("b1")],
    )
    signals = build_signals([s], REPO)
    assert signals["a.py"].test_failures == 1


def test_passing_test_charges_nothing_and_clears_pending():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "Bash", command="pytest -q")),
            msg("m3", FAST, call("b2", "Bash", command="pytest -q")),
        ],
        [ok("e1"), ok("b1"), err("b2")],
    )
    # a.py was already validated by the passing run, so the later failure is not charged to it.
    assert build_signals([s], REPO)["a.py"].test_failures == 0


def test_failure_after_pass_only_charges_new_edits():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="a.py")),
            msg("m2", FAST, call("b1", "Bash", command="pytest -q")),
            msg("m3", FAST, call("e2", "Edit", file_path="c:/work/demo/b.py")),
            msg("m4", FAST, call("b2", "Bash", command="pytest -q")),
        ],
        [ok("e1"), ok("b1"), ok("e2"), err("b2")],
    )
    signals = build_signals([s], REPO)
    assert signals["a.py"].test_failures == 0
    assert signals["b.py"].test_failures == 1


def test_repeated_failures_accumulate_per_file():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "Bash", command="pytest")),
            msg("m3", FAST, call("e2", "Edit", file_path="c:/work/demo/b.py")),
            msg("m4", FAST, call("b2", "Bash", command="pytest")),
            msg("m5", FAST, call("b3", "Bash", command="pytest")),
        ],
        [ok("e1"), err("b1"), ok("e2"), err("b2"), err("b3")],
    )
    signals = build_signals([s], REPO)
    # a.py was edited before all three failing runs; b.py before the last two.
    assert signals["a.py"].test_failures == 3
    assert signals["b.py"].test_failures == 2


def test_failure_with_no_pending_edits_charges_nobody():
    s = session([msg("m1", FAST, call("b1", "Bash", command="pytest"))], [err("b1")])
    assert build_signals([s], REPO) == {}


def test_non_test_bash_failure_is_not_a_test_failure():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "Bash", command="python app.py")),
        ],
        [ok("e1"), err("b1")],
    )
    assert build_signals([s], REPO)["a.py"].test_failures == 0


def test_powershell_test_command_is_recognised():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "PowerShell", command="python -m pytest")),
        ],
        [ok("e1"), err("b1")],
    )
    assert build_signals([s], REPO)["a.py"].test_failures == 1


def test_edit_after_failure_stays_pending_for_next_test():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/a.py")),
            msg("m2", FAST, call("b1", "Bash", command="pytest")),
            msg("m3", FAST, call("e2", "Edit", file_path="c:/work/demo/a.py")),
            msg("m4", FAST, call("b2", "Bash", command="pytest")),
        ],
        [ok("e1"), err("b1"), ok("e2"), err("b2")],
    )
    assert build_signals([s], REPO)["a.py"].test_failures == 2


# --- scoring -----------------------------------------------------------------


def test_weights_sum_to_one():
    total = WEIGHT_TOOL_ERRORS + WEIGHT_TEST_FAILURES + WEIGHT_REEDITS + WEIGHT_REVISIT_SESSIONS + WEIGHT_STRONG_SHARE
    assert total == pytest.approx(1.0)


def test_untouched_file_scores_zero():
    assert score_file(FileSignals(path="a.py")) == 0.0
    assert FileSignals(path="a.py").level == "easy"


def test_read_only_file_without_errors_scores_zero():
    sig = FileSignals(path="a.py", tool_calls=5, touches=5, sessions=3, strong_messages=2)
    assert sig.score == 0.0


def test_single_tool_error_score():
    sig = FileSignals(path="a.py", edits=1, tool_errors=1, fast_messages=1)
    assert sig.score == round(100 * WEIGHT_TOOL_ERRORS / SATURATE_TOOL_ERRORS, 1)


def test_tool_errors_saturate():
    few = FileSignals(path="a.py", edits=1, tool_errors=3)
    many = FileSignals(path="a.py", edits=1, tool_errors=50)
    assert few.score == many.score


def test_test_failures_saturate():
    few = FileSignals(path="a.py", edits=1, test_failures=2)
    many = FileSignals(path="a.py", edits=1, test_failures=20)
    assert few.score == many.score


def test_reedits_saturate():
    few = FileSignals(path="a.py", edits=1 + SATURATE_REEDITS)
    many = FileSignals(path="a.py", edits=1 + 20)
    assert few.score == many.score
    assert FileSignals(path="a.py", edits=1).reedits == 0
    assert FileSignals(path="a.py", edits=0).reedits == 0


def test_revisit_sessions_saturate():
    few = FileSignals(path="a.py", edits=1, sessions=1 + SATURATE_REVISIT_SESSIONS)
    many = FileSignals(path="a.py", edits=1, sessions=30)
    assert few.score == many.score
    assert FileSignals(path="a.py", edits=1, sessions=1).revisit_sessions == 0
    assert FileSignals(path="a.py", edits=1, sessions=0).revisit_sessions == 0


def test_strong_share_adds_its_weight():
    fast = FileSignals(path="a.py", edits=1, fast_messages=4)
    strong = FileSignals(path="a.py", edits=1, strong_messages=4)
    assert strong.score - fast.score == pytest.approx(100 * WEIGHT_STRONG_SHARE, abs=0.2)


def test_max_score_is_100():
    sig = FileSignals(
        path="a.py",
        edits=10,
        tool_errors=10,
        test_failures=10,
        sessions=10,
        strong_messages=5,
    )
    assert sig.score == 100.0
    assert sig.level == "hard"


def test_score_never_exceeds_100_with_huge_values():
    sig = FileSignals(path="a.py", edits=10_000, tool_errors=10_000, test_failures=10_000, sessions=10_000, strong_messages=10_000)
    assert sig.score == 100.0


def test_exact_combined_score():
    # Saturate every term except strong share (all strong) -> exactly 100.
    sig = FileSignals(
        path="a.py",
        edits=1 + SATURATE_REEDITS,
        tool_errors=int(SATURATE_TOOL_ERRORS),
        test_failures=int(SATURATE_TEST_FAILURES),
        sessions=1 + SATURATE_REVISIT_SESSIONS,
        strong_messages=1,
    )
    assert sig.score == 100.0


@pytest.mark.parametrize(
    ("score", "level"),
    [(100.0, "hard"), (HARD_THRESHOLD, "hard"), (HARD_THRESHOLD - 0.1, "medium"), (MEDIUM_THRESHOLD, "medium"), (MEDIUM_THRESHOLD - 0.1, "easy"), (0.0, "easy")],
)
def test_level_thresholds(score, level):
    assert level_for(score) == level


def test_more_struggle_scores_higher():
    easy = FileSignals(path="a.py", edits=1, fast_messages=1)
    medium = FileSignals(path="a.py", edits=3, tool_errors=1, fast_messages=1)
    hard = FileSignals(path="a.py", edits=5, tool_errors=3, test_failures=2, sessions=3, strong_messages=2)
    assert easy.score < medium.score < hard.score


def test_signals_sorted_by_score_then_path():
    s = session(
        [
            msg("m1", FAST, call("e1", "Edit", file_path="c:/work/demo/easy.py")),
            msg("m2", FAST, call("e2", "Edit", file_path="c:/work/demo/hard.py")),
            msg("m3", FAST, call("e3", "Edit", file_path="c:/work/demo/hard.py")),
            msg("m4", FAST, call("e4", "Edit", file_path="c:/work/demo/tie_b.py")),
            msg("m5", FAST, call("e5", "Edit", file_path="c:/work/demo/tie_a.py")),
        ],
        [ok("e1"), err("e2"), err("e3"), ok("e4"), ok("e5")],
    )
    assert list(build_signals([s], REPO)) == ["hard.py", "easy.py", "tie_a.py", "tie_b.py"]


def test_build_signals_empty_input():
    assert build_signals([], REPO) == {}
