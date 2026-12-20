"""Minimal Fireworks (OpenAI-compatible) chat client, standard library only.

Endpoint: ``https://api.fireworks.ai/inference/v1/chat/completions``
Key: ``FIREWORKS_API_KEY`` (never logged, never written to disk).
Model: ``OUTRIDER_MODEL`` or the ``model`` argument; defaults to ``auto``
(Nexus Auto), which lets Nexus pick the model for each call. Set it to an
ultra-fast model id (for example ``deepseek-v4p1-flash-1214-ultrafast``) to
pin the scout to one model.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "https://api.fireworks.ai/inference/v1"
DEFAULT_MODEL = "auto"
API_KEY_ENV = "FIREWORKS_API_KEY"
MODEL_ENV = "OUTRIDER_MODEL"
BASE_URL_ENV = "FIREWORKS_BASE_URL"
#: Waits before retrying a dropped connection or a busy server (seconds). Empty = no retries.
RETRY_DELAYS = (2.0, 5.0)
#: HTTP statuses worth retrying: rate limited or temporarily unavailable.
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
REPO_ROOT = Path(__file__).resolve().parents[1]


def dotenv_values(paths: Iterable[Path] | None = None) -> dict[str, str]:
    """Read ``KEY=VALUE`` lines from ``.env`` files without touching ``os.environ``.

    Looks in the current directory first, then the Outrider repo root. Blank
    lines, ``#`` comments and lines without ``=`` are ignored; surrounding
    quotes are stripped. The first file to define a key wins.
    """
    candidates = list(paths) if paths is not None else [Path.cwd() / ".env", REPO_ROOT / ".env"]
    values: dict[str, str] = {}
    for candidate in candidates:
        try:
            text = candidate.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value and key not in values:
                values[key] = value
    return values


class FireworksError(RuntimeError):
    """Any failure talking to Fireworks (missing key, HTTP error, bad reply)."""


@dataclass
class ChatResponse:
    content: str | None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    model: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


def scrub(text: str, secret: str | None) -> str:
    """Remove the API key from text that may end up in logs or errors."""
    if secret:
        text = text.replace(secret, "[redacted]")
    return text


def parse_chat_response(payload: dict[str, Any]) -> ChatResponse:
    """Turn an OpenAI-compatible chat completion payload into a ChatResponse."""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise FireworksError("response has no choices")
    first = choices[0]
    message = first.get("message") if isinstance(first, dict) else None
    if not isinstance(message, dict):
        raise FireworksError("response choice has no message")

    content = message.get("content")
    if not isinstance(content, str):
        content = None

    tool_calls: list[dict[str, Any]] = []
    raw_calls = message.get("tool_calls")
    if isinstance(raw_calls, list):
        for raw_call in raw_calls:
            if not isinstance(raw_call, dict):
                continue
            function = raw_call.get("function")
            if not isinstance(function, dict):
                continue
            name = function.get("name")
            if not isinstance(name, str) or not name:
                continue
            arguments = function.get("arguments")
            if not isinstance(arguments, str):
                arguments = json.dumps(arguments or {}, ensure_ascii=False)
            tool_calls.append(
                {
                    "id": raw_call.get("id") if isinstance(raw_call.get("id"), str) else "",
                    "type": "function",
                    "function": {"name": name, "arguments": arguments},
                }
            )

    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    model = payload.get("model") if isinstance(payload.get("model"), str) else None
    return ChatResponse(content=content, tool_calls=tool_calls, model=model, usage=usage, raw=payload)


class FireworksClient:
    """Calls ``/chat/completions`` with an OpenAI-style body."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = 90.0,
    ) -> None:
        file_env = dotenv_values()
        self.api_key = api_key if api_key is not None else (os.environ.get(API_KEY_ENV) or file_env.get(API_KEY_ENV, ""))
        self.base_url = (
            base_url or os.environ.get(BASE_URL_ENV) or file_env.get(BASE_URL_ENV) or DEFAULT_BASE_URL
        ).rstrip("/")
        self.model = model or os.environ.get(MODEL_ENV) or file_env.get(MODEL_ENV) or DEFAULT_MODEL
        self.timeout = timeout
        #: Every request body (no auth header) and raw response payload, in order.
        self.history: list[dict[str, Any]] = []

    def _send(self, request: urllib.request.Request) -> str:
        """POST once, retrying dropped connections, timeouts and busy-server errors."""
        attempts = len(RETRY_DELAYS) + 1
        for attempt in range(attempts):
            last = attempt == attempts - 1
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return response.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as exc:
                if exc.code in RETRY_STATUSES and not last:
                    time.sleep(RETRY_DELAYS[attempt])
                    continue
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", errors="replace")[:500]
                except Exception:  # pragma: no cover - best effort only
                    pass
                raise FireworksError(scrub(f"HTTP {exc.code} from Fireworks: {detail}", self.api_key)) from None
            except urllib.error.URLError as exc:
                if not last:
                    time.sleep(RETRY_DELAYS[attempt])
                    continue
                raise FireworksError(f"could not reach Fireworks: {scrub(str(exc.reason), self.api_key)}") from None
            except (TimeoutError, ConnectionError):
                if not last:
                    time.sleep(RETRY_DELAYS[attempt])
                    continue
                raise FireworksError(f"Fireworks request timed out after {self.timeout:.0f}s") from None
        raise FireworksError("could not reach Fireworks")  # pragma: no cover - loop always returns or raises

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        temperature: float = 0.0,
        max_tokens: int = 1500,
        model: str | None = None,
        tool_choice: str | dict[str, Any] | None = "auto",
    ) -> ChatResponse:
        if not self.api_key:
            raise FireworksError(f"{API_KEY_ENV} is not set")
        body: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            body["tools"] = tools
            if tool_choice is not None:
                body["tool_choice"] = tool_choice
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "outrider-scout",
            },
            method="POST",
        )
        raw = self._send(request)

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            raise FireworksError("Fireworks returned a non-JSON response") from None
        if not isinstance(payload, dict):
            raise FireworksError("Fireworks returned an unexpected response shape")
        self.history.append({"request": body, "response": payload})
        return parse_chat_response(payload)
