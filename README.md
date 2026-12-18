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
| 310 tests, run on Linux and Windows, Python 3.11 and 3.12 | [CI workflow](.github/workflows/ci.yml) · [docs/assets/test-summary.json](docs/assets/test-summary.json) |
| Security scanning on every push | [CodeQL workflow](.github/workflows/codeql.yml) |

Live demo and demo video: coming before submission (Dec 20).

## Status

What is built right now:

- **Transcript parser** (`outrider/transcripts.py`): turns `~/.claude/projects/<slug>/*.jsonl` into sessions, assistant messages grouped by API response, tool calls (with the model that issued them) and paired tool results with error flags.
- **Difficulty signals** (`outrider/signals.py`): per-file edits, tool errors, failed test runs, revisits across sessions and strong-model share, combined into a 0-100 score with fixed, documented weights.
- **Heat map** (`outrider map`): writes `.outrider/map.html`, a self-contained page with a treemap (red = agents struggle, green = easy) and a click-through detail panel showing every signal behind a file's score.
- **CLI**: `outrider map` builds the page. `outrider brief` is a stub.
- **CI**: pytest on Ubuntu + Windows (Python 3.11, 3.12), test-summary badge data, CodeQL.

Next: the ultra-fast scout (`outrider brief`, MCP tool, Claude Code hook) and the before/after eval.

## Run it

```bash
pip install -e ".[dev]"
outrider map            # build the heat map from local transcripts and open it
outrider map --no-open  # write .outrider/map.html without opening a browser
pytest                  # run the tests
```

Everything runs locally. Nothing is sent anywhere.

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
