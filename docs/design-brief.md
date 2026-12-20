# Outrider — design brief for Figma

**For:** product designer. **What:** turn the existing working UI into a polished, consistent visual system and prepare the public landing page, social assets and video thumbnail.

**Product in one line:** Outrider shows where AI coding agents struggle in your codebase, and sends an ultra-fast scout ahead of them there.

**Existing references (source of truth for current behaviour and copy):**
- `outrider/map.py` — the actual local app page (HTML/CSS/JS template): treemap + detail panel + "Scout a task" panel.
- `docs/index.html` — the static landing page (content and sections already written).
- `docs/branding.txt` — positioning, voice, colours, proof numbers.
- Run `python -m outrider serve` in the repo to click the real app at `http://127.0.0.1:8765/`.

---

## 1. What we need from you (deliverables)

1. **Local app screen — "Map"** (desktop 1440×900 + mobile 390×844): the main product screen.
2. **Local app screen — "Scout a task"** with three states: idle, running ("Scout is exploring the repo…"), result (verified claims vs dropped claims).
3. **Landing page** (desktop 1440 + mobile 390), using the existing copy in `docs/index.html`.
4. **Brand assets:** wordmark "Outrider", favicon (32×32), social preview 1280×662, video thumbnail 1280×720.
5. **Component sheet** in Figma: colours, type, tiles, pills, bars, buttons, inputs, claim list items, cards, stat tiles, legend.

Export: PNG at 2x for landing/social/thumbnail, SVG for wordmark/favicon, and keep a clean Figma file with named layers and auto-layout.

---

## 2. The product in the user's head (so the design makes sense)

1. Developer has been coding with Claude Code (routed through Nexus). Session logs already exist on their machine.
2. They run `outrider serve` in their repo → a browser tab opens on `127.0.0.1:8765`.
3. They see a **heat map of files**: red = agents struggled here, amber = medium, green = easy. Tile size = how hot.
4. They click a red file → a side panel answers **"why is this red?"** with the raw signals (edits, failed tests, revisits, model share) and a 0–100 score.
5. Under the map there is a **"Scout a task"** box. They type a task (e.g. "Add a test for the repo path fallback"). The scout explores, then the page lists **Verified claims** (green) next to **Dropped claims** (red, with the reason). That contrast is the product's signature moment.
6. Same briefing is also delivered automatically inside Claude Code via a hook / MCP tool — the page is for seeing and trying.

Everything is local, fast, no accounts. The app is one page; keep it that way.

---

## 3. Visual system (already shipped — refine, don't reinvent)

**Mood:** dark, calm, technical, honest. Developer tool, not a consumer app. No purple AI gradients, no robots, no glowing brains, no stock photos. The treemap itself is the hero visual.

**Colour tokens**

| Token | Hex | Use |
|---|---|---|
| background | `#0f1115` | page background |
| panel | `#171a21` | cards, aside, scout panel, code blocks |
| line | `#2a2f3a` | 1px borders, dividers, progress track |
| text | `#e6e9ef` | primary text |
| muted | `#8b93a7` | secondary text, labels |
| accent | `#5b9dff` | primary buttons, links, focus, progress fill |

> Two modes: marketing pages (landing, social) are **light** with accent `#2f6fe4`; the product UI stays **dark**. No webfonts. Full decision in `docs/branding.txt` section 10.
| hard | `#d64545` | red — hard files, dropped claims |
| medium | `#d99a2b` | amber — medium files |
| easy | `#2f9e6b` | green — easy files, verified claims |

Rule: red/amber/green are **only** for difficulty/verification. Never decorative.

**Type**
- UI: `system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`. Base 14–16px, line-height 1.45–1.55.
- Code/paths/commands: `ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`, ~13px. No webfonts (offline-friendly).
- Headings: 18px (app header), 22px (landing section), clamp 30–48px (landing hero).

**Shape & spacing:** radius 8–10px on cards/panels/buttons, 6px on inputs; flat with 1px `line` borders; no drop shadows; spacing on a 4/8px grid; section padding 16–20px in the app, 36–64px on the landing page.

**Logo idea:** wordmark "Outrider" in the UI sans (weight 700, slight letter-spacing) + a simple mark: a 2×2 or 3×2 treemap of tiles with one red tile ahead of the others, or a forward path/chevron. Must read at 16px favicon.

---

## 4. Screen specs

### A. Local app — Map (`/`)

```
┌───────────────────────────────────────────────────────────────┐
│ Outrider map     repo · 53 files · 2 sessions · 120 messages  │  header, 1px bottom border
├───────────────────────────────────────────┬───────────────────┤
│                                           │  calc.py          │
│   TREEMAP (16:10, tiles sized by score,   │  app/calc.py      │
│   coloured hard/medium/easy, filename +   │  [medium · 40]    │  detail panel (340px)
│   score on each tile)                     │  ▓▓▓▓▓▓▓▓▓▓ 40%    │  appears on click
│                                           │  Edits    13 (3)  │
│                                           │  Tool calls ...   │
│                                           │  Test failures .. │
│                                           │  Sessions ....... │
│                                           │  Strong share ... │
├───────────────────────────────────────────┴───────────────────┤
│ hard  medium  easy                                            │  legend
├───────────────────────────────────────────────────────────────┤
│ Scout a task                                                  │
│ An ultra-fast model explores ...                              │
│ [ textarea: e.g. Fix the rounding bug ...        ] [Brief me]│
│ status line                                                   │
│ Scout model: … | steps: 5 | claims: 8 submitted, 8 verified… │
│ VERIFIED CLAIMS            DROPPED (did not verify)          │
│ • app/calc.py:2 - return…  • [fact] line 9 does not match…   │
│ ▸ Raw briefing (collapsible)                                  │
└───────────────────────────────────────────────────────────────┘
```

- **Treemap tile states:** default, hover, focus (2px white inset outline), selected (persistent outline). Text: filename (600), score below (12px, 85% opacity). Hide text when the tile is too small; tooltip has the full path.
- **Detail panel:** filename as h2, path in muted, level pill + score, thin score bar, then the signal table (label left, value right, tabular numerals). Empty state: "Click a file to see why it is hot."
- **Scout panel:** textarea + primary button; button shows disabled + "Scout is exploring the repo…" while running (typical 10–30s); result shows meta line, two lists (verified first, dropped second, dropped item = reason text), collapsible raw markdown. Error state: red inline message ("Scout failed: …") — never an alert.
- **Empty state** (no transcripts for this repo): friendly panel "No sessions recorded for this repo yet — run Claude Code here first, then reload." (to be added; design it).
- **Narrow screens:** stack — treemap on top, detail below, scout at bottom.
- **Header:** "Outrider map" + muted meta (repo · files · sessions · messages). Optionally a small "local · 127.0.0.1" chip to signal privacy.

### B. Landing page (`docs/index.html`)

Sections already written: sticky-lite header with nav → hero (H1 + lead + 3 buttons) → "What happens, in order" (3 step cards) → "What we measured" (4 stat tiles) → "Run it locally" (code block) → "Documents for builders and judges" (link grid) → footer. Polish the visual hierarchy, spacing, and make sure the treemap or a treemap-like graphic appears above the fold or right after the hero — it is the product. Keep it static (no scripts, no external fonts/images).

### C. Social / video assets

- **Social preview 1280×662:** dark background, wordmark, one-line pitch ("See where your agents struggle. Send a scout ahead."), a small treemap cluster with one red tile, muted footer "Built with Fireworks Nexus".
- **Video thumbnail 1280×720:** same system, big title "Outrider", subtitle "Checked briefings before your agent starts".

---

## 5. Content rules

- Copy comes from `docs/index.html` and `docs/branding.txt`; keep numbers exact (9/9 verified, −23% / −16% steps, 6/8 → 7/8, 662 tests).
- Always show the **verified vs dropped** contrast with reasons — it is the trust story.
- Do not add login, pricing, testimonials, or "trusted by" logos — the product has none of those.
- Never describe the map as judging Nexus; it shows where tasks were hard in the codebase.
- Accessibility: text contrast at least 4.5:1 on panels; tiles use white text on red/amber/green — check contrast and darken text or add a subtle dark scrim if needed; visible focus rings; buttons are real buttons; the treemap has an aria-label.

---

## 6. What NOT to change without asking

- The colour meaning (red/amber/green = hard/medium/easy), the local-only nature (no accounts, no cloud, no external requests), and the single-page app structure.
- Any copy that states a number or a claim: it must match `README.md` / `docs/runs/`.

## 7. Handy commands

```bash
python -m outrider serve      # live app at http://127.0.0.1:8765/ (needs transcripts for the repo)
python -m outrider map --no-open   # static .outrider/map.html snapshot
```
