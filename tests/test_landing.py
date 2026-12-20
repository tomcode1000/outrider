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
    assert "See where your agents struggle.<span>Send a scout ahead.</span>" in html
    assert "Outrider shows where AI coding agents struggle in your codebase, and sends an ultra-fast scout ahead of them there." in html


def test_landing_page_sections():
    html = page()
    for anchor in ['id="problem"', 'id="map"', 'id="how"', 'id="scout"', 'id="evidence"', 'id="delivery"', 'id="start"']:
        assert anchor in html


MEASURED_LINE = (
    "On 8 hard billing tasks, the scout cut the coding agent's steps by 22–25% for all three fast models tested, "
    "and every claim it handed over was checked in code before the agent saw it."
)


def test_readme_and_site_open_with_the_same_measured_line():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert MEASURED_LINE in page()
    assert MEASURED_LINE in readme
    assert readme.index(MEASURED_LINE) < readme.index("## In 30 seconds")
    html = page()
    assert html.index('id="problem"') < html.index(MEASURED_LINE) < html.index('id="map"'), "the value line sits under the problem, not in the crowded hero"


def test_landing_page_uses_the_approved_brand_copy():
    html = page().replace("&#39;", "'")
    for line in [
        "Repository intelligence for AI coding agents",
        "Outrider maps the files your coding agents keep struggling with, using Claude Code session logs already on your machine.",
        "Local-first", "Built from existing session logs", "Checked claims", "No account or database",
        "Your agents don't struggle everywhere. They struggle somewhere.",
        "A heat map backed by the session trail.",
        "A briefing that has to prove itself.",
        "Unverified claims are dropped, with the reason shown.",
        "Measured in our seeded evaluations",
        "Your repo stays on your machine.",
        "Give the next task a better starting point.",
        "Explore the map", "Read the docs", "View on GitHub",
        MEASURED_LINE,
    ]:
        assert line in html, line


def test_landing_page_relative_links_and_images_resolve():
    html = page()
    refs = re.findall(r'(?:href|src)="([^"]+)"', html)
    relative = [r for r in refs if not r.startswith(("http://", "https://", "#"))]
    assert "demo/map.html" in relative
    assert "assets/treemap.svg" in relative
    for ref in relative:
        assert (DOCS / ref.split("#")[0]).exists(), f"broken relative link: {ref}"


def test_landing_page_links_the_key_documents():
    html = page()
    for name in [
        "runs/2026-12-18T124539Z-brief.json",
        "runs/eval-2026-12-18.md",
        "runs/eval-hard-2026-12-18.md",
        "runs/eval-hard-glm-flash-2026-12-18.md",
        "docs.html",
        "demo/map.html",
        "https://github.com/tomcode1000/outrider",
    ]:
        assert name in html
    docs = (DOCS / "docs.html").read_text(encoding="utf-8")
    assert "https://github.com/tomcode1000/outrider#for-judges" in docs


def test_landing_page_is_self_contained():
    for name in ("index.html", "docs.html"):
        html = (DOCS / name).read_text(encoding="utf-8")
        assert not re.search(r'<link[^>]+href="https?://', html), "no external stylesheets"
        assert not re.search(r'src="https?://', html), "no external images or scripts"
        assert "@import" not in html and "fonts.googleapis" not in html
    assert "<script" not in page()
    css = (DOCS / "assets" / "site.css").read_text(encoding="utf-8")
    assert "@import" not in css
    urls = re.findall(r'url\("?([^")]+)"?\)', css)
    assert urls, "expected bundled fonts"
    for url in urls:
        assert not url.startswith(("http:", "https:", "//")), url
        assert (DOCS / "assets" / url).is_file(), url


def test_bundled_fonts_are_woff2_with_licences():
    fonts = DOCS / "assets" / "fonts"
    for name in ("inter-latin.woff2", "manrope-latin.woff2"):
        assert (fonts / name).read_bytes()[:4] == b"wOF2"
    for name in ("OFL-Inter.txt", "OFL-Manrope.txt"):
        assert "SIL Open Font License" in (fonts / name).read_text(encoding="utf-8")


def test_hero_preview_numbers_match_the_demo_map():
    html = page()
    demo = DEMO.read_text(encoding="utf-8")
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', demo, re.S).group(1))
    counts = {lvl: sum(f["level"] == lvl for f in data["files"]) for lvl in ("hard", "medium", "easy")}
    total = len(data["files"])
    assert f'data-stat="files">{total}<' in html
    for lvl in ("hard", "medium"):
        assert f'data-stat="{lvl}">{counts[lvl]}<' in html
    for lvl in ("hard", "medium", "easy"):
        assert f'data-pct="{lvl}">{round(counts[lvl] / total * 100)}%<' in html


def test_landing_page_does_not_overclaim_network_or_hosting():
    html = page()
    lowered = html.lower()
    assert "the only thing that leaves is the scout's request to fireworks" in lowered
    for banned in ["zero network", "no network request", "guaranteed", "guarantees better", "10x", "works with every", "eliminates hallucination"]:
        assert banned not in lowered


def test_landing_page_keeps_semantic_colours_out_of_the_accent():
    css = (DOCS / "assets" / "site.css").read_text(encoding="utf-8")
    accent = re.search(r"--accent:\s*(#[0-9a-fA-F]{6})", css).group(1).lower()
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
    items = re.findall(r'<li class="ok">(.*?)</li>', html, re.S)
    shown = [q for item in items for q in re.findall(r"<code>([^<]+)</code>", item)]
    assert len(items) == 3 and len(shown) == 2
    for quote in shown:
        assert quote in quotes


@pytest.mark.parametrize("name", ["index.html", "docs.html"])
def test_public_pages_contain_no_invented_content(name):
    text = (DOCS / name).read_text(encoding="utf-8").lower()
    for banned in ["npm ", "npx ", "node.js", "gitlab", "bitbucket", "no data is sent", "247", "74%", "2.4x", "2.4×", "92%", "ship with confidence"]:
        assert banned not in text, f"{banned!r} found in {name}"


def test_docs_page_sections_and_links():
    html = (DOCS / "docs.html").read_text(encoding="utf-8")
    for anchor in ["getting-started", "map-guide", "scout-guide", "verification", "architecture", "integrations", "evaluation", "privacy", "faq", "resources"]:
        assert f'id="{anchor}"' in html
        assert f'href="#{anchor}"' in html
    for ref in re.findall(r'(?:href|src)="([^"#][^"]*)"', html):
        if not ref.startswith(("http://", "https://")):
            assert (DOCS / ref.split("#")[0]).exists(), f"broken link in docs.html: {ref}"


def test_docs_page_numbers_match_the_records():
    html = (DOCS / "docs.html").read_text(encoding="utf-8")
    weak = json.loads((DOCS / "runs" / "eval-hard-glm-flash-2026-12-18.json").read_text(encoding="utf-8"))["summary"]
    assert f"{weak['baseline']['mean_steps']} → {weak['briefing']['mean_steps']}" in html
    summary = json.loads((DOCS / "assets" / "test-summary.json").read_text(encoding="utf-8"))
    assert summary["message"].split()[0] in html


def test_docs_page_documents_real_cli_commands():
    from outrider.cli import _build_parser

    html = (DOCS / "docs.html").read_text(encoding="utf-8")
    sub = next(a for a in _build_parser()._actions if a.dest == "command")
    for name in sub.choices:
        assert f"python -m outrider {name}" in html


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
        for secret in (Path.home().name, str(Path.home()), "fw_"):
            assert secret not in text, f"{secret} leaked into {path.name}"
    html = DEMO.read_text(encoding="utf-8")
    data_block = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1)
    for private in ("PLAN.md", ".env"):
        assert private not in data_block
        assert private not in SVG.read_text(encoding="utf-8")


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


def test_update_hero_rewrites_stats_and_donut():
    make_demo = _load_make_demo()
    html = (
        '<b data-stat="files">1</b><b data-stat="hard">1</b><b data-stat="medium">1</b>'
        '<span style="background: conic-gradient(#000 0deg 360deg)"></span>'
        '<em data-pct="hard">1%</em><em data-pct="medium">1%</em><em data-pct="easy">1%</em>'
    )
    files = [{"level": "hard"}] + [{"level": "medium"}] * 3 + [{"level": "easy"}] * 6
    out = make_demo.update_hero(html, {"files": files})
    assert 'data-stat="files">10<' in out and 'data-stat="hard">1<' in out and 'data-stat="medium">3<' in out
    assert 'data-pct="hard">10%<' in out and 'data-pct="medium">30%<' in out and 'data-pct="easy">60%<' in out
    assert "conic-gradient(#d64545 0.0deg 36.0deg, #d99a2b 36.0deg 144.0deg, #2f9e6b 144.0deg 360.0deg)" in out


def test_demo_map_says_it_is_an_example():
    html = DEMO.read_text(encoding="utf-8")
    assert "Example map: this is Outrider's own repository." in html
    assert '$("example-banner").hidden = !data.note;' in html


def test_docs_and_readme_explain_local_app_vs_example():
    docs = (DOCS / "docs.html").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "your app vs the example map" in docs
    assert "The website can never show your figures" in docs
    assert "Your app vs the example map." in readme
    assert "Your own figures only ever appear in the app on your machine" in readme


def test_run_records_contain_no_local_paths():
    home = Path.home()
    for record in (DOCS / "runs").glob("*.json"):
        text = record.read_text(encoding="utf-8")
        assert str(home) not in text and str(home).replace("\\", "\\\\") not in text, record.name
        assert str(ROOT) not in text and str(ROOT).replace("\\", "\\\\") not in text, record.name


def test_scout_replay_page_uses_the_real_run_record():
    html = (DOCS / "demo" / "scout.html").read_text(encoding="utf-8")
    assert "Replay of a real run" in html
    assert "../runs/case-fairvenue-bot-brief.json" in html
    assert (DOCS / "runs" / "case-fairvenue-bot-brief.json").is_file()
    assert "<script src=" not in html and not re.search(r'src="https?://', html)
    for ref in re.findall(r'href="([^"#]+)"', html):
        if not ref.startswith(("http://", "https://")):
            assert (DOCS / "demo" / ref).resolve().exists(), ref


def test_site_links_the_replay_from_the_hero_and_the_example_map():
    assert 'href="demo/scout.html"' in page()
    demo = DEMO.read_text(encoding="utf-8")
    assert 'href="scout.html"' in demo
    assert '$("replay-link").hidden = !data.note;' in demo
