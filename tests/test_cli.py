from pathlib import Path

import pytest

from outrider import __version__
from outrider.cli import _repo_root, main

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


def test_map_clean_repo_omits_skipped_line_and_unknown_models(capsys):
    code = main(["map", "--repo", "c:/work/other", "--projects-dir", str(PROJECTS)])
    out = capsys.readouterr().out
    assert code == 0
    assert "sessions:    1" in out
    assert "messages:    1" in out
    assert "tool calls:  1 (1 edits, 0 errors)" in out
    assert "files:       1" in out
    assert "skipped" not in out
    assert "<unknown>" not in out


def test_map_lists_models_most_common_first(capsys):
    main(["map", "--repo", "c:/work/demo", "--projects-dir", str(PROJECTS)])
    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    models = lines[lines.index("models:") + 1 :]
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
    assert "--projects-dir" in capsys.readouterr().out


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
