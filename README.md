# Outrider

[![CI](https://github.com/tomcode1000/outrider/actions/workflows/ci.yml/badge.svg)](https://github.com/tomcode1000/outrider/actions/workflows/ci.yml)
[![tests](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/tomcode1000/outrider/main/docs/assets/test-summary.json)](docs/assets/test-summary.json)
[![CodeQL](https://github.com/tomcode1000/outrider/actions/workflows/codeql.yml/badge.svg)](https://github.com/tomcode1000/outrider/actions/workflows/codeql.yml)
![built with Fireworks Nexus](https://img.shields.io/badge/built%20with-Fireworks%20Nexus-ff5a1f)
[![live site](https://img.shields.io/badge/live-outrider--one.vercel.app-3b82f6)](https://outrider-one.vercel.app)

**Outrider shows where AI coding agents struggle in your codebase, and sends an ultra-fast scout ahead of them there.**

On 8 hard billing tasks, the scout cut the coding agent's steps by 22–25% for all three fast models tested, and every claim it handed over was checked in code before the agent saw it.

**Live site:** https://outrider-one.vercel.app · example map: https://outrider-one.vercel.app/demo/map.html

Jump to: [For judges](#for-judges) · [Real-world example](#real-world-example) · [How the scout helps](#after-the-red-how-the-scout-helps-the-agent) · [Run it](#run-it) · [Eval](#eval)

**Category:** Indie track · Nexus Auto, open and closed weights · coding agent: Claude Code

Built for the [Fireworks Ultra-fast Buildathon](https://ultra-fast-buildathon.fireworks.ai/) (Indie track). Every line of this project was written in a Claude Code session routed through Fireworks Nexus.

## In 30 seconds

- **What it does:** reads the Claude Code session logs already on your machine, maps every file by how much agents struggled there (red, amber, green), and before a task in a hard area sends an ultra-fast scout that hands your agent a short briefing. Every claim in the briefing is checked; anything unverified is dropped.
- **Why it matters:** the agent starts at the right lines with checked facts instead of re-exploring the hardest parts of your repo.
- **How it helps the agent after the red:** on a real trading-bot project, the map flagged `config.py` and `risk.py` red. For the next task there, the scout handed the agent 10 checked facts before its first step (where the cap must go, which orders to skip, which existing test a wrong default would break), the mistakes that made those files red. [See the example](#after-the-red-how-the-scout-helps-the-agent).
- **Measured:** across 3 fast models and 9 repeated runs of 8 hard tasks, briefed runs took **22-25% fewer steps** for every model and passed **7/8 in every run** (63/72 with the briefing vs 57/67 without). A live brief through Nexus Auto verified **9 of 9** claims.
- **Where it works:** in your agent (Claude Code hook, MCP tool `outrider_brief`), in the terminal (`outrider brief`), and in a local web app (`outrider serve`).
- **Try it:** `python -m pip install -e .` then `python -m outrider serve` in a repo where you use Claude Code. Landing page: [docs/index.html](docs/index.html) · example map: [docs/demo/map.html](docs/demo/map.html) · docs: [docs/docs.html](docs/docs.html).

## The problem

Coding agents don't struggle everywhere. They struggle somewhere. Some files they breeze through; others they edit, fail the tests on, and come back to across sessions. You only ever see one session at a time, so you can't see where those places are, and every new task starts blind. Faster, cheaper models need the most help in exactly those places.

## What Outrider offers

1. **See where** - `outrider map` reads the Claude Code session logs already on your machine (tool calls, errors, and the model Nexus routed each turn) and scores every file by how much agents struggled there: red hard, amber medium, green easy. Click a file to see the evidence.
2. **Scout ahead** - before a task in a hot area, an ultra-fast open model explores the repo and writes a short briefing. Every claim is checked mechanically (quoted lines match, symbols exist, failing test commands really fail); unverified claims are dropped. The briefing reaches your agent through the Claude Code hook, the `outrider_brief` MCP tool, the CLI, or the local web app.

It is not a notes file: briefings are per-task and verified. It is not a router: Outrider reads the trail Nexus leaves and calls Fireworks with `model: auto`.

## What it solves

| Without Outrider | With Outrider |
|---|---|
| You can't see where agents keep struggling in your repo | A heat map of every file, with the evidence behind each score |
| Each task in a hard area starts blind, and the agent re-explores | The agent starts with the exact lines, symbols and failing tests that matter |
| Agents can act on guessed or stale context | Unverified claims are dropped before the agent sees them |
| In a red file, the agent learns the traps by failing tests first | The agent starts with the traps already checked: the right place to change, what not to break |
| Cheaper, faster models struggle most in the hard parts | A weaker model passed 6/8 → 7/8 hard tasks with the same briefings |
| Nothing tells you where to add tests or refactor | Red files are your list of where to invest |

## Real-world example

Outrider pointed at a real trading-bot project of ours (`fairvenue-bot`), using nothing but the Claude Code history already on disk: 2 sessions, 32 tracked files mapped.

![Outrider map of fairvenue-bot: two hard files in red, five medium in amber](docs/assets/case-fairvenue-bot.svg)

| File | Level | Score | Why |
|---|---|---|---|
| `fvbot/config.py` | hard | 80.8 | 2 failed tool calls, 2 failed test runs after edits, came back to in 2 sessions |
| `fvbot/risk.py` | hard | 69.2 | 8 edits, 1 failed tool call, 3 failed test runs, 2 sessions |
| `fvbot/model.py` | medium | 59.2 | 1 failed tool call, 2 failed test runs, 2 sessions |
| `fvbot/strategy.py` | medium | 57.5 | 6 edits, 3 failed test runs, 2 sessions |

Map data: [docs/runs/case-fairvenue-bot-map.json](docs/runs/case-fairvenue-bot-map.json). The red files are also the developer's shortlist for new tests or a refactor.

## After the red: how the scout helps the agent

The map tells you where agents struggle. The scout changes what happens the next time an agent works there.

**When it runs:** after you give a task that touches a hot file, before your agent takes its first step. With the Claude Code hook this is automatic: name a red or amber file in your prompt and the scout runs first; name only green files and it stays silent.

**A real run on the red files above.** Task: *"Add a max_order_notional setting to fvbot/config.py that caps the USDC value of a single order, load it from the JSON config like the other values, and enforce it in fvbot/risk.py."* The scout (`deepseek-v4p1-flash-1214-ultrafast`) took 8 steps and handed over 10 claims, all 10 verified against the code, including:

| Checked fact | What it saves the agent from |
|---|---|
| `fvbot/config.py:60`: `Config.load` coerces by the default's type, so a `Decimal` default needs no loader change | Rewriting the config loader for nothing |
| `fvbot/config.py:51`: unknown config keys raise `ValueError` | Adding the key to `config.json` before the field exists, and failing |
| `fvbot/risk.py:133`: `filter_actions` is the single enforcement point for order caps | Putting the cap in the wrong place |
| `fvbot/risk.py:142`: the cap logic must skip `reduce_only` orders | Blocking the orders that close risk |
| `tests/test_risk.py:118`: an existing test places ~120.5 USDC with the default config | Choosing a default that breaks existing tests |
| `config.json:3`: Decimal values are stored as strings | A deployed config that silently keeps the default |

Without the briefing, the agent has to find each of these by exploring, or by failing the tests first, which is exactly the trail that made these files red. Record: [docs/runs/case-fairvenue-bot-brief.json](docs/runs/case-fairvenue-bot-brief.json).

**What it changes, measured:**

- **Fewer steps to a fix:** with the briefing, the ultra-fast model needed 6.0 → 4.6 steps (n = 10) and 6.12 → 5.12 steps (n = 8).
- **More tasks solved by a cheaper model:** with the same briefings, `glm-flash-latest` passed 6/8 → 7/8 hard tasks. The task it gained: without the briefing it added raw floats and returned 2.01 instead of 2.02; the briefing quoted the exact lines and the rounding behaviour, and it rounded each entry and passed.
- **No made-up context:** every claim the agent receives was checked against the code; claims that do not check out are dropped before the agent sees them.


## External evidence

Outrider's scout follows a mechanism that has been tested at a much larger scale:

- **Scrouting** ([arXiv 2608.04804](https://arxiv.org/abs/2608.04804)): a small model scouts the repository first and hands over claims that are "sandbox-verified, with false claims stripped before delivery". On 266 SWE-bench Pro tasks it matched the best single model (159 vs 158 solved) at about a fifth of the cost per solve. The ablation shows "the handoff rather than the routing decision carries the result", and the handoff lifted the cheaper fixers while slightly hurting the strongest. Our own eval below shows the same pattern on a shipped tool: the strong fast model reaches the same pass rate in fewer steps, and a cheaper model solves more.
- **SWE-agent** ([arXiv 2405.15793](https://arxiv.org/abs/2405.15793)): "Any attempt at editing has a 90.5% chance of eventually being successful. This probability drops off to 57.2% after a single failed edit." Failed edits compound, which is why Outrider maps where they happen.
- **AGENTS.md study, ETH Zürich** ([arXiv 2602.11988](https://arxiv.org/abs/2602.11988)): repository context files "do not generally improve task success rates, while increasing inference cost by over 20%". So Outrider writes per-task, verified briefings, not a notes file.

## For judges

| Claim | Evidence |
|---|---|
| Demo video: the problem, a live run on a real project, and how Nexus was used | Recorded on the buildathon submission recorder and attached to the submission |
| Repeated eval, 3 fast models x 3 runs x 8 hard tasks: 22-25% fewer steps with the briefing for every model; 7/8 passed in every briefed run (63/72 vs 57/67 without) | [docs/runs/eval-hard-repeated.md](docs/runs/eval-hard-repeated.md) · [raw runs](docs/runs/rep/) |
| Outrider reads real Claude Code transcripts, including the model that served each turn (Nexus routing trail) | [tests/test_transcripts.py](tests/test_transcripts.py) · [outrider/transcripts.py](outrider/transcripts.py) |
| Parsing never crashes on a bad transcript: malformed lines are counted and skipped; unreadable files are skipped | `test_malformed_lines_are_counted_not_fatal`, `test_load_sessions_skips_unreadable_file` in [tests/test_transcripts.py](tests/test_transcripts.py) |
| Edge cases are covered: CRLF files, invalid UTF-8, non-object JSON, unicode paths, duplicate and orphan results, missing message ids, odd tool inputs | [tests/test_transcripts_edge.py](tests/test_transcripts_edge.py) |
| Sessions are matched to the target repo across Windows/POSIX separators, git-bash paths and subdirectories | `test_is_within*`, `test_to_repo_relative*` in [tests/test_transcripts.py](tests/test_transcripts.py) |
| Difficulty signals per file: edits and re-edits, tool errors, failed test commands (including failures the tool did not flag as errors), cross-session revisits, strong-model share | [tests/test_signals.py](tests/test_signals.py) · [outrider/signals.py](outrider/signals.py) |
| The heat map is a squarified treemap: rectangles cover the canvas, never overlap, stay in bounds, area proportional to weight | [tests/test_map.py](tests/test_map.py) · [outrider/map.py](outrider/map.py) |
| The map page is self-contained: no external requests, strict Content-Security-Policy, embedded data cannot break out of its script tag | [tests/test_map.py](tests/test_map.py) |
| Public landing page and a static demo map of Outrider's own repo (gitignored files filtered out); every number on the page is checked against the saved run records | [docs/index.html](docs/index.html) · [docs/demo/map.html](docs/demo/map.html) · [tests/test_landing.py](tests/test_landing.py) |
| Every scout claim is checked mechanically: quoted lines must match, symbols must exist in the file, repro commands must be test commands with no shell operators and must actually fail. Unverified claims are dropped | [tests/test_scout.py](tests/test_scout.py) · [outrider/scout.py](outrider/scout.py) |
| The scout's Fireworks client: request shape, response parsing, HTTP/network/timeout errors, and the API key is scrubbed from every error message | [tests/test_fireworks.py](tests/test_fireworks.py) · [outrider/fireworks.py](outrider/fireworks.py) |
| Live Fireworks run through Nexus Auto (`model: auto` → `deepseek-v4p1-flash-1214-ultrafast`): 6 steps, 9 claims submitted, 9 verified, 0 dropped, key absent from the saved record | [docs/runs/2026-12-18T124539Z-brief.json](docs/runs/2026-12-18T124539Z-brief.json) |
| MCP tool `outrider_brief` (stdio JSON-RPC) and the Claude Code `UserPromptSubmit` hook, which never blocks a prompt | [tests/test_mcp_hook.py](tests/test_mcp_hook.py) · [outrider/mcp_server.py](outrider/mcp_server.py) · [outrider/hook.py](outrider/hook.py) |
| The before/after eval harness: fresh workspace per run, exact-match edits, hidden tests added only after the agent stops, original fixture never touched, API failures counted as failed runs | [tests/test_evaluate.py](tests/test_evaluate.py) · [outrider/evaluate.py](outrider/evaluate.py) |
| The local server (`outrider serve`): loopback only, no files served from disk, POST `/api/brief` requires JSON and is size-capped, the map is cached, and the live scout panel renders verified vs dropped claims | [tests/test_server.py](tests/test_server.py) · [outrider/server.py](outrider/server.py) |
| Before/after eval on 10 seeded tasks (`deepseek-v4p1-flash-1214-ultrafast`): baseline 10/10, briefing 10/10; mean steps 6.0 → 4.6, mean seconds 13.95 → 12.56 | [docs/runs/eval-2026-12-18.md](docs/runs/eval-2026-12-18.md) · [raw JSON](docs/runs/eval-2026-12-18.json) |
| Harder eval (8 billing tasks, subtler and multi-file bugs, same model): baseline 7/8, briefing 7/8; mean steps 6.12 → 5.12, mean seconds 14.28 → 12.86 | [docs/runs/eval-hard-2026-12-18.md](docs/runs/eval-hard-2026-12-18.md) · [raw JSON](docs/runs/eval-hard-2026-12-18.json) |
| Harder eval with a weaker fixer (`glm-flash-latest`) and the same ultra-fast briefings: baseline 6/8 (75%), briefing 7/8 (88%); the flipped task `running-balance-rounding` failed at 2.01 vs 2.02 without the briefing | [docs/runs/eval-hard-glm-flash-2026-12-18.md](docs/runs/eval-hard-glm-flash-2026-12-18.md) · [raw JSON](docs/runs/eval-hard-glm-flash-2026-12-18.json) |
| 664 tests, run on Linux and Windows, Python 3.11 and 3.12 | [CI workflow](.github/workflows/ci.yml) · [docs/assets/test-summary.json](docs/assets/test-summary.json) |
| Security scanning on every push | [CodeQL workflow](.github/workflows/codeql.yml) |

**Live vs simulated:** the map, the scout, the briefings and every eval number come from real runs (records in `docs/runs/`). The CI test suite uses a scripted fake model so it needs no API key. Live site: https://outrider-one.vercel.app.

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

## How the pieces fit

```
Claude Code sessions (routed by Nexus)
  ~/.claude/projects/<slug>/*.jsonl          (already on the developer's machine)
        |
   transcripts.py  ->  signals.py  ->  map.py  ->  .outrider/map.html   (static file)
                                   \->  server.py ->  outrider serve   (http://127.0.0.1:8765/)
                                                         |
                                            map page + "Scout a task" box

A task (outrider brief | MCP outrider_brief | Claude Code hook | Scout box)
        |
   scout.py: ultra-fast model (Fireworks, model=auto) + read_file / grep
        |
   claims  ->  verify_claim: line quote matches | symbol exists | test command fails
        |
   checked briefing  ->  the coding agent
```

Everything runs on the developer's machine. `outrider serve` is the local web UI; there is no hosted backend, no account and no database - the page is generated from the local transcripts on request, and the only network call is the scout's request to Fireworks.

## Run it

**Requirements:** Python 3.11 or newer (no third-party runtime dependencies). Claude Code with local transcripts (`~/.claude/projects/`) for the map. A Fireworks API key only for the scout features (`brief`, the `serve` panel, `mcp`, `hook`, `eval`); the key is never needed for `map`.

```bash
python -m pip install -e ".[dev]"          # runtime has no deps; [dev] adds pytest

python -m outrider map                     # heat map from local transcripts -> opens .outrider/map.html
python -m outrider map --no-open           # write .outrider/map.html without opening a browser
python -m outrider serve                   # map + live scout panel at http://127.0.0.1:8765/ (Ctrl+C stops)

python -m outrider brief "fix the rounding bug in app/calc.py"   # scout a task (model: auto by default)
python -m outrider brief "..." --model deepseek-v4p1-flash-1214-ultrafast --json
python -m outrider brief "..." --save-run docs/runs              # also save the scrubbed request/response record
python -m outrider eval --model deepseek-v4p1-flash-1214-ultrafast --out docs/runs/eval.json

python -m pytest                           # 664 tests
```

`python -m outrider ...` works everywhere Python is on PATH. If your Python's `Scripts` directory is on PATH (common on macOS/Linux and python.org installs on Windows), the short `outrider ...` form works too; on Microsoft Store Python for Windows it usually does not.

Every command accepts `--help`. Useful options: `map`/`serve`/`brief` take `--repo` (default: current directory) and `--projects-dir` (default `~/.claude/projects`); `serve` takes `--port` (default 8765) and `--no-open`; `brief` takes `--model`, `--max-steps` (default 10) and `--json`.

**The key:** set `FIREWORKS_API_KEY` in the environment, or put `FIREWORKS_API_KEY=...` in a `.env` file in the current directory or repo root (gitignored; the environment wins). `map` and the transcript parsing stay entirely local. `brief` (and the `serve` panel, hook and MCP tool) send the task and the files the scout reads to Fireworks. The model is `OUTRIDER_MODEL` or `--model`, defaulting to `auto` (Nexus Auto); pin an ultra-fast id if you want one model.

### The UI

`python -m outrider serve` runs a local web app on `127.0.0.1:8765` (loopback only). It has four screens:

1. **Repository Map** - stat cards (total, hard and medium files, sessions), a treemap of every file agents touched, sized and coloured by difficulty (red hard, amber medium, green easy), a difficulty donut and a file search.
2. **File detail** - click a tile: score out of 100, level, a plain-language "Why is this red/amber/green?" built from the file's signals, and the signals themselves (edits and re-edits, tool calls, tool errors, failed test runs, messages, sessions, strong-model share).
3. **Scout a Task** - type a task; the ultra-fast scout explores the repo and the page lists Verified Claims next to Dropped Claims with the reason for each, plus the raw briefing. A failure shows the error, and nothing is passed to your agent.
4. **Docs** - a quick reference for the CLI, MCP tool and hook.

If the repository has no Claude Code sessions yet, the app shows "No Sessions Yet".

**Your app vs the example map.** The website's "Explore the map" opens [docs/demo/map.html](docs/demo/map.html): the same screens, but a fixed snapshot of *Outrider's own* repository, labelled as an example, with the scout disabled. Your own figures only ever appear in the app on your machine; a website has no access to your logs. `scripts/make_demo.py` rebuilds the example (tracked files only) and the landing page preview numbers.

Routes: `GET /` (page), `GET /api/map` (map JSON), `GET /api/health`, `POST /api/brief` (`{"task": "..."}`). Nothing is served from disk; POSTs must be `application/json` and are capped at 64 KiB.

There is deliberately no hosted dashboard: all data is your local transcripts, and the scout's main surface is inside your agent (MCP tool + hook).

### Plug it into your agent

MCP (Claude Code and other MCP clients):

```bash
claude mcp add outrider -- python -m outrider mcp
```

Claude Code hook (`~/.claude/settings.json`) - scouts only when the prompt names a hard/medium file, prints nothing otherwise, and never blocks the prompt:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [ { "type": "command", "command": "python -m outrider hook" } ] }
    ]
  }
}
```

### Troubleshooting

- **`No transcripts found for <repo>`** - run from the repo directory where you used Claude Code, pass `--repo <path>`, or point `--projects-dir` at a different Claude projects folder. Transcripts are `~/.claude/projects/<slug>/*.jsonl`.
- **`FIREWORKS_API_KEY is not set`** - only the scout features need it; see "The key" above.
- **Port already in use** - `outrider serve --port 8766`.
- **Nothing in the map is red** - the map only has evidence from the transcripts it read: failed test runs, tool errors, re-edits and cross-session revisits. A short clean session produces mostly green files.

## Eval

`evals/fixture` is a small `ledger` package with 10 seeded bugs (one per task in `evals/tasks.json`); the visible tests pass on the seeded code. For each task the fixer model runs twice on a fresh copy of the repo - once with no briefing, once with the scout's checked briefing for that task in its system prompt - using `read_file`, `grep`, `edit_file` and `run_tests`. When the agent stops, a hidden test for the task is copied in and the full suite is run; the task passes only if every test passes. Raw runs (per-step transcript, edit args, test output) are in `docs/runs/eval-2026-12-18.json`.

Model: `deepseek-v4p1-flash-1214-ultrafast` for both the scout and the fixer, 10 tasks, one run per condition.

| Condition | Passed | Pass rate | Mean steps | Mean edits | Mean seconds |
|---|---|---|---|---|---|
| baseline | 10/10 | 100% | 6.0 | 1.0 | 13.95 |
| briefing | 10/10 | 100% | 4.6 | 1.1 | 12.56 |

With the briefing the model reached the same 10/10 in fewer steps (6.0 → 4.6, -23%) and less time (13.95s → 12.56s).

### Harder set

`evals/fixture_hard` (`billing` package) and `evals/tasks_hard.json` hold 8 harder tasks: marginal pricing tiers, coupon stacking with a 50% cap, overdue days and proration against real month lengths, running-balance ordering and per-entry rounding, and a multi-file `checkout` that depends on the other modules. All 8 hidden tests fail on the seeded repo; a reference fix passes the whole suite.

| Condition | Passed | Pass rate | Mean steps | Mean edits | Mean seconds |
|---|---|---|---|---|---|
| baseline | 7/8 | 88% | 6.12 | 1.5 | 14.28 |
| briefing | 7/8 | 88% | 5.12 | 2.0 | 12.86 |

With the briefing the model reached the same 7/8 in fewer steps (6.12 → 5.12, -16%) and less time (14.28s → 12.86s). Raw runs: [docs/runs/eval-hard-2026-12-18.json](docs/runs/eval-hard-2026-12-18.json).

#### Weaker fixer

Same 8 hard tasks, same briefings (reused verbatim from the run above, generated by the ultra-fast scout), fixer pinned to `glm-flash-latest`:

| Condition | Passed | Pass rate | Mean steps | Mean edits | Mean seconds |
|---|---|---|---|---|---|
| baseline | 6/8 | 75% | 5.5 | 1.5 | 15.03 |
| briefing | 7/8 | 88% | 4.88 | 1.88 | 14.47 |

With the briefing the weaker model solved one more task (6/8 → 7/8) in fewer steps (5.5 → 4.88). The task it gained, `running-balance-rounding`: without the briefing it added raw floats and produced 2.01 instead of 2.02; with the briefing, which quotes `total += entry["amount"]` and `round(total, 2)` and flags the rounding behaviour, it rounded each entry half up and passed. Raw runs: [docs/runs/eval-hard-glm-flash-2026-12-18.json](docs/runs/eval-hard-glm-flash-2026-12-18.json) (with [a re-run record](docs/runs/eval-hard-glm-flash-checkout-rerun.json)).

The harness can also separate the two roles: `--model` picks the scout's model, `--fixer-model` the fixing agent's, and `--reuse-briefings <report.json>` reuses the briefings from an earlier run so two fixers are compared on identical briefings.

### Repeated runs: 3 models x 3 runs

The hard set again, with fresh briefings from the scout (generated once and reused unchanged, so every model sees identical briefings), each fixer run 3 times per condition:

| Fixer model | Without briefing | With briefing | Mean steps |
|---|---|---|---|
| `deepseek-v4p1-flash-1214-ultrafast` | 19/22 (86%), per run 7, 6, 7 | 21/24 (88%), 7 every run | 6.0 → 4.71 (-22%) |
| `glm-flash-latest` | 19/23 (83%), per run 6, 6, 7 | 21/24 (88%), 7 every run | 5.26 → 4.12 (-22%) |
| `kimi-fast-latest` | 19/22 (86%), per run 6, 7, 7 | 21/24 (88%), 7 every run | 5.5 → 4.12 (-25%) |

The briefing cut steps by 22-25% for every model, and every briefed run passed 7/8. Five baseline runs could not reach the API (network errors); they are excluded and listed, not counted as failures. Aggregate: [docs/runs/eval-hard-repeated.md](docs/runs/eval-hard-repeated.md); every run's raw report: [docs/runs/rep/](docs/runs/rep/).

**Limit:** `checkout-order` failed in every condition for every model. It needs coordinated changes across three modules, and a single briefing does not get a fast model there.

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

## License

MIT. See [LICENSE](LICENSE). Bundled fonts (Inter, Manrope) are under the SIL Open Font License; licences are in `docs/assets/fonts/`.
