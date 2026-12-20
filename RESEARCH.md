# Outrider: the research behind it

**Outrider shows where AI agents struggle in your codebase, and scouts ahead of them there.**

This research was done on 2026-12-18, before the build started, with AI assistance (Claude). Outrider itself is built in a Claude Code session routed through Fireworks Nexus.

---

## 1. The problem: coding agents struggle in specific places, and developers can't see where

| Finding | Source |
|---|---|
| 66% of developers name "AI solutions that are almost right, but not quite" as their top frustration (Stack Overflow 2025 survey). | [Syncfusion summary](https://dev.to/syncfusion/why-ai-coding-agents-fail-in-large-codebases-and-how-to-fix-it-1cak) |
| Finding where the problem is (localization) is the primary bottleneck for coding agents; failed runs are 12–82% longer than successful ones. | [Inside the Scaffold, arXiv 2604.03515](https://arxiv.org/pdf/2604.03515) |
| After one failed edit, the chance that an edit eventually succeeds falls from 90.5% to 57.2% ("Any attempt at editing has a 90.5% chance of eventually being successful. This probability drops off to 57.2% after a single failed edit.") | [SWE-agent, Yang et al. 2024, arXiv 2405.15793](https://arxiv.org/abs/2405.15793) |
| Even the strongest models are "still far from being proficient debuggers", especially the cheaper ones. | [debug-gym, Microsoft Research](https://www.microsoft.com/en-us/research/blog/debug-gym-an-environment-for-ai-coding-tools-to-learn-how-to-debug-code-like-programmers/) |

Developers see the failures one session at a time. Nothing shows them **where** in their own codebase agents keep struggling.

---

## 2. The data already exists: Nexus leaves a trail

| Fact | Source |
|---|---|
| Nexus Auto picks a model for each turn; the response `model` field names the model that served it. | [Nexus Auto docs](https://docs.fireworks.ai/nexus/auto) |
| Claude Code saves every session locally (`~/.claude/projects/<project>/*.jsonl`): the model per reply, every tool call with its inputs (file paths, commands) and every tool result. | Checked on a real machine, 2026-12-18 |

Outrider reads this trail. Nothing new has to be recorded.

---

## 3. How Outrider measures difficulty (and why not the router alone)

Research shows a router's first pick is a weak signal on its own:
- Routers "mostly learn how often to use each model rather than which task needs which model." ([RouteMatrix, arXiv 2612.09311](https://arxiv.org/pdf/2612.09311))
- The main router bottleneck is "information deficit rather than reasoning failure." ([Agent-as-a-Router, arXiv 2606.22902](https://arxiv.org/html/2606.22902v2))
- "The real difficulty lives in the repo," and files that keep coming back in a session mark unfinished work. ([Archestra](https://archestra.ai/blog/routing-coding-agents-on-the-cheap))

So Outrider combines **outcome signals per file**: failed tool calls, failed test runs, edits and re-edits, revisits across turns and sessions, plus which model Nexus needed.

---

## 4. Why the fix is a scout, not a notes file

**Generic notes don't work.**
- Context files (AGENTS.md / CLAUDE.md) "do not generally improve task success rates, while increasing inference cost by over 20% on average." ([ETH Zurich, arXiv 2602.11988](https://arxiv.org/pdf/2602.11988))
- A two-agent study found context files made no measurable difference; agents failed on "implementation skill… not on missing repository knowledge." ([arXiv 2607.27250](https://arxiv.org/pdf/2607.27250))
- The ETH authors say such files should contain only specific information beyond what the code already shows.

**A verified, task-specific briefing does work.**
- *Scrouting*: a small fast scout explores the repo first and writes a handoff whose claims are verified by running them; false claims are removed. On 266 SWE-bench Pro tasks it matched the best single model's solve rate (159 vs 158) at about one fifth of the cost. ([arXiv 2608.04804](https://arxiv.org/abs/2608.04804), [code](https://github.com/TransformerOptimus/superscout))
- A later review found that "the handoff, rather than the router, carried the measured result," and that it lifted the cheaper models. ([arXiv 2608.13867](https://arxiv.org/pdf/2608.13867))
- Agents that spend more steps validating their work succeed more often (9,374 trajectories). ([arXiv 2604.02547](https://arxiv.org/html/2604.02547))

**Outrider's design follows this:** when a task touches a hard area, an ultra-fast scout writes a short briefing for that task, every claim is checked (file and symbol exist, quoted lines match, the reproduction actually fails), and unchecked claims are dropped.

---

## 5. Why it needs Ultra-fast open models

The scout runs **before** each task, while the developer waits. It has to read files, draft claims and verify them in seconds. Fireworks' Ultra-fast open models stream at up to 1,200 tokens per second ([Fireworks](https://x.com/FireworksAI_HQ/status/2129022778267631636)), which makes a pre-task scout practical.

---

## 6. What exists today

| Tool | What it does | What it doesn't do |
|---|---|---|
| Nexus Auto | Picks a model per turn | Doesn't show where in your codebase agents struggle |
| Context files (AGENTS.md, CLAUDE.md) | Static notes for agents | Generic; shown not to improve success |
| SuperScout (research code) | Scout-then-fix on benchmark tasks | Not a tool for your own repo or sessions |
| Routers (RouteLLM, pyagent-router) | Score prompt difficulty | Score the prompt, not the codebase |

In our searches (2026-12-18) we found no tool that builds a per-file map of agent difficulty from a team's own coding sessions.

---

## 7. What we measure

On a test repo with tasks in hard areas, a fast model runs each task **with and without** an Outrider briefing. We report pass rate, attempts and time, with the raw runs saved in the repo.
