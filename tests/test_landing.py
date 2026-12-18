"""Checks on the static landing page in docs/index.html."""

import re
from pathlib import Path

DOCS = Path(__file__).parents[1] / "docs"
PAGE = DOCS / "index.html"


def page():
    return PAGE.read_text(encoding="utf-8")


def test_landing_page_exists_and_has_the_pitch():
    html = page()
    assert html.startswith("<!DOCTYPE html>")
    assert "Outrider shows you where" in html
    assert "sends a scout ahead" in html


def test_landing_page_sections():
    html = page()
    for anchor in ['id="how"', 'id="evidence"', 'id="start"', 'id="docs"']:
        assert anchor in html


def test_landing_page_relative_links_resolve():
    html = page()
    hrefs = re.findall(r'href="([^"]+)"', html)
    relative = [h for h in hrefs if not h.startswith(("http://", "https://", "#"))]
    assert relative, "expected relative links to the docs"
    for href in relative:
        assert (DOCS / href).exists(), f"broken relative link: {href}"


def test_landing_page_links_the_key_documents():
    html = page()
    for name in [
        "runs/2026-12-18T124539Z-brief.json",
        "runs/eval-2026-12-18.md",
        "runs/eval-hard-2026-12-18.md",
        "runs/eval-hard-glm-flash-2026-12-18.md",
        "https://github.com/tomcode1000/outrider#readme",
        "https://github.com/tomcode1000/outrider#for-judges",
        "https://github.com/tomcode1000/outrider/blob/main/RESEARCH.md",
    ]:
        assert name in html


def test_landing_page_is_self_contained():
    html = page()
    assert "<script" not in html
    assert "<link" not in html
    assert "src=" not in html
    assert "@import" not in html

