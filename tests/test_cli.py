import json
from pathlib import Path

import pytest

from outrider import __version__
from outrider.cli import _repo_root, main

PROJECTS = Path(__file__).parent / "fixtures" / "projects"


def run_map(tmp_path, capsys, *args):
    """Run ``outrider map`` without opening a browser or writing into the repo."""
    code = main(["map", *args, "--no-open", "--out", str(tmp_path / "map.html")])
    return code, capsys.readouterr().out


def test_map_summarises_repo_sessions(tmp_path, capsys):
    code, out = run_map(tmp_path, capsys, "--repo", "c:\\work\\demo", "--projects-dir", str(PROJECTS))
    assert code == 0
    assert "sessions:    2" in out
    assert "messages:    7" in out
    assert "tool calls:  7 (4 edits, 2 errors)" in out
    assert "deepseek-v4p1-flash-1214-ultrafast" in out
    assert "kimi-k3p1-pro-ultrafast" in out
    assert "skipped:     2 malformed lines" in out


def test_map_lists_repo_relative_files(tmp_path, capsys):
    _, out = run_map(tmp_path, capsys, "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS))
    assert "files:       3" in out  # app/calc.py, pkg/util.py, pkg/__init__.py


def test_map_writes_page_and_prints_its_path(tmp_path, capsys):
    out_file = tmp_path / "nested" / "map.html"
    code = main(["map", "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS), "--no-open", "--out", str(out_file)])
    out = capsys.readouterr().out
    assert code == 0
    assert f"map:         {out_file}" in out
    assert out_file.is_file()
    html = out_file.read_text(encoding="utf-8")
    assert "Outrider map" in html
    assert "app/calc.py" in html


def test_map_page_contains_no_script_breakout(tmp_path, capsys):
    out_file = tmp_path / "map.html"
    main(["map", "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS), "--no-open", "--out", str(out_file)])
    html = out_file.read_text(encoding="utf-8")
    # The embedded JSON must not be able to close its own <script> element.
    data_start = html.index('<script id="data"')
    data_end = html.index("</script>", data_start)
    embedded = html[data_start:data_end]
    assert embedded.count("</script>") == 0
    assert "</" not in embedded.split(">", 1)[1]


def test_map_opens_browser_with_file_uri(tmp_path, capsys, monkeypatch):
    opened = []
    monkeypatch.setattr("outrider.cli.webbrowser.open", lambda url: opened.append(url) or True)
    out_file = tmp_path / "map.html"
    code = main(["map", "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS), "--out", str(out_file)])
    assert code == 0
    assert len(opened) == 1
    assert opened[0].startswith("file://")
    assert opened[0].endswith("map.html")


def test_map_does_not_open_browser_with_no_open(tmp_path, capsys, monkeypatch):
    opened = []
    monkeypatch.setattr("outrider.cli.webbrowser.open", lambda url: opened.append(url) or True)
    code, _ = run_map(tmp_path, capsys, "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS))
    assert code == 0
    assert opened == []


def test_map_default_output_is_under_repo_dot_outrider(tmp_path, capsys):
    repo = tmp_path / "myrepo"
    repo.mkdir()
    projects = tmp_path / "projects"
    (projects / "slug").mkdir(parents=True)
    record = {
        "type": "assistant",
        "cwd": str(repo),
        "message": {
            "id": "m1",
            "model": "fast-flash-1",
            "content": [{"type": "tool_use", "id": "t1", "name": "Edit", "input": {"file_path": str(repo / "a.py")}}],
        },
    }
    (projects / "slug" / "s.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
    code = main(["map", "--repo", str(repo), "--projects-dir", str(projects), "--no-open"])
    out = capsys.readouterr().out
    expected = repo / ".outrider" / "map.html"
    assert code == 0
    assert expected.is_file()
    assert f"map:         {expected}" in out


def test_repo_root_keeps_foreign_path_as_written():
    # Regression: on Linux, Path("c:/work/demo").resolve() glued it under the cwd.
    assert _repo_root("c:/work/demo") == "c:/work/demo"


def test_repo_root_resolves_existing_relative_path(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sub").mkdir()
    assert _repo_root("sub") == str((tmp_path / "sub").resolve())


def test_map_default_repo_is_relative_dot(monkeypatch, tmp_path, capsys):
    # Regression: repo "." was compared un-resolved and matched nothing.
    monkeypatch.chdir(tmp_path)
    code = main(["map", "--projects-dir", str(PROJECTS), "--no-open", "--out", str(tmp_path / "map.html")])
    out = capsys.readouterr().out
    assert code == 1
    assert str(tmp_path.resolve()) in out  # resolved path is shown, not "."


def test_map_with_no_matching_sessions_exits_nonzero(tmp_path, capsys):
    code, out = run_map(tmp_path, capsys, "--repo", "c:/work/nothing", "--projects-dir", str(PROJECTS))
    assert code == 1
    assert "No transcripts found" in out
    assert not (tmp_path / "map.html").exists()


def test_map_with_missing_projects_dir_exits_nonzero(tmp_path, capsys):
    code, out = run_map(tmp_path, capsys, "--repo", "c:/work/demo", "--projects-dir", str(tmp_path / "missing"))
    assert code == 1
    assert "No transcripts found" in out


def test_brief_without_api_key_exits_2(monkeypatch, capsys):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    code = main(["brief", "fix the rounding bug"])
    assert code == 2
    assert "FIREWORKS_API_KEY is not set" in capsys.readouterr().err


class _ScriptedClient:
    def __init__(self, claims=None, error=None):
        self.claims = claims if claims is not None else [{"kind": "fact", "path": "a.py", "line": 1, "quote": "x = 1"}]
        self.error = error
        self.calls = []

    def chat(self, messages, tools=None, **kwargs):
        from outrider.fireworks import ChatResponse

        self.calls.append(messages)
        if self.error:
            raise self.error
        call = {"id": "c1", "type": "function", "function": {"name": "submit_brief", "arguments": json.dumps({"claims": self.claims})}}
        return ChatResponse(content=None, model="fast-1", tool_calls=[call])


def _tiny_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    return repo


def test_cmd_brief_renders_briefing(tmp_path, capsys):
    from outrider.cli import cmd_brief

    repo = _tiny_repo(tmp_path)
    client = _ScriptedClient()
    code = cmd_brief("fix a.py", repo=str(repo), projects_dir=str(tmp_path / "none"), client=client)
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("# Outrider briefing: fix a.py")
    assert "- `a.py:1` - `x = 1`" in out
    assert "1 submitted, 1 verified, 0 dropped" in out
    assert len(client.calls) == 1


def test_cmd_brief_json_output(tmp_path, capsys):
    from outrider.cli import cmd_brief

    repo = _tiny_repo(tmp_path)
    code = cmd_brief("fix a.py", repo=str(repo), projects_dir=str(tmp_path / "none"), as_json=True, client=_ScriptedClient())
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert data["task"] == "fix a.py"
    assert data["verified"] == 1
    assert data["claims"][0]["path"] == "a.py"
    assert data["model"] == "fast-1"


def test_cmd_brief_save_run_writes_scrubbed_record(tmp_path, capsys):
    from outrider.cli import cmd_brief

    repo = _tiny_repo(tmp_path)
    client = _ScriptedClient()
    client.api_key = "fw-SECRET-XYZ"
    client.history = [{"request": {"model": "auto"}, "response": {"note": "echo fw-SECRET-XYZ"}}]
    outdir = tmp_path / "runs"
    code = cmd_brief("fix a.py", repo=str(repo), projects_dir=str(tmp_path / "none"), client=client, save_run=str(outdir))
    files = list(outdir.glob("*-brief.json"))
    assert code == 0
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert "fw-SECRET-XYZ" not in text
    data = json.loads(text)
    assert data["task"] == "fix a.py"
    assert data["brief"]["verified"] == 1
    assert data["api_calls"] == [{"request": {"model": "auto"}, "response": {"note": "echo [redacted]"}}]
    assert "saved run:" in capsys.readouterr().err


def test_cmd_brief_without_save_run_writes_nothing(tmp_path, capsys):
    from outrider.cli import cmd_brief

    repo = _tiny_repo(tmp_path)
    before = set(tmp_path.rglob("*"))
    cmd_brief("fix a.py", repo=str(repo), projects_dir=str(tmp_path / "none"), client=_ScriptedClient())
    assert set(tmp_path.rglob("*")) == before


def test_cmd_brief_fireworks_error_exits_1(tmp_path, capsys):
    from outrider.cli import cmd_brief
    from outrider.fireworks import FireworksError

    repo = _tiny_repo(tmp_path)
    code = cmd_brief("fix a.py", repo=str(repo), projects_dir=str(tmp_path / "none"), client=_ScriptedClient(error=FireworksError("HTTP 500")))
    assert code == 1
    assert "HTTP 500" in capsys.readouterr().err


def test_cmd_brief_passes_hot_files_to_scout(tmp_path, capsys):
    from outrider.cli import cmd_brief, hot_files

    repo = _tiny_repo(tmp_path)
    projects = tmp_path / "projects"
    (projects / "slug").mkdir(parents=True)
    cwd = str(repo.resolve())
    records = [
        {"type": "assistant", "cwd": cwd, "message": {"id": "m1", "model": "fast-1", "content": [
            {"type": "tool_use", "id": "e1", "name": "Edit", "input": {"file_path": "a.py"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]}},
        {"type": "assistant", "cwd": cwd, "message": {"id": "m2", "model": "fast-1", "content": [
            {"type": "tool_use", "id": "e2", "name": "Edit", "input": {"file_path": "a.py"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [{"type": "tool_result", "tool_use_id": "e2", "content": "ok"}]}},
        {"type": "assistant", "cwd": cwd, "message": {"id": "m3", "model": "fast-1", "content": [
            {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "pytest -q"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [
            {"type": "tool_result", "tool_use_id": "b1", "content": "1 failed", "is_error": True}]}},
        {"type": "assistant", "cwd": cwd, "message": {"id": "m4", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "b2", "name": "Bash", "input": {"command": "pytest -q"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [
            {"type": "tool_result", "tool_use_id": "b2", "content": "1 failed", "is_error": True}]}},
    ]
    (projects / "slug" / "s.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    hot = hot_files(str(repo.resolve()), str(projects))
    assert [h.path for h in hot] == ["a.py"]
    assert hot[0].level == "medium"

    client = _ScriptedClient()
    code = cmd_brief("fix a.py", repo=str(repo), projects_dir=str(projects), client=client)
    out = capsys.readouterr().out
    assert code == 0
    assert "Hot files (from your transcripts):" in out
    assert "- a.py - medium" in out


def test_version_flag(capsys):
    try:
        main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    assert __version__ in capsys.readouterr().out


def test_map_clean_repo_omits_skipped_line_and_unknown_models(tmp_path, capsys):
    code, out = run_map(tmp_path, capsys, "--repo", "c:/work/other", "--projects-dir", str(PROJECTS))
    assert code == 0
    assert "sessions:    1" in out
    assert "messages:    1" in out
    assert "tool calls:  1 (1 edits, 0 errors)" in out
    assert "files:       1" in out
    assert "skipped" not in out
    assert "<unknown>" not in out


def test_map_lists_models_most_common_first(tmp_path, capsys):
    _, out = run_map(tmp_path, capsys, "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS))
    lines = [line.strip() for line in out.splitlines()]
    start = lines.index("models:") + 1
    end = next(i for i in range(start, len(lines)) if lines[i].startswith("map:"))
    models = lines[start:end]
    assert models[0].endswith("deepseek-v4p1-flash-1214-ultrafast")
    assert models[-1].endswith("<unknown>")


def test_no_command_exits_with_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    assert "usage" in capsys.readouterr().err.lower()


def test_unknown_command_exits_with_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["scout"])
    assert exc.value.code == 2


def test_map_requires_repo_value(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["map", "--repo"])
    assert exc.value.code == 2


def test_brief_requires_task(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["brief"])
    assert exc.value.code == 2


def test_map_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["map", "--help"])
    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    assert "--projects-dir" in help_text
    assert "--no-open" in help_text
    assert "--out" in help_text


def test_module_entry_point_runs(tmp_path):
    import subprocess
    import sys

    root = Path(__file__).parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "outrider", "--version"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0
    assert "outrider" in result.stdout


def test_mcp_and_hook_help_available(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["mcp", "--help"])
    assert exc.value.code == 0
    with pytest.raises(SystemExit) as exc:
        main(["hook", "--help"])
    assert exc.value.code == 0


def test_scrub_local_paths_replaces_repo_and_home():
    from outrider.cli import scrub_local_paths

    home = str(Path.home())
    repo = home + "\\proj\\repo" if "\\" in home else home + "/proj/repo"
    raw = json.dumps({"repo": repo, "other": home + "/x", "plain": repo.replace("\\", "/")})
    out = scrub_local_paths(raw, repo)
    assert home not in out and home.replace("\\", "\\\\") not in out
    assert "<repo>" in out and "<home>" in out
    assert scrub_local_paths("nothing here", None) == "nothing here"
