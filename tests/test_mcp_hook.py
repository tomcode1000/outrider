"""Tests for the MCP server (outrider_brief tool) and the Claude Code hook."""

import io
import json

import pytest

from outrider import mcp_server
from outrider.fireworks import ChatResponse
from outrider.hook import run_hook, should_fire
from outrider.mcp_server import handle_message, serve
from outrider.signals import FileSignals


# --- helpers -----------------------------------------------------------------


def write_project(tmp_path, repo):
    """Create transcripts for ``repo`` that make app/a.py medium (score 30)."""
    projects = tmp_path / "projects"
    slug = projects / "slug"
    slug.mkdir(parents=True)
    cwd = str(repo.resolve())
    records = [
        {"type": "assistant", "cwd": cwd, "message": {"id": "m1", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "e1", "name": "Edit", "input": {"file_path": "app/a.py"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]}},
        {"type": "assistant", "cwd": cwd, "message": {"id": "m2", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "pytest -q"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [
            {"type": "tool_result", "tool_use_id": "b1", "content": "1 failed", "is_error": True}]}},
        {"type": "assistant", "cwd": cwd, "message": {"id": "m3", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "e2", "name": "Edit", "input": {"file_path": "app/a.py"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [{"type": "tool_result", "tool_use_id": "e2", "content": "ok"}]}},
        {"type": "assistant", "cwd": cwd, "message": {"id": "m4", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "b2", "name": "Bash", "input": {"command": "pytest -q"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [
            {"type": "tool_result", "tool_use_id": "b2", "content": "1 failed", "is_error": True}]}},
    ]
    (slug / "s1.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return projects


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "a.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "app" / "b.py").write_text("def sub(a, b):\n    return a - b\n", encoding="utf-8")
    return repo


def tc(call_id, name, args):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class FakeClient:
    def __init__(self, claims=None, error=None):
        self.claims = claims if claims is not None else [
            {"kind": "fact", "path": "app/a.py", "line": 2, "quote": "return a + b", "note": "the line"}
        ]
        self.error = error
        self.calls = []

    def chat(self, messages, tools=None, **kwargs):
        self.calls.append(messages)
        if self.error:
            raise self.error
        return ChatResponse(content=None, model="fast-1", tool_calls=[tc("c1", "submit_brief", {"claims": self.claims})])


# --- MCP: handle_message -----------------------------------------------------


def test_initialize_echoes_protocol_version():
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}, lambda t, r: "")
    assert resp["id"] == 1
    assert resp["result"]["protocolVersion"] == "2025-03-26"
    assert resp["result"]["capabilities"] == {"tools": {}}
    assert resp["result"]["serverInfo"]["name"] == "outrider"


def test_initialize_defaults_protocol_version():
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, lambda t, r: "")
    assert resp["result"]["protocolVersion"] == mcp_server.PROTOCOL_VERSION


def test_initialized_notification_gets_no_response():
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}, lambda t, r: "") is None
    assert handle_message({"jsonrpc": "2.0", "method": "notifications/cancelled"}, lambda t, r: "") is None


def test_ping():
    assert handle_message({"jsonrpc": "2.0", "id": "p", "method": "ping"}, lambda t, r: "") == {"jsonrpc": "2.0", "id": "p", "result": {}}


def test_tools_list_exposes_outrider_brief():
    resp = handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, lambda t, r: "")
    tools = resp["result"]["tools"]
    assert [t["name"] for t in tools] == ["outrider_brief"]
    schema = tools[0]["inputSchema"]
    assert schema["required"] == ["task"]
    assert set(schema["properties"]) == {"task", "repo"}


def test_tools_call_runs_brief():
    seen = {}

    def run_brief(task, repo):
        seen["args"] = (task, repo)
        return "# Brief\nok"

    resp = handle_message(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "outrider_brief", "arguments": {"task": "fix a.py"}}},
        run_brief,
    )
    assert seen["args"] == ("fix a.py", None)
    assert resp["result"] == {"content": [{"type": "text", "text": "# Brief\nok"}], "isError": False}


def test_tools_call_passes_repo_argument():
    seen = {}
    handle_message(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "outrider_brief", "arguments": {"task": "t", "repo": "c:/r"}}},
        lambda task, repo: seen.setdefault("repo", repo) or "ok",
    )
    assert seen["repo"] == "c:/r"


def test_tools_call_blank_repo_becomes_none():
    seen = {}
    handle_message(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "outrider_brief", "arguments": {"task": "t", "repo": "  "}}},
        lambda task, repo: seen.setdefault("repo", repo) or "ok",
    )
    assert seen["repo"] is None


def test_tools_call_reports_runner_failure_in_band():
    def run_brief(task, repo):
        raise RuntimeError("no key")

    resp = handle_message(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "outrider_brief", "arguments": {"task": "t"}}},
        run_brief,
    )
    assert resp["result"]["isError"] is True
    assert "no key" in resp["result"]["content"][0]["text"]


def test_tools_call_unknown_tool():
    resp = handle_message(
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
        lambda t, r: "",
    )
    assert resp["error"]["code"] == -32602


@pytest.mark.parametrize("arguments", [{}, {"task": ""}, {"task": 5}, "not a dict", None])
def test_tools_call_requires_task(arguments):
    resp = handle_message(
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "outrider_brief", "arguments": arguments}},
        lambda t, r: "",
    )
    assert resp["error"]["code"] == -32602
    assert "task is required" in resp["error"]["message"]


def test_unknown_method_returns_method_not_found():
    resp = handle_message({"jsonrpc": "2.0", "id": 7, "method": "resources/list"}, lambda t, r: "")
    assert resp["error"]["code"] == -32601


def test_unknown_notification_gets_no_response():
    assert handle_message({"jsonrpc": "2.0", "method": "resources/list"}, lambda t, r: "") is None


@pytest.mark.parametrize("bad", [None, "string", [], {"jsonrpc": "1.0", "id": 1, "method": "ping"}, {"id": 1, "method": "ping"}])
def test_invalid_requests(bad):
    resp = handle_message(bad, lambda t, r: "")
    assert resp["error"]["code"] == -32600


# --- MCP: serve loop ---------------------------------------------------------


def _lines(*objs):
    return [json.dumps(o) + "\n" for o in objs]


def test_serve_handles_stream_and_parse_errors():
    out = io.StringIO()
    lines = [
        "\n",
        "   \n",
        "{broken json\n",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n",
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}) + "\n",
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "outrider_brief", "arguments": {"task": "t"}}}) + "\n",
    ]
    code = serve(lines, out, lambda task, repo: f"brief for {task}")
    assert code == 0
    responses = [json.loads(line) for line in out.getvalue().splitlines()]
    assert len(responses) == 3
    assert responses[0]["error"]["code"] == -32700
    assert responses[0]["id"] is None
    assert responses[1] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert responses[2]["result"]["content"][0]["text"] == "brief for t"


def test_serve_empty_input():
    out = io.StringIO()
    assert serve([], out, lambda t, r: "") == 0
    assert out.getvalue() == ""


def test_serve_tool_error_is_reported_in_band():
    out = io.StringIO()
    lines = _lines({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "outrider_brief", "arguments": {"task": "t"}}})

    def failing(task, repo):
        raise ValueError("kaput")

    serve(lines, out, failing)
    resp = json.loads(out.getvalue())
    assert resp["result"]["isError"] is True
    assert "kaput" in resp["result"]["content"][0]["text"]


# --- hook: should_fire -------------------------------------------------------


def hot():
    return [
        FileSignals(path="app/calc.py", edits=3, tool_errors=1),
        FileSignals(path="src/deep/nested/parser.py", edits=3, tool_errors=1),
    ]


@pytest.mark.parametrize(
    "prompt",
    [
        "fix the rounding bug in app/calc.py",
        "fix calc.py please",
        "CALC.PY is broken",
        "look at src/deep/nested/parser.py",
        "the parser.py fails",
    ],
)
def test_should_fire_on_mentioned_hot_files(prompt):
    assert len(should_fire(prompt, hot())) >= 1


@pytest.mark.parametrize("prompt", ["", "   ", "add a README section", "fix calc", "refactor the parser module", "touch other.py"])
def test_should_not_fire_when_no_hot_file_named(prompt):
    assert should_fire(prompt, hot()) == []


def test_should_fire_returns_only_mentioned_files():
    hits = should_fire("fix calc.py and parser.py", hot())
    assert [h.path for h in hits] == ["app/calc.py", "src/deep/nested/parser.py"]


def test_should_fire_with_no_hot_files():
    assert should_fire("fix calc.py", []) == []


# --- hook: run_hook ----------------------------------------------------------


def test_hook_writes_brief_when_prompt_names_hot_file(tmp_path):
    repo = make_repo(tmp_path)
    projects = write_project(tmp_path, repo)
    client = FakeClient()
    out, err = io.StringIO(), io.StringIO()
    code = run_hook({"prompt": "fix the add bug in app/a.py", "cwd": str(repo)}, projects_dir=projects, client=client, out=out, err=err)
    assert code == 0
    text = out.getvalue()
    assert "# Outrider briefing: fix the add bug in app/a.py" in text
    assert "Hot files (from your transcripts):" in text
    assert "- app/a.py - medium (30.0)" in text
    assert "- `app/a.py:2` - `return a + b` - the line" in text
    assert "1 verified" in text
    assert err.getvalue() == ""
    assert len(client.calls) == 1


def test_hook_stays_silent_when_prompt_names_no_hot_file(tmp_path):
    repo = make_repo(tmp_path)
    projects = write_project(tmp_path, repo)
    client = FakeClient()
    out, err = io.StringIO(), io.StringIO()
    code = run_hook({"prompt": "write a changelog entry", "cwd": str(repo)}, projects_dir=projects, client=client, out=out, err=err)
    assert code == 0
    assert out.getvalue() == ""
    assert err.getvalue() == ""
    assert client.calls == []


def test_hook_ignores_easy_files(tmp_path):
    # app/b.py was never touched in the transcripts, so it is not even in the signals.
    repo = make_repo(tmp_path)
    projects = write_project(tmp_path, repo)
    client = FakeClient()
    out = io.StringIO()
    run_hook({"prompt": "change app/b.py", "cwd": str(repo)}, projects_dir=projects, client=client, out=out, err=io.StringIO())
    assert out.getvalue() == ""
    assert client.calls == []


def test_hook_no_transcripts(tmp_path):
    repo = make_repo(tmp_path)
    client = FakeClient()
    out = io.StringIO()
    code = run_hook({"prompt": "fix app/a.py", "cwd": str(repo)}, projects_dir=tmp_path / "empty", client=client, out=out, err=io.StringIO())
    assert code == 0
    assert out.getvalue() == ""
    assert client.calls == []


@pytest.mark.parametrize("payload", [None, "text", [], {}, {"prompt": ""}, {"prompt": 5}, {"cwd": "x"}])
def test_hook_ignores_bad_payloads(tmp_path, payload):
    out, err = io.StringIO(), io.StringIO()
    assert run_hook(payload, projects_dir=tmp_path, client=FakeClient(), out=out, err=err) == 0
    assert out.getvalue() == ""
    assert err.getvalue() == ""


def test_hook_never_blocks_when_scout_fails(tmp_path):
    repo = make_repo(tmp_path)
    projects = write_project(tmp_path, repo)
    client = FakeClient(error=RuntimeError("Fireworks down"))
    out, err = io.StringIO(), io.StringIO()
    code = run_hook({"prompt": "fix app/a.py", "cwd": str(repo)}, projects_dir=projects, client=client, out=out, err=err)
    assert code == 0
    assert out.getvalue() == ""
    assert "outrider hook" in err.getvalue()
    assert "Fireworks down" in err.getvalue()


def test_hook_reports_missing_api_key_without_blocking(tmp_path, monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    repo = make_repo(tmp_path)
    projects = write_project(tmp_path, repo)
    out, err = io.StringIO(), io.StringIO()
    code = run_hook({"prompt": "fix app/a.py", "cwd": str(repo)}, projects_dir=projects, client=None, out=out, err=err)
    assert code == 0
    assert out.getvalue() == ""
    assert "FIREWORKS_API_KEY is not set" in err.getvalue()


def test_hook_explicit_repo_overrides_payload_cwd(tmp_path):
    repo = make_repo(tmp_path)
    projects = write_project(tmp_path, repo)
    client = FakeClient()
    out = io.StringIO()
    run_hook({"prompt": "fix app/a.py", "cwd": str(tmp_path / "elsewhere")}, repo=str(repo), projects_dir=projects, client=client, out=out, err=io.StringIO())
    assert "# Outrider briefing" in out.getvalue()
    assert len(client.calls) == 1
