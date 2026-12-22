"""OpenAI-kompatibilis LLM kliens: streamelt válasz, tool-call összegyűjtés, failover."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from .config import Provider


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass
class ChatResult:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = ""
    model: str = ""


class LLMError(Exception):
    def __init__(self, message: str, provider: str = "", status: int | None = None):
        super().__init__(message)
        self.provider = provider
        self.status = status


def _short(text: str, limit: int = 300) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[:limit] + "…"


def _error_from_body(body: str) -> str:
    try:
        obj = json.loads(body)
    except json.JSONDecodeError:
        return _short(body)
    err = obj.get("error", obj) if isinstance(obj, dict) else obj
    if isinstance(err, dict):
        return _short(str(err.get("message") or err.get("detail") or err))
    return _short(str(err))


def _collect_tool_calls(acc: dict[int, dict]) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for idx in sorted(acc):
        item = acc[idx]
        if not item.get("name"):
            continue
        calls.append(
            ToolCall(
                id=item.get("id") or f"call_{idx}",
                name=item["name"],
                arguments=item.get("arguments") or "{}",
            )
        )
    return calls


def _parse_non_stream(obj: dict) -> ChatResult:
    choices = obj.get("choices") or []
    if not choices:
        raise LLMError("a válaszban nincs choices")
    msg = choices[0].get("message") or {}
    calls = []
    for i, tc in enumerate(msg.get("tool_calls") or []):
        fn = tc.get("function") or {}
        calls.append(
            ToolCall(
                id=tc.get("id") or f"call_{i}",
                name=fn.get("name") or "",
                arguments=fn.get("arguments") or "{}",
            )
        )
    return ChatResult(
        content=msg.get("content") or "",
        tool_calls=[c for c in calls if c.name],
        finish_reason=choices[0].get("finish_reason") or "",
        model=obj.get("model") or "",
    )


def _request_once(
    provider: Provider,
    messages: list[dict],
    tools: list[dict] | None,
    timeout: float,
    temperature: float | None,
    max_tokens: int | None,
    on_delta,
) -> ChatResult:
    url = provider.base_url.rstrip("/") + "/chat/completions"
    body: dict = {"model": provider.model, "messages": messages, "stream": True}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    if temperature is not None:
        body["temperature"] = temperature
    if max_tokens:
        body["max_tokens"] = max_tokens

    headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "User-Agent": "minicode/0.1",
    }
    key = provider.key()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    headers.update(provider.extra_headers or {})

    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = _error_from_body(exc.read().decode("utf-8", "replace"))
        except Exception:
            pass
        hint = " (limit / rate limit)" if exc.code == 429 else ""
        raise LLMError(f"HTTP {exc.code}{hint}: {detail or exc.reason}", provider.name, exc.code) from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise LLMError(f"kapcsolódási hiba: {reason}", provider.name) from None

    with resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if "event-stream" not in ctype and "json" in ctype:
            raw = resp.read().decode("utf-8", "replace")
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                raise LLMError(f"értelmezhetetlen válasz: {_short(raw)}", provider.name) from None
            if isinstance(obj, dict) and obj.get("error"):
                raise LLMError(f"API hiba: {_error_from_body(raw)}", provider.name)
            result = _parse_non_stream(obj)
            if result.content and on_delta:
                on_delta(result.content)
            return result

        content_parts: list[str] = []
        tool_acc: dict[int, dict] = {}
        finish = ""
        model = ""
        started = False
        try:
            while True:
                raw_line = resp.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", "replace").strip()
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict) and obj.get("error") and not obj.get("choices"):
                    raise LLMError(f"API hiba: {_error_from_body(data)}", provider.name)
                model = obj.get("model") or model
                choices = obj.get("choices") or []
                if not choices:
                    continue
                choice = choices[0]
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
                delta = choice.get("delta") or {}
                text = delta.get("content")
                if text:
                    content_parts.append(text)
                    started = True
                    if on_delta:
                        on_delta(text)
                for tc in delta.get("tool_calls") or []:
                    idx = int(tc.get("index", 0))
                    acc = tool_acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                    if tc.get("id"):
                        acc["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name") and not acc["name"]:
                        acc["name"] = fn["name"]
                    if fn.get("arguments"):
                        acc["arguments"] += fn["arguments"]
                    started = True
        except LLMError:
            raise
        except (socket.timeout, TimeoutError, ConnectionError, OSError) as exc:
            if started:
                raise LLMError(f"a válasz megszakadt: {exc}", provider.name) from None
            raise LLMError(f"kapcsolódási hiba: {exc}", provider.name) from None

    return ChatResult(
        content="".join(content_parts),
        tool_calls=_collect_tool_calls(tool_acc),
        finish_reason=finish,
        model=model,
    )


def chat_with_failover(
    providers: list[Provider],
    messages: list[dict],
    tools: list[dict] | None = None,
    on_delta=None,
    on_attempt=None,
    timeout: float = 120.0,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> tuple[Provider, ChatResult]:
    """Végigpróbálja a szolgáltatókat, amíg az egyik válaszol.

    on_attempt(provider, index, total) minden próba előtt meghívódik.
    Visszatérés: (sikeres_provider, eredmény). Ha mindegyik bukik: LLMError.
    """
    if not providers:
        raise LLMError("nincs használható szolgáltató (állíts be legalább egy API-kulcsot)")
    errors: list[str] = []
    total = len(providers)
    for index, provider in enumerate(providers):
        if on_attempt:
            on_attempt(provider, index, total)
        try:
            result = _request_once(
                provider, messages, tools, timeout, temperature, max_tokens, on_delta
            )
            return provider, result
        except LLMError as exc:
            errors.append(f"{provider.display()}: {exc}")
            continue
    raise LLMError("minden szolgáltató hibázott -> " + " | ".join(errors))
