"""Tests for the before/after eval harness: tasks, tools, agent loop, grading, report."""

import json
from pathlib import Path

import pytest

from outrider import evaluate
from outrider.evaluate import (
    AGENT_SYSTEM_PROMPT,
    BRIEFING_HEADER,
    Task,
    TaskFileError,
    TaskResult,
    load_tasks,
    prepare_workspace,
    render_report,
    run_agent,
    run_eval,
    run_task,
    tool_edit_file,
    tool_run_tests,
)
from outrider.fireworks import ChatResponse, FireworksError

REPO_ROOT = Path(__file__).parents[1]
REAL_FIXTURE = REPO_ROOT / "evals" / "fixture"
REAL_TASKS = REPO_ROOT / "evals" / "tasks.json"
REAL_HIDDEN = REPO_ROOT / "evals" / "hidden"


@pytest.fixture
def mini(tmp_path):
    """A tiny fixture repo with one bug and one hidden test."""
    fixture = tmp_path / "fixture"
    (fixture / "pkg").mkdir(parents=True)
    (fixture / "tests").mkdir()
    (fixture / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (fixture / "pkg" / "mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (fixture / "tests" / "test_visible.py").write_text(
        "from pkg.mod import add\n\ndef test_zero():\n    assert add(0, 0) == 0\n", encoding="utf-8"
    )
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "t1.py").write_text("from pkg.mod import add\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8")
    tasks = [Task(id="t1", prompt="add(2, 3) returns -1; it should return 5", hot_files=("pkg/mod.py",), max_steps=4)]
    return {"fixture": fixture, "hidden": hidden, "tasks": tasks, "tmp": tmp_path}


def tc(call_id, name, args):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class ScriptedClient:
    """Plays back a list of ChatResponses (or a function of the messages)."""

    def __init__(self, responses):
        self.responses = list(responses) if not callable(responses) else responses
        self.calls = []
        self.model = "fake-model"

    def chat(self, messages, tools=None, **kwargs):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools, **kwargs})
        if callable(self.responses):
            return self.responses(messages, tools, kwargs)
        return self.responses.pop(0)


def good_fix_client():
    return ScriptedClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[tc("c1", "edit_file", {"path": "pkg/mod.py", "old_string": "return a - b", "new_string": "return a + b"})]),
            ChatResponse(content=None, model="m", tool_calls=[tc("c2", "submit", {})]),
        ]
    )


def wrong_fix_client():
    return ScriptedClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[tc("c1", "edit_file", {"path": "pkg/mod.py", "old_string": "return a - b", "new_string": "return a * b"})]),
            ChatResponse(content=None, model="m", tool_calls=[tc("c2", "submit", {})]),
        ]
    )


# --- load_tasks --------------------------------------------------------------


def test_load_real_tasks_and_fixture():
    tasks = load_tasks(REAL_TASKS, REAL_FIXTURE)
    assert len(tasks) == 10
    assert len({t.id for t in tasks}) == 10
    for task in tasks:
        assert (REAL_HIDDEN / f"{task.id}.py").is_file()
        assert task.hot_files


def test_load_hard_tasks_and_fixture():
    tasks = load_tasks(REPO_ROOT / "evals" / "tasks_hard.json", REPO_ROOT / "evals" / "fixture_hard")
    assert len(tasks) == 8
    for task in tasks:
        assert (REPO_ROOT / "evals" / "hidden_hard" / f"{task.id}.py").is_file()
        assert task.hot_files


@pytest.mark.parametrize("fixture_name", ["fixture", "fixture_hard"])
def test_seeded_fixture_visible_tests_pass(fixture_name, tmp_path):
    """The visible tests must be green on the seeded (buggy) repos."""
    import subprocess
    import sys

    ws = prepare_workspace(REPO_ROOT / "evals" / fixture_name, tmp_path, "seeded")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=ws,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_load_tasks_fields(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps({"tasks": [{"id": "a", "prompt": " do it ", "hot_files": ["x.py"], "max_steps": 3}]}), encoding="utf-8")
    [task] = load_tasks(path)
    assert task == Task(id="a", prompt="do it", hot_files=("x.py",), max_steps=3)


def test_load_tasks_defaults_and_bare_list(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps([{"id": "a", "prompt": "p"}]), encoding="utf-8")
    [task] = load_tasks(path)
    assert task.hot_files == ()
    assert task.max_steps == 8


def test_load_tasks_missing_or_bad_file(tmp_path):
    with pytest.raises(TaskFileError):
        load_tasks(tmp_path / "nope.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(TaskFileError, match="could not read"):
        load_tasks(bad)


@pytest.mark.parametrize(
    "payload",
    [
        {"tasks": []},
        {"tasks": "nope"},
        {},
        {"tasks": ["string"]},
        {"tasks": [{"prompt": "p"}]},
        {"tasks": [{"id": "a", "prompt": " "}]},
        {"tasks": [{"id": "a", "prompt": "p"}, {"id": "a", "prompt": "q"}]},
        {"tasks": [{"id": "a", "prompt": "p", "hot_files": "x.py"}]},
        {"tasks": [{"id": "a", "prompt": "p", "hot_files": [1]}]},
        {"tasks": [{"id": "a", "prompt": "p", "max_steps": 0}]},
        {"tasks": [{"id": "a", "prompt": "p", "max_steps": True}]},
        {"tasks": [{"id": "a", "prompt": "p", "max_steps": "3"}]},
    ],
)
def test_load_tasks_validation(tmp_path, payload):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(TaskFileError):
        load_tasks(path)


def test_load_tasks_checks_hot_files_against_fixture(tmp_path):
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps({"tasks": [{"id": "a", "prompt": "p", "hot_files": ["missing.py"]}]}), encoding="utf-8")
    with pytest.raises(TaskFileError, match="hot file not in fixture"):
        load_tasks(path, tmp_path)


# --- workspace and tools -----------------------------------------------------


def test_prepare_workspace_copies_and_ignores_caches(mini):
    src = mini["fixture"]
    (src / "__pycache__").mkdir()
    (src / "__pycache__" / "x.pyc").write_bytes(b"\x00")
    ws = prepare_workspace(src, mini["tmp"] / "work", "run1")
    assert (ws / "pkg" / "mod.py").is_file()
    assert not (ws / "__pycache__").exists()
    # A fresh copy replaces a previous one.
    (ws / "extra.txt").write_text("stale", encoding="utf-8")
    ws2 = prepare_workspace(src, mini["tmp"] / "work", "run1")
    assert not (ws2 / "extra.txt").exists()


def test_edit_file_replaces_once(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "e1")
    assert tool_edit_file(ws, {"path": "pkg/mod.py", "old_string": "return a - b", "new_string": "return a + b"}) == "edited pkg/mod.py"
    assert "return a + b" in (ws / "pkg" / "mod.py").read_text(encoding="utf-8")


def test_edit_file_rejects_missing_or_ambiguous_old_string(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "e2")
    assert "not found" in tool_edit_file(ws, {"path": "pkg/mod.py", "old_string": "nope", "new_string": "x"})
    (ws / "pkg" / "mod.py").write_text("a\nb\na\n", encoding="utf-8")
    assert "appears 2 times" in tool_edit_file(ws, {"path": "pkg/mod.py", "old_string": "a", "new_string": "c"})


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ({"path": "pkg/mod.py", "new_string": "x"}, "old_string is required"),
        ({"path": "pkg/mod.py", "old_string": "", "new_string": "x"}, "old_string is required"),
        ({"path": "pkg/mod.py", "old_string": "a"}, "new_string is required"),
        ({"path": "nope.py", "old_string": "a", "new_string": "b"}, "file not found"),
        ({"path": "../../outside.py", "old_string": "a", "new_string": "b"}, "outside the repo"),
        ({"old_string": "a", "new_string": "b"}, "path is required"),
    ],
)
def test_edit_file_errors(mini, args, expected):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "e3")
    out = tool_edit_file(ws, args)
    assert out.startswith("error:")
    assert expected in out


def test_run_tests_reports_pass_and_fail(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "r1")
    passing = tool_run_tests(ws)
    assert passing.startswith("exit code 0")
    (ws / "tests" / "test_break.py").write_text("def test_bad():\n    assert False\n", encoding="utf-8")
    failing = tool_run_tests(ws)
    assert failing.startswith("exit code 1")


# --- agent loop --------------------------------------------------------------


def test_agent_applies_edit_and_submits(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "a1")
    client = good_fix_client()
    transcript, steps, edits, model, error = run_agent(mini["tasks"][0], ws, client)
    assert (steps, edits, model, error) == (2, 1, "m", None)
    assert [c["name"] for c in transcript[0]["calls"]] == ["edit_file"]
    assert transcript[1]["calls"][0]["name"] == "submit"
    assert "return a + b" in (ws / "pkg" / "mod.py").read_text(encoding="utf-8")
    # The model saw the edit result and the original task.
    assert client.calls[0]["messages"][1]["content"] == mini["tasks"][0].prompt
    tool_msgs = [m for m in client.calls[1]["messages"] if m.get("role") == "tool"]
    assert tool_msgs[0]["content"] == "edited pkg/mod.py"


def test_agent_prompt_with_and_without_briefing(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "a2")
    baseline = ScriptedClient([ChatResponse(content=None, model="m", tool_calls=[tc("c1", "submit", {})])])
    run_agent(mini["tasks"][0], ws, baseline, briefing=None)
    sys_base = baseline.calls[0]["messages"][0]["content"]
    assert sys_base == AGENT_SYSTEM_PROMPT
    assert "THE BRIEF" not in sys_base

    briefed = ScriptedClient([ChatResponse(content=None, model="m", tool_calls=[tc("c1", "submit", {})])])
    run_agent(mini["tasks"][0], ws, briefed, briefing="THE BRIEF")
    sys_brief = briefed.calls[0]["messages"][0]["content"]
    assert sys_brief.startswith(AGENT_SYSTEM_PROMPT)
    assert BRIEFING_HEADER in sys_brief
    assert "THE BRIEF" in sys_brief


def test_agent_without_tool_call_stops_with_error(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "a3")
    client = ScriptedClient([ChatResponse(content="I think it is fine", model="m", tool_calls=[])])
    transcript, steps, edits, model, error = run_agent(mini["tasks"][0], ws, client)
    assert steps == 1
    assert error == "agent replied without calling a tool"
    assert edits == 0


def test_agent_handles_unknown_tool_and_bad_arguments(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "a4")
    client = ScriptedClient(
        [
            ChatResponse(
                content=None,
                model="m",
                tool_calls=[
                    tc("c1", "rm_rf", {}),
                    {"id": "c2", "type": "function", "function": {"name": "read_file", "arguments": "{oops"}},
                ],
            ),
            ChatResponse(content=None, model="m", tool_calls=[tc("c3", "submit", {})]),
        ]
    )
    transcript, _, _, _, error = run_agent(mini["tasks"][0], ws, client)
    assert error is None
    outputs = [c["output"] for c in transcript[0]["calls"]]
    assert any("unknown tool" in o for o in outputs)
    assert any("path is required" in o for o in outputs)


def test_agent_forces_submit_on_final_step(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "a5")
    client = ScriptedClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[tc("c1", "grep", {"pattern": "add"})]),
            ChatResponse(content=None, model="m", tool_calls=[tc("c2", "grep", {"pattern": "return"})]),
        ]
    )
    _, steps, _, _, error = run_agent(mini["tasks"][0], ws, client, max_steps=2)
    forced = {"type": "function", "function": {"name": "submit"}}
    assert [c["tool_choice"] for c in client.calls] == ["auto", forced]
    assert steps == 2
    assert error == "agent did not submit within the step limit"


def test_agent_reads_and_greps_the_workspace(mini):
    ws = prepare_workspace(mini["fixture"], mini["tmp"] / "work", "a6")
    client = ScriptedClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[tc("c1", "read_file", {"path": "pkg/mod.py"}), tc("c2", "grep", {"pattern": "return"})]),
            ChatResponse(content=None, model="m", tool_calls=[tc("c3", "submit", {})]),
        ]
    )
    transcript, _, _, _, _ = run_agent(mini["tasks"][0], ws, client)
    outputs = [c["output"] for c in transcript[0]["calls"]]
    assert "1\tdef add(a, b):" in outputs[0]
    assert "pkg/mod.py:2: return a - b" in outputs[1]


# --- run_task ----------------------------------------------------------------


def test_run_task_good_fix_passes(mini):
    result = run_task(mini["tasks"][0], mini["fixture"], mini["hidden"], good_fix_client(), "baseline", work_root=mini["tmp"] / "work")
    assert result.passed is True
    assert result.test_exit_code == 0
    assert result.steps == 2
    assert result.edits == 1
    assert result.model == "m"
    assert result.error is None
    ws = mini["tmp"] / "work" / "t1--baseline"
    assert (ws / "tests" / "test_hidden_t1.py").is_file()


def test_run_task_wrong_fix_fails_with_hidden_test_output(mini):
    result = run_task(mini["tasks"][0], mini["fixture"], mini["hidden"], wrong_fix_client(), "baseline", work_root=mini["tmp"] / "work")
    assert result.passed is False
    assert result.test_exit_code != 0
    assert "test_hidden_t1" in result.test_output


def test_run_task_leaves_the_fixture_untouched(mini):
    run_task(mini["tasks"][0], mini["fixture"], mini["hidden"], good_fix_client(), "baseline", work_root=mini["tmp"] / "work")
    assert "return a - b" in (mini["fixture"] / "pkg" / "mod.py").read_text(encoding="utf-8")
    assert not (mini["fixture"] / "tests" / "test_hidden_t1.py").exists()


def test_run_task_briefing_only_in_briefing_condition(mini):
    c1 = good_fix_client()
    run_task(mini["tasks"][0], mini["fixture"], mini["hidden"], c1, "baseline", briefing="SECRET BRIEF", work_root=mini["tmp"] / "work")
    assert "SECRET BRIEF" not in c1.calls[0]["messages"][0]["content"]
    c2 = good_fix_client()
    run_task(mini["tasks"][0], mini["fixture"], mini["hidden"], c2, "briefing", briefing="SECRET BRIEF", work_root=mini["tmp"] / "work")
    assert "SECRET BRIEF" in c2.calls[0]["messages"][0]["content"]


def test_run_task_api_exception_is_a_failed_run(mini):
    class Boom:
        model = "m"

        def chat(self, *a, **k):
            raise FireworksError("HTTP 503")

    result = run_task(mini["tasks"][0], mini["fixture"], mini["hidden"], Boom(), "baseline", work_root=mini["tmp"] / "work")
    assert result.passed is False
    assert result.steps == 0
    assert "FireworksError: HTTP 503" in result.error


def test_run_task_missing_hidden_test_raises(mini):
    task = Task(id="missing", prompt="p", hot_files=())
    with pytest.raises(TaskFileError, match="hidden test not found"):
        run_task(task, mini["fixture"], mini["hidden"], good_fix_client(), "baseline", work_root=mini["tmp"] / "work")


def test_run_task_uses_injected_clock(mini):
    ticks = iter([100.0, 112.5])
    result = run_task(
        mini["tasks"][0], mini["fixture"], mini["hidden"], good_fix_client(), "baseline",
        work_root=mini["tmp"] / "work", clock=lambda: next(ticks),
    )
    assert result.seconds == 12.5


def test_run_task_max_steps_override(mini):
    client = ScriptedClient(
        [ChatResponse(content=None, model="m", tool_calls=[tc("c1", "grep", {"pattern": "add"})]) for _ in range(1)]
    )
    result = run_task(mini["tasks"][0], mini["fixture"], mini["hidden"], client, "baseline", work_root=mini["tmp"] / "work", max_steps=1)
    assert result.steps == 1
    assert "did not submit" in result.error
    assert result.passed is False


# --- run_eval / report -------------------------------------------------------


def test_run_eval_briefing_beats_baseline(mini):
    def client_factory(messages, tools, kwargs):
        is_briefed = BRIEFING_HEADER in messages[0]["content"]
        last = messages[-1]
        if last.get("role") == "user":
            if is_briefed:
                return ChatResponse(content=None, model="m", tool_calls=[tc("c1", "edit_file", {"path": "pkg/mod.py", "old_string": "return a - b", "new_string": "return a + b"})])
            return ChatResponse(content=None, model="m", tool_calls=[tc("c1", "edit_file", {"path": "pkg/mod.py", "old_string": "return a - b", "new_string": "return a * b"})])
        return ChatResponse(content=None, model="m", tool_calls=[tc("c2", "submit", {})])

    client = ScriptedClient(client_factory)
    task2 = Task(id="t2", prompt="same bug again", hot_files=("pkg/mod.py",))
    (mini["hidden"] / "t2.py").write_text("from pkg.mod import add\n\ndef test_add():\n    assert add(4, 4) == 8\n", encoding="utf-8")
    ticks = iter(range(0, 1000))
    report = run_eval(
        [mini["tasks"][0], task2], mini["fixture"], mini["hidden"], client,
        briefings={"t1": "brief one", "t2": "brief two"}, work_root=mini["tmp"] / "work", clock=lambda: next(ticks),
    )
    assert report["summary"]["baseline"]["passed"] == 0
    assert report["summary"]["baseline"]["pass_rate"] == 0.0
    assert report["summary"]["briefing"]["passed"] == 2
    assert report["summary"]["briefing"]["pass_rate"] == 1.0
    assert report["summary"]["briefing"]["mean_steps"] == 2.0
    assert report["summary"]["briefing"]["mean_edits"] == 1.0
    assert len(report["results"]) == 4
    assert report["model"] == "fake-model"
    assert report["briefings"] == {"t1": "brief one", "t2": "brief two"}
    json.dumps(report)  # serialisable

    markdown = render_report(report)
    assert "| baseline | 0/2 | 0% |" in markdown
    assert "| briefing | 2/2 | 100% |" in markdown
    assert "| t1 | fail (2 steps" in markdown
    assert "| t1 | fail (2 steps, " in markdown and "| pass (2 steps, " in markdown


def test_run_eval_rejects_unknown_condition(mini):
    with pytest.raises(ValueError, match="unknown condition"):
        run_eval(mini["tasks"], mini["fixture"], mini["hidden"], good_fix_client(), {}, work_root=mini["tmp"] / "work", conditions=["magic"])


def test_run_eval_progress_callback(mini):
    messages = []
    run_eval(mini["tasks"], mini["fixture"], mini["hidden"], good_fix_client(), {"t1": "b"}, work_root=mini["tmp"] / "work", conditions=["baseline"], progress=messages.append)
    assert any("t1 ..." in m for m in messages)
    assert any("t1: PASS" in m for m in messages)


def test_render_report_with_partial_conditions():
    report = {
        "model": "m",
        "generated_at": "2026-12-18T00:00:00Z",
        "tasks": [{"id": "a"}],
        "summary": {"baseline": {"passed": 1, "total": 1, "pass_rate": 1.0, "mean_steps": 2.0, "mean_edits": 1.0, "mean_seconds": 0.5}},
        "results": [{"task_id": "a", "condition": "baseline", "passed": True, "steps": 2, "seconds": 0.5}],
    }
    markdown = render_report(report)
    assert "| baseline | 1/1 | 100% |" in markdown
    assert "briefing" not in markdown.split("| Task |")[1].replace("| Baseline | Briefing |", "")
    assert "| a | pass (2 steps, 0.5s) | — |" in markdown


def test_summarise_empty():
    assert evaluate._summarise([]) == {"passed": 0, "total": 0, "pass_rate": 0.0, "mean_steps": 0.0, "mean_seconds": 0.0, "mean_edits": 0.0}


# --- evaluate.main -----------------------------------------------------------


class FullFakeClient:
    """Answers scout calls with an empty brief and agent calls with the good fix."""

    model = "fake-model"
    api_key = "k"

    def __init__(self):
        self.calls = []

    def chat(self, messages, tools=None, **kwargs):
        self.calls.append(messages)
        tool_names = {t["function"]["name"] for t in (tools or [])}
        if "submit_brief" in tool_names:
            return ChatResponse(content=None, model="fake-model", tool_calls=[tc("s1", "submit_brief", {"claims": []})])
        last = messages[-1]
        if last.get("role") == "user":
            return ChatResponse(content=None, model="fake-model", tool_calls=[tc("c1", "edit_file", {"path": "pkg/mod.py", "old_string": "return a - b", "new_string": "return a + b"})])
        return ChatResponse(content=None, model="fake-model", tool_calls=[tc("c2", "submit", {})])


def _write_eval_inputs(tmp_path):
    tasks = tmp_path / "tasks.json"
    tasks.write_text(json.dumps({"tasks": [{"id": "t1", "prompt": "fix add", "hot_files": ["pkg/mod.py"]}]}), encoding="utf-8")
    return tasks


def test_main_writes_raw_report_and_markdown(tmp_path, capsys):
    fixture = tmp_path / "fixture"
    (fixture / "pkg").mkdir(parents=True)
    (fixture / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (fixture / "pkg" / "mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "t1.py").write_text("from pkg.mod import add\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8")
    tasks = _write_eval_inputs(tmp_path)
    out = tmp_path / "runs" / "eval.json"
    report_md = tmp_path / "report.md"

    code = evaluate.main(
        ["--fixture", str(fixture), "--tasks", str(tasks), "--hidden", str(hidden), "--work-dir", str(tmp_path / "work"), "--out", str(out), "--report", str(report_md)],
        client=FullFakeClient(),
    )
    stdout = capsys.readouterr().out
    assert code == 0
    assert "# Outrider eval" in stdout
    assert "| baseline | 1/1 | 100% |" in stdout
    assert out.is_file()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"]["briefing"]["passed"] == 1
    assert len(data["results"]) == 2
    assert data["results"][0]["transcript"][0]["calls"][0]["name"] == "edit_file"
    assert report_md.read_text(encoding="utf-8") == stdout


def test_main_without_api_key_exits_2(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    code = evaluate.main(["--fixture", str(REAL_FIXTURE), "--tasks", str(REAL_TASKS)])
    assert code == 2
    assert "FIREWORKS_API_KEY is not set" in capsys.readouterr().err


def test_main_bad_tasks_file_exits_2(tmp_path, capsys):
    code = evaluate.main(["--tasks", str(tmp_path / "missing.json")], client=FullFakeClient())
    assert code == 2
    assert "outrider eval:" in capsys.readouterr().err


def test_main_fireworks_error_exits_1(tmp_path, capsys):
    class Boom(FullFakeClient):
        def chat(self, *a, **k):
            raise FireworksError("HTTP 500")

    code = evaluate.main(
        ["--fixture", str(REAL_FIXTURE), "--tasks", str(REAL_TASKS), "--hidden", str(REAL_HIDDEN), "--work-dir", str(tmp_path / "work")],
        client=Boom(),
    )
    assert code == 1
    assert "HTTP 500" in capsys.readouterr().err


def test_load_briefings(tmp_path):
    path = tmp_path / "report.json"
    path.write_text(json.dumps({"briefings": {"a": "brief a", "b": "brief b"}}), encoding="utf-8")
    assert evaluate.load_briefings(path) == {"a": "brief a", "b": "brief b"}
    for bad in ['{"briefings": "nope"}', '{"briefings": {"a": 1}}', "{}", "[]"]:
        path.write_text(bad, encoding="utf-8")
        with pytest.raises(TaskFileError, match="no briefings map"):
            evaluate.load_briefings(path)
    with pytest.raises(TaskFileError, match="could not read"):
        evaluate.load_briefings(tmp_path / "missing.json")
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(TaskFileError, match="could not read"):
        evaluate.load_briefings(path)


def _eval_inputs(tmp_path):
    fixture = tmp_path / "fixture"
    (fixture / "pkg").mkdir(parents=True)
    (fixture / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (fixture / "pkg" / "mod.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    (hidden / "t1.py").write_text("from pkg.mod import add\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8")
    tasks = _write_eval_inputs(tmp_path)
    return fixture, hidden, tasks


def test_main_reuses_briefings_without_running_the_scout(tmp_path, capsys):
    fixture, hidden, tasks = _eval_inputs(tmp_path)
    previous = tmp_path / "previous.json"
    previous.write_text(json.dumps({"briefings": {"t1": "CUSTOM REUSED BRIEF"}}), encoding="utf-8")
    client = FullFakeClient()
    code = evaluate.main(
        ["--fixture", str(fixture), "--tasks", str(tasks), "--hidden", str(hidden), "--work-dir", str(tmp_path / "work"), "--reuse-briefings", str(previous)],
        client=client,
    )
    assert code == 0
    capsys.readouterr()
    # No message list should have carried the scout system prompt.
    assert not any("Outrider's scout" in (m[0]["content"] if m else "") for m in client.calls)
    assert any("CUSTOM REUSED BRIEF" in m[0]["content"] for m in client.calls)


def test_main_reuse_briefings_missing_task_exits_1(tmp_path, capsys):
    fixture, hidden, tasks = _eval_inputs(tmp_path)
    previous = tmp_path / "previous.json"
    previous.write_text(json.dumps({"briefings": {"other": "x"}}), encoding="utf-8")
    code = evaluate.main(
        ["--fixture", str(fixture), "--tasks", str(tasks), "--hidden", str(hidden), "--work-dir", str(tmp_path / "work"), "--reuse-briefings", str(previous)],
        client=FullFakeClient(),
    )
    assert code == 1
    assert "missing tasks: t1" in capsys.readouterr().err


def test_main_with_separate_fixer_model(tmp_path, capsys):
    fixture, hidden, tasks = _eval_inputs(tmp_path)
    scout = FullFakeClient()
    scout.model = "scout-model"
    fixer = FullFakeClient()
    fixer.model = "fixer-model"
    out = tmp_path / "report.json"
    code = evaluate.main(
        ["--fixture", str(fixture), "--tasks", str(tasks), "--hidden", str(hidden), "--work-dir", str(tmp_path / "work"), "--out", str(out)],
        client=scout,
        fixer_client=fixer,
    )
    stdout = capsys.readouterr().out
    assert code == 0
    assert "Fixer model: `fixer-model` · Scout model: `scout-model`" in stdout
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["model"] == "fixer-model"
    assert data["scout_model"] == "scout-model"
    # The scout generated the briefings; the fixer ran the tasks.
    assert any("Outrider's scout" in m[0]["content"] for m in scout.calls)
    assert not any("Outrider's scout" in m[0]["content"] for m in fixer.calls)
    assert len(fixer.calls) == 4  # two agent runs (baseline, briefing) x two chat calls each


def test_render_report_same_model_omits_scout_line():
    report = {
        "model": "m",
        "scout_model": "m",
        "generated_at": "2026-12-18T00:00:00Z",
        "tasks": [],
        "summary": {},
        "results": [],
    }
    markdown = render_report(report)
    assert "Fixer model: `m`" in markdown
    assert "Scout model" not in markdown


def test_cli_eval_forwards_fixer_options(monkeypatch, capsys):
    from outrider.cli import main as cli_main

    seen = {}
    monkeypatch.setattr("outrider.evaluate.main", lambda argv: seen.setdefault("argv", argv) and 0)
    cli_main(["eval", "--model", "scout-m", "--fixer-model", "fixer-m", "--reuse-briefings", "prev.json", "--out", "o.json"])
    argv = seen["argv"]
    assert ["--model", "scout-m"] == argv[argv.index("--model") : argv.index("--model") + 2]
    assert ["--fixer-model", "fixer-m"] == argv[argv.index("--fixer-model") : argv.index("--fixer-model") + 2]
    assert ["--reuse-briefings", "prev.json"] == argv[argv.index("--reuse-briefings") : argv.index("--reuse-briefings") + 2]


def test_main_only_filters_tasks(tmp_path, capsys):
    fixture, hidden, tasks = _eval_inputs(tmp_path)
    two = json.loads(tasks.read_text(encoding="utf-8"))
    two["tasks"].append({"id": "t2", "prompt": "same", "hot_files": ["pkg/mod.py"]})
    tasks.write_text(json.dumps(two), encoding="utf-8")
    (hidden / "t2.py").write_text("from pkg.mod import add\n\ndef test_add():\n    assert add(1, 1) == 2\n", encoding="utf-8")
    out = tmp_path / "report.json"
    code = evaluate.main(
        ["--fixture", str(fixture), "--tasks", str(tasks), "--hidden", str(hidden), "--work-dir", str(tmp_path / "work"), "--only", "t2", "--out", str(out)],
        client=FullFakeClient(),
    )
    assert code == 0
    capsys.readouterr()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert [t["id"] for t in data["tasks"]] == ["t2"]
    assert {r["task_id"] for r in data["results"]} == {"t2"}
    assert len(data["results"]) == 2


@pytest.mark.parametrize("only", ["nope", "t1,nope", ","])
def test_main_only_unknown_task_exits_2(tmp_path, capsys, only):
    fixture, hidden, tasks = _eval_inputs(tmp_path)
    code = evaluate.main(
        ["--fixture", str(fixture), "--tasks", str(tasks), "--hidden", str(hidden), "--only", only],
        client=FullFakeClient(),
    )
    assert code == 2
    assert "--only" in capsys.readouterr().err


def test_cli_eval_help():
    from outrider.cli import main as cli_main

    with pytest.raises(SystemExit) as exc:
        cli_main(["eval", "--help"])
    assert exc.value.code == 0
