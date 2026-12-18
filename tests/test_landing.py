"""Checks on the static landing page (docs/index.html) and the public demo assets."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from outrider.map import LEVEL_COLOURS, build_map, render_html, render_svg
from outrider.signals import FileSignals

ROOT = Path(__file__).parents[1]
DOCS = ROOT / "docs"
PAGE = DOCS / "index.html"
DEMO = DOCS / "demo" / "map.html"
SVG = DOCS / "assets" / "treemap.svg"


def page():
    return PAGE.read_text(encoding="utf-8")


def _load_make_demo():
    spec = importlib.util.spec_from_file_location("make_demo", ROOT / "scripts" / "make_demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- landing page ------------------------------------------------------------


def test_landing_page_has_the_approved_pitch():
    html = page()
    assert html.startswith("<!DOCTYPE html>")
    assert "See where your agents struggle. Send a scout ahead." in html
    assert "Repository intelligence for AI coding agents" in html
    assert "Outrider shows where AI coding agents struggle in your codebase, and sends an ultra-fast scout ahead of them there." in html


def test_landing_page_sections():
    html = page()
    for anchor in ['id="problem"', 'id="map"', 'id="how"', 'id="evidence"', 'id="local"', 'id="docs"']:
        assert anchor in html


def test_landing_page_relative_links_and_images_resolve():
    html = page()
    refs = re.findall(r'(?:href|src)="([^"]+)"', html)
    relative = [r for r in refs if not r.startswith(("http://", "https://", "#"))]
    assert "demo/map.html" in relative
    assert "assets/treemap.svg" in relative
    for ref in relative:
        assert (DOCS / ref).exists(), f"broken relative link: {ref}"


def test_landing_page_links_the_key_documents():
    html = page()
    for name in [
        "runs/2026-12-18T124539Z-brief.json",
        "runs/eval-2026-12-18.md",
        "runs/eval-hard-2026-12-18.md",
        "runs/eval-hard-glm-flash-2026-12-18.md",
        "https://github.com/tomcode1000/outrider#readme",
        "https://github.com/tomcode1000/outrider#for-judges",
    ]:
        assert name in html


def test_landing_page_is_self_contained():
    html = page()
    assert "<script" not in html
    assert "<link" not in html
    assert "@import" not in html
    assert not re.search(r'src="https?://', html), "no external images or scripts"
    assert "fonts.googleapis" not in html


def test_landing_page_does_not_overclaim_network_or_hosting():
    html = page()
    lowered = html.lower()
    assert "the only thing that leaves is the scout's request to fireworks" in lowered
    for banned in ["zero network", "no network request", "guaranteed", "guarantees better", "10x", "works with every", "eliminates hallucination"]:
        assert banned not in lowered


def test_landing_page_keeps_semantic_colours_out_of_the_accent():
    html = page()
    accent = re.search(r"--accent:\s*(#[0-9a-fA-F]{6})", html).group(1).lower()
    assert accent not in {c.lower() for c in LEVEL_COLOURS.values()}
    assert accent != "#3ecf8e"


def test_landing_page_numbers_match_the_records():
    html = page()
    weak = json.loads((DOCS / "runs" / "eval-hard-glm-flash-2026-12-18.json").read_text(encoding="utf-8"))["summary"]
    hard = json.loads((DOCS / "runs" / "eval-hard-2026-12-18.json").read_text(encoding="utf-8"))["summary"]
    easy = json.loads((DOCS / "runs" / "eval-2026-12-18.json").read_text(encoding="utf-8"))["summary"]
    live = json.loads((DOCS / "runs" / "2026-12-18T124539Z-brief.json").read_text(encoding="utf-8"))["brief"]
    assert f"{weak['baseline']['passed']}/8 → {weak['briefing']['passed']}/8" in html
    assert f"{hard['baseline']['mean_steps']} → {hard['briefing']['mean_steps']}" in html
    assert f"{easy['baseline']['mean_steps']} → {easy['briefing']['mean_steps']}" in html
    assert f"{live['verified']} / {len(live['claims'])}" in html
    assert f"{live['verified']} verified, {live['dropped']} dropped" in html


def test_landing_page_verified_claims_are_real():
    html = page()
    claims = json.loads((DOCS / "runs" / "2026-12-18T124539Z-brief.json").read_text(encoding="utf-8"))["brief"]["claims"]
    quotes = {c["quote"].strip() for c in claims if c.get("quote")}
    shown = re.findall(r'<li class="ok"><code>[^<]+</code> <code>([^<]+)</code>', html)
    assert shown
    for quote in shown:
        assert quote.replace("&quot;", '"') in quotes


# --- demo map and treemap image ---------------------------------------------


def test_demo_map_is_static_and_labelled():
    html = DEMO.read_text(encoding="utf-8")
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1))
    assert data["repo"] == "outrider"
    assert "snapshot of Outrider's own build sessions" in data["note"]
    assert "live" not in data
    assert data["files"]


def test_demo_assets_contain_no_private_data():
    for path in (DEMO, SVG):
        text = path.read_text(encoding="utf-8")
        for secret in ("user", "OneDrive", "fw_", "PLAN.md", ".env"):
            assert secret not in text, f"{secret} leaked into {path.name}"


def test_demo_files_are_all_tracked_paths():
    html = DEMO.read_text(encoding="utf-8")
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1))
    for entry in data["files"]:
        assert not entry["path"].startswith(("/", "..")) and ":" not in entry["path"]


def test_treemap_svg_is_standalone():
    svg = SVG.read_text(encoding="utf-8")
    assert svg.startswith("<svg ")
    assert "<script" not in svg
    assert "href=" not in svg
    assert 'role="img"' in svg


# --- render_svg --------------------------------------------------------------


def _data(signals):
    return build_map(signals, "c:/work/demo", generated_at="2026-12-18T00:00:00Z")


def test_render_svg_draws_one_rect_per_file_plus_background():
    signals = {
        "a/hot.py": FileSignals(path="a/hot.py", edits=6, tool_errors=3, test_failures=2, sessions=3, strong_messages=1),
        "b/mid.py": FileSignals(path="b/mid.py", edits=3, tool_errors=1, test_failures=1),
        "c/easy.py": FileSignals(path="c/easy.py", edits=1),
    }
    svg = render_svg(_data(signals), 800, 500)
    assert svg.count("<rect ") == 1 + 3
    assert LEVEL_COLOURS["hard"] in svg
    assert LEVEL_COLOURS["easy"] in svg
    assert 'viewBox="0 0 800 500"' in svg
    assert "<title>a/hot.py - hard" in svg


def test_render_svg_escapes_file_names():
    name = 'x/<script>&"evil".py'
    svg = render_svg(_data({name: FileSignals(path=name, edits=1)}))
    assert "<script>" not in svg
    assert "&lt;script&gt;&amp;" in svg


def test_render_svg_hides_labels_on_small_tiles():
    signals = {f"f{i}.py": FileSignals(path=f"f{i}.py", edits=1) for i in range(200)}
    svg = render_svg(_data(signals), 300, 200)
    assert svg.count("<text ") == 0


def test_render_svg_truncates_long_names():
    long_name = "src/" + "a" * 120 + ".py"
    svg = render_svg(_data({long_name: FileSignals(path=long_name, edits=1)}), 400, 300)
    label = re.search(r'font-weight="600">([^<]+)</text>', svg).group(1)
    assert label.endswith("\u2026")
    assert len(label) < 60


def test_render_svg_empty_map():
    svg = render_svg({"files": []}, 100, 50)
    assert svg.count("<rect ") == 1
    assert svg.strip().endswith("</svg>")


# --- map page note -----------------------------------------------------------


def test_map_page_renders_optional_note():
    data = _data({"a.py": FileSignals(path="a.py", edits=1)})
    data["note"] = "snapshot note"
    html = render_html(data)
    assert '"note": "snapshot note"' in html
    assert "data.note" in html


# --- make_demo ---------------------------------------------------------------


def test_keep_tracked_drops_untracked_files():
    make_demo = _load_make_demo()
    signals = {
        "PLAN.md": FileSignals(path="PLAN.md", edits=3),
        ".env": FileSignals(path=".env", edits=1),
        "outrider/cli.py": FileSignals(path="outrider/cli.py", edits=2),
    }
    kept = make_demo.keep_tracked(signals, {"outrider/cli.py", "README.md"})
    assert list(kept) == ["outrider/cli.py"]


def test_build_demo_from_fixture_transcripts():
    make_demo = _load_make_demo()
    projects = ROOT / "tests" / "fixtures" / "projects"
    data = make_demo.build_demo(Path("c:/work/demo"), projects, {"app/calc.py"}, "2026-12-18T12:00:00Z")
    assert [f["path"] for f in data["files"]] == ["app/calc.py"]
    assert data["repo"] == "outrider"
    assert data["note"] == "snapshot of Outrider's own build sessions, 2026-12-18"
    assert data["sessions"] == 2


def test_make_demo_main_writes_assets(tmp_path, monkeypatch):
    make_demo = _load_make_demo()
    projects = ROOT / "tests" / "fixtures" / "projects"
    monkeypatch.setattr(make_demo, "tracked_files", lambda repo: {"app/calc.py", "pkg/util.py"})
    code = make_demo.main(["--projects-dir", str(projects), "--repo", "c:/work/demo", "--out-dir", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "demo" / "map.html").is_file()
    assert (tmp_path / "assets" / "treemap.svg").read_text(encoding="utf-8").startswith("<svg ")


def test_make_demo_main_refuses_empty_output(tmp_path, monkeypatch):
    make_demo = _load_make_demo()
    projects = ROOT / "tests" / "fixtures" / "projects"
    monkeypatch.setattr(make_demo, "tracked_files", lambda repo: set())
    code = make_demo.main(["--projects-dir", str(projects), "--repo", "c:/work/demo", "--out-dir", str(tmp_path)])
    assert code == 1
    assert not (tmp_path / "demo").exists()
