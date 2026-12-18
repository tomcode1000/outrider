from pathlib import Path

from outrider import __version__
from outrider.cli import main

PROJECTS = Path(__file__).parent / "fixtures" / "projects"


def test_map_summarises_repo_sessions(capsys):
    code = main(["map", "--repo", "c:\\work\\demo", "--projects-dir", str(PROJECTS)])
    out = capsys.readouterr().out
    assert code == 0
    assert "sessions:    2" in out
    assert "messages:    7" in out
    assert "tool calls:  7 (4 edits, 2 errors)" in out
    assert "deepseek-v4p1-flash-1214-ultrafast" in out
    assert "kimi-k3p1-pro-ultrafast" in out
    assert "skipped:     2 malformed lines" in out


def test_map_lists_repo_relative_files(capsys):
    main(["map", "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS)])
    out = capsys.readouterr().out
    assert "files:       3" in out  # app/calc.py, pkg/util.py, __init__.py


def test_map_default_repo_is_relative_dot(monkeypatch, tmp_path, capsys):
    # Regression: repo "." was compared un-resolved and matched nothing.
    monkeypatch.chdir(tmp_path)
    code = main(["map", "--projects-dir", str(PROJECTS)])
    out = capsys.readouterr().out
    assert code == 1
    assert str(tmp_path.resolve()) in out  # resolved path is shown, not "."


def test_map_with_no_matching_sessions_exits_nonzero(capsys):
    code = main(["map", "--repo", "c:/work/nothing", "--projects-dir", str(PROJECTS)])
    out = capsys.readouterr().out
    assert code == 1
    assert "No transcripts found" in out


def test_map_with_missing_projects_dir_exits_nonzero(tmp_path, capsys):
    code = main(["map", "--repo", "c:/work/demo", "--projects-dir", str(tmp_path / "missing")])
    assert code == 1
    assert "No transcripts found" in capsys.readouterr().out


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
