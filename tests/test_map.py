"""Tests for the treemap layout, the map model and the HTML page."""

import json
import re

import pytest

from outrider.map import BASE_WEIGHT, Rect, build_map, file_weight, render_html, squarify, write_map
from outrider.signals import FileSignals


def overlaps(a: Rect, b: Rect, eps: float = 1e-9) -> bool:
    return (
        a.x < b.x + b.w - eps
        and b.x < a.x + a.w - eps
        and a.y < b.y + b.h - eps
        and b.y < a.y + a.h - eps
    )


def inside(rect: Rect, width: float = 1.0, height: float = 1.0, eps: float = 1e-9) -> bool:
    return rect.x >= -eps and rect.y >= -eps and rect.x + rect.w <= width + eps and rect.y + rect.h <= height + eps


# --- squarify ----------------------------------------------------------------


def test_squarify_empty():
    assert squarify([]) == {}


def test_squarify_drops_non_positive_weights():
    rects = squarify([("a", 1.0), ("b", 0.0), ("c", -2.0)])
    assert list(rects) == ["a"]
    assert rects["a"] == Rect(0.0, 0.0, 1.0, 1.0)


def test_squarify_single_item_fills_canvas():
    rects = squarify([("only", 3.0)], width=2.0, height=0.5)
    assert rects == {"only": Rect(0.0, 0.0, 2.0, 0.5)}


def test_squarify_rejects_zero_canvas():
    assert squarify([("a", 1.0)], width=0.0, height=1.0) == {}
    assert squarify([("a", 1.0)], width=1.0, height=0.0) == {}
    assert squarify([("a", 1.0)], width=-1.0, height=1.0) == {}


@pytest.mark.parametrize(
    "weights",
    [
        [5.0],
        [1.0, 1.0],
        [10.0, 3.0, 2.0, 1.0, 1.0],
        [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
        [100.0, 1.0, 1.0, 1.0, 50.0, 0.5, 0.25, 12.0],
        [0.01, 0.02, 0.03],
    ],
)
def test_squarify_properties(weights):
    items = [(f"f{i}", w) for i, w in enumerate(weights)]
    rects = squarify(items, width=16.0, height=10.0)

    assert set(rects) == {key for key, _ in items}
    assert all(inside(r, 16.0, 10.0) for r in rects.values())
    assert all(r.w > 0 and r.h > 0 for r in rects.values())

    total = sum(r.w * r.h for r in rects.values())
    assert total == pytest.approx(160.0, rel=1e-9)

    # Area is proportional to weight.
    weight_sum = sum(weights)
    for (key, weight), rect in zip(items, [rects[k] for k, _ in items]):
        assert rect.w * rect.h == pytest.approx(160.0 * weight / weight_sum, rel=1e-9)

    # No two rectangles overlap.
    values = list(rects.values())
    for i in range(len(values)):
        for j in range(i + 1, len(values)):
            assert not overlaps(values[i], values[j]), (values[i], values[j])


def test_squarify_does_not_mutate_input():
    items = [("b", 1.0), ("a", 2.0)]
    snapshot = list(items)
    squarify(items)
    assert items == snapshot


def test_squarify_tie_break_is_deterministic():
    first = squarify([("b", 1.0), ("a", 1.0)])
    second = squarify([("a", 1.0), ("b", 1.0)])
    assert first == second


def test_file_weight_adds_floor():
    assert file_weight(FileSignals(path="a.py")) == BASE_WEIGHT
    hot = FileSignals(path="a.py", edits=5, tool_errors=3)
    assert file_weight(hot) == BASE_WEIGHT + hot.score
    assert file_weight(hot) > file_weight(FileSignals(path="b.py"))


# --- build_map ---------------------------------------------------------------


def test_build_map_model():
    signals = {
        "app/calc.py": FileSignals(
            path="app/calc.py", edits=2, tool_calls=3, tool_errors=1, test_failures=1,
            touches=2, sessions=2, fast_messages=1, strong_messages=1,
        ),
        "README.md": FileSignals(path="README.md", edits=1, touches=1, fast_messages=1),
    }
    data = build_map(signals, "c:/work/demo", sessions=3, messages=9, generated_at="2026-12-18T12:00:00Z")

    assert data["repo"] == "demo"
    assert data["sessions"] == 3
    assert data["messages"] == 9
    assert data["generated_at"] == "2026-12-18T12:00:00Z"
    assert [f["path"] for f in data["files"]] == ["app/calc.py", "README.md"]

    hot = data["files"][0]
    assert hot["score"] == signals["app/calc.py"].score
    assert hot["level"] == signals["app/calc.py"].level
    assert hot["reedits"] == 1
    assert hot["revisit_sessions"] == 1
    assert hot["strong_share"] == pytest.approx(0.5)
    assert hot["edits"] == 2
    assert hot["tool_errors"] == 1
    assert set(hot["rect"]) == {"x", "y", "w", "h"}


def test_build_map_keeps_every_file_even_with_zero_score():
    signals = {f"f{i}.py": FileSignals(path=f"f{i}.py") for i in range(20)}
    data = build_map(signals, "c:/work/demo")
    assert len(data["files"]) == 20
    total = sum(f["rect"]["w"] * f["rect"]["h"] for f in data["files"])
    assert total == pytest.approx(1.0, rel=1e-9)


def test_build_map_empty():
    data = build_map({}, "c:/work/demo", generated_at="2026-12-18T12:00:00Z")
    assert data["files"] == []
    assert data["repo"] == "demo"
    assert data["sessions"] == 0
    assert data["messages"] == 0


def test_build_map_generates_utc_timestamp():
    data = build_map({}, "c:/work/demo")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", data["generated_at"])


def test_build_map_is_json_serialisable():
    signals = {"a.py": FileSignals(path="a.py", edits=3, tool_errors=2, strong_messages=1, fast_messages=1)}
    json.dumps(build_map(signals, "c:/work/demo"))


def test_build_map_rects_cover_canvas_and_do_not_overlap():
    signals = {f"f{i}.py": FileSignals(path=f"f{i}.py", edits=i, tool_errors=i % 4) for i in range(1, 15)}
    data = build_map(signals, "c:/work/demo")
    rects = [Rect(**f["rect"]) for f in data["files"]]
    assert all(inside(r) for r in rects)
    assert sum(r.w * r.h for r in rects) == pytest.approx(1.0, rel=1e-9)
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            assert not overlaps(rects[i], rects[j])


# --- render_html / write_map -------------------------------------------------


def _sample_data():
    signals = {
        "app/calc.py": FileSignals(path="app/calc.py", edits=3, tool_errors=2, test_failures=1, strong_messages=2),
        "README.md": FileSignals(path="README.md", edits=1, fast_messages=1),
    }
    return build_map(signals, "c:/work/demo", sessions=2, messages=7, generated_at="2026-12-18T12:00:00Z")


def test_render_html_is_self_contained():
    html = render_html(_sample_data())
    assert html.startswith("<!DOCTYPE html>")
    assert "http://" not in html and "https://" not in html
    assert "src=" not in html
    assert "<link" not in html


def test_render_html_embeds_the_data_as_json():
    data = _sample_data()
    html = render_html(data)
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    assert match is not None
    embedded = json.loads(match.group(1))
    assert embedded == data


def test_render_html_has_required_elements():
    html = render_html(_sample_data())
    for needle in ['id="treemap"', 'id="detail"', 'id="data"', 'id="meta"', "Content-Security-Policy"]:
        assert needle in html


def test_render_html_escapes_script_close_in_data():
    evil = build_map(
        {"</script><script>alert(1)</script>.py": FileSignals(path="</script><script>alert(1)</script>.py", edits=2)},
        "c:/work/demo",
        generated_at="2026-12-18T12:00:00Z",
    )
    html = render_html(evil)
    # Only the two real closing tags remain: the data block and the app script.
    assert html.count("</script>") == 2
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    assert match is not None
    assert json.loads(match.group(1)) == evil


def test_render_html_keeps_unicode_readable():
    data = build_map({"données/日本.py": FileSignals(path="données/日本.py", edits=1)}, "c:/work/demo", generated_at="2026-12-18T12:00:00Z")
    html = render_html(data)
    assert "données/日本.py" in html


def test_write_map_creates_parents_and_writes_utf8(tmp_path):
    out = tmp_path / "deep" / "nested" / "map.html"
    data = _sample_data()
    written = write_map(data, out)
    assert written == out
    assert out.is_file()
    assert "app/calc.py" in out.read_text(encoding="utf-8")


def test_write_map_overwrites_existing(tmp_path):
    out = tmp_path / "map.html"
    out.write_text("old", encoding="utf-8")
    write_map(_sample_data(), out)
    assert "Outrider map" in out.read_text(encoding="utf-8")


# --- redesigned app page -----------------------------------------------------


def test_app_page_has_all_views():
    html = render_html(_sample_data())
    for needle in ['id="view-map"', 'id="detail"', 'id="scout"', 'id="view-docs"', "Repository Map", "No Sessions Yet",
                   "Difficulty Distribution", "Scout Failed", "Verified Claims", "Dropped Claims", 'id="search"']:
        assert needle in html


def test_app_page_static_mode_explains_how_to_run_the_scout():
    html = render_html(_sample_data())
    assert 'id="scout-static"' in html
    assert "python -m outrider serve" in html
    assert "Static snapshot" in html


def test_app_page_contains_no_invented_content():
    lowered = render_html(_sample_data()).lower()
    for banned in ["npm ", "npx ", "settings", "notifications", "activity trend", "success rate", "gitlab"]:
        assert banned not in lowered


def test_build_map_carries_the_package_version():
    from outrider import __version__

    assert build_map({}, "c:/work/demo")["version"] == __version__
