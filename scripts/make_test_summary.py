"""Turn a pytest JUnit XML report into the shields.io endpoint JSON the README badge reads.

Usage: python scripts/make_test_summary.py report.xml docs/assets/test-summary.json
"""

from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def summarise(junit_path: str | Path) -> dict:
    root = ET.parse(junit_path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))

    tests = failures = errors = skipped = 0
    for suite in suites:
        tests += int(suite.get("tests", 0))
        failures += int(suite.get("failures", 0))
        errors += int(suite.get("errors", 0))
        skipped += int(suite.get("skipped", 0))

    passed = max(tests - failures - errors - skipped, 0)
    failed = failures + errors
    parts = [f"{passed} passed"]
    if failed:
        parts.append(f"{failed} failed")
    if skipped:
        parts.append(f"{skipped} skipped")
    message = ", ".join(parts)
    return {
        "schemaVersion": 1,
        "label": "tests",
        "message": message,
        "color": "brightgreen" if failed == 0 and tests > 0 else "red",
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[2], file=sys.stderr)
        return 2
    junit_path, out_path = argv
    summary = summarise(junit_path)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"{out}: {summary['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
