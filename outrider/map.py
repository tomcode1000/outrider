"""Build the heat-map data and the self-contained local web page."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .signals import FileSignals

#: Smallest rectangle a file can get, regardless of score, so every file shows.
BASE_WEIGHT = 1.0


@dataclass(frozen=True)
class Rect:
    """A rectangle in the treemap, in fractions of the canvas (0..1)."""

    x: float
    y: float
    w: float
    h: float


def _worst_ratio(row: list[tuple[str, float]], length: float) -> float:
    total = sum(area for _, area in row)
    largest = max(area for _, area in row)
    smallest = min(area for _, area in row)
    return max((length * length * largest) / (total * total), (total * total) / (length * length * smallest))


def squarify(items: list[tuple[str, float]], width: float = 1.0, height: float = 1.0) -> dict[str, Rect]:
    """Squarified treemap: lay ``(key, weight)`` items out inside a rectangle.

    Items with zero or negative weight are dropped. Rectangles never overlap
    and stay inside ``(0, 0, width, height)``.
    """
    out: dict[str, Rect] = {}
    areas = [(key, weight) for key, weight in items if weight > 0]
    if not areas or width <= 0 or height <= 0:
        return out
    areas.sort(key=lambda kv: (-kv[1], kv[0]))
    total = sum(weight for _, weight in areas)
    scale = (width * height) / total
    _layout([(key, weight * scale) for key, weight in areas], 0.0, 0.0, width, height, out)
    return out


def _layout(
    areas: list[tuple[str, float]],
    x: float,
    y: float,
    w: float,
    h: float,
    out: dict[str, Rect],
) -> None:
    if not areas:
        return
    if len(areas) == 1:
        out[areas[0][0]] = Rect(x, y, w, h)
        return

    length = min(w, h)
    row = [areas[0]]
    index = 1
    while index < len(areas) and _worst_ratio(row + [areas[index]], length) <= _worst_ratio(row, length):
        row.append(areas[index])
        index += 1

    row_area = sum(area for _, area in row)
    rest = areas[index:]
    if w >= h:
        column_w = row_area / h
        cursor = y
        for key, area in row:
            rect_h = area / column_w
            out[key] = Rect(x, cursor, column_w, rect_h)
            cursor += rect_h
        _layout(rest, x + column_w, y, w - column_w, h, out)
    else:
        row_h = row_area / w
        cursor = x
        for key, area in row:
            rect_w = area / row_h
            out[key] = Rect(cursor, y, rect_w, row_h)
            cursor += rect_w
        _layout(rest, x, y + row_h, w, h - row_h, out)


def file_weight(sig: FileSignals) -> float:
    """Treemap area weight: every file gets a floor, harder files get more."""
    return BASE_WEIGHT + sig.score


def build_map(
    signals: dict[str, FileSignals],
    repo: str,
    *,
    sessions: int = 0,
    messages: int = 0,
    generated_at: str | None = None,
) -> dict:
    """JSON-serialisable heat-map model: files with signals, score and layout."""
    rects = squarify([(path, file_weight(sig)) for path, sig in signals.items()])
    files = []
    for path, sig in signals.items():
        rect = rects.get(path)
        if rect is None:
            continue
        entry = asdict(sig)
        entry.update(
            {
                "score": sig.score,
                "level": sig.level,
                "reedits": sig.reedits,
                "revisit_sessions": sig.revisit_sessions,
                "strong_share": round(sig.strong_share, 3),
                "rect": asdict(rect),
            }
        )
        files.append(entry)
    return {
        "version": __version__,
        "repo": Path(repo).name or str(repo),
        "generated_at": generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sessions": sessions,
        "messages": messages,
        "files": files,
    }


LEVEL_COLOURS = {"hard": "#d64545", "medium": "#d99a2b", "easy": "#2f9e6b"}


def render_svg(
    data: dict,
    width: int = 960,
    height: int = 600,
    *,
    background: str = "#0f1115",
    min_label_px: tuple[float, float] = (70.0, 30.0),
) -> str:
    """Draw the map's treemap as a standalone SVG (no scripts, no external refs)."""
    from xml.sax.saxutils import escape

    gap = 2.0
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Outrider heat map of files by agent difficulty">',
        f'<rect width="{width}" height="{height}" fill="{escape(background)}"/>',
    ]
    for file in data.get("files", []):
        rect = file.get("rect") or {}
        x = rect.get("x", 0.0) * width
        y = rect.get("y", 0.0) * height
        w = rect.get("w", 0.0) * width
        h = rect.get("h", 0.0) * height
        if w <= gap or h <= gap:
            continue
        colour = LEVEL_COLOURS.get(file.get("level"), LEVEL_COLOURS["easy"])
        path = str(file.get("path", ""))
        title = escape(f"{path} - {file.get('level')} ({file.get('score')})")
        parts.append(
            f'<g><title>{title}</title>'
            f'<rect x="{x + gap / 2:.1f}" y="{y + gap / 2:.1f}" width="{w - gap:.1f}" height="{h - gap:.1f}" '
            f'rx="3" fill="{colour}"/>'
        )
        if w >= min_label_px[0] and h >= min_label_px[1]:
            name = path.rsplit("/", 1)[-1]
            max_chars = max(int((w - 12) / 7.2), 3)
            if len(name) > max_chars:
                name = name[: max_chars - 1] + "\u2026"
            parts.append(
                f'<text x="{x + 8:.1f}" y="{y + 19:.1f}" fill="#ffffff" '
                f'font-family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif" '
                f'font-size="13" font-weight="600">{escape(name)}</text>'
            )
            if h >= min_label_px[1] + 14:
                parts.append(
                    f'<text x="{x + 8:.1f}" y="{y + 35:.1f}" fill="#ffffff" fill-opacity="0.85" '
                    f'font-family="system-ui, -apple-system, Segoe UI, Roboto, sans-serif" '
                    f'font-size="12">{escape(str(file.get("score")))}</text>'
                )
        parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def _embed_json(data: dict) -> str:
    """JSON safe to place inside a <script> element."""
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


def render_html(data: dict) -> str:
    """Return the self-contained heat-map page (no external requests)."""
    return _TEMPLATE.replace("__OUTRIDER_DATA__", _embed_json(data))


def write_map(data: dict, out_path: str | Path) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(data), encoding="utf-8")
    return out


_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'">
<title>Outrider map</title>
<style>
  :root {
    --bg: #0f1115; --side: #0c0e12; --panel: #171a21; --panel-2: #1d212a; --line: #2a2f3a;
    --text: #e6e9ef; --muted: #8b93a7; --accent: #5b9dff; --btn: #3b82f6;
    --hard: #d64545; --medium: #d99a2b; --easy: #2f9e6b; --slate: #3a4252;
    --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
  * { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body { margin: 0; font: 14px/1.5 Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); }
  svg.i { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; flex: none; }
  button { font: inherit; color: inherit; }
  .app { display: grid; grid-template-columns: 232px minmax(0, 1fr); min-height: 100vh; }
  .side { background: var(--side); border-right: 1px solid var(--line); padding: 20px 14px; display: flex; flex-direction: column; position: sticky; top: 0; height: 100vh; }
  .logo { display: flex; align-items: center; gap: 10px; font-size: 18px; font-weight: 700; padding: 0 8px 22px; }
  .mark { display: grid; grid-template-columns: 11px 11px; grid-template-rows: 11px 11px; gap: 3px; }
  .mark span { border-radius: 2px; }
  .mark .g { background: var(--easy); } .mark .s { background: var(--slate); } .mark .r { background: var(--hard); } .mark .b { background: var(--accent); }
  .nav button { display: flex; align-items: center; gap: 12px; width: 100%; padding: 10px 12px; margin-bottom: 4px; border: 0; border-radius: 8px; background: none; color: var(--muted); cursor: pointer; text-align: left; }
  .nav button:hover { color: var(--text); background: var(--panel); }
  .nav button.active { background: #1c2a45; color: var(--text); }
  .nav button.active svg { color: var(--accent); }
  .side-foot { margin-top: auto; padding: 0 8px; font-size: 12px; color: var(--muted); }
  .side-foot .mode { display: flex; align-items: center; gap: 8px; color: var(--text); font-weight: 600; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--easy); display: inline-block; }
  .main { min-width: 0; padding: 0 32px 48px; }
  .topbar { display: flex; align-items: center; gap: 12px; padding: 18px 0; border-bottom: 1px solid var(--line); margin-bottom: 28px; }
  .search { flex: 1; max-width: 520px; display: flex; align-items: center; gap: 10px; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 0 12px; color: var(--muted); }
  .search input { flex: 1; background: none; border: 0; outline: 0; color: var(--text); padding: 10px 0; font: inherit; }
  .btn { display: inline-flex; align-items: center; gap: 8px; padding: 9px 16px; border-radius: 8px; border: 1px solid var(--line); background: var(--panel); cursor: pointer; font-weight: 600; text-decoration: none; }
  .btn:hover { border-color: #3a4150; }
  .btn.primary { background: var(--btn); border-color: var(--btn); color: #fff; }
  .btn.primary:disabled { opacity: .6; cursor: progress; }
  .topbar .btn { margin-left: auto; }
  h1 { font-size: 26px; line-height: 1.2; margin: 0 0 4px; letter-spacing: -.01em; }
  h2 { font-size: 15px; margin: 0 0 12px; }
  .sub { color: var(--muted); margin: 0; font-size: 15px; }
  .meta { color: var(--muted); font-size: 12px; margin: 6px 0 0; }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 18px; }
  .head { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; flex-wrap: wrap; margin-bottom: 22px; }
  .stats { display: flex; gap: 12px; flex-wrap: wrap; }
  .stat { display: flex; align-items: center; gap: 12px; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; min-width: 140px; }
  .stat span { display: block; color: var(--muted); font-size: 12px; }
  .stat b { font-size: 20px; }
  .stat .ic-files { color: var(--easy); } .stat .ic-hard { color: var(--hard); } .stat .ic-medium { color: var(--medium); } .stat .ic-sessions { color: var(--accent); }
  .grid { display: grid; grid-template-columns: minmax(0, 1fr) 280px; gap: 16px; }
  #treemap { position: relative; width: 100%; aspect-ratio: 16 / 10; border-radius: 6px; overflow: hidden; background: var(--bg); }
  .tile { position: absolute; border: 2px solid var(--panel); padding: 8px 10px; overflow: hidden; cursor: pointer; color: #fff; text-align: left; border-radius: 6px; }
  .tile:hover, .tile:focus { outline: 2px solid #fff; outline-offset: -2px; z-index: 2; }
  .tile .name { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; display: block; }
  .tile .score { font-size: 12px; opacity: .85; }
  .tile.tiny .name, .tile.tiny .score { display: none; }
  .tile.dim { opacity: .18; }
  .tile.hard { background: var(--hard); } .tile.medium { background: var(--medium); } .tile.easy { background: var(--easy); }
  .legend { display: flex; gap: 16px; color: var(--muted); font-size: 12px; margin-top: 12px; }
  .legend span::before, .dlegend .sw { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; vertical-align: -1px; }
  .legend .hard::before, .sw.hard { background: var(--hard); } .legend .medium::before, .sw.medium { background: var(--medium); } .legend .easy::before, .sw.easy { background: var(--easy); }
  .donut { width: 150px; height: 150px; border-radius: 50%; margin: 8px auto 18px; display: grid; place-items: center; background: var(--line); }
  .donut .hole { width: 104px; height: 104px; border-radius: 50%; background: var(--panel); display: grid; place-content: center; text-align: center; }
  .donut .hole b { font-size: 22px; } .donut .hole span { color: var(--muted); font-size: 12px; }
  .dlegend { list-style: none; margin: 0; padding: 0; }
  .dlegend li { display: flex; align-items: center; padding: 6px 0; border-top: 1px solid var(--line); font-size: 13px; }
  .dlegend li .n { margin-left: auto; color: var(--muted); font-variant-numeric: tabular-nums; }
  .empty { text-align: center; padding: 72px 20px; }
  .empty svg.big { width: 120px; height: 90px; color: var(--muted); margin-bottom: 18px; }
  .empty p { color: var(--muted); max-width: 440px; margin: 8px auto 22px; font-size: 15px; }
  .back { display: inline-flex; align-items: center; gap: 8px; border: 0; background: none; color: var(--muted); cursor: pointer; padding: 0; margin-bottom: 18px; }
  .back:hover { color: var(--text); }
  .dhead { display: flex; align-items: center; gap: 16px; margin-bottom: 20px; flex-wrap: wrap; }
  .swatch { width: 44px; height: 44px; border-radius: 8px; flex: none; }
  .dhead .names { min-width: 0; flex: 1; }
  .dhead h1 { word-break: break-all; }
  .path { color: var(--muted); font-family: var(--mono); font-size: 13px; word-break: break-all; }
  .pill { padding: 4px 14px; border-radius: 999px; font-size: 13px; font-weight: 600; text-transform: capitalize; }
  .pill.hard { background: rgba(214,69,69,.18); color: #f08a8a; } .pill.medium { background: rgba(217,154,43,.18); color: #f0c06d; } .pill.easy { background: rgba(47,158,107,.18); color: #6fd3a3; }
  .bigscore { font-size: 34px; font-weight: 700; font-variant-numeric: tabular-nums; }
  .bigscore small { font-size: 18px; color: var(--muted); font-weight: 500; }
  .dbody { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 28px; }
  .dbody p { color: var(--muted); margin: 0; font-size: 15px; }
  .signals { list-style: none; margin: 0; padding: 0; }
  .signals li { display: flex; justify-content: space-between; padding: 8px 0; border-top: 1px solid var(--line); }
  .signals li:first-child { border-top: 0; }
  .signals li span { color: var(--muted); }
  .signals li b { font-variant-numeric: tabular-nums; }
  .dfoot { display: flex; align-items: center; gap: 18px; margin-top: 16px; }
  .dfoot .lbl { color: var(--muted); font-size: 12px; display: block; }
  .dfoot .btn { margin-left: auto; }
  .scoutform { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 20px; max-width: 760px; }
  .bolt { width: 56px; height: 56px; border-radius: 10px; background: var(--panel-2); display: grid; place-items: center; color: var(--accent); }
  .bolt svg.i { width: 26px; height: 26px; }
  label.f { display: block; font-weight: 600; margin: 0 0 8px; }
  textarea { width: 100%; min-height: 96px; resize: vertical; background: var(--bg); color: var(--text); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; font: inherit; }
  textarea:focus { outline: 2px solid var(--btn); outline-offset: -1px; }
  .repo { display: flex; align-items: center; gap: 10px; background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 10px 12px; margin: 0 0 18px; color: var(--muted); font-family: var(--mono); font-size: 13px; }
  .actions { display: flex; justify-content: flex-end; gap: 10px; }
  .hint { color: var(--muted); font-size: 13px; margin: 10px 0 0; }
  .running { display: flex; align-items: center; gap: 28px; max-width: 760px; padding: 28px; }
  .spin { width: 96px; height: 96px; border-radius: 50%; border: 6px solid var(--line); border-top-color: var(--btn); animation: spin 1s linear infinite; flex: none; }
  @keyframes spin { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .spin { animation: none; } }
  .running h2 { font-size: 18px; margin-bottom: 6px; }
  .running p { color: var(--muted); margin: 0; }
  .results { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin: 18px 0 14px; }
  .rcard { border-radius: 10px; padding: 18px; border: 1px solid; }
  .rcard.ok { background: rgba(47,158,107,.10); border-color: rgba(47,158,107,.35); }
  .rcard.no { background: rgba(214,69,69,.10); border-color: rgba(214,69,69,.35); }
  .rhead { display: flex; align-items: center; gap: 10px; font-weight: 700; font-size: 15px; margin-bottom: 12px; }
  .rcard.ok .rhead svg { color: var(--easy); } .rcard.no .rhead svg { color: var(--hard); }
  .count { margin-left: auto; min-width: 26px; text-align: center; border-radius: 999px; padding: 1px 8px; font-size: 12px; background: rgba(255,255,255,.08); }
  .claims { list-style: none; margin: 0; padding: 0; }
  .claims li { position: relative; padding: 6px 0 6px 20px; }
  .claims li::before { content: ""; position: absolute; left: 0; top: 13px; width: 9px; height: 9px; border-radius: 50%; }
  .rcard.ok .claims li::before { background: var(--easy); } .rcard.no .claims li::before { background: var(--hard); }
  .claims .t { display: block; word-break: break-word; }
  .claims .s { display: block; color: var(--muted); font-family: var(--mono); font-size: 12px; word-break: break-all; }
  .claims .none { color: var(--muted); padding-left: 0; } .claims .none::before { display: none; }
  details.raw { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 16px; }
  details.raw summary { cursor: pointer; font-weight: 600; }
  details.raw pre { white-space: pre-wrap; font: 12px/1.5 var(--mono); color: var(--muted); margin: 12px 0 0; }
  .errorcard { text-align: center; max-width: 620px; margin: 24px auto 0; padding: 32px; }
  .errorcard .big { width: 64px; height: 64px; color: var(--hard); }
  .errorcard p { color: var(--muted); }
  .errbox { text-align: left; background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 14px 16px; margin: 16px 0 20px; font-size: 13px; }
  .errbox span { color: var(--muted); display: block; margin-bottom: 4px; }
  .docgrid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-top: 22px; }
  .docgrid .card svg.i { color: var(--accent); width: 22px; height: 22px; }
  .docgrid h2 { margin: 10px 0 6px; }
  .docgrid p { color: var(--muted); margin: 0 0 10px; }
  code, .code { font-family: var(--mono); font-size: 12.5px; }
  .code { display: block; background: var(--bg); border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; margin-top: 6px; color: var(--text); word-break: break-all; }
  .banner { display: flex; gap: 12px; align-items: flex-start; background: rgba(59,130,246,.10); border: 1px solid rgba(59,130,246,.35); border-radius: 10px; padding: 12px 16px; margin-bottom: 22px; }
  .banner svg { color: var(--accent); margin-top: 2px; }
  .bottomnav { display: none; }
  @media (max-width: 900px) {
    .grid, .dbody, .results, .docgrid { grid-template-columns: 1fr; }
  }
  @media (max-width: 760px) {
    .app { grid-template-columns: 1fr; }
    .side { display: none; }
    .main { padding: 0 16px 88px; }
    .bottomnav { display: flex; position: fixed; bottom: 0; left: 0; right: 0; background: var(--side); border-top: 1px solid var(--line); z-index: 10; }
    .bottomnav button { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 10px 0 12px; border: 0; background: none; color: var(--muted); font-size: 11px; cursor: pointer; }
    .bottomnav button.active { color: var(--accent); }
    .scoutform { grid-template-columns: 1fr; }
    .bolt { display: none; }
    .stat { min-width: 0; flex: 1 1 40%; }
  }
</style>
</head>
<body>
<div class="app">
  <aside class="side">
    <div class="logo"><span class="mark" aria-hidden="true"><span class="g"></span><span class="s"></span><span class="r"></span><span class="b"></span></span>Outrider</div>
    <nav class="nav" aria-label="Main">
      <button type="button" data-view="map"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>Map</button>
      <button type="button" data-view="scout"><svg class="i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg>Scout a Task</button>
      <button type="button" data-view="docs"><svg class="i" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h8"/></svg>Docs</button>
    </nav>
    <div class="side-foot">
      <div class="mode"><span class="dot"></span><span id="mode">Local Mode</span></div>
      <div id="ver"></div>
    </div>
  </aside>

  <div class="main">
    <header class="topbar">
      <label class="search"><svg class="i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg><input id="search" type="search" placeholder="Search files..." aria-label="Search files"></label>
      <button type="button" id="reload" class="btn primary" hidden><svg class="i" viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/></svg>Refresh</button>
    </header>

    <section id="view-map" class="view">
      <div class="banner" id="example-banner" hidden>
        <svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>
        <div><b>Example map: this is Outrider's own repository.</b> Your map is built from your own Claude Code sessions, on your machine. Run <code>python -m outrider serve</code> in your project to see yours.</div>
      </div>
      <div class="head">
        <div>
          <h1>Repository Map</h1>
          <p class="sub">See where AI agents struggle in your codebase.</p>
          <p class="meta" id="meta"></p>
        </div>
        <div class="stats" id="stats">
          <div class="stat"><svg class="i ic-files" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg><div><span>Total Files</span><b id="st-files">0</b></div></div>
          <div class="stat"><svg class="i ic-hard" viewBox="0 0 24 24"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/></svg><div><span>Hard Files</span><b id="st-hard">0</b></div></div>
          <div class="stat"><svg class="i ic-medium" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/></svg><div><span>Medium Files</span><b id="st-medium">0</b></div></div>
          <div class="stat"><svg class="i ic-sessions" viewBox="0 0 24 24"><path d="M12 2 2 7l10 5 10-5z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/></svg><div><span>Sessions</span><b id="st-sessions">0</b></div></div>
        </div>
      </div>
      <div class="grid" id="map-grid">
        <div class="card">
          <div id="treemap" role="img" aria-label="Heat map of files by agent difficulty"></div>
          <div class="legend"><span class="hard">hard</span><span class="medium">medium</span><span class="easy">easy</span></div>
        </div>
        <div class="card">
          <h2>Difficulty Distribution</h2>
          <div class="donut" id="donut"><div class="hole"><b id="donut-total">0</b><span>files</span></div></div>
          <ul class="dlegend" id="dist"></ul>
        </div>
      </div>
      <div class="empty card" id="empty" hidden>
        <svg class="i big" viewBox="0 0 40 30"><rect x="1" y="1" width="30" height="24" rx="1.5"/><path d="M1 9h12M13 1v24M13 15h18M22 15v10"/><circle cx="33" cy="22" r="6"/><path d="M33 20v4M33 18.5h.01"/></svg>
        <h1>No Sessions Yet</h1>
        <p>Run Claude Code in your project and reload the page to see your repository map.</p>
        <button type="button" class="btn primary" data-view="docs">Learn How It Works <svg class="i" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
      </div>
    </section>

    <section id="detail" class="view" hidden>
      <button type="button" class="back" data-view="map"><svg class="i" viewBox="0 0 24 24"><path d="M19 12H5M11 18l-6-6 6-6"/></svg>Back to Map</button>
      <div class="dhead">
        <span class="swatch" id="d-swatch"></span>
        <div class="names"><h1 id="d-name"></h1><div class="path" id="d-path"></div></div>
        <span class="pill" id="d-pill"></span>
        <span class="bigscore"><span id="d-score"></span><small>/100</small></span>
      </div>
      <div class="card dbody">
        <div><h2 id="d-why-title"></h2><p id="d-why"></p></div>
        <ul class="signals" id="d-signals"></ul>
      </div>
      <div class="card dfoot">
        <span class="dot" id="d-dot"></span>
        <div><span class="lbl">Difficulty</span><b id="d-score2"></b></div>
        <button type="button" class="btn primary" data-view="map">View in Map <svg class="i" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
      </div>
    </section>

    <section id="scout" hidden class="view">
      <h1>Scout a Task</h1>
      <p class="sub" id="scout-sub">Ask Outrider to explore your repository and verify claims.</p>
      <div class="card" id="scout-static" style="margin-top:22px;max-width:760px" hidden>
        <h2>The scout runs in the local app</h2>
        <p class="sub">This is a static snapshot, so it cannot call the scout. Run Outrider in your repository to scout a task:</p>
        <span class="code">python -m outrider serve</span>
        <p class="hint">The scout needs FIREWORKS_API_KEY in the environment or a .env file.</p>
        <a class="btn primary" id="replay-link" href="scout.html" style="margin-top:14px" hidden>Watch a real scout run (replay)</a>
      </div>
      <form class="card scoutform" id="scout-form" style="margin-top:22px">
        <div class="bolt"><svg class="i" viewBox="0 0 24 24"><path d="M13 2 3 14h9l-1 8 10-12h-9z"/></svg></div>
        <div>
          <label class="f" for="scout-task">Task Description</label>
          <textarea id="scout-task" placeholder="e.g. Add a test for the repo path fallback in outrider/cli.py"></textarea>
          <label class="f" style="margin-top:16px">Repository</label>
          <div class="repo"><svg class="i" viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg><span id="scout-repo"></span></div>
          <div class="actions"><button type="submit" class="btn primary" id="scout-run">Scout Task <svg class="i" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button></div>
          <p class="hint" id="scout-hint"></p>
        </div>
      </form>
      <div class="card running" id="scout-running" style="margin-top:22px" hidden>
        <div class="spin" aria-hidden="true"></div>
        <div><h2>Scout is exploring the repo...</h2><p>This usually takes 10 to 30 seconds. Every claim is checked before it is shown.</p></div>
      </div>
      <div id="scout-result" hidden>
        <p class="meta" id="scout-meta"></p>
        <div class="results">
          <div class="rcard ok"><div class="rhead"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg>Verified Claims<span class="count" id="ok-count">0</span></div><ul class="claims" id="scout-verified"></ul></div>
          <div class="rcard no"><div class="rhead"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m15 9-6 6M9 9l6 6"/></svg>Dropped Claims<span class="count" id="no-count">0</span></div><ul class="claims" id="scout-dropped"></ul></div>
        </div>
        <details class="raw"><summary>Raw Details</summary><pre id="scout-markdown"></pre></details>
        <div class="actions" style="margin-top:16px"><button type="button" class="btn" id="scout-again">Run Again</button><button type="button" class="btn primary" id="scout-done">Done</button></div>
      </div>
      <div class="card errorcard" id="scout-error" hidden>
        <svg class="i big" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M12 7v6M12 17h.01"/></svg>
        <h1>Scout Failed</h1>
        <p>Something went wrong while scouting. Nothing was passed to your agent.</p>
        <div class="errbox"><span>Error Details</span><div id="scout-error-msg"></div></div>
        <button type="button" class="btn" id="scout-retry">Try Again</button>
      </div>
    </section>

    <section id="view-docs" class="view" hidden>
      <h1>Docs</h1>
      <p class="sub">Quick reference. The full documentation is docs/docs.html in the Outrider repository.</p>
      <div class="docgrid">
        <div class="card"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg><h2>Map</h2><p>Scores every file the agent touched from your local Claude Code logs: tool errors, failed test runs, re-edits, revisits across sessions and model mix.</p><span class="code">python -m outrider map</span></div>
        <div class="card"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/></svg><h2>Scout</h2><p>An ultra-fast model proposes facts, symbols and failing test commands; each is checked mechanically and unverified claims are dropped.</p><span class="code">python -m outrider brief "&lt;task&gt;"</span></div>
        <div class="card"><svg class="i" viewBox="0 0 24 24"><path d="m4 17 6-6-6-6M12 19h8"/></svg><h2>In your agent</h2><p>Delivered through the MCP tool outrider_brief or the Claude Code UserPromptSubmit hook.</p><span class="code">claude mcp add outrider -- python -m outrider mcp</span><span class="code">python -m outrider hook</span></div>
      </div>
    </section>
  </div>

  <nav class="bottomnav" aria-label="Main">
    <button type="button" data-view="map"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></svg>Map</button>
    <button type="button" data-view="scout"><svg class="i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/></svg>Scout</button>
    <button type="button" data-view="docs"><svg class="i" viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/></svg>Docs</button>
  </nav>
</div>
<script id="data" type="application/json">__OUTRIDER_DATA__</script>
<script>
(function () {
  var data = JSON.parse(document.getElementById("data").textContent);
  function $(id) { return document.getElementById(id); }
  var COLOUR = { hard: "#d64545", medium: "#d99a2b", easy: "#2f9e6b" };
  var WORD = { hard: "red", medium: "amber", easy: "green" };
  var LEVELS = ["hard", "medium", "easy"];
  var views = { map: $("view-map"), file: $("detail"), scout: $("scout"), docs: $("view-docs") };

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }

  function show(name) {
    Object.keys(views).forEach(function (key) { views[key].hidden = key !== name; });
    var navName = name === "file" ? "map" : name;
    document.querySelectorAll("nav [data-view]").forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-view") === navName);
    });
    window.scrollTo(0, 0);
  }
  document.querySelectorAll("[data-view]").forEach(function (btn) {
    btn.addEventListener("click", function () { show(btn.getAttribute("data-view")); });
  });

  $("mode").textContent = data.live ? "Local Mode" : "Static snapshot";
  $("example-banner").hidden = !data.note;
  $("replay-link").hidden = !data.note;
  $("ver").textContent = data.version ? "v" + data.version : "";
  if (data.live) {
    $("reload").hidden = false;
    $("reload").addEventListener("click", function () { window.location.reload(); });
  }
  $("meta").textContent = data.repo + " · " + plural(data.files.length, "file", "files") + " · " + plural(data.sessions, "session", "sessions") + " · " + plural(data.messages, "message", "messages") +
    (data.note ? " · " + data.note : "");

  var counts = { hard: 0, medium: 0, easy: 0 };
  data.files.forEach(function (f) { counts[f.level] = (counts[f.level] || 0) + 1; });
  $("st-files").textContent = data.files.length;
  $("st-hard").textContent = counts.hard;
  $("st-medium").textContent = counts.medium;
  $("st-sessions").textContent = data.sessions;

  if (!data.files.length) {
    $("map-grid").hidden = true;
    $("stats").hidden = true;
    $("empty").hidden = false;
  } else {
    var total = data.files.length, start = 0, stops = [];
    LEVELS.forEach(function (level) {
      var end = start + (counts[level] / total) * 360;
      if (counts[level]) stops.push(COLOUR[level] + " " + start + "deg " + end + "deg");
      start = end;
      var li = el("li");
      li.appendChild(el("span", "sw " + level));
      li.appendChild(el("span", "", level.charAt(0).toUpperCase() + level.slice(1)));
      li.appendChild(el("span", "n", counts[level] + " · " + Math.round((counts[level] / total) * 100) + "%"));
      $("dist").appendChild(li);
    });
    $("donut").style.background = "conic-gradient(" + stops.join(", ") + ")";
    $("donut-total").textContent = total;
  }

  function explain(f) {
    var parts = [];
    if (f.tool_errors) parts.push(plural(f.tool_errors, "tool call on it failed", "tool calls on it failed"));
    if (f.test_failures) parts.push("test runs failed " + plural(f.test_failures, "time", "times") + " after it was edited");
    if (f.reedits) parts.push("it was edited " + f.edits + " times");
    if (f.revisit_sessions) parts.push("agents came back to it in " + f.sessions + " sessions");
    if (f.strong_messages) parts.push(Math.round(f.strong_share * 100) + "% of the messages touching it were served by a stronger model");
    if (!parts.length) return "Agents worked on this file without tool errors, failed test runs or repeated edits.";
    var last = parts.pop();
    return "In the recorded sessions, " + (parts.length ? parts.join(", ") + " and " + last : last) + ".";
  }

  function openFile(f) {
    $("d-swatch").style.background = COLOUR[f.level];
    $("d-dot").style.background = COLOUR[f.level];
    $("d-name").textContent = f.path.split("/").pop();
    $("d-path").textContent = f.path;
    $("d-pill").className = "pill " + f.level;
    $("d-pill").textContent = f.level;
    $("d-score").textContent = f.score;
    $("d-score2").textContent = f.score + "/100";
    $("d-why-title").textContent = "Why is this " + WORD[f.level] + "?";
    $("d-why").textContent = explain(f);
    var list = $("d-signals");
    list.textContent = "";
    [
      ["Edits", f.edits + " (" + f.reedits + " re-edits)"],
      ["Tool calls", f.tool_calls],
      ["Tool errors", f.tool_errors],
      ["Failed test runs", f.test_failures],
      ["Messages touching it", f.touches],
      ["Sessions", f.sessions],
      ["Strong-model share", Math.round(f.strong_share * 100) + "%"]
    ].forEach(function (row) {
      var li = el("li");
      li.appendChild(el("span", "", row[0]));
      li.appendChild(el("b", "", String(row[1])));
      list.appendChild(li);
    });
    show("file");
  }

  var tree = $("treemap");
  data.files.forEach(function (file) {
    var tile = el("button", "tile " + file.level);
    tile.type = "button";
    tile.style.left = (file.rect.x * 100) + "%";
    tile.style.top = (file.rect.y * 100) + "%";
    tile.style.width = (file.rect.w * 100) + "%";
    tile.style.height = (file.rect.h * 100) + "%";
    if (file.rect.w < 0.07 || file.rect.h < 0.07) tile.classList.add("tiny");
    tile.title = file.path + " · " + file.level + " · score " + file.score;
    tile.setAttribute("data-path", file.path.toLowerCase());
    tile.appendChild(el("span", "name", file.path.split("/").pop()));
    tile.appendChild(el("span", "score", String(file.score)));
    tile.addEventListener("click", function () { openFile(file); });
    tree.appendChild(tile);
  });

  $("search").addEventListener("input", function () {
    var q = this.value.trim().toLowerCase();
    if (q && views.map.hidden) show("map");
    tree.querySelectorAll(".tile").forEach(function (tile) {
      tile.classList.toggle("dim", q !== "" && tile.getAttribute("data-path").indexOf(q) === -1);
    });
  });

  var form = $("scout-form"), running = $("scout-running"), result = $("scout-result"), failure = $("scout-error");
  function scoutState(state) {
    form.hidden = state !== "form";
    running.hidden = state !== "running";
    result.hidden = state !== "result";
    failure.hidden = state !== "error";
    $("scout-sub").textContent = state === "running" ? "Exploring your repository..." :
      state === "result" ? "Here is what Outrider checked." : "Ask Outrider to explore your repository and verify claims.";
  }
  function claimTitle(c) {
    if (c.note) return c.note;
    if (c.kind === "fact") return (c.quote || "").trim();
    if (c.kind === "symbol") return c.name || "";
    if (c.kind === "repro") return c.command || "";
    return c.kind || "claim";
  }
  function claimWhere(c) {
    if (c.kind === "fact") return c.path + ":" + c.line + "  " + (c.quote || "").trim();
    if (c.kind === "symbol") return c.name + " in " + c.path;
    if (c.kind === "repro") return c.command + "  (" + c.reason + ")";
    return "";
  }
  function fillList(list, claims, verified) {
    list.textContent = "";
    claims.forEach(function (c) {
      var li = el("li");
      li.appendChild(el("span", "t", verified ? claimTitle(c) : "[" + (c.kind || "?") + "] " + claimTitle(c)));
      li.appendChild(el("span", "s", verified ? claimWhere(c) : "Reason: " + c.reason));
      list.appendChild(li);
    });
    if (!claims.length) list.appendChild(el("li", "none", verified ? "None verified." : "None dropped."));
  }

  if (!data.live) {
    form.hidden = true;
    $("scout-static").hidden = false;
    $("scout-sub").textContent = "The scout explores your repository and verifies its claims before your agent starts.";
  } else {
    $("scout-repo").textContent = data.repo;
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var task = $("scout-task").value.trim();
      if (!task) { $("scout-hint").textContent = "Describe the task first."; return; }
      $("scout-hint").textContent = "";
      $("scout-run").disabled = true;
      scoutState("running");
      fetch("/api/brief", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task: task }) })
        .then(function (resp) { return resp.json().then(function (body) { return { ok: resp.ok, status: resp.status, body: body }; }); })
        .then(function (res) {
          if (!res.ok) throw new Error(res.body.error || ("HTTP " + res.status));
          var brief = res.body.brief;
          var ok = brief.claims.filter(function (c) { return c.verified; });
          var no = brief.claims.filter(function (c) { return !c.verified; });
          $("scout-meta").textContent = "Scout model: " + (brief.model || "unknown") + " · " + plural(brief.steps, "step", "steps") + " · " +
            brief.claims.length + " submitted" + (brief.error ? " · " + brief.error : "");
          $("ok-count").textContent = ok.length;
          $("no-count").textContent = no.length;
          fillList($("scout-verified"), ok, true);
          fillList($("scout-dropped"), no, false);
          $("scout-markdown").textContent = res.body.markdown;
          scoutState("result");
        })
        .catch(function (err) {
          $("scout-error-msg").textContent = err.message;
          scoutState("error");
        })
        .then(function () { $("scout-run").disabled = false; });
    });
    $("scout-again").addEventListener("click", function () { scoutState("form"); });
    $("scout-retry").addEventListener("click", function () { scoutState("form"); });
    $("scout-done").addEventListener("click", function () { $("scout-task").value = ""; scoutState("form"); show("map"); });
  }

  show("map");
})();
</script>
</body>
</html>
"""
