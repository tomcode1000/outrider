"""Tests for the local server and the live scout panel on the map page."""

import http.client
import json

import pytest

from outrider.cli import cmd_serve, main as cli_main
from outrider.map import build_map, render_html
from outrider.server import MAX_BODY_BYTES, create_server, make_brief_fn, map_data, serve_in_thread
from outrider.signals import FileSignals


def write_project(tmp_path, repo):
    projects = tmp_path / "projects"
    slug = projects / "slug"
    slug.mkdir(parents=True)
    cwd = str(repo.resolve())
    records = [
        {"type": "assistant", "cwd": cwd, "message": {"id": "m1", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "e1", "name": "Edit", "input": {"file_path": "app/a.py"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]}},
        {"type": "assistant", "cwd": cwd, "message": {"id": "m2", "model": "flash-1", "content": [
            {"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "pytest -q"}}]}},
        {"type": "user", "cwd": cwd, "message": {"content": [
            {"type": "tool_result", "tool_use_id": "b1", "content": "1 failed", "is_error": True}]}},
    ]
    (slug / "s1.jsonl").write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return projects


class BriefSpy:
    def __init__(self, error=None):
        self.tasks = []
        self.error = error

    def __call__(self, task):
        self.tasks.append(task)
        if self.error:
            raise self.error
        return {
            "brief": {
                "task": task,
                "model": "flash-1",
                "steps": 2,
                "verified": 1,
                "dropped": 1,
                "claims": [
                    {"kind": "fact", "path": "app/a.py", "line": 1, "quote": "def f():", "verified": True, "reason": "line 1 matches"},
                    {"kind": "fact", "path": "app/a.py", "line": 9, "quote": "x", "verified": False, "reason": "line 9 does not match"},
                ],
            },
            "markdown": "# Outrider briefing: " + task + "\n",
        }


@pytest.fixture
def live(tmp_path):
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    projects = write_project(tmp_path, repo)
    spy = BriefSpy()
    server = create_server(str(repo), projects, 0, brief_fn=spy)
    serve_in_thread(server)
    port = server.server_address[1]
    try:
        yield {"server": server, "port": port, "repo": repo, "projects": projects, "spy": spy}
    finally:
        server.shutdown()
        server.server_close()


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, dict(resp.getheaders()), resp.read()
    finally:
        conn.close()


def post_json(port, path, payload):
    return request(port, "POST", path, json.dumps(payload).encode("utf-8"), {"Content-Type": "application/json"})


# --- GET routes --------------------------------------------------------------


def test_server_binds_to_loopback(live):
    assert live["server"].server_address[0] == "127.0.0.1"


def test_health(live):
    status, headers, body = request(live["port"], "GET", "/api/health")
    assert status == 200
    assert json.loads(body) == {"ok": True}
    assert headers["Content-Type"].startswith("application/json")


def test_index_serves_live_map_page(live):
    status, headers, body = request(live["port"], "GET", "/")
    html = body.decode("utf-8")
    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"
    assert "Outrider map" in html
    assert '"live": true' in html
    assert 'id="scout"' in html
    assert "/api/brief" in html


def test_api_map_returns_signals_without_live_flag(live):
    status, _, body = request(live["port"], "GET", "/api/map")
    data = json.loads(body)
    assert status == 200
    assert "live" not in data
    [entry] = data["files"]
    assert entry["path"] == "app/a.py"
    assert entry["edits"] == 1
    assert entry["test_failures"] == 1
    assert entry["level"] == "easy"


def test_unknown_paths_are_404(live):
    for path in ["/nope", "/api/nope", "/../../etc/passwd", "/api/../secret", "/outrider/server.py", "/api/brief"]:
        status, _, body = request(live["port"], "GET", path)
        assert status == 404, path
        assert json.loads(body) == {"error": "not found"}


# --- POST /api/brief ---------------------------------------------------------


def test_brief_runs_the_scout_and_returns_brief_and_markdown(live):
    status, headers, body = post_json(live["port"], "/api/brief", {"task": "  fix app/a.py  "})
    data = json.loads(body)
    assert status == 200
    assert headers["Content-Type"].startswith("application/json")
    assert live["spy"].tasks == ["fix app/a.py"]
    assert data["brief"]["model"] == "flash-1"
    assert data["brief"]["verified"] == 1
    assert data["brief"]["dropped"] == 1
    assert data["markdown"].startswith("# Outrider briefing: fix app/a.py")


def test_brief_scout_failure_is_reported_as_502(live):
    live["server"].RequestHandlerClass.brief_fn = staticmethod(BriefSpy(error=RuntimeError("Fireworks down")))
    status, _, body = post_json(live["port"], "/api/brief", {"task": "fix it"})
    assert status == 502
    assert "Fireworks down" in json.loads(body)["error"]


def test_brief_requires_json_content_type(live):
    for content_type in ["text/plain", "application/x-www-form-urlencoded", None]:
        headers = {"Content-Type": content_type} if content_type else {}
        status, _, body = request(live["port"], "POST", "/api/brief", b'{"task": "x"}', headers)
        assert status == 415, content_type
    assert live["spy"].tasks == []


def test_brief_accepts_content_type_with_charset(live):
    status, _, _ = request(live["port"], "POST", "/api/brief", b'{"task": "x"}', {"Content-Type": "application/json; charset=utf-8"})
    assert status == 200


@pytest.mark.parametrize(
    "payload",
    [{"task": ""}, {"task": "   "}, {"task": 5}, {"nope": "x"}, ["task"], "task", None],
)
def test_brief_validates_task(live, payload):
    status, _, body = post_json(live["port"], "/api/brief", payload)
    assert status == 400
    assert "task is required" in json.loads(body)["error"]
    assert live["spy"].tasks == []


@pytest.mark.parametrize("raw", [b"{not json", b"\xff\xfe", b"", b"   "])
def test_brief_rejects_bad_bodies(live, raw):
    status, _, _ = request(live["port"], "POST", "/api/brief", raw, {"Content-Type": "application/json"})
    assert status in (400, 400, 400, 400)
    assert live["spy"].tasks == []


def test_brief_rejects_oversized_body(live):
    big = b'{"task": "' + b"a" * (MAX_BODY_BYTES + 10) + b'"}'
    status, _, body = request(live["port"], "POST", "/api/brief", big, {"Content-Type": "application/json"})
    assert status == 413
    assert "too large" in json.loads(body)["error"]
    assert live["spy"].tasks == []


def test_post_to_unknown_path_is_404(live):
    status, _, _ = post_json(live["port"], "/api/map", {"task": "x"})
    assert status == 404


# --- helpers -----------------------------------------------------------------


def test_map_data_live_flag(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    projects = write_project(tmp_path, repo)
    assert "live" not in map_data(str(repo), projects)
    assert map_data(str(repo), projects, live=True)["live"] is True


def test_static_render_has_scout_panel_hidden(tmp_path):
    data = build_map({"a.py": FileSignals(path="a.py")}, str(tmp_path), generated_at="2026-12-18T00:00:00Z")
    html = render_html(data)
    assert 'id="scout" hidden' in html
    assert '"live"' not in html
    assert "connect-src 'self'" in html


def test_live_render_enables_scout_panel(tmp_path):
    data = build_map({"a.py": FileSignals(path="a.py")}, str(tmp_path), generated_at="2026-12-18T00:00:00Z")
    data["live"] = True
    html = render_html(data)
    assert '"live": true' in html


def test_map_is_cached_between_requests(live, monkeypatch):
    import outrider.server as server_mod

    calls = []
    real = server_mod.map_data

    def counting(*args, **kwargs):
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(server_mod, "map_data", counting)
    live["server"]._map_cache = None
    first = request(live["port"], "GET", "/api/map")
    second = request(live["port"], "GET", "/")
    assert first[0] == 200 and second[0] == 200
    assert len(calls) == 1
    # The cached dict is not mutated by the live flag.
    assert "live" not in json.loads(first[2])
    assert '"live": true' in second[2].decode("utf-8")

    live["server"]._map_cache_time -= server_mod.MAP_CACHE_SECONDS + 1
    assert request(live["port"], "GET", "/api/map")[0] == 200
    assert len(calls) == 2


def test_make_brief_fn_without_key_raises(tmp_path, monkeypatch):
    from outrider.fireworks import FireworksError

    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    fn = make_brief_fn(str(tmp_path), tmp_path)
    with pytest.raises(FireworksError, match="FIREWORKS_API_KEY is not set"):
        fn("do something")


# --- CLI ---------------------------------------------------------------------


def test_cmd_serve_prints_url_and_stops(monkeypatch, capsys, tmp_path):
    started = {}

    class FakeServer:
        server_address = ("127.0.0.1", 9999)

        def serve_forever(self, poll_interval=0.2):
            started["served"] = True

        def server_close(self):
            started["closed"] = True

    def fake_create(repo, projects_dir, port, brief_fn=None):
        started["args"] = (repo, str(projects_dir), port)
        return FakeServer()

    monkeypatch.setattr("outrider.server.create_server", fake_create)
    monkeypatch.setattr("outrider.cli.webbrowser.open", lambda url: started.setdefault("opened", url))
    code = cmd_serve(".", "proj", port=9999)
    out = capsys.readouterr().out
    assert code == 0
    assert started["served"] and started["closed"]
    assert started["opened"] == "http://127.0.0.1:9999/"
    assert "open: http://127.0.0.1:9999/" in out


def test_cmd_serve_no_open_and_bind_error(monkeypatch, capsys, tmp_path):
    class FakeServer:
        server_address = ("127.0.0.1", 1234)

        def serve_forever(self, poll_interval=0.2):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    monkeypatch.setattr("outrider.server.create_server", lambda *a, **k: FakeServer())
    monkeypatch.setattr("outrider.cli.webbrowser.open", lambda url: (_ for _ in ()).throw(AssertionError("should not open")))
    assert cmd_serve(".", "proj", port=1234, open_browser=False) == 0

    def boom(*a, **k):
        raise OSError("address in use")

    monkeypatch.setattr("outrider.server.create_server", boom)
    assert cmd_serve(".", "proj", port=1234) == 1
    assert "could not listen" in capsys.readouterr().err


def test_cli_serve_help():
    with pytest.raises(SystemExit) as exc:
        cli_main(["serve", "--help"])
    assert exc.value.code == 0
