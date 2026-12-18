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


def test_brief_is_a_stub_for_now(capsys):
    code = main(["brief", "fix the rounding bug"])
    assert code == 2
    assert "not built yet" in capsys.readouterr().err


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
        [sys.executable, "-m", "outrider", "brief", "x"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 2
    assert "not built yet" in result.stderr
