"""Edge-case tests for the transcript parser: odd records, odd content, odd files."""

import json
import sys
from pathlib import Path

import pytest

from outrider.transcripts import (
    _flatten_content,
    is_within,
    normalize_path,
    parse_session,
    to_repo_relative,
)

PROJECTS = Path(__file__).parent / "fixtures" / "projects"


def write_lines(tmp_path, lines, name="t.jsonl"):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_records(tmp_path, records, name="t.jsonl"):
    return write_lines(tmp_path, [json.dumps(r) for r in records], name)


def assistant(content, *, msg_id="m1", model="fast-1", ts="2026-12-18T10:00:00Z", **extra):
    message = {"role": "assistant", "content": content}
    if msg_id is not None:
        message["id"] = msg_id
    if model is not None:
        message["model"] = model
    record = {"type": "assistant", "message": message, "uuid": "u-" + str(msg_id), "cwd": "c:/work/demo"}
    if ts is not None:
        record["timestamp"] = ts
    record.update(extra)
    return record


def tool_use(call_id, name, tool_input, **extra):
    return {"type": "tool_use", "id": call_id, "name": name, "input": tool_input, **extra}


def tool_result(call_id, content, is_error=None, **extra):
    block = {"type": "tool_result", "tool_use_id": call_id, "content": content}
    if is_error is not None:
        block["is_error"] = is_error
    block.update(extra)
    return {"type": "user", "message": {"role": "user", "content": [block]}, "cwd": "c:/work/demo"}


# --- _flatten_content --------------------------------------------------------


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (None, ""),
        ("plain text", "plain text"),
        ("", ""),
        (["a", "b"], "a\nb"),
        ([{"type": "text", "text": "x"}, "y", {"type": "text", "text": "z"}], "x\ny\nz"),
        ([{"type": "image", "source": {}}], "[image]"),
        ([{"type": "text"}, {"type": "text", "text": 5}], ""),
        ([1, None, {"type": "text", "text": "kept"}], "kept"),
        ({"type": "text", "text": "from dict"}, "from dict"),
        ({"other": 1}, '{"other": 1}'),
        (42, "42"),
        (["nested", {"type": "image"}], "nested\n[image]"),
    ],
)
def test_flatten_content(content, expected):
    assert _flatten_content(content) == expected


def test_file_paths_excludes_generic_path_key():
    from outrider.transcripts import ToolCall

    call = ToolCall(id="x", name="Grep", input={"file_path": "a.py", "path": "src", "notebook_path": "n.ipynb"})
    assert call.file_paths() == ["a.py", "n.ipynb"]
    assert call.paths() == ["a.py", "n.ipynb", "src"]


def test_file_paths_ignores_blank_and_non_string():
    from outrider.transcripts import ToolCall

    call = ToolCall(id="x", name="Edit", input={"file_path": " ", "notebook_path": None})
    assert call.file_paths() == []


def test_flatten_content_unicode_is_preserved():
    assert _flatten_content([{"type": "text", "text": "café — 日本語 🚀"}]) == "café — 日本語 🚀"


def test_flatten_content_dict_with_non_string_text_falls_back_to_json():
    assert _flatten_content({"text": 7}) == '{"text": 7}'


# --- assistant records -------------------------------------------------------


def test_assistant_record_with_non_dict_message_is_ignored(tmp_path):
    path = write_records(tmp_path, [{"type": "assistant", "message": "oops", "cwd": "c:/work/demo"}])
    session = parse_session(path)
    assert session.messages == []
    assert session.cwd == "c:/work/demo"


def test_assistant_with_string_content_is_text(tmp_path):
    path = write_records(tmp_path, [assistant("Done, fixed it.")])
    session = parse_session(path)
    assert len(session.messages) == 1
    assert session.messages[0].has_text is True
    assert session.messages[0].tool_calls == ()


def test_assistant_with_whitespace_string_content_is_not_text(tmp_path):
    path = write_records(tmp_path, [assistant("   \n ")])
    assert parse_session(path).messages[0].has_text is False


def test_assistant_with_empty_text_block_is_not_text(tmp_path):
    path = write_records(tmp_path, [assistant([{"type": "text", "text": "  "}])])
    assert parse_session(path).messages[0].has_text is False


def test_non_dict_blocks_are_skipped(tmp_path):
    path = write_records(tmp_path, [assistant(["stray", 3, None, tool_use("t1", "Read", {"file_path": "a.py"})])])
    session = parse_session(path)
    assert [c.id for c in session.messages[0].tool_calls] == ["t1"]


def test_tool_use_with_non_dict_input_becomes_empty_mapping(tmp_path):
    path = write_records(tmp_path, [assistant([tool_use("t1", "Edit", "not-a-dict")])])
    call = parse_session(path).tool_calls[0]
    assert dict(call.input) == {}
    assert call.paths() == []
    assert call.is_edit is True


def test_tool_use_with_missing_name_is_not_edit(tmp_path):
    path = write_records(tmp_path, [assistant([{"type": "tool_use", "id": "t1", "input": {}}])])
    call = parse_session(path).tool_calls[0]
    assert call.name == ""
    assert call.is_edit is False


def test_tool_use_with_non_string_id_gets_empty_id(tmp_path):
    path = write_records(tmp_path, [assistant([{"type": "tool_use", "id": 123, "name": "Bash", "input": {}}])])
    call = parse_session(path).tool_calls[0]
    assert call.id == ""
    assert parse_session(path).result_for(call) is None


def test_empty_message_id_falls_back_to_uuid_and_line(tmp_path):
    path = write_records(
        tmp_path,
        [
            {"type": "assistant", "message": {"id": "", "model": "m", "content": []}, "uuid": "abc"},
        ],
    )
    assert parse_session(path).messages[0].id == "abc:1"


def test_missing_message_id_and_uuid_falls_back_to_line(tmp_path):
    path = write_records(tmp_path, [{"type": "assistant", "message": {"model": "m", "content": []}}])
    assert parse_session(path).messages[0].id == "line:1"


def test_same_message_id_merges_model_timestamp_sidechain_and_text(tmp_path):
    path = write_records(
        tmp_path,
        [
            assistant([{"type": "thinking", "thinking": "hmm"}], msg_id="m1", model=None, ts=None),
            assistant(
                [tool_use("t1", "Edit", {"file_path": "a.py"}), {"type": "text", "text": "editing"}],
                msg_id="m1",
                model="slow-1",
                ts="2026-12-18T10:00:05Z",
                isSidechain=True,
            ),
        ],
    )
    session = parse_session(path)
    assert len(session.messages) == 1
    msg = session.messages[0]
    assert msg.model == "slow-1"
    assert msg.timestamp == "2026-12-18T10:00:05Z"
    assert msg.has_text is True
    assert msg.is_sidechain is True
    assert [c.id for c in msg.tool_calls] == ["t1"]
    assert msg.tool_calls[0].model == "slow-1"


def test_first_model_wins_when_later_record_disagrees(tmp_path):
    path = write_records(
        tmp_path,
        [
            assistant([{"type": "thinking", "thinking": "a"}], msg_id="m1", model="first"),
            assistant([{"type": "thinking", "thinking": "b"}], msg_id="m1", model="second"),
        ],
    )
    assert parse_session(path).messages[0].model == "first"


def test_message_id_none_means_each_record_stands_alone(tmp_path):
    path = write_records(
        tmp_path,
        [
            assistant([tool_use("t1", "Read", {"file_path": "a.py"})], msg_id=None),
            assistant([tool_use("t2", "Read", {"file_path": "b.py"})], msg_id=None),
        ],
    )
    assert len(parse_session(path).messages) == 2


def test_non_string_model_is_treated_as_unknown(tmp_path):
    path = write_records(tmp_path, [assistant([], model=123)])
    session = parse_session(path)
    assert session.messages[0].model is None
    assert session.model_counts() == {"<unknown>": 1}


def test_model_counts_empty_session():
    from outrider.transcripts import Session

    assert Session(path=Path("x"), session_id=None, cwd=None, git_branch=None).model_counts() == {}


# --- user / tool_result records ---------------------------------------------


def test_user_record_with_non_dict_message_is_ignored(tmp_path):
    path = write_records(tmp_path, [{"type": "user", "message": "hi"}])
    assert parse_session(path).results == {}


def test_user_string_prompt_is_ignored(tmp_path):
    path = write_records(tmp_path, [{"type": "user", "message": {"role": "user", "content": "fix it"}}])
    assert parse_session(path).results == {}


def test_tool_result_with_missing_or_empty_tool_use_id_is_ignored(tmp_path):
    path = write_records(
        tmp_path,
        [
            tool_result(None, "x"),
            tool_result("", "y"),
            tool_result(5, "z"),
        ],
    )
    assert parse_session(path).results == {}


def test_duplicate_tool_result_keeps_the_first(tmp_path):
    path = write_records(tmp_path, [tool_result("t1", "first"), tool_result("t1", "second")])
    assert parse_session(path).results["t1"].content == "first"


def test_non_tool_result_blocks_are_ignored(tmp_path):
    path = write_records(
        tmp_path,
        [
            {
                "type": "user",
                "message": {"role": "user", "content": [{"type": "text", "text": "x"}, "stray", 1]},
            }
        ],
    )
    assert parse_session(path).results == {}


def test_result_without_timestamp_has_none(tmp_path):
    path = write_records(tmp_path, [tool_result("t1", "ok")])
    assert parse_session(path).results["t1"].timestamp is None


def test_result_is_error_defaults_false_when_key_absent(tmp_path):
    path = write_records(tmp_path, [tool_result("t1", "ok")])
    assert parse_session(path).results["t1"].is_error is False


def test_result_is_error_truthy_values_are_booleanised(tmp_path):
    path = write_records(tmp_path, [tool_result("t1", "ok", is_error=1)])
    assert parse_session(path).results["t1"].is_error is True


# --- metadata ----------------------------------------------------------------


def test_non_string_metadata_is_ignored_and_later_string_is_used(tmp_path):
    path = write_records(
        tmp_path,
        [
            {"type": "summary", "cwd": 5, "sessionId": ["x"], "gitBranch": None},
            {"type": "summary", "cwd": "c:/work/demo", "sessionId": "s1", "gitBranch": "dev"},
            {"type": "summary", "cwd": "c:/elsewhere", "sessionId": "s2", "gitBranch": "other"},
        ],
    )
    session = parse_session(path)
    assert (session.cwd, session.session_id, session.git_branch) == ("c:/work/demo", "s1", "dev")


def test_missing_metadata_is_all_none(tmp_path):
    path = write_records(tmp_path, [{"type": "summary"}])
    session = parse_session(path)
    assert (session.cwd, session.session_id, session.git_branch) == (None, None, None)


# --- file-level robustness ---------------------------------------------------


def test_crlf_line_endings_parse(tmp_path):
    path = tmp_path / "crlf.jsonl"
    raw = "\r\n".join(
        [
            json.dumps(assistant([tool_use("t1", "Edit", {"file_path": "c:/work/demo/a.py"})])),
            json.dumps(tool_result("t1", "ok")),
            "",
        ]
    )
    path.write_bytes(raw.encode("utf-8"))
    session = parse_session(path)
    assert len(session.messages) == 1
    assert session.results["t1"].content == "ok"
    assert session.malformed_lines == 0


def test_whitespace_only_file_is_empty_session(tmp_path):
    path = write_lines(tmp_path, ["   ", "\t", ""])
    session = parse_session(path)
    assert session.messages == []
    assert session.malformed_lines == 0


@pytest.mark.parametrize("bad", ["null", "42", '"a string"', "true", "[1,2]", "{broken", "{\"a\": }"])
def test_non_object_or_broken_lines_count_as_malformed(tmp_path, bad):
    path = write_lines(tmp_path, [bad])
    session = parse_session(path)
    assert session.malformed_lines == 1
    assert session.messages == []


def test_parsing_continues_after_malformed_lines(tmp_path):
    path = write_lines(
        tmp_path,
        [
            "{broken",
            json.dumps(assistant([tool_use("t1", "Read", {"file_path": "a.py"})])),
            "not json at all",
            json.dumps(tool_result("t1", "ok")),
        ],
    )
    session = parse_session(path)
    assert session.malformed_lines == 2
    assert [c.id for c in session.tool_calls] == ["t1"]
    assert session.results["t1"].content == "ok"


def test_unicode_paths_and_content_survive(tmp_path):
    path = write_records(
        tmp_path,
        [
            assistant([tool_use("t1", "Write", {"file_path": "c:/work/demo/données/日本.py", "content": "é"})]),
            tool_result("t1", "écrit ✅"),
        ],
    )
    session = parse_session(path)
    call = session.tool_calls[0]
    assert to_repo_relative(call.paths()[0], "c:/work/demo") == "données/日本.py"
    assert session.results["t1"].content == "écrit ✅"


def test_invalid_utf8_bytes_do_not_crash(tmp_path):
    path = tmp_path / "binary.jsonl"
    path.write_bytes(b'{"type":"summary","cwd":"c:/work/demo"}\n\xff\xfe bad bytes\n')
    session = parse_session(path)
    assert session.cwd == "c:/work/demo"
    assert session.malformed_lines == 1


def test_unknown_record_types_are_ignored(tmp_path):
    path = write_records(
        tmp_path,
        [
            {"type": "summary", "summary": "x"},
            {"type": "attachment", "attachment": {}},
            {"type": "api-request", "model": "m"},
            {"type": "file-history-snapshot", "snapshot": {}},
        ],
    )
    session = parse_session(path)
    assert session.messages == []
    assert session.results == {}
    assert session.malformed_lines == 0


def test_sidechain_user_record_does_not_break_results(tmp_path):
    path = write_records(tmp_path, [dict(tool_result("t1", "ok"), isSidechain=True)])
    assert parse_session(path).results["t1"].content == "ok"


# --- quick cwd peek and repo filtering --------------------------------------


def test_quick_cwd_reads_first_cwd(tmp_path):
    from outrider.transcripts import quick_cwd

    path = write_records(tmp_path, [{"type": "user", "cwd": "c:\\work\\demo"}, {"type": "user", "cwd": "c:/elsewhere"}])
    assert quick_cwd(path) == "c:\\work\\demo"


def test_quick_cwd_handles_escaped_quotes_and_unicode(tmp_path):
    from outrider.transcripts import quick_cwd

    path = write_records(tmp_path, [{"type": "user", "cwd": 'c:/work/"quoted"/données'}])
    assert quick_cwd(path) == 'c:/work/"quoted"/données'


def test_quick_cwd_none_when_missing_or_unreadable(tmp_path):
    from outrider.transcripts import quick_cwd

    assert quick_cwd(write_records(tmp_path, [{"type": "summary"}])) is None
    assert quick_cwd(tmp_path / "missing.jsonl") is None


def test_quick_cwd_none_when_cwd_is_beyond_first_chunk(tmp_path):
    from outrider.transcripts import quick_cwd

    big = "x" * 70_000
    path = write_lines(tmp_path, [json.dumps({"type": "summary", "pad": big}), json.dumps({"type": "user", "cwd": "c:/work/demo"})])
    assert quick_cwd(path) is None


def test_load_sessions_skips_other_repos_without_full_parse(monkeypatch, tmp_path):
    import outrider.transcripts as tr

    other = write_records(tmp_path, [{"type": "user", "cwd": "c:/work/other"}], name="other.jsonl")
    (tmp_path / "slug").mkdir()
    other.rename(tmp_path / "slug" / "other.jsonl")
    parsed = []
    real = tr.parse_session

    def spy(path):
        parsed.append(Path(path).name)
        return real(path)

    monkeypatch.setattr(tr, "parse_session", spy)
    assert tr.load_sessions(tmp_path, repo="c:/work/demo") == []
    assert parsed == []


def test_load_sessions_still_parses_files_without_early_cwd(monkeypatch, tmp_path):
    import outrider.transcripts as tr

    slug = tmp_path / "slug"
    slug.mkdir()
    big = "x" * 70_000
    path = slug / "late.jsonl"
    path.write_text(
        "\n".join([json.dumps({"type": "summary", "pad": big}), json.dumps({"type": "user", "cwd": "c:/work/demo"})]) + "\n",
        encoding="utf-8",
    )
    [session] = tr.load_sessions(tmp_path, repo="c:/work/demo")
    assert session.cwd == "c:/work/demo"


def test_load_sessions_keeps_matching_repo_after_peek(tmp_path):
    from outrider.transcripts import load_sessions

    assert [s.session_id for s in load_sessions(PROJECTS, repo="c:/work/demo")] == ["sess-a", "sess-c"]


# --- path helpers, extra cases ----------------------------------------------


def test_normalize_path_accepts_path_objects():
    assert normalize_path(Path("c:/work/demo")) == normalize_path("c:\\work\\demo")


def test_normalize_path_collapses_dot_segments():
    assert normalize_path("c:/work/demo/app/../app/calc.py") == normalize_path("c:/work/demo/app/calc.py")


def test_normalize_path_single_quotes():
    assert normalize_path("'c:/work/demo'") == normalize_path("c:/work/demo")


def test_normalize_path_git_bash_uppercase_drive():
    assert normalize_path("/C/Users/me/repo") == normalize_path("c:/Users/me/repo")


def test_normalize_path_drive_letter_folds_on_every_platform():
    assert normalize_path("/C/Users/me/repo") == normalize_path("C:\\Users\\me\\repo")
    assert normalize_path("D:/repo") == normalize_path("d:/repo")


def test_normalize_path_non_drive_case_follows_platform():
    # Case-insensitive on Windows, case-sensitive elsewhere (POSIX paths).
    same = normalize_path("/Work/Demo") == normalize_path("/work/demo")
    assert same is (sys.platform == "win32")


def test_is_within_git_bash_spelling():
    assert is_within("/c/work/demo/app/calc.py", "c:\\work\\demo") is True


def test_is_within_accepts_path_objects():
    assert is_within(Path("c:/work/demo/app"), Path("c:/work/demo")) is True


def test_to_repo_relative_accepts_trailing_slash_and_path_objects():
    assert to_repo_relative(Path("c:/work/demo/app/calc.py"), "c:/work/demo/") == "app/calc.py"


def test_to_repo_relative_git_bash_path_against_windows_repo():
    assert to_repo_relative("/c/work/demo/app/calc.py", "c:\\work\\demo") == "app/calc.py"


def test_to_repo_relative_empty_root_is_none():
    assert to_repo_relative("c:/work/demo/app.py", "") is None


# --- sessions started in another folder --------------------------------------


def _session_file(tmp_path, name, cwd, file_path):
    slug = tmp_path / "slug"
    slug.mkdir(exist_ok=True)
    records = [
        {"type": "assistant", "cwd": cwd, "message": {"id": "m1", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "e1", "name": "Edit", "input": {"file_path": file_path}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]}},
    ]
    path = slug / name
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


def test_session_started_elsewhere_counts_when_it_edits_the_repo(tmp_path):
    from outrider.transcripts import load_sessions

    _session_file(tmp_path, "a.jsonl", "c:/work/launcher", "c:/work/demo/app/calc.py")
    [session] = load_sessions(tmp_path, repo="c:/work/demo")
    assert session.cwd == "c:/work/launcher"


def test_session_started_elsewhere_without_repo_files_is_excluded(tmp_path):
    from outrider.transcripts import load_sessions

    _session_file(tmp_path, "a.jsonl", "c:/work/launcher", "c:/work/other/main.py")
    assert load_sessions(tmp_path, repo="c:/work/demo") == []


def test_sibling_folder_with_shared_prefix_is_not_the_repo(tmp_path):
    from outrider.transcripts import load_sessions

    _session_file(tmp_path, "a.jsonl", "c:/work/launcher", "c:/work/demo2/app.py")
    assert load_sessions(tmp_path, repo="c:/work/demo") == []


def test_transcripts_not_mentioning_the_repo_are_not_parsed(tmp_path, monkeypatch):
    import outrider.transcripts as tr

    _session_file(tmp_path, "a.jsonl", "c:/work/launcher", "c:/work/other/main.py")
    parsed = []
    real = tr.parse_session
    monkeypatch.setattr(tr, "parse_session", lambda p: parsed.append(p) or real(p))
    assert tr.load_sessions(tmp_path, repo="c:/work/demo") == []
    assert parsed == []


def test_signals_from_a_session_started_elsewhere(tmp_path):
    from outrider.signals import build_signals
    from outrider.transcripts import load_sessions

    _session_file(tmp_path, "a.jsonl", "c:/work/launcher", "c:/work/demo/app/calc.py")
    sessions = load_sessions(tmp_path, repo="c:/work/demo")
    assert list(build_signals(sessions, "c:/work/demo")) == ["app/calc.py"]
