"""Combine repeated eval reports into one table per fixer model.

Usage: python scripts/aggregate_evals.py docs/runs/rep docs/runs/eval-hard-repeated
Reads every *.json eval report in the folder (written by `outrider eval --out`),
groups them by fixer model, and writes <out>.json and <out>.md.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

CONDITIONS = ("baseline", "briefing")


def infra_failure(result: dict) -> bool:
    """True when a run failed because the model API could not be reached, not because the model failed."""
    return str(result.get("error") or "").startswith("FireworksError")


def load_reports(folder: str | Path) -> list[dict]:
    reports = []
    for path in sorted(Path(folder).glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "results" in data and "summary" in data:
            data["_file"] = path.name
            reports.append(data)
    return reports


def aggregate(reports: list[dict]) -> dict:
    by_model: dict[str, list[dict]] = defaultdict(list)
    for rep in reports:
        by_model[str(rep.get("model"))].append(rep)
    out = {}
    for model, reps in sorted(by_model.items()):
        entry = {"runs": len(reps), "files": [r["_file"] for r in reps], "conditions": {}, "tasks": {}}
        for cond in CONDITIONS:
            all_results = [res for r in reps for res in r["results"] if res["condition"] == cond]
            results = [res for res in all_results if not infra_failure(res)]
            per_run = [sum(1 for res in r["results"] if res["condition"] == cond and res["passed"]) for r in reps]
            total = len(results)
            passed = sum(1 for res in results if res["passed"])
            entry["conditions"][cond] = {
                "passed": passed,
                "total": total,
                "pass_rate": round(passed / total, 3) if total else 0.0,
                "per_run": per_run,
                "mean_steps": round(sum(res["steps"] for res in results) / total, 2) if total else 0.0,
                "excluded_network_errors": len(all_results) - total,
            }
        tasks = sorted({res["task_id"] for r in reps for res in r["results"]})
        for task in tasks:
            entry["tasks"][task] = {
                cond: [res["passed"] for r in reps for res in r["results"] if res["task_id"] == task and res["condition"] == cond and not infra_failure(res)]
                for cond in CONDITIONS
            }
        out[model] = entry
    return out


def render(agg: dict, title: str = "Repeated eval") -> str:
    lines = [f"# {title}", "", "| Fixer model | Runs | Baseline passed | Briefing passed | Baseline mean steps | Briefing mean steps |", "|---|---|---|---|---|---|"]
    for model, e in agg.items():
        b, f = e["conditions"]["baseline"], e["conditions"]["briefing"]
        lines.append(
            f"| `{model}` | {e['runs']} | {b['passed']}/{b['total']} ({b['pass_rate'] * 100:.0f}%), per run {b['per_run']} "
            f"| {f['passed']}/{f['total']} ({f['pass_rate'] * 100:.0f}%), per run {f['per_run']} | {b['mean_steps']} | {f['mean_steps']} |"
        )
    for model, e in agg.items():
        lines += ["", f"## `{model}`: passes per task", "", "| Task | Baseline | Briefing |", "|---|---|---|"]
        for task, cells in e["tasks"].items():
            fmt = lambda xs: f"{sum(xs)}/{len(xs)}"
            lines.append(f"| {task} | {fmt(cells['baseline'])} | {fmt(cells['briefing'])} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    folder, out = argv
    reports = load_reports(folder)
    if not reports:
        print(f"no eval reports in {folder}", file=sys.stderr)
        return 1
    agg = aggregate(reports)
    Path(f"{out}.json").write_text(json.dumps(agg, indent=1) + "\n", encoding="utf-8")
    Path(f"{out}.md").write_text(render(agg), encoding="utf-8")
    print(render(agg))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
