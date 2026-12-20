import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "aggregate_evals.py"


def _load():
    spec = importlib.util.spec_from_file_location("aggregate_evals", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report(model, rows):
    results = [{"task_id": t, "condition": c, "passed": p, "steps": s} for t, c, p, s in rows]
    return {"model": model, "summary": {}, "results": results}


def test_aggregate_sums_runs_per_model(tmp_path):
    m = _load()
    (tmp_path / "a.json").write_text(json.dumps(_report("fast", [("t1", "baseline", False, 6), ("t1", "briefing", True, 4)])), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(_report("fast", [("t1", "baseline", True, 5), ("t1", "briefing", True, 4)])), encoding="utf-8")
    (tmp_path / "c.json").write_text(json.dumps(_report("cheap", [("t1", "baseline", False, 7), ("t1", "briefing", False, 3)])), encoding="utf-8")
    (tmp_path / "notes.json").write_text('{"not": "a report"}', encoding="utf-8")
    agg = m.aggregate(m.load_reports(tmp_path))
    assert set(agg) == {"fast", "cheap"}
    fast = agg["fast"]
    assert fast["runs"] == 2
    assert fast["conditions"]["baseline"] == {"passed": 1, "total": 2, "pass_rate": 0.5, "per_run": [0, 1], "mean_steps": 5.5, "excluded_network_errors": 0}
    assert fast["conditions"]["briefing"]["passed"] == 2
    assert fast["tasks"]["t1"] == {"baseline": [False, True], "briefing": [True, True]}


def test_render_table(tmp_path):
    m = _load()
    agg = m.aggregate([dict(_report("fast", [("t1", "baseline", False, 6), ("t1", "briefing", True, 4)]), _file="a.json")])
    md = m.render(agg, "Hard set")
    assert md.startswith("# Hard set")
    assert "| `fast` | 1 | 0/1 (0%), per run [0] | 1/1 (100%), per run [1] | 6.0 | 4.0 |" in md
    assert "| t1 | 0/1 | 1/1 |" in md


def test_main_writes_files_and_handles_errors(tmp_path):
    m = _load()
    assert m.main([]) == 2
    assert m.main([str(tmp_path), str(tmp_path / "out")]) == 1
    (tmp_path / "a.json").write_text(json.dumps(_report("fast", [("t1", "baseline", True, 5), ("t1", "briefing", True, 4)])), encoding="utf-8")
    assert m.main([str(tmp_path), str(tmp_path / "out")]) == 0
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["fast"]["runs"] == 1
    assert (tmp_path / "out.md").read_text(encoding="utf-8").startswith("# Repeated eval")


def test_network_failures_are_excluded_not_counted_as_fails(tmp_path):
    m = _load()
    rep = _report("fast", [("t1", "baseline", True, 5), ("t2", "baseline", False, 0), ("t1", "briefing", True, 4)])
    rep["results"][1]["error"] = "FireworksError: could not reach Fireworks: [Errno 11001] getaddrinfo failed"
    rep["_file"] = "a.json"
    agg = m.aggregate([rep])
    base = agg["fast"]["conditions"]["baseline"]
    assert base["total"] == 1 and base["passed"] == 1
    assert base["excluded_network_errors"] == 1
    assert agg["fast"]["tasks"]["t2"]["baseline"] == []
