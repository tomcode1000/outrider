import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "make_test_summary.py"


def _load():
    spec = importlib.util.spec_from_file_location("make_test_summary", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_summarise_all_passing(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text(
        '<?xml version="1.0"?><testsuites><testsuite tests="12" failures="0" errors="0" skipped="0"/></testsuites>',
        encoding="utf-8",
    )
    assert _load().summarise(xml) == {
        "schemaVersion": 1,
        "label": "tests",
        "message": "12 passed",
        "color": "brightgreen",
    }


def test_summarise_counts_failures_errors_and_skips(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text(
        '<?xml version="1.0"?><testsuite tests="10" failures="2" errors="1" skipped="1"/>',
        encoding="utf-8",
    )
    summary = _load().summarise(xml)
    assert summary["message"] == "6 passed, 3 failed, 1 skipped"
    assert summary["color"] == "red"


def test_summarise_empty_suite_is_red(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuite tests="0" failures="0" errors="0" skipped="0"/>', encoding="utf-8")
    assert _load().summarise(xml)["color"] == "red"


def test_main_writes_json(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuite tests="3" failures="0" errors="0" skipped="0"/>', encoding="utf-8")
    out = tmp_path / "assets" / "test-summary.json"
    assert _load().main([str(xml), str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["message"] == "3 passed"


def test_main_rejects_wrong_arguments():
    assert _load().main([]) == 2
    assert _load().main(["only-one"]) == 2


def test_summarise_sums_multiple_suites(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text(
        '<?xml version="1.0"?><testsuites>'
        '<testsuite tests="4" failures="0" errors="0" skipped="0"/>'
        '<testsuite tests="6" failures="1" errors="0" skipped="2"/>'
        "</testsuites>",
        encoding="utf-8",
    )
    summary = _load().summarise(xml)
    assert summary["message"] == "7 passed, 1 failed, 2 skipped"
    assert summary["color"] == "red"


def test_summarise_errors_count_as_failed(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuite tests="2" failures="0" errors="2" skipped="0"/>', encoding="utf-8")
    summary = _load().summarise(xml)
    assert summary["message"] == "0 passed, 2 failed"
    assert summary["color"] == "red"


def test_summarise_all_skipped_is_green_with_zero_passed(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuite tests="3" failures="0" errors="0" skipped="3"/>', encoding="utf-8")
    summary = _load().summarise(xml)
    assert summary["message"] == "0 passed, 3 skipped"
    assert summary["color"] == "brightgreen"


def test_main_output_is_shields_endpoint_schema(tmp_path):
    xml = tmp_path / "report.xml"
    xml.write_text('<testsuite tests="1" failures="0" errors="0" skipped="0"/>', encoding="utf-8")
    out = tmp_path / "summary.json"
    _load().main([str(xml), str(out)])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert set(data) == {"schemaVersion", "label", "message", "color"}
    assert data["schemaVersion"] == 1
    assert out.read_text(encoding="utf-8").endswith("\n")
