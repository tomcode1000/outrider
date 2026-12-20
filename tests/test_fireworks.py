"""Tests for the Fireworks client: request shape, response parsing, failures, scrubbing."""

import io
import json
import urllib.error

import pytest

from outrider.fireworks import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    ChatResponse,
    FireworksClient,
    FireworksError,
    dotenv_values,
    parse_chat_response,
    scrub,
)


class FakeHTTPResponse:
    def __init__(self, body: bytes):
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def payload(content="hello", tool_calls=None, model="deepseek-v4p1-flash-1214-ultrafast"):
    message = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return {
        "id": "cmpl-1",
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


# --- parse_chat_response -----------------------------------------------------


def test_parse_plain_content():
    resp = parse_chat_response(payload("hi there"))
    assert resp.content == "hi there"
    assert resp.tool_calls == []
    assert resp.model == "deepseek-v4p1-flash-1214-ultrafast"
    assert resp.usage["total_tokens"] == 15


def test_parse_tool_calls_with_string_arguments():
    calls = [{"id": "call_1", "type": "function", "function": {"name": "read_file", "arguments": '{"path": "a.py"}'}}]
    resp = parse_chat_response(payload(None, calls))
    assert resp.content is None
    assert resp.tool_calls == calls


def test_parse_tool_calls_with_dict_arguments_are_serialised():
    calls = [{"id": "call_1", "type": "function", "function": {"name": "grep", "arguments": {"pattern": "x"}}}]
    resp = parse_chat_response(payload(None, calls))
    assert json.loads(resp.tool_calls[0]["function"]["arguments"]) == {"pattern": "x"}


def test_parse_tool_call_without_id_gets_empty_id():
    calls = [{"type": "function", "function": {"name": "read_file", "arguments": "{}"}}]
    resp = parse_chat_response(payload(None, calls))
    assert resp.tool_calls[0]["id"] == ""


def test_parse_skips_malformed_tool_calls():
    calls = [
        "not a dict",
        {"id": "a", "function": "nope"},
        {"id": "b", "function": {"arguments": "{}"}},  # no name
        {"id": "c", "function": {"name": ""}},
        {"id": "d", "function": {"name": "ok", "arguments": None}},
    ]
    resp = parse_chat_response(payload(None, calls))
    assert [c["id"] for c in resp.tool_calls] == ["d"]
    assert resp.tool_calls[0]["function"]["arguments"] == "{}"


def test_parse_non_list_tool_calls_ignored():
    resp = parse_chat_response(payload("x", tool_calls="oops"))
    assert resp.tool_calls == []


def test_parse_non_string_content_becomes_none():
    resp = parse_chat_response(payload([{"type": "text", "text": "x"}]))
    assert resp.content is None


def test_parse_missing_or_bad_choices_raise():
    with pytest.raises(FireworksError):
        parse_chat_response({})
    with pytest.raises(FireworksError):
        parse_chat_response({"choices": []})
    with pytest.raises(FireworksError):
        parse_chat_response({"choices": ["nope"]})
    with pytest.raises(FireworksError):
        parse_chat_response({"choices": [{"message": "nope"}]})


def test_parse_missing_model_and_usage_default():
    resp = parse_chat_response({"choices": [{"message": {"content": "ok"}}]})
    assert resp.model is None
    assert resp.usage == {}


def test_chat_response_defaults():
    resp = ChatResponse(content=None)
    assert resp.tool_calls == []
    assert resp.model is None
    assert resp.raw == {}


# --- scrub -------------------------------------------------------------------


def test_scrub_removes_secret():
    assert scrub("bad key fw-secret-123 here", "fw-secret-123") == "bad key [redacted] here"


def test_scrub_without_secret_or_with_none():
    assert scrub("nothing to hide", None) == "nothing to hide"
    assert scrub("nothing to hide", "") == "nothing to hide"


# --- client construction -----------------------------------------------------


def test_defaults(monkeypatch):
    monkeypatch.delenv("OUTRIDER_MODEL", raising=False)
    monkeypatch.delenv("FIREWORKS_BASE_URL", raising=False)
    client = FireworksClient(api_key="k")
    assert client.model == DEFAULT_MODEL == "auto"
    assert client.base_url == DEFAULT_BASE_URL == "https://api.fireworks.ai/inference/v1"
    assert client.timeout == 90.0


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("OUTRIDER_MODEL", "env-model")
    monkeypatch.setenv("FIREWORKS_BASE_URL", "https://example.test/v1/")
    monkeypatch.setenv("FIREWORKS_API_KEY", "env-key")
    client = FireworksClient()
    assert client.model == "env-model"
    assert client.base_url == "https://example.test/v1"
    assert client.api_key == "env-key"


def test_explicit_arguments_override_env(monkeypatch):
    monkeypatch.setenv("OUTRIDER_MODEL", "env-model")
    monkeypatch.setenv("FIREWORKS_API_KEY", "env-key")
    client = FireworksClient(api_key="arg-key", base_url="https://x.test/v1/", model="arg-model", timeout=5)
    assert (client.api_key, client.model, client.base_url, client.timeout) == ("arg-key", "arg-model", "https://x.test/v1", 5)


def test_missing_key_raises_without_network(monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    client = FireworksClient()
    with pytest.raises(FireworksError, match="FIREWORKS_API_KEY is not set"):
        client.chat([{"role": "user", "content": "hi"}])


# --- .env loading ------------------------------------------------------------


def test_dotenv_values_parses_lines(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        '# comment\n\nFIREWORKS_API_KEY="fw-abc"\nOUTRIDER_MODEL=my-model\nQUOTED=\'x y\'\nnoequals\n=novalue\nEMPTY=\n',
        encoding="utf-8",
    )
    assert dotenv_values([env]) == {"FIREWORKS_API_KEY": "fw-abc", "OUTRIDER_MODEL": "my-model", "QUOTED": "x y"}


def test_dotenv_values_first_file_wins_and_missing_files_ignored(tmp_path):
    a = tmp_path / "a.env"
    b = tmp_path / "b.env"
    a.write_text("K=first\nONLY_A=1\n", encoding="utf-8")
    b.write_text("K=second\nONLY_B=2\n", encoding="utf-8")
    assert dotenv_values([tmp_path / "missing.env", a, b]) == {"K": "first", "ONLY_A": "1", "ONLY_B": "2"}


def test_dotenv_values_empty_when_no_files():
    assert dotenv_values([]) == {}


def test_client_reads_key_from_cwd_dotenv(tmp_path, monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    monkeypatch.delenv("OUTRIDER_MODEL", raising=False)
    monkeypatch.delenv("FIREWORKS_BASE_URL", raising=False)
    (tmp_path / ".env").write_text('FIREWORKS_API_KEY="fw-from-dotenv"\nOUTRIDER_MODEL=dotenv-model\nFIREWORKS_BASE_URL=https://env.test/v1\n', encoding="utf-8")
    client = FireworksClient()
    assert client.api_key == "fw-from-dotenv"
    assert client.model == "dotenv-model"
    assert client.base_url == "https://env.test/v1"


def test_client_reads_key_from_repo_dotenv(tmp_path, monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    repo = tmp_path / "repo-root"
    repo.mkdir()
    (repo / ".env").write_text("FIREWORKS_API_KEY=fw-repo\n", encoding="utf-8")
    monkeypatch.setattr("outrider.fireworks.REPO_ROOT", repo)
    assert FireworksClient().api_key == "fw-repo"


def test_real_env_beats_dotenv(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("FIREWORKS_API_KEY=fw-dotenv\nOUTRIDER_MODEL=dotenv-model\n", encoding="utf-8")
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-env")
    monkeypatch.setenv("OUTRIDER_MODEL", "env-model")
    client = FireworksClient()
    assert client.api_key == "fw-env"
    assert client.model == "env-model"


def test_explicit_argument_beats_env_and_dotenv(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("FIREWORKS_API_KEY=fw-dotenv\nOUTRIDER_MODEL=dotenv-model\n", encoding="utf-8")
    monkeypatch.setenv("FIREWORKS_API_KEY", "fw-env")
    monkeypatch.setenv("OUTRIDER_MODEL", "env-model")
    client = FireworksClient(api_key="fw-arg", model="arg-model")
    assert client.api_key == "fw-arg"
    assert client.model == "arg-model"


def test_dotenv_without_key_leaves_api_key_empty(tmp_path, monkeypatch):
    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)
    (tmp_path / ".env").write_text("OUTRIDER_MODEL=m\n", encoding="utf-8")
    assert FireworksClient().api_key == ""


# --- request / response over a fake transport --------------------------------


def _capture(monkeypatch, response_body: bytes):
    captured = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["method"] = request.get_method()
        captured["timeout"] = timeout
        return FakeHTTPResponse(response_body)

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", fake_urlopen)
    return captured


def test_chat_sends_openai_compatible_request(monkeypatch):
    captured = _capture(monkeypatch, json.dumps(payload("done")).encode("utf-8"))
    client = FireworksClient(api_key="fw-key", base_url="https://api.fireworks.ai/inference/v1/", model="m1", timeout=12)
    messages = [{"role": "user", "content": "hello"}]
    tools = [{"type": "function", "function": {"name": "t", "parameters": {}}}]

    resp = client.chat(messages, tools=tools, temperature=0.2, max_tokens=99)

    assert resp.content == "done"
    assert captured["url"] == "https://api.fireworks.ai/inference/v1/chat/completions"
    assert captured["method"] == "POST"
    assert captured["timeout"] == 12
    assert captured["headers"]["Authorization"] == "Bearer fw-key"
    assert captured["headers"]["Content-type"] == "application/json"
    assert captured["body"] == {
        "model": "m1",
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 99,
        "tools": tools,
        "tool_choice": "auto",
    }


def test_chat_without_tools_omits_tools_fields(monkeypatch):
    captured = _capture(monkeypatch, json.dumps(payload()).encode("utf-8"))
    FireworksClient(api_key="k").chat([{"role": "user", "content": "x"}])
    assert "tools" not in captured["body"]
    assert "tool_choice" not in captured["body"]
    assert captured["body"]["model"] == "auto"
    assert captured["body"]["temperature"] == 0.0
    assert captured["body"]["max_tokens"] == 1500


def test_chat_per_call_model_override(monkeypatch):
    captured = _capture(monkeypatch, json.dumps(payload()).encode("utf-8"))
    FireworksClient(api_key="k", model="base").chat([], model="override")
    assert captured["body"]["model"] == "override"


def test_chat_custom_tool_choice_is_sent(monkeypatch):
    captured = _capture(monkeypatch, json.dumps(payload()).encode("utf-8"))
    forced = {"type": "function", "function": {"name": "submit_brief"}}
    tools = [{"type": "function", "function": {"name": "submit_brief", "parameters": {}}}]
    FireworksClient(api_key="k").chat([], tools=tools, tool_choice=forced)
    assert captured["body"]["tool_choice"] == forced


def test_chat_tool_choice_none_is_omitted(monkeypatch):
    captured = _capture(monkeypatch, json.dumps(payload()).encode("utf-8"))
    tools = [{"type": "function", "function": {"name": "t", "parameters": {}}}]
    FireworksClient(api_key="k").chat([], tools=tools, tool_choice=None)
    assert "tool_choice" not in captured["body"]
    assert captured["body"]["tools"] == tools


def test_chat_http_error_is_reported_and_scrubbed(monkeypatch):
    secret = "fw-SECRET-123"

    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", {}, io.BytesIO(f'{{"error": "bad key {secret}"}}'.encode("utf-8"))
        )

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", fake_urlopen)
    with pytest.raises(FireworksError) as excinfo:
        FireworksClient(api_key=secret).chat([])
    message = str(excinfo.value)
    assert "HTTP 401" in message
    assert secret not in message
    assert "[redacted]" in message


def test_chat_network_error(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.URLError("name resolution failed")

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", fake_urlopen)
    with pytest.raises(FireworksError, match="could not reach Fireworks"):
        FireworksClient(api_key="k").chat([])


def test_chat_timeout(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise TimeoutError("slow")

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", fake_urlopen)
    with pytest.raises(FireworksError, match="timed out"):
        FireworksClient(api_key="k", timeout=7).chat([])


def test_chat_non_json_response(monkeypatch):
    _capture(monkeypatch, b"<html>gateway error</html>")
    with pytest.raises(FireworksError, match="non-JSON"):
        FireworksClient(api_key="k").chat([])


def test_chat_unexpected_json_shape(monkeypatch):
    _capture(monkeypatch, b"[1, 2, 3]")
    with pytest.raises(FireworksError, match="unexpected response shape"):
        FireworksClient(api_key="k").chat([])


def test_chat_payload_without_choices(monkeypatch):
    _capture(monkeypatch, b'{"error": {"message": "model not found"}}')
    with pytest.raises(FireworksError, match="no choices"):
        FireworksClient(api_key="k").chat([])


# --- history recording -------------------------------------------------------


def test_chat_records_request_and_response_history(monkeypatch):
    _capture(monkeypatch, json.dumps(payload("done")).encode("utf-8"))
    client = FireworksClient(api_key="fw-secret-key")
    client.chat([{"role": "user", "content": "hi"}], max_tokens=5)
    assert len(client.history) == 1
    entry = client.history[0]
    assert entry["request"]["model"] == "auto"
    assert entry["request"]["max_tokens"] == 5
    assert entry["response"]["choices"][0]["message"]["content"] == "done"
    assert "fw-secret-key" not in json.dumps(entry)


def test_failed_call_is_not_added_to_history(monkeypatch):
    def fake_urlopen(request, timeout=None):
        raise urllib.error.URLError("down")

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", fake_urlopen)
    client = FireworksClient(api_key="k")
    with pytest.raises(FireworksError):
        client.chat([])
    assert client.history == []


# --- retries -------------------------------------------------------------------


def _no_sleep(monkeypatch):
    slept = []
    monkeypatch.setattr("outrider.fireworks.time.sleep", lambda s: slept.append(s))
    return slept


def test_dropped_connection_is_retried_then_succeeds(monkeypatch):
    slept = _no_sleep(monkeypatch)
    calls = {"n": 0}

    def flaky(request, timeout=None):
        calls["n"] += 1
        if calls["n"] < 3:
            raise urllib.error.URLError("getaddrinfo failed")
        return FakeHTTPResponse(json.dumps(payload("ok")).encode("utf-8"))

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", flaky)
    resp = FireworksClient(api_key="k").chat([])
    assert resp.content == "ok"
    assert calls["n"] == 3
    assert slept == [2.0, 5.0]


def test_persistent_network_failure_raises_after_retries(monkeypatch):
    slept = _no_sleep(monkeypatch)

    def down(request, timeout=None):
        raise urllib.error.URLError("getaddrinfo failed")

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", down)
    with pytest.raises(FireworksError, match="could not reach Fireworks"):
        FireworksClient(api_key="k").chat([])
    assert len(slept) == 2


@pytest.mark.parametrize("code", [429, 503])
def test_busy_server_is_retried(monkeypatch, code):
    _no_sleep(monkeypatch)
    calls = {"n": 0}

    def busy(request, timeout=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(request.full_url, code, "busy", {}, io.BytesIO(b"{}"))
        return FakeHTTPResponse(json.dumps(payload("ok")).encode("utf-8"))

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", busy)
    assert FireworksClient(api_key="k").chat([]).content == "ok"
    assert calls["n"] == 2


def test_client_errors_are_not_retried(monkeypatch):
    slept = _no_sleep(monkeypatch)
    calls = {"n": 0}

    def unauthorized(request, timeout=None):
        calls["n"] += 1
        raise urllib.error.HTTPError(request.full_url, 401, "no", {}, io.BytesIO(b'{"error": "bad key"}'))

    monkeypatch.setattr("outrider.fireworks.urllib.request.urlopen", unauthorized)
    with pytest.raises(FireworksError, match="HTTP 401"):
        FireworksClient(api_key="k").chat([])
    assert calls["n"] == 1 and slept == []
