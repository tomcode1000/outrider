# Outrider

[![CI](https://github.com/tomcode1000/outrider/actions/workflows/ci.yml/badge.svg)](https://github.com/tomcode1000/outrider/actions/workflows/ci.yml)
[![tests](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tomcode1000/outrider/main/docs/assets/test-summary.json)](docs/assets/test-summary.json)
[![CodeQL](https://github.com/tomcode1000/outrider/actions/workflows/codeql.yml/badge.svg)](https://github.com/tomcode1000/outrider/actions/workflows/codeql.yml)
![built with Fireworks Nexus](https://img.shields.io/badge/built%20with-Fireworks%20Nexus-ff5a1f)

**Outrider shows where AI coding agents struggle in your codebase, and sends an ultra-fast scout ahead of them there.**

Built for the [Fireworks Ultra-fast Buildathon](https://ultra-fast-buildathon.fireworks.ai/) (Indie track). Every line of this project was written in a Claude Code session routed through Fireworks Nexus.

## For judges

| Claim | Evidence |
|---|---|
| Outrider reads real Claude Code transcripts, including the model that served each turn (Nexus routing trail) | [tests/test_transcripts.py](tests/test_transcripts.py) · [outrider/transcripts.py](outrider/transcripts.py) |
| Parsing never crashes on a bad transcript: malformed lines are counted and skipped; unreadable files are skipped | `test_malformed_lines_are_counted_not_fatal`, `test_load_sessions_skips_unreadable_file` in [tests/test_transcripts.py](tests/test_transcripts.py) |
| Edge cases are covered: CRLF files, invalid UTF-8, non-object JSON, unicode paths, duplicate and orphan results, missing message ids, odd tool inputs | [tests/test_transcripts_edge.py](tests/test_transcripts_edge.py) |
| Sessions are matched to the target repo across Windows/POSIX separators, git-bash paths and subdirectories | `test_is_within*`, `test_to_repo_relative*` in [tests/test_transcripts.py](tests/test_transcripts.py) |
| Difficulty signals per file: edits and re-edits, tool errors, failed test commands (including failures the tool did not flag as errors), cross-session revisits, strong-model share | [tests/test_signals.py](tests/test_signals.py) · [outrider/signals.py](outrider/signals.py) |
| The heat map is a squarified treemap: rectangles cover the canvas, never overlap, stay in bounds, area proportional to weight | [tests/test_map.py](tests/test_map.py) · [outrider/map.py](outrider/map.py) |
| The map page is self-contained: no external requests, strict Content-Security-Policy, embedded data cannot break out of its script tag | [tests/test_map.py](tests/test_map.py) |
| Every scout claim is checked mechanically: quoted lines must match, symbols must exist in the file, repro commands must be test commands with no shell operators and must actually fail. Unverified claims are dropped | [tests/test_scout.py](tests/test_scout.py) · [outrider/scout.py](outrider/scout.py) |
| The scout's Fireworks client: request shape, response parsing, HTTP/network/timeout errors, and the API key is scrubbed from every error message | [tests/test_fireworks.py](tests/test_fireworks.py) · [outrider/fireworks.py](outrider/fireworks.py) |
| Live Fireworks run through Nexus Auto (`model: auto` → `deepseek-v4p1-flash-1214-ultrafast`): 6 steps, 9 claims submitted, 9 verified, 0 dropped, key absent from the saved record | [docs/runs/2026-12-18T124539Z-brief.json](docs/runs/2026-12-18T124539Z-brief.json) |
| MCP tool `outrider_brief` (stdio JSON-RPC) and the Claude Code `UserPromptSubmit` hook, which never blocks a prompt | [tests/test_mcp_hook.py](tests/test_mcp_hook.py) · [outrider/mcp_server.py](outrider/mcp_server.py) · [outrider/hook.py](outrider/hook.py) |
| The before/after eval harness: fresh workspace per run, exact-match edits, hidden tests added only after the agent stops, original fixture never touched, API failures counted as failed runs | [tests/test_evaluate.py](tests/test_evaluate.py) · [outrider/evaluate.py](outrider/evaluate.py) |
| The local server (`outrider serve`): loopback only, no files served from disk, POST `/api/brief` requires JSON and is size-capped, the map is cached, and the live scout panel renders verified vs dropped claims | [tests/test_server.py](tests/test_server.py) · [outrider/server.py](outrider/server.py) |
| Before/after eval on 10 seeded tasks (`deepseek-v4p1-flash-1214-ultrafast`): baseline 10/10, briefing 10/10; mean steps 6.0 → 4.6, mean seconds 13.95 → 12.56 | [docs/runs/eval-2026-12-18.md](docs/runs/eval-2026-12-18.md) · [raw JSON](docs/runs/eval-2026-12-18.json) |
| 591 tests, run on Linux and Windows, Python 3.11 and 3.12 | [CI workflow](.github/workflows/ci.yml) · [docs/assets/test-summary.json](docs/assets/test-summary.json) |
| Security scanning on every push | [CodeQL workflow](.github/workflows/codeql.yml) |

Live demo and demo video: coming before submission (Dec 20).

## Status

What is built right now:

- **Transcript parser** (`outrider/transcripts.py`): turns `~/.claude/projects/<slug>/*.jsonl` into sessions, assistant messages grouped by API response, tool calls (with the model that issued them) and paired tool results with error flags.
- **Difficulty signals** (`outrider/signals.py`): per-file edits, tool errors, failed test runs, revisits across sessions and strong-model share, combined into a 0-100 score with fixed, documented weights.
- **Heat map** (`outrider map`): writes `.outrider/map.html`, a self-contained page with a treemap (red = agents struggle, green = easy) and a click-through detail panel showing every signal behind a file's score.
- **Local server + scout panel** (`outrider serve`): serves the map at `http://127.0.0.1:8765/` with a "Scout a task" box: type a task, the scout explores, and the page shows verified claims next to the dropped ones and why.
- **Scout** (`outrider brief "<task>"`): an ultra-fast model (Fireworks, OpenAI-compatible API) explores the repo with `read_file` and `grep` tools, submits claims, and only the mechanically verified claims reach the briefing. Repro commands are restricted to test commands with no shell operators, run without a shell, and must fail.
- **Agent integrations**: MCP server (`outrider mcp`) exposing `outrider_brief`, and a Claude Code `UserPromptSubmit` hook (`outrider hook`) that scouts only when the prompt names a hot file.
- **Before/after eval** (`outrider eval`): 10 seeded bug-fix tasks in `evals/fixture`; a fast model runs each task on a fresh copy with and without the scout's briefing, then a hidden test grades the result. Result: both conditions passed 10/10; the briefing needed fewer steps (6.0 → 4.6) and slightly less time.
- **CI**: pytest on Ubuntu + Windows (Python 3.11, 3.12), test-summary badge data, CodeQL.

In CI the scout runs against a scripted fake model. A live run against Fireworks is saved in [docs/runs/2026-12-18T124539Z-brief.json](docs/runs/2026-12-18T124539Z-brief.json): the brief, every verified claim, and the raw request/response history (no auth headers).

## Run it

```bash
pip install -e ".[dev]"
outrider map            # build the heat map from local transcripts and open it
outrider map --no-open  # write .outrider/map.html without opening a browser
outrider serve          # map + live scout panel at http://127.0.0.1:8765/ (Ctrl+C to stop)
outrider eval --model deepseek-v4p1-flash-1214-ultrafast --out docs/runs/eval.json
export FIREWORKS_API_KEY=...   # or put FIREWORKS_API_KEY=... in .env (gitignored)
outrider brief "fix the rounding bug in app/calc.py"   # scout a task (model: auto by default)
outrider brief "..." --model deepseek-v4p1-flash-1214-ultrafast --json
outrider brief "..." --save-run docs/runs   # also save the scrubbed request/response record
pytest                  # run the tests
```

The key is read from `FIREWORKS_API_KEY` (environment, or a gitignored `.env` in the current directory or repo root; the environment wins). `map` and the transcript parsing stay entirely local. `brief` (and the hook / MCP tool) send the task and the files the scout reads to Fireworks. The model is `OUTRIDER_MODEL` or `--model`, defaulting to `auto` (Nexus Auto); pin an ultra-fast id if you want one model.

### Plug it into your agent

MCP (Claude Code and other MCP clients):

```bash
claude mcp add outrider -- outrider mcp
```

Claude Code hook (`~/.claude/settings.json`):

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [ { "type": "command", "command": "outrider hook" } ] }
    ]
  }
}
```

## Eval

`evals/fixture` is a small `ledger` package with 10 seeded bugs (one per task in `evals/tasks.json`); the visible tests pass on the seeded code. For each task the fixer model runs twice on a fresh copy of the repo - once with no briefing, once with the scout's checked briefing for that task in its system prompt - using `read_file`, `grep`, `edit_file` and `run_tests`. When the agent stops, a hidden test for the task is copied in and the full suite is run; the task passes only if every test passes. Raw runs (per-step transcript, edit args, test output) are in `docs/runs/eval-2026-12-18.json`.

Model: `deepseek-v4p1-flash-1214-ultrafast` for both the scout and the fixer, 10 tasks, one run per condition.

| Condition | Passed | Pass rate | Mean steps | Mean edits | Mean seconds |
|---|---|---|---|---|---|
| baseline | 10/10 | 100% | 6.0 | 1.0 | 13.95 |
| briefing | 10/10 | 100% | 4.6 | 1.1 | 12.56 |

Both conditions solved all 10 tasks; with the briefing the model reached a fix in fewer steps (4.6 vs 6.0, -23%) and slightly less time. An earlier run before the hidden discount test was relaxed to a half-cent tolerance and two prompts were clarified scored baseline 7/10 and briefing 9/10 ([docs/runs/eval-2026-12-18-run1.md](docs/runs/eval-2026-12-18-run1.md), [raw](docs/runs/eval-2026-12-18-run1.json)).

## How a file gets its score

Every term is capped so one bad file cannot run away with the score:

| Signal | Weight | Saturates at |
|---|---|---|
| Tool errors on calls naming the file | 35% | 3 |
| Failed test runs charged to the file (edited since the last passing test run) | 25% | 2 |
| Re-edits (edits beyond the first) | 15% | 3 |
| Revisits across sessions (sessions beyond the first) | 15% | 2 |
| Share of touching messages served by a non-fast model | 10% | 100% |

Score 60 or more is **hard** (red), 30 or more **medium** (amber), below 30 **easy** (green). A file that was only read, with no errors, scores 0.
