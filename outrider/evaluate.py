"""Before/after eval: does an Outrider briefing help a fast model fix seeded bugs?

For each task in ``evals/tasks.json`` the agent runs twice on a fresh copy of
``evals/fixture``: once with no briefing (baseline) and once with the scout's
checked briefing for that task injected into its system prompt. The agent
gets read_file, grep, edit_file, run_tests and submit tools. When it stops,
a hidden test for the task is copied into the workspace and the whole test
suite is run; the task passes only if every test passes.

Raw results (transcript per tool call, final test output, timings) are saved
as JSON; :func:`render_report` produces the markdown table.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .scout import _safe_repo_path, run_command, tool_grep, tool_read_file

DEFAULT_FIXTURE = Path("evals/fixture")
DEFAULT_TASKS = Path("evals/tasks.json")
DEFAULT_HIDDEN = Path("evals/hidden")
DEFAULT_WORK_DIR = Path(".outrider/eval")

CONDITIONS = ("baseline", "briefing")
BRIEFING_HEADER = "\n\n## Outrider briefing (verified before you start)\n\n"

AGENT_SYSTEM_PROMPT = """You are a coding agent fixing a bug in a small Python repository.

Use the tools to inspect the code, make the smallest correct change with edit_file, and run the tests with run_tests. Call submit when you are done.

Rules:
- edit_file replaces old_string with new_string in a file. old_string must match the file exactly and appear only once.
- Do not change the public function names or signatures.
- Keep the change minimal; existing tests must keep passing."""

AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file in the repo, with line numbers.",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, "required": ["path"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep",
            "description": "Search repo files with a regular expression. Returns path:line: text.",
            "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}}, "required": ["pattern"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Replace one exact occurrence of old_string with new_string in a file.",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}}, "required": ["path", "old_string", "new_string"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_tests",
            "description": "Run the repository's test suite (pytest) and return the output.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit",
            "description": "Finish and submit your change.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


@dataclass(frozen=True)
class Task:
    id: str
    prompt: str
    hot_files: tuple[str, ...]
    max_steps: int = 8


@dataclass
class TaskResult:
    task_id: str
    condition: str
    passed: bool
    steps: int
    seconds: float
    edits: int
    model: str | None = None
    error: str | None = None
    test_exit_code: int | None = None
    test_output: str = ""
    transcript: list[dict[str, Any]] = field(default_factory=list)


class TaskFileError(ValueError):
    pass


def load_tasks(path: str | Path, fixture_dir: str | Path | None = None) -> list[Task]:
    """Load and validate ``tasks.json``; optionally check hot files exist in the fixture."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TaskFileError(f"could not read tasks file: {exc}") from None
    items = raw.get("tasks") if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise TaskFileError("tasks file has no tasks")
    tasks: list[Task] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise TaskFileError("each task must be an object")
        task_id = item.get("id")
        prompt = item.get("prompt")
        hot = item.get("hot_files", [])
        if not isinstance(task_id, str) or not task_id.strip():
            raise TaskFileError("task id is required")
        if task_id in seen:
            raise TaskFileError(f"duplicate task id: {task_id}")
        if not isinstance(prompt, str) or not prompt.strip():
            raise TaskFileError(f"task {task_id} has no prompt")
        if not isinstance(hot, list) or not all(isinstance(p, str) for p in hot):
            raise TaskFileError(f"task {task_id} has invalid hot_files")
        max_steps = item.get("max_steps", 8)
        if not isinstance(max_steps, int) or isinstance(max_steps, bool) or max_steps < 1:
            raise TaskFileError(f"task {task_id} has invalid max_steps")
        if fixture_dir is not None:
            for rel in hot:
                if not (Path(fixture_dir) / rel).is_file():
                    raise TaskFileError(f"task {task_id}: hot file not in fixture: {rel}")
        seen.add(task_id)
        tasks.append(Task(id=task_id, prompt=prompt.strip(), hot_files=tuple(hot), max_steps=max_steps))
    return tasks


def prepare_workspace(fixture_dir: str | Path, work_root: str | Path, name: str) -> Path:
    """Copy the fixture repo into a fresh directory for one run."""
    workspace = Path(work_root) / name
    if workspace.exists():
        shutil.rmtree(workspace)
    shutil.copytree(
        fixture_dir,
        workspace,
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc", ".git"),
    )
    return workspace


# --- agent tools -------------------------------------------------------------


def tool_edit_file(workspace: str | Path, args: dict[str, Any]) -> str:
    """Exact single-occurrence string replacement inside the workspace."""
    target, error = _safe_repo_path(str(workspace), args.get("path"))
    if error or target is None:
        return f"error: {error}"
    old = args.get("old_string")
    new = args.get("new_string")
    if not isinstance(old, str) or not old:
        return "error: old_string is required"
    if not isinstance(new, str):
        return "error: new_string is required"
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as exc:
        return f"error: could not read file: {exc}"
    count = text.count(old)
    if count == 0:
        return "error: old_string not found in file"
    if count > 1:
        return f"error: old_string appears {count} times; include more context so it is unique"
    try:
        target.write_text(text.replace(old, new, 1), encoding="utf-8")
    except OSError as exc:
        return f"error: could not write file: {exc}"
    return f"edited {args.get('path')}"


def tool_run_tests(workspace: str | Path) -> str:
    """Run pytest in the workspace (the same command the final grader uses)."""
    result = run_command([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], str(workspace), timeout=120)
    if result.error:
        return f"error: {result.error}"
    return f"exit code {result.exit_code}\n{result.output[-2000:]}"


def _parse_arguments(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def run_agent(
    task: Task,
    workspace: Path,
    client: Any,
    briefing: str | None = None,
    max_steps: int | None = None,
) -> tuple[list[dict[str, Any]], int, int, str | None, str | None]:
    """Run the agent loop. Returns (transcript, steps, edits, model, error)."""
    steps_allowed = max_steps or task.max_steps
    system_prompt = AGENT_SYSTEM_PROMPT
    if briefing:
        system_prompt += BRIEFING_HEADER + briefing.strip()
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": task.prompt},
    ]
    transcript: list[dict[str, Any]] = []
    edits = 0
    model: str | None = None
    error: str | None = None
    submitted = False
    steps = 0

    for step in range(1, steps_allowed + 1):
        steps = step
        force_submit = step == steps_allowed
        tool_choice: Any = {"type": "function", "function": {"name": "submit"}} if force_submit else "auto"
        response = client.chat(messages, tools=AGENT_TOOLS, tool_choice=tool_choice)
        model = response.model or model
        assistant_message: dict[str, Any] = {"role": "assistant", "content": response.content or ""}
        if response.tool_calls:
            assistant_message["tool_calls"] = response.tool_calls
        messages.append(assistant_message)
        entry: dict[str, Any] = {"step": step, "model": response.model, "content": response.content or "", "calls": []}
        transcript.append(entry)
        if not response.tool_calls:
            error = "agent replied without calling a tool"
            break

        for call in response.tool_calls:
            function = call.get("function") or {}
            name = function.get("name") or ""
            args = _parse_arguments(function.get("arguments"))
            if name == "read_file":
                output = tool_read_file(str(workspace), args)
            elif name == "grep":
                output = tool_grep(str(workspace), args)
            elif name == "edit_file":
                output = tool_edit_file(workspace, args)
                if output.startswith("edited "):
                    edits += 1
            elif name == "run_tests":
                output = tool_run_tests(workspace)
            elif name == "submit":
                output = "Submitted."
                submitted = True
            else:
                output = f"error: unknown tool {name!r}"
            entry["calls"].append({"name": name, "args": args, "output": output[:1500]})
            messages.append({"role": "tool", "tool_call_id": call.get("id") or "", "name": name, "content": output[:8000]})
        if submitted:
            break

    if not submitted and error is None:
        error = "agent did not submit within the step limit"
    return transcript, steps, edits, model, error


def run_task(
    task: Task,
    fixture_dir: str | Path,
    hidden_dir: str | Path,
    client: Any,
    condition: str,
    *,
    briefing: str | None = None,
    work_root: str | Path,
    max_steps: int | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> TaskResult:
    """Run one task in one condition and grade it with the hidden test."""
    workspace = prepare_workspace(fixture_dir, work_root, f"{task.id}--{condition}")
    hidden_source = Path(hidden_dir) / f"{task.id}.py"
    if not hidden_source.is_file():
        raise TaskFileError(f"hidden test not found for task {task.id}: {hidden_source}")

    start = clock()
    try:
        transcript, steps, edits, model, error = run_agent(
            task, workspace, client, briefing=briefing if condition == "briefing" else None, max_steps=max_steps
        )
    except Exception as exc:  # a model/API failure is a failed run, not a crash
        transcript, steps, edits, model, error = [], 0, 0, None, f"{type(exc).__name__}: {exc}"

    hidden_target = workspace / "tests" / f"test_hidden_{task.id.replace('-', '_')}.py"
    hidden_target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(hidden_source, hidden_target)
    graded = run_command([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], str(workspace), timeout=120)
    seconds = clock() - start
    passed = graded.exit_code == 0 and not graded.error
    if graded.error:
        error = (error + "; " if error else "") + graded.error
    return TaskResult(
        task_id=task.id,
        condition=condition,
        passed=passed,
        steps=steps,
        seconds=round(seconds, 3),
        edits=edits,
        model=model,
        error=error,
        test_exit_code=graded.exit_code,
        test_output=(graded.output or "")[-2000:],
        transcript=transcript,
    )


# --- eval runner -------------------------------------------------------------


def _summarise(results: list[TaskResult]) -> dict[str, Any]:
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    return {
        "passed": passed,
        "total": total,
        "pass_rate": round(passed / total, 3) if total else 0.0,
        "mean_steps": round(sum(r.steps for r in results) / total, 2) if total else 0.0,
        "mean_seconds": round(sum(r.seconds for r in results) / total, 2) if total else 0.0,
        "mean_edits": round(sum(r.edits for r in results) / total, 2) if total else 0.0,
    }


def generate_briefings(tasks: Iterable[Task], fixture_dir: str | Path, client: Any, max_steps: int = 6) -> dict[str, str]:
    """Run the scout for each task against the fixture repo, with its hot files seeded."""
    from .scout import scout_brief
    from .signals import FileSignals

    briefings: dict[str, str] = {}
    for task in tasks:
        hot = [
            FileSignals(path=p, edits=4, tool_errors=2, test_failures=1, sessions=2, fast_messages=1, strong_messages=1)
            for p in task.hot_files
        ]
        brief = scout_brief(task.prompt, str(fixture_dir), client, hot_files=hot, max_steps=max_steps)
        briefings[task.id] = brief.render()
    return briefings


def run_eval(
    tasks: list[Task],
    fixture_dir: str | Path,
    hidden_dir: str | Path,
    client: Any,
    briefings: dict[str, str],
    *,
    work_root: str | Path,
    conditions: Iterable[str] = CONDITIONS,
    max_steps: int | None = None,
    clock: Callable[[], float] = time.monotonic,
    progress: Callable[[str], None] | None = None,
    scout_model: str | None = None,
) -> dict[str, Any]:
    """Run every task in every condition and return the JSON-serialisable report."""
    results: list[TaskResult] = []
    for condition in conditions:
        if condition not in CONDITIONS:
            raise ValueError(f"unknown condition: {condition}")
        for task in tasks:
            if progress:
                progress(f"[{condition}] {task.id} ...")
            result = run_task(
                task,
                fixture_dir,
                hidden_dir,
                client,
                condition,
                briefing=briefings.get(task.id),
                work_root=work_root,
                max_steps=max_steps,
                clock=clock,
            )
            results.append(result)
            if progress:
                progress(f"[{condition}] {task.id}: {'PASS' if result.passed else 'FAIL'} ({result.steps} steps, {result.seconds}s)")
    summary = {
        condition: _summarise([r for r in results if r.condition == condition])
        for condition in conditions
    }
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model": getattr(client, "model", None),
        "scout_model": scout_model or getattr(client, "model", None),
        "tasks": [asdict(t) for t in tasks],
        "briefings": dict(briefings),
        "summary": summary,
        "results": [asdict(r) for r in results],
    }


def render_report(report: dict[str, Any]) -> str:
    """Markdown summary table of a report returned by :func:`run_eval`."""
    summary = report.get("summary", {})
    scout_model = report.get("scout_model")
    model_line = f"Fixer model: `{report.get('model')}`"
    if scout_model and scout_model != report.get("model"):
        model_line += f" · Scout model: `{scout_model}`"
    lines = [
        "# Outrider eval",
        "",
        f"{model_line} · generated {report.get('generated_at')} · {len(report.get('tasks', []))} tasks",
        "",
        "| Condition | Passed | Pass rate | Mean steps | Mean edits | Mean seconds |",
        "|---|---|---|---|---|---|",
    ]
    for condition in CONDITIONS:
        s = summary.get(condition)
        if not s:
            continue
        lines.append(
            f"| {condition} | {s['passed']}/{s['total']} | {s['pass_rate'] * 100:.0f}% | {s['mean_steps']} | {s['mean_edits']} | {s['mean_seconds']} |"
        )
    lines += ["", "| Task | Baseline | Briefing |", "|---|---|---|"]
    by_key = {(r["task_id"], r["condition"]): r for r in report.get("results", [])}
    for task in report.get("tasks", []):
        cells = []
        for condition in CONDITIONS:
            r = by_key.get((task["id"], condition))
            cells.append("—" if r is None else ("pass" if r["passed"] else "fail") + f" ({r['steps']} steps, {r['seconds']}s)")
        lines.append(f"| {task['id']} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines) + "\n"


# --- CLI ---------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="outrider eval", description="Run the before/after briefing eval.")
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--tasks", default=str(DEFAULT_TASKS))
    parser.add_argument("--hidden", default=str(DEFAULT_HIDDEN))
    parser.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    parser.add_argument("--model", default=None, help="Fireworks model id for the scout (default: OUTRIDER_MODEL or 'auto')")
    parser.add_argument("--fixer-model", default=None, help="Fireworks model id for the fixing agent (default: same as --model)")
    parser.add_argument("--reuse-briefings", default=None, metavar="REPORT_JSON", help="Load the briefings from a previous report instead of running the scout again")
    parser.add_argument("--max-steps", type=int, default=None, help="Override per-task step limit")
    parser.add_argument("--only", default=None, metavar="IDS", help="Comma-separated task ids to run (default: all)")
    parser.add_argument("--out", default=None, help="Save the raw report JSON here")
    parser.add_argument("--report", default=None, help="Also write the markdown report here")
    return parser


def load_briefings(path: str | Path) -> dict[str, str]:
    """Read the ``briefings`` map out of a previous eval report."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TaskFileError(f"could not read briefings from {path}: {exc}") from None
    briefings = data.get("briefings") if isinstance(data, dict) else None
    if not isinstance(briefings, dict) or not all(isinstance(v, str) for v in briefings.values()):
        raise TaskFileError(f"{path} has no briefings map")
    return briefings


def main(argv: list[str] | None = None, client: Any = None, fixer_client: Any = None) -> int:
    from .fireworks import FireworksClient, FireworksError

    args = build_parser().parse_args(argv)
    try:
        tasks = load_tasks(args.tasks, args.fixture)
        if args.only:
            wanted = [part.strip() for part in args.only.split(",") if part.strip()]
            known = {t.id for t in tasks}
            unknown = [w for w in wanted if w not in known]
            if unknown or not wanted:
                raise TaskFileError(f"unknown task ids in --only: {', '.join(unknown) or '(none)'}")
            tasks = [t for t in tasks if t.id in wanted]
        reused = load_briefings(args.reuse_briefings) if args.reuse_briefings else None
    except TaskFileError as exc:
        print(f"outrider eval: {exc}", file=sys.stderr)
        return 2
    if client is None:
        client = FireworksClient(model=args.model)
        if not client.api_key:
            print("outrider eval: FIREWORKS_API_KEY is not set", file=sys.stderr)
            return 2
    if fixer_client is None:
        fixer_client = client if not args.fixer_model else FireworksClient(model=args.fixer_model)

    def progress(message: str) -> None:
        print(message, file=sys.stderr, flush=True)

    try:
        if reused is not None:
            missing = [t.id for t in tasks if t.id not in reused]
            if missing:
                raise TaskFileError(f"reused briefings are missing tasks: {', '.join(missing)}")
            briefings = {t.id: reused[t.id] for t in tasks}
            progress(f"reusing {len(briefings)} briefings")
        else:
            progress(f"generating {len(tasks)} briefings with the scout ...")
            briefings = generate_briefings(tasks, args.fixture, client)
        work_root = Path(args.work_dir)
        work_root.mkdir(parents=True, exist_ok=True)
        report = run_eval(
            tasks,
            args.fixture,
            args.hidden,
            fixer_client,
            briefings,
            work_root=work_root,
            max_steps=args.max_steps,
            progress=progress,
            scout_model=getattr(client, "model", None),
        )
    except (FireworksError, TaskFileError) as exc:
        print(f"outrider eval: {exc}", file=sys.stderr)
        return 1

    markdown = render_report(report)
    sys.stdout.write(markdown)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        progress(f"saved report: {out}")
    if args.report:
        Path(args.report).write_text(markdown, encoding="utf-8")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
