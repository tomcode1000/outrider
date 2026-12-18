import sys
from pathlib import Path

import pytest

from outrider.transcripts import (
    EDIT_TOOLS,
    AssistantMessage,
    Session,
    ToolCall,
    find_transcript_files,
    is_within,
    iter_sessions_with_errors,
    load_sessions,
    normalize_path,
    parse_session,
    session_matches_repo,
    to_repo_relative,
)

PROJECTS = Path(__file__).parent / "fixtures" / "projects"
SESSION_A = PROJECTS / "demo" / "session-a.jsonl"
SESSION_B = PROJECTS / "other" / "session-b.jsonl"
SESSION_C = PROJECTS / "demo" / "session-c.jsonl"


# --- discovery ---------------------------------------------------------------


def test_find_transcript_files_sorted():
    # Sorted by path: demo/session-a, demo/session-c, other/session-b
    assert find_transcript_files(PROJECTS) == [SESSION_A, SESSION_C, SESSION_B]


def test_find_transcript_files_missing_dir_returns_empty(tmp_path):
    assert find_transcript_files(tmp_path / "nope") == []


def test_find_transcript_files_ignores_non_jsonl(tmp_path):
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "notes.txt").write_text("x", encoding="utf-8")
    (tmp_path / "top.jsonl").write_text("", encoding="utf-8")
    assert find_transcript_files(tmp_path) == []


# --- parse_session -----------------------------------------------------------


def test_parse_metadata_from_first_non_null_values():
    session = parse_session(SESSION_A)
    assert session.session_id == "sess-a"
    assert session.cwd == "c:\\work\\demo"
    assert session.git_branch == "main"
    assert session.path == SESSION_A


def test_malformed_lines_are_counted_not_fatal():
    session = parse_session(SESSION_A)
    assert session.malformed_lines == 2  # "{not json" and "[1, 2, 3]"


def test_blank_lines_and_unknown_record_types_are_not_malformed():
    session = parse_session(SESSION_A)
    assert session.malformed_lines == 2
    assert len(session.messages) == 5


def test_assistant_blocks_with_same_message_id_are_one_message():
    session = parse_session(SESSION_A)
    first = session.messages[0]
    assert first.id == "msg_1"
    assert first.model == "deepseek-v4p1-flash-1214-ultrafast"
    assert len(first.tool_calls) == 1
    assert first.tool_calls[0].name == "Read"
    assert first.has_text is False  # thinking alone is not text


def test_text_and_tool_use_merge_into_one_message():
    session = parse_session(SESSION_A)
    msg3 = [m for m in session.messages if m.id == "msg_3"]
    assert len(msg3) == 1
    assert msg3[0].has_text is True
    assert [c.name for c in msg3[0].tool_calls] == ["Bash"]


def test_tool_call_carries_model_and_timestamp():
    session = parse_session(SESSION_A)
    bash = next(c for c in session.tool_calls if c.id == "toolu_b1")
    assert bash.model == "kimi-k3p1-pro-ultrafast"
    assert bash.timestamp == "2026-12-18T10:00:07.100Z"
    assert bash.message_id == "msg_3"
    assert bash.input["command"] == "pytest -q"


def test_assistant_without_message_id_stands_alone():
    session = parse_session(SESSION_A)
    last = session.messages[-1]
    assert last.id == "a7:16"
    assert last.model is None
    assert last.tool_calls[0].name == "Write"


def test_model_counts():
    session = parse_session(SESSION_A)
    assert session.model_counts() == {
        "deepseek-v4p1-flash-1214-ultrafast": 2,
        "kimi-k3p1-pro-ultrafast": 2,
        "<unknown>": 1,  # the record without message.id carried no model
    }


def test_tool_calls_flattened_in_order():
    session = parse_session(SESSION_A)
    assert [c.id for c in session.tool_calls] == [
        "toolu_r1",
        "toolu_e1",
        "toolu_b1",
        "toolu_e2",
        "toolu_w1",
    ]


# --- tool results ------------------------------------------------------------


def test_successful_result_is_paired():
    session = parse_session(SESSION_A)
    call = next(c for c in session.tool_calls if c.id == "toolu_r1")
    result = session.result_for(call)
    assert result is not None
    assert result.is_error is False
    assert result.content == "1\tdef add(a, b):\n2\t    return a + b"
    assert result.timestamp == "2026-12-18T10:00:01.400Z"


def test_error_result_is_flagged():
    session = parse_session(SESSION_A)
    call = next(c for c in session.tool_calls if c.id == "toolu_e1")
    result = session.result_for(call)
    assert result is not None
    assert result.is_error is True
    assert "String to replace not found" in result.content


def test_missing_result_returns_none():
    session = parse_session(SESSION_C)
    call = next(c for c in session.tool_calls if c.name == "Bash")
    assert call.id == ""
    assert session.result_for(call) is None


def test_orphan_result_is_kept_but_matches_nothing():
    session = parse_session(SESSION_A)
    assert "toolu_orphan" in session.results
    assert all(c.id != "toolu_orphan" for c in session.tool_calls)


def test_dict_and_null_result_content_are_flattened():
    session = parse_session(SESSION_C)
    assert session.results["toolu_c1"].content == "updated"
    null_result = session.results["toolu_c2"]
    assert null_result.content == ""
    assert null_result.is_error is True


def test_sidechain_is_recorded_on_message_and_call():
    session = parse_session(SESSION_C)
    assert session.messages[0].is_sidechain is True
    assert session.messages[0].tool_calls[0].is_sidechain is True
    assert session.messages[1].is_sidechain is False


def test_human_prompt_is_not_a_tool_result():
    session = parse_session(SESSION_A)
    assert "" not in session.results
    assert len(session.results) == 5  # r1, e1, b1, e2, orphan


def test_parse_missing_file_raises(tmp_path):
    with pytest.raises(OSError):
        parse_session(tmp_path / "missing.jsonl")


def test_parse_empty_file(tmp_path):
    path = tmp_path / "empty.jsonl"
    path.write_text("", encoding="utf-8")
    session = parse_session(path)
    assert session.messages == []
    assert session.results == {}
    assert session.cwd is None
    assert session.malformed_lines == 0


# --- tool call helpers -------------------------------------------------------


@pytest.mark.parametrize("name", sorted(EDIT_TOOLS))
def test_edit_tools(name):
    assert ToolCall(id="x", name=name, input={}).is_edit is True


@pytest.mark.parametrize("name", ["Read", "Bash", "Grep", "WriteFile", "edit"])
def test_non_edit_tools(name):
    assert ToolCall(id="x", name=name, input={}).is_edit is False


def test_read_tool_flag():
    assert ToolCall(id="x", name="Read", input={}).is_read is True
    assert ToolCall(id="x", name="NotebookRead", input={}).is_read is True
    assert ToolCall(id="x", name="Edit", input={}).is_read is False


def test_paths_reads_file_path_notebook_path_and_path():
    assert ToolCall(id="x", name="Edit", input={"file_path": "a.py"}).paths() == ["a.py"]
    assert ToolCall(id="x", name="NotebookEdit", input={"notebook_path": "n.ipynb"}).paths() == ["n.ipynb"]
    assert ToolCall(id="x", name="Grep", input={"path": "src"}).paths() == ["src"]


def test_paths_ignores_blank_and_non_string_values():
    call = ToolCall(id="x", name="Edit", input={"file_path": "  ", "notebook_path": 3, "path": None})
    assert call.paths() == []


# --- path normalisation ------------------------------------------------------


def test_normalize_path_mixed_separators():
    assert normalize_path("c:/work/demo") == normalize_path("c:\\work\\demo")
    assert normalize_path("c:/work/demo/") == normalize_path("c:\\work\\demo")


def test_normalize_path_git_bash_drive():
    assert normalize_path("/c/Users/me/repo") == normalize_path("c:/Users/me/repo")


def test_normalize_path_strips_quotes_and_space():
    assert normalize_path(' "c:/work/demo" ') == normalize_path("c:/work/demo")


def test_normalize_path_empty():
    assert normalize_path("") == ""
    assert normalize_path("   ") == ""


@pytest.mark.skipif(sys.platform != "win32", reason="case-insensitive only on Windows")
def test_normalize_path_case_on_windows():
    assert normalize_path("C:\\Work\\Demo") == normalize_path("c:/work/demo")


def test_is_within():
    assert is_within("c:/work/demo", "c:/work/demo") is True
    assert is_within("c:/work/demo/app/calc.py", "c:\\work\\demo") is True
    assert is_within("c:/work/demo/pkg", "c:/work/demo") is True


def test_is_within_rejects_sibling_with_shared_prefix():
    assert is_within("c:/work/demo2/app.py", "c:/work/demo") is False
    assert is_within("c:/work/other", "c:/work/demo") is False


def test_is_within_rejects_parent_and_empty():
    assert is_within("c:/work", "c:/work/demo") is False
    assert is_within("", "c:/work/demo") is False
    assert is_within("c:/work/demo", "") is False


def test_to_repo_relative():
    assert to_repo_relative("c:\\work\\demo\\app\\calc.py", "c:/work/demo") == "app/calc.py"
    assert to_repo_relative("c:/work/demo/pkg/__init__.py", "c:\\work\\demo") == "pkg/__init__.py"


def test_to_repo_relative_root_itself_is_empty_string():
    assert to_repo_relative("c:/work/demo", "c:/work/demo") == ""


def test_to_repo_relative_outside_is_none():
    assert to_repo_relative("c:/work/other/main.py", "c:/work/demo") is None
    assert to_repo_relative("c:/work/demo2/app.py", "c:/work/demo") is None
    assert to_repo_relative("", "c:/work/demo") is None


# --- loading and repo filtering ---------------------------------------------


def test_load_sessions_filters_by_repo_including_subdirectories():
    sessions = load_sessions(PROJECTS, repo="c:\\work\\demo")
    assert [s.session_id for s in sessions] == ["sess-a", "sess-c"]


def test_load_sessions_without_repo_returns_all():
    sessions = load_sessions(PROJECTS)
    assert [s.session_id for s in sessions] == ["sess-a", "sess-c", "sess-b"]


def test_load_sessions_missing_dir_is_empty(tmp_path):
    assert load_sessions(tmp_path / "nope") == []


def test_session_matches_repo_without_cwd():
    session = Session(path=Path("x.jsonl"), session_id=None, cwd=None, git_branch=None)
    assert session_matches_repo(session, "c:/work/demo") is False


def test_iter_sessions_with_errors_reports_unreadable_file(monkeypatch, tmp_path):
    bad = tmp_path / "demo" / "bad.jsonl"
    bad.parent.mkdir(parents=True)
    bad.write_text("", encoding="utf-8")
    good = tmp_path / "demo" / "good.jsonl"
    good.write_text("", encoding="utf-8")

    real_parse = parse_session

    def flaky(path):
        if Path(path) == bad:
            raise OSError("locked")
        return real_parse(path)

    monkeypatch.setattr("outrider.transcripts.parse_session", flaky)
    results = dict(iter_sessions_with_errors(tmp_path))
    assert results[bad] is None
    assert isinstance(results[good], Session)


def test_load_sessions_skips_unreadable_file(monkeypatch, tmp_path):
    bad = tmp_path / "demo" / "bad.jsonl"
    bad.parent.mkdir(parents=True)
    bad.write_text("", encoding="utf-8")

    def always_fail(path):
        raise OSError("locked")

    monkeypatch.setattr("outrider.transcripts.parse_session", always_fail)
    assert load_sessions(tmp_path) == []


def test_assistant_message_defaults():
    msg = AssistantMessage(id="m", model=None, timestamp=None)
    assert msg.tool_calls == ()
    assert msg.has_text is False
