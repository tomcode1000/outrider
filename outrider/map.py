"""Build the heat-map data and the self-contained local web page."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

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
        "repo": Path(repo).name or str(repo),
        "generated_at": generated_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sessions": sessions,
        "messages": messages,
        "files": files,
    }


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


_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Outrider map</title>
<style>
  :root {
    --bg: #0f1115; --panel: #171a21; --line: #2a2f3a; --text: #e6e9ef; --muted: #8b93a7;
    --hard: #d64545; --medium: #d99a2b; --easy: #2f9e6b; --accent: #5b9dff;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font: 14px/1.45 system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background: var(--bg); color: var(--text); }
  header { padding: 16px 20px; border-bottom: 1px solid var(--line); display: flex; gap: 16px; align-items: baseline; flex-wrap: wrap; }
  header h1 { margin: 0; font-size: 18px; }
  header .meta { color: var(--muted); }
  main { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 16px; padding: 16px 20px; }
  @media (max-width: 900px) { main { grid-template-columns: 1fr; } }
  #treemap { position: relative; width: 100%; aspect-ratio: 16 / 10; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .tile { position: absolute; border: 1px solid rgba(0,0,0,.45); padding: 6px 8px; overflow: hidden; cursor: pointer; color: #fff; text-align: left; font: inherit; border-radius: 0; }
  .tile:hover, .tile:focus { outline: 2px solid #fff; outline-offset: -2px; z-index: 2; }
  .tile .name { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; display: block; }
  .tile .score { font-size: 12px; opacity: .85; }
  .tile.hard { background: var(--hard); }
  .tile.medium { background: var(--medium); }
  .tile.easy { background: var(--easy); }
  aside { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 16px; min-height: 200px; }
  aside h2 { margin: 0 0 4px; font-size: 15px; word-break: break-all; }
  aside .path { color: var(--muted); word-break: break-all; margin-bottom: 12px; }
  dl { display: grid; grid-template-columns: auto 1fr; gap: 4px 12px; margin: 0 0 12px; }
  dt { color: var(--muted); }
  dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; }
  .pill { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  .pill.hard { background: var(--hard); } .pill.medium { background: var(--medium); } .pill.easy { background: var(--easy); }
  .bar { height: 8px; background: var(--line); border-radius: 4px; overflow: hidden; margin: 4px 0 12px; }
  .bar > div { height: 100%; background: var(--accent); }
  .hint { color: var(--muted); }
  .legend { display: flex; gap: 12px; padding: 0 20px 16px; color: var(--muted); }
  .legend span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 6px; }
  .legend .hard::before { background: var(--hard); } .legend .medium::before { background: var(--medium); } .legend .easy::before { background: var(--easy); }
</style>
</head>
<body>
<header>
  <h1>Outrider map</h1>
  <span class="meta" id="meta"></span>
</header>
<main>
  <div id="treemap" role="img" aria-label="Heat map of files by agent difficulty"></div>
  <aside id="detail" aria-live="polite">
    <p class="hint">Click a file to see why it is hot.</p>
  </aside>
</main>
<div class="legend"><span class="hard">hard</span><span class="medium">medium</span><span class="easy">easy</span></div>
<script id="data" type="application/json">__OUTRIDER_DATA__</script>
<script>
(function () {
  var data = JSON.parse(document.getElementById("data").textContent);
  var tree = document.getElementById("treemap");
  var detail = document.getElementById("detail");
  document.getElementById("meta").textContent =
    data.repo + " · " + data.files.length + " files · " + data.sessions + " sessions · " + data.messages + " messages";

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function row(dl, label, value) {
    dl.appendChild(el("dt", "", label));
    dl.appendChild(el("dd", "", String(value)));
  }

  function show(file) {
    detail.textContent = "";
    detail.appendChild(el("h2", "", file.path.split("/").pop()));
    detail.appendChild(el("div", "path", file.path));
    var pill = el("span", "pill " + file.level, file.level + " · score " + file.score);
    detail.appendChild(pill);
    var bar = el("div", "bar");
    var fill = el("div");
    fill.style.width = Math.min(100, file.score) + "%";
    bar.appendChild(fill);
    detail.appendChild(bar);
    var dl = el("dl");
    row(dl, "Edits", file.edits + " (" + file.reedits + " re-edits)");
    row(dl, "Tool calls", file.tool_calls);
    row(dl, "Tool errors", file.tool_errors);
    row(dl, "Test failures", file.test_failures);
    row(dl, "Messages touching it", file.touches);
    row(dl, "Sessions", file.sessions);
    row(dl, "Fast-model messages", file.fast_messages);
    row(dl, "Strong-model messages", file.strong_messages);
    row(dl, "Strong-model share", Math.round(file.strong_share * 100) + "%");
    detail.appendChild(dl);
  }

  data.files.forEach(function (file) {
    var tile = el("button", "tile " + file.level);
    tile.type = "button";
    tile.style.left = (file.rect.x * 100) + "%";
    tile.style.top = (file.rect.y * 100) + "%";
    tile.style.width = (file.rect.w * 100) + "%";
    tile.style.height = (file.rect.h * 100) + "%";
    tile.title = file.path + " — score " + file.score;
    tile.appendChild(el("span", "name", file.path.split("/").pop()));
    tile.appendChild(el("span", "score", String(file.score)));
    tile.addEventListener("click", function () { show(file); });
    tree.appendChild(tile);
  });
})();
</script>
</body>
</html>
"""
