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
| 141 tests, run on Linux and Windows, Python 3.11 and 3.12 | [CI workflow](.github/workflows/ci.yml) · [docs/assets/test-summary.json](docs/assets/test-summary.json) |
| Security scanning on every push | [CodeQL workflow](.github/workflows/codeql.yml) |

Live demo and demo video: coming before submission (Dec 20).

## Status

What is built right now:

- **Transcript parser** (`outrider/transcripts.py`): turns `~/.claude/projects/<slug>/*.jsonl` into sessions, assistant messages grouped by API response, tool calls (with the model that issued them) and paired tool results with error flags.
- **CLI skeleton**: `outrider map` summarises the sessions recorded for the current repo. `outrider brief` is a stub.
- **CI**: pytest on Ubuntu + Windows (Python 3.11, 3.12), test-summary badge data, CodeQL.

Next: per-file difficulty signals and the heat-map page (`outrider map`), then the ultra-fast scout (`outrider brief`, MCP tool, Claude Code hook) and the before/after eval.

## Run it

```bash
pip install -e ".[dev]"
outrider map            # summarise agent sessions recorded in this repo
pytest                  # run the tests
```

Everything runs locally. Nothing is sent anywhere.
