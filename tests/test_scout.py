"""Tests for the scout: exploration tools, claim verification, briefing and rendering."""

import json
import sys
from pathlib import Path

import pytest

from outrider.fireworks import ChatResponse
from outrider.scout import (
    COMMAND_TIMEOUT,
    MAX_CLAIMS,
    MAX_GREP_MATCHES,
    MAX_READ_LINES,
    Claim,
    CommandResult,
    claims_from_dicts,
    render_brief,
    run_command,
    scout_brief,
    tool_grep,
    tool_read_file,
    verify_claim,
)
from outrider.signals import FileSignals

CALC = "def add(a, b):\n    return a + b\n\nclass Calc:\n    def run(self):\n        return add(1, 2)\n"


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / "app").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / ".git").mkdir()
    (root / "app" / "calc.py").write_text(CALC, encoding="utf-8")
    (root / "tests" / "test_calc.py").write_text("from app.calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8")
    (root / ".git" / "config").write_text("needle in git config\n", encoding="utf-8")
    (root / "blob.bin").write_bytes(b"\x00\x01needle\x00")
    (root / "README.md").write_text("needle project\n", encoding="utf-8")
    return root


def tc(call_id, name, args):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def chat(self, messages, tools=None, **kwargs):
        self.calls.append({"messages": [dict(m) for m in messages], "tools": tools, **kwargs})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def failing_runner(argv, cwd, timeout=COMMAND_TIMEOUT):
    failing_runner.calls.append((argv, cwd, timeout))
    return CommandResult(1, "1 failed")


failing_runner.calls = []


def passing_runner(argv, cwd, timeout=COMMAND_TIMEOUT):
    passing_runner.calls.append((argv, cwd, timeout))
    return CommandResult(0, "3 passed")


passing_runner.calls = []


# --- read_file tool ----------------------------------------------------------


def test_read_file_numbered(repo):
    out = tool_read_file(str(repo), {"path": "app/calc.py"})
    assert out.splitlines()[0] == "1\tdef add(a, b):"
    assert "6\t        return add(1, 2)" in out


def test_read_file_accepts_absolute_path_inside_repo(repo):
    out = tool_read_file(str(repo), {"path": str(repo / "app" / "calc.py")})
    assert out.startswith("1\tdef add")


def test_read_file_range(repo):
    out = tool_read_file(str(repo), {"path": "app/calc.py", "start_line": 4, "end_line": 5})
    assert out.splitlines() == ["4\tclass Calc:", "5\t    def run(self):"]


def test_read_file_clamps_range(repo):
    out = tool_read_file(str(repo), {"path": "app/calc.py", "start_line": 0, "end_line": 999})
    assert out.count("\n") == 5  # 6 lines total


def test_read_file_caps_number_of_lines(repo, tmp_path):
    big = tmp_path / "repo" / "big.txt"
    big.write_text("\n".join(f"line {i}" for i in range(1, MAX_READ_LINES + 50)), encoding="utf-8")
    out = tool_read_file(str(repo), {"path": "big.txt"})
    assert f"{MAX_READ_LINES}\tline {MAX_READ_LINES}" in out
    assert f"{MAX_READ_LINES + 1}\t" not in out


def test_read_file_start_past_end(repo):
    assert "only 6 lines" in tool_read_file(str(repo), {"path": "app/calc.py", "start_line": 50})


def test_read_file_missing(repo):
    assert "file not found" in tool_read_file(str(repo), {"path": "nope.py"})


def test_read_file_missing_path(repo):
    assert "path is required" in tool_read_file(str(repo), {})


def test_read_file_outside_repo(repo):
    assert "outside the repo" in tool_read_file(str(repo), {"path": "../../etc/passwd"})
    assert "outside the repo" in tool_read_file(str(repo), {"path": "c:/Windows/win.ini"})


def test_read_file_directory_is_rejected(repo):
    assert "file not found" in tool_read_file(str(repo), {"path": "app"})


def test_read_file_non_integer_range(repo):
    assert "must be integers" in tool_read_file(str(repo), {"path": "app/calc.py", "start_line": "1"})


def test_read_file_empty_file(repo):
    (repo / "empty.txt").write_text("", encoding="utf-8")
    assert tool_read_file(str(repo), {"path": "empty.txt"}) == "(empty file)"


def test_read_file_binary_does_not_crash(repo):
    out = tool_read_file(str(repo), {"path": "blob.bin"})
    assert out.startswith("1\t")


# --- grep tool ---------------------------------------------------------------


def test_grep_finds_matches_with_path_and_line(repo):
    out = tool_grep(str(repo), {"pattern": r"return a \+ b"})
    assert out == "app/calc.py:2: return a + b"


def test_grep_skips_git_and_binary_files(repo):
    out = tool_grep(str(repo), {"pattern": "needle"})
    assert out.splitlines() == ["README.md:1: needle project"]


def test_grep_is_case_sensitive_unless_asked(repo):
    assert tool_grep(str(repo), {"pattern": "NEEDLE"}) == "no matches"
    assert "README.md" in tool_grep(str(repo), {"pattern": "(?i)needle"})


def test_grep_in_subdirectory(repo):
    out = tool_grep(str(repo), {"pattern": "def ", "path": "tests"})
    assert out.startswith("tests/test_calc.py:3: def test_add")


def test_grep_with_repo_root_as_path(repo):
    out = tool_grep(str(repo), {"pattern": "class Calc", "path": "."})
    assert "app/calc.py:4" in out


def test_grep_with_file_as_path(repo):
    out = tool_grep(str(repo), {"pattern": "Calc", "path": "app/calc.py"})
    assert out == "app/calc.py:4: class Calc:"


def test_grep_invalid_regex(repo):
    assert "invalid regex" in tool_grep(str(repo), {"pattern": "("})


def test_grep_missing_pattern(repo):
    assert "pattern is required" in tool_grep(str(repo), {})


def test_grep_outside_repo(repo):
    assert "outside the repo" in tool_grep(str(repo), {"pattern": "x", "path": "../.."})


def test_grep_caps_matches(repo):
    (repo / "many.txt").write_text("\n".join("hit" for _ in range(MAX_GREP_MATCHES + 20)), encoding="utf-8")
    out = tool_grep(str(repo), {"pattern": "hit"})
    assert out.count("many.txt:") == MAX_GREP_MATCHES
    assert "stopped at" in out


def test_grep_skips_large_files(repo, monkeypatch):
    monkeypatch.setattr("outrider.scout.MAX_FILE_BYTES", 10)
    assert tool_grep(str(repo), {"pattern": "Calc"}) == "no matches"


# --- verify_claim: fact ------------------------------------------------------


def test_fact_verified(repo):
    claim = verify_claim(Claim(kind="fact", path="app/calc.py", line=2, quote="    return a + b"), str(repo))
    assert claim.verified is True
    assert "matches" in claim.reason


def test_fact_quote_compared_after_strip(repo):
    claim = verify_claim(Claim(kind="fact", path="app/calc.py", line=2, quote="return a + b"), str(repo))
    assert claim.verified is True


def test_fact_wrong_quote_dropped_with_actual_text(repo):
    claim = verify_claim(Claim(kind="fact", path="app/calc.py", line=2, quote="return a - b"), str(repo))
    assert claim.verified is False
    assert "does not match" in claim.reason
    assert "return a + b" in claim.reason


def test_fact_line_out_of_range(repo):
    claim = verify_claim(Claim(kind="fact", path="app/calc.py", line=99, quote="x"), str(repo))
    assert claim.verified is False
    assert "only 6 lines" in claim.reason


@pytest.mark.parametrize("line", [0, -1, None, True, "2"])
def test_fact_bad_line_number(repo, line):
    claim = verify_claim(Claim(kind="fact", path="app/calc.py", line=line, quote="x"), str(repo))
    assert claim.verified is False
    assert "positive integer" in claim.reason


@pytest.mark.parametrize("quote", [None, "", "   "])
def test_fact_missing_quote(repo, quote):
    claim = verify_claim(Claim(kind="fact", path="app/calc.py", line=2, quote=quote), str(repo))
    assert claim.verified is False
    assert "quote is required" in claim.reason


def test_fact_missing_file_and_outside_path(repo):
    assert verify_claim(Claim(kind="fact", path="nope.py", line=1, quote="x"), str(repo)).verified is False
    outside = verify_claim(Claim(kind="fact", path="../../x.py", line=1, quote="x"), str(repo))
    assert outside.verified is False
    assert "outside the repo" in outside.reason


def test_fact_blank_line_reports_blank(repo):
    claim = verify_claim(Claim(kind="fact", path="app/calc.py", line=3, quote="something"), str(repo))
    assert claim.verified is False
    assert "(blank line)" in claim.reason


# --- verify_claim: symbol ----------------------------------------------------


def test_symbol_verified(repo):
    claim = verify_claim(Claim(kind="symbol", path="app/calc.py", name="add"), str(repo))
    assert claim.verified is True
    assert "line 1" in claim.reason


def test_symbol_must_match_whole_word(repo):
    claim = verify_claim(Claim(kind="symbol", path="app/calc.py", name="ad"), str(repo))
    assert claim.verified is False
    assert "not found" in claim.reason


def test_symbol_dotted_method(repo):
    (repo / "app" / "use.py").write_text("x = 1\nresult = Calc.run()\n", encoding="utf-8")
    claim = verify_claim(Claim(kind="symbol", path="app/use.py", name="Calc.run"), str(repo))
    assert claim.verified is True
    assert "line 2" in claim.reason


def test_symbol_dotted_method_needs_the_dotted_use(repo):
    # Calc and run both exist in calc.py, but the literal "Calc.run" does not.
    claim = verify_claim(Claim(kind="symbol", path="app/calc.py", name="Calc.run"), str(repo))
    assert claim.verified is False


def test_symbol_missing(repo):
    claim = verify_claim(Claim(kind="symbol", path="app/calc.py", name="subtract"), str(repo))
    assert claim.verified is False


@pytest.mark.parametrize("name", [None, "", "two words", "a;b", "1abc", "foo-bar", "a.b."])
def test_symbol_invalid_name(repo, name):
    claim = verify_claim(Claim(kind="symbol", path="app/calc.py", name=name), str(repo))
    assert claim.verified is False
    assert "plain identifier" in claim.reason


def test_symbol_missing_file(repo):
    assert verify_claim(Claim(kind="symbol", path="nope.py", name="add"), str(repo)).verified is False


# --- verify_claim: repro -----------------------------------------------------


def test_repro_verified_when_command_fails(repo):
    failing_runner.calls = []
    claim = verify_claim(Claim(kind="repro", command="pytest tests/test_calc.py -q"), str(repo), runner=failing_runner)
    assert claim.verified is True
    assert "exit code 1" in claim.reason
    assert failing_runner.calls == [(["pytest", "tests/test_calc.py", "-q"], str(repo), COMMAND_TIMEOUT)]


def test_repro_dropped_when_command_passes(repo):
    claim = verify_claim(Claim(kind="repro", command="pytest -q"), str(repo), runner=passing_runner)
    assert claim.verified is False
    assert "exit code 0" in claim.reason


def test_repro_dropped_when_runner_reports_error(repo):
    def broken(argv, cwd, timeout):
        return CommandResult(None, "", "timed out after 120s")

    claim = verify_claim(Claim(kind="repro", command="pytest -q"), str(repo), runner=broken)
    assert claim.verified is False
    assert "could not verify" in claim.reason


@pytest.mark.parametrize(
    "command",
    [
        "pytest -q && rm -rf /",
        "pytest -q; rm -rf /",
        "pytest -q | cat",
        "pytest -q > out.txt",
        "pytest -q $(whoami)",
        "pytest -q `whoami`",
        "pytest -q\nrm -rf /",
        "pytest -q & rm -rf /",
        "pytest -q < input.txt",
    ],
)
def test_repro_rejects_shell_operators(repo, command):
    called = []
    claim = verify_claim(Claim(kind="repro", command=command), str(repo), runner=lambda *a: called.append(a))
    assert claim.verified is False
    assert "shell operators" in claim.reason
    assert called == []


@pytest.mark.parametrize("command", ["rm -rf /", "ls", "python app.py", "git status", "curl http://x"])
def test_repro_rejects_non_test_commands(repo, command):
    called = []
    claim = verify_claim(Claim(kind="repro", command=command), str(repo), runner=lambda *a: called.append(a))
    assert claim.verified is False
    assert "only test commands" in claim.reason
    assert called == []


@pytest.mark.parametrize("command", [None, "", "   "])
def test_repro_missing_command(repo, command):
    claim = verify_claim(Claim(kind="repro", command=command), str(repo))
    assert claim.verified is False
    assert "command is required" in claim.reason


def test_repro_unbalanced_quotes(repo):
    claim = verify_claim(Claim(kind="repro", command='pytest "unclosed'), str(repo), runner=failing_runner)
    assert claim.verified is False
    assert "command rejected" in claim.reason


def test_repro_python_m_pytest_is_allowed(repo):
    failing_runner.calls = []
    claim = verify_claim(Claim(kind="repro", command="python -m pytest tests/ -x"), str(repo), runner=failing_runner)
    assert claim.verified is True
    assert failing_runner.calls[0][0] == ["python", "-m", "pytest", "tests/", "-x"]


# --- verify_claim: unknown kinds --------------------------------------------


@pytest.mark.parametrize("kind", ["", "guess", "opinion"])
def test_unknown_claim_kind_is_dropped(repo, kind):
    claim = verify_claim(Claim(kind=kind), str(repo))
    assert claim.verified is False
    assert "unknown claim kind" in claim.reason


# --- run_command -------------------------------------------------------------


def test_run_command_captures_exit_code_and_output(tmp_path):
    result = run_command([sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"], str(tmp_path))
    assert result.exit_code == 3
    assert "out" in result.output and "err" in result.output
    assert result.error == ""


def test_run_command_zero_exit(tmp_path):
    result = run_command([sys.executable, "-c", "print('ok')"], str(tmp_path))
    assert result.exit_code == 0
    assert result.error == ""


def test_run_command_missing_binary(tmp_path):
    result = run_command(["definitely-not-a-real-binary-xyz"], str(tmp_path))
    assert result.exit_code is None
    assert "command not found" in result.error


def test_run_command_timeout(tmp_path):
    result = run_command([sys.executable, "-c", "import time; time.sleep(10)"], str(tmp_path), timeout=0.3)
    assert result.exit_code is None
    assert "timed out" in result.error


# --- claims_from_dicts -------------------------------------------------------


def test_claims_from_dicts_parses_fields():
    claims = claims_from_dicts([{"kind": "fact", "path": "a.py", "line": 3, "quote": "x", "note": "why"}])
    assert claims == [Claim(kind="fact", path="a.py", line=3, quote="x", note="why")]


def test_claims_from_dicts_tolerates_bad_types():
    claims = claims_from_dicts(
        [
            "not a dict",
            {"kind": "fact", "path": 5, "line": "3", "quote": None, "note": "  "},
            {"kind": "fact", "line": True},
            {"kind": None},
        ]
    )
    assert len(claims) == 3
    assert claims[0] == Claim(kind="fact")
    assert claims[1].line is None
    assert claims[2].kind == ""


def test_claims_from_dicts_non_list_and_cap():
    assert claims_from_dicts(None) == []
    assert claims_from_dicts({"kind": "fact"}) == []
    many = [{"kind": "symbol", "path": "a.py", "name": f"f{i}"} for i in range(MAX_CLAIMS + 10)]
    assert len(claims_from_dicts(many)) == MAX_CLAIMS


# --- scout_brief loop --------------------------------------------------------


def test_scout_explores_then_verifies_claims(repo):
    failing_runner.calls = []
    client = FakeClient(
        [
            ChatResponse(content=None, model="fast-1", tool_calls=[tc("c1", "read_file", {"path": "app/calc.py"})]),
            ChatResponse(content=None, model="fast-1", tool_calls=[tc("c2", "grep", {"pattern": "return"})]),
            ChatResponse(
                content=None,
                model="fast-1",
                tool_calls=[
                    tc(
                        "c3",
                        "submit_brief",
                        {
                            "claims": [
                                {"kind": "fact", "path": "app/calc.py", "line": 2, "quote": "return a + b", "note": "the bug"},
                                {"kind": "fact", "path": "app/calc.py", "line": 2, "quote": "return a * b"},
                                {"kind": "symbol", "path": "app/calc.py", "name": "add"},
                                {"kind": "symbol", "path": "app/calc.py", "name": "subtract"},
                                {"kind": "repro", "command": "pytest tests/test_calc.py -q"},
                                {"kind": "repro", "command": "pytest -q"},
                                {"kind": "repro", "command": "pytest -q && rm -rf /"},
                                {"kind": "guess", "note": "vibes"},
                            ]
                        },
                    )
                ],
            ),
        ]
    )
    hot = [FileSignals(path="app/calc.py", edits=3, tool_errors=2, test_failures=1)]
    # First repro fails, second passes.
    runners = iter([failing_runner, passing_runner])

    def runner(argv, cwd, timeout=COMMAND_TIMEOUT):
        return next(runners)(argv, cwd, timeout)

    brief = scout_brief("fix rounding in add", str(repo), client, hot_files=hot, runner=runner)

    assert brief.steps == 3
    assert brief.model == "fast-1"
    assert brief.error is None
    assert len(brief.claims) == 8
    assert [c.kind for c in brief.verified] == ["fact", "symbol", "repro"]
    assert len(brief.dropped) == 5
    assert brief.verified[0].note == "the bug"
    assert brief.hot_files[0]["path"] == "app/calc.py"

    # The model saw tool results from its exploration.
    second_call_messages = client.calls[1]["messages"]
    assert any(m.get("role") == "tool" and "def add(a, b):" in m["content"] for m in second_call_messages)
    third_call_messages = client.calls[2]["messages"]
    assert any(m.get("role") == "tool" and "app/calc.py:2:" in m["content"] for m in third_call_messages)
    # And the task plus hot files were in the first user message.
    first_user = client.calls[0]["messages"][1]["content"]
    assert "fix rounding in add" in first_user
    assert "app/calc.py" in first_user
    # Tools were offered on every call.
    assert all(call["tools"] for call in client.calls)


def test_scout_stops_when_model_answers_without_tools(repo):
    client = FakeClient([ChatResponse(content="I think it is fine", model="fast-1", tool_calls=[])])
    brief = scout_brief("task", str(repo), client, runner=failing_runner)
    assert brief.error == "scout did not submit a brief"
    assert brief.claims == []
    assert brief.steps == 1


def test_scout_forces_submit_brief_on_the_final_step(repo):
    responses = [
        ChatResponse(content=None, model="m", tool_calls=[tc(f"c{i}", "grep", {"pattern": "def"})]) for i in range(3)
    ]
    client = FakeClient(responses)
    brief = scout_brief("task", str(repo), client, max_steps=3, runner=failing_runner)
    forced = {"type": "function", "function": {"name": "submit_brief"}}
    assert [call["tool_choice"] for call in client.calls] == ["auto", "auto", forced]
    assert brief.error == "scout did not submit a brief"


def test_scout_forced_final_step_submission_is_verified(repo):
    client = FakeClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[tc("c1", "grep", {"pattern": "def"})]),
            ChatResponse(
                content=None,
                model="m",
                tool_calls=[tc("c2", "submit_brief", {"claims": [{"kind": "symbol", "path": "app/calc.py", "name": "add"}]})],
            ),
        ]
    )
    brief = scout_brief("task", str(repo), client, max_steps=2, runner=failing_runner)
    assert brief.error is None
    assert [c.verified for c in brief.claims] == [True]


def test_scout_prompt_states_the_round_budget(repo):
    client = FakeClient([ChatResponse(content=None, model="m", tool_calls=[tc("c1", "submit_brief", {"claims": []})])])
    scout_brief("task", str(repo), client, max_steps=4, runner=failing_runner)
    first_user = client.calls[0]["messages"][1]["content"]
    assert "at most 4 rounds" in first_user
    assert "submit_brief" in first_user


def test_scout_stops_at_max_steps(repo):
    responses = [
        ChatResponse(content=None, model="fast-1", tool_calls=[tc(f"c{i}", "grep", {"pattern": "def"})]) for i in range(5)
    ]
    client = FakeClient(responses)
    brief = scout_brief("task", str(repo), client, max_steps=3, runner=failing_runner)
    assert brief.error == "scout did not submit a brief"
    assert brief.steps == 3
    assert len(client.calls) == 3


def test_scout_handles_unknown_tool_and_bad_arguments(repo):
    client = FakeClient(
        [
            ChatResponse(
                content=None,
                model="m",
                tool_calls=[
                    tc("c1", "delete_everything", {}),
                    {"id": "c2", "type": "function", "function": {"name": "read_file", "arguments": "{not json"}},
                ],
            ),
            ChatResponse(content=None, model="m", tool_calls=[tc("c3", "submit_brief", {"claims": []})]),
        ]
    )
    brief = scout_brief("task", str(repo), client, runner=failing_runner)
    tool_outputs = [m["content"] for m in client.calls[1]["messages"] if m.get("role") == "tool"]
    assert any("unknown tool" in out for out in tool_outputs)
    assert any("path is required" in out for out in tool_outputs)
    assert brief.error is None
    assert brief.claims == []


def test_scout_submit_with_non_list_claims_gives_empty_brief(repo):
    client = FakeClient(
        [ChatResponse(content=None, model="m", tool_calls=[tc("c1", "submit_brief", {"claims": "nope"})])]
    )
    brief = scout_brief("task", str(repo), client, runner=failing_runner)
    assert brief.error is None
    assert brief.claims == []


def test_scout_accepts_dict_arguments_in_tool_call(repo):
    call = {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": {"path": "app/calc.py"}}}
    client = FakeClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[call]),
            ChatResponse(content=None, model="m", tool_calls=[tc("c2", "submit_brief", {"claims": []})]),
        ]
    )
    scout_brief("task", str(repo), client, runner=failing_runner)
    assert any("def add" in m["content"] for m in client.calls[1]["messages"] if m.get("role") == "tool")


def test_scout_model_propagates_through_client_error(repo):
    client = FakeClient([RuntimeError("boom")])
    with pytest.raises(RuntimeError, match="boom"):
        scout_brief("task", str(repo), client, runner=failing_runner)


# --- rendering ---------------------------------------------------------------


def test_render_brief_lists_verified_and_dropped(repo):
    client = FakeClient(
        [
            ChatResponse(
                content=None,
                model="fast-1",
                tool_calls=[
                    tc(
                        "c1",
                        "submit_brief",
                        {
                            "claims": [
                                {"kind": "fact", "path": "app/calc.py", "line": 2, "quote": "return a + b", "note": "key line"},
                                {"kind": "fact", "path": "app/calc.py", "line": 2, "quote": "wrong"},
                            ]
                        },
                    )
                ],
            )
        ]
    )
    hot = [FileSignals(path="app/calc.py", edits=2, tool_errors=1)]
    brief = scout_brief("fix add", str(repo), client, hot_files=hot, runner=failing_runner)
    text = brief.render()

    assert text.startswith("# Outrider briefing: fix add")
    assert "Scout model: fast-1" in text
    assert "2 submitted, 1 verified, 1 dropped" in text
    assert "Hot files (from your transcripts):" in text
    assert "- app/calc.py - easy" in text
    assert "## Checked facts (verified mechanically)" in text
    assert "- `app/calc.py:2` - `return a + b` - key line" in text
    assert "## Dropped (did not verify)" in text
    assert "does not match" in text


def test_render_brief_with_no_claims_and_error():
    from outrider.scout import Brief

    brief = Brief(task="t", repo="r", model=None, error="scout did not submit a brief")
    text = render_brief(brief)
    assert "Scout model: unknown" in text
    assert "Note: scout did not submit a brief" in text
    assert "## Checked facts\n- none verified" in text
    assert "Dropped" not in text


def test_brief_to_dict_is_json_serialisable():
    from outrider.scout import Brief

    brief = Brief(task="t", repo="r", model="m", claims=[Claim(kind="fact", path="a.py", line=1, quote="x", verified=True, reason="ok")])
    data = json.loads(json.dumps(brief.to_dict()))
    assert data["verified"] == 1
    assert data["dropped"] == 0
    assert data["claims"][0]["quote"] == "x"
    assert data["claims"][0]["verified"] is True


def test_claim_summary_variants():
    assert Claim(kind="fact", path="a.py", line=3, quote="x").summary() == "`a.py:3` - `x`"
    assert Claim(kind="symbol", path="a.py", name="f", note="n").summary() == "`f` in `a.py` - n"
    assert Claim(kind="repro", command="pytest").summary() == "`pytest` fails"
    assert Claim(kind="weird", reason="unknown claim kind").summary() == "weird: unknown claim kind"


# --- cut-off submissions ------------------------------------------------------


def test_scout_asks_for_more_room_per_reply(repo):
    from outrider.scout import SCOUT_MAX_TOKENS

    client = FakeClient([ChatResponse(content=None, model="m", tool_calls=[tc("c1", "submit_brief", {"claims": []})])])
    scout_brief("task", str(repo), client, runner=failing_runner)
    assert client.calls[0]["max_tokens"] == SCOUT_MAX_TOKENS >= 4096


def test_cut_off_submission_is_rejected_and_resubmitted(repo):
    broken = {"id": "c1", "type": "function", "function": {"name": "submit_brief", "arguments": '{"claims": [{"kind": "symbol", "path": "app/ca'}}
    client = FakeClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[broken]),
            ChatResponse(content=None, model="m", tool_calls=[tc("c2", "submit_brief", {"claims": [{"kind": "symbol", "path": "app/calc.py", "name": "add"}]})]),
        ]
    )
    brief = scout_brief("task", str(repo), client, max_steps=3, runner=failing_runner)
    tool_msgs = [m for m in client.calls[1]["messages"] if m.get("role") == "tool"]
    assert "cut off" in tool_msgs[-1]["content"]
    assert brief.error is None
    assert [c.verified for c in brief.claims] == [True]


def test_cut_off_submission_on_the_last_step_gets_one_extra_round(repo):
    broken = {"id": "c1", "type": "function", "function": {"name": "submit_brief", "arguments": "{not json"}}
    client = FakeClient(
        [
            ChatResponse(content=None, model="m", tool_calls=[broken]),
            ChatResponse(content=None, model="m", tool_calls=[tc("c2", "submit_brief", {"claims": [{"kind": "symbol", "path": "app/calc.py", "name": "add"}]})]),
        ]
    )
    brief = scout_brief("task", str(repo), client, max_steps=1, runner=failing_runner)
    forced = {"type": "function", "function": {"name": "submit_brief"}}
    assert [c["tool_choice"] for c in client.calls] == [forced, forced]
    assert brief.steps == 2
    assert len(brief.verified) == 1


def test_cut_off_submission_twice_still_ends(repo):
    broken = {"id": "c1", "type": "function", "function": {"name": "submit_brief", "arguments": "{not json"}}
    client = FakeClient([ChatResponse(content=None, model="m", tool_calls=[broken]) for _ in range(3)])
    brief = scout_brief("task", str(repo), client, max_steps=1, runner=failing_runner)
    assert brief.steps == 2
    assert brief.error == "scout did not submit a brief"
