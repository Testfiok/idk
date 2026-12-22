"""Hamis, OpenAI-kompatibilis chat szerver teszteléshez (kulcs és internet nélkül).

A viselkedést egy lépéslista (script) vezérli: minden beérkező kérés a következő
lépést kapja. Az útvonal elé írt prefixszel hibát is szimulálhatunk:
    /v1/...       normál, szkriptelt válasz
    /limited/v1/  mindig HTTP 429
    /broken/v1/   mindig HTTP 500
    /json/v1/     nem-streamelt (sima JSON) válasz
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


class MockState:
    def __init__(self, script: list[dict]):
        self.script = list(script)
        self.requests: list[dict] = []
        self.lock = threading.Lock()

    def next_step(self) -> dict | None:
        with self.lock:
            if not self.script:
                return None
            return self.script.pop(0)


def _chunk(delta: dict, finish: str | None = None) -> dict:
    return {
        "id": "chatcmpl-mock",
        "object": "chat.completion.chunk",
        "model": "mock-model",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def _pieces(text: str, n: int = 3) -> list[str]:
    if not text:
        return [""]
    step = max(1, len(text) // n + (1 if len(text) % n else 0))
    return [text[i : i + step] for i in range(0, len(text), step)]


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # csendben maradunk
        pass

    def _json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _sse(self, chunks: list[dict]) -> None:
        body = bytearray()
        for c in chunks:
            body += ("data: " + json.dumps(c, ensure_ascii=False) + "\n\n").encode("utf-8")
        body += b"data: [DONE]\n\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(bytes(body))

    def do_POST(self):
        state: MockState = self.server.state  # type: ignore[attr-defined]
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            self._json(400, {"error": {"message": "invalid json"}})
            return
        state.requests.append(
            {"path": self.path, "body": body, "authorization": self.headers.get("Authorization", "")}
        )
        path = urlparse(self.path).path
        if path.startswith("/limited/"):
            self._json(429, {"error": {"message": "Rate limit exceeded (mock)"}})
            return
        if path.startswith("/broken/"):
            self._json(500, {"error": {"message": "Internal error (mock)"}})
            return

        step = state.next_step()
        if step is None:
            self._json(500, {"error": {"message": "mock script exhausted"}})
            return
        if "status" in step:
            self._json(int(step["status"]), {"error": {"message": step.get("message", "hiba (mock)")}})
            return

        if path.startswith("/json/"):
            message: dict = {"role": "assistant", "content": step.get("text", "")}
            if "tool" in step:
                message["tool_calls"] = [
                    {
                        "id": "call_json_1",
                        "type": "function",
                        "function": {"name": step["tool"], "arguments": json.dumps(step.get("args", {}))},
                    }
                ]
                message["content"] = None
            self._json(
                200,
                {
                    "id": "chatcmpl-mock",
                    "model": "mock-model",
                    "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                },
            )
            return

        if step.get("delay"):
            time.sleep(float(step["delay"]))

        chunks: list[dict] = []
        if "tool" in step:
            chunks.append(
                _chunk(
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_mock_1",
                                "type": "function",
                                "function": {"name": step["tool"], "arguments": ""},
                            }
                        ],
                    }
                )
            )
            raw_args = step.get("raw_args")
            if raw_args is None:
                raw_args = json.dumps(step.get("args", {}), ensure_ascii=False)
            for piece in _pieces(raw_args, 3):
                chunks.append(_chunk({"tool_calls": [{"index": 0, "function": {"arguments": piece}}]}))
            chunks.append(_chunk({}, "tool_calls"))
        else:
            text = step.get("text", "")
            chunks.append(_chunk({"role": "assistant", "content": ""}))
            for piece in _pieces(text, 4):
                chunks.append(_chunk({"content": piece}))
            chunks.append(_chunk({}, "stop"))
        self._sse(chunks)


class ScriptedServer:
    """Használat:  with ScriptedServer([...]) as srv:  srv.url("/v1")"""

    def __init__(self, script: list[dict]):
        self.state = MockState(script)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.state = self.state  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self) -> "ScriptedServer":
        self.thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)

    def __enter__(self) -> "ScriptedServer":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    @property
    def port(self) -> int:
        return self.httpd.server_address[1]

    def url(self, prefix: str = "/v1") -> str:
        return f"http://127.0.0.1:{self.port}{prefix}"

    @property
    def requests(self) -> list[dict]:
        return self.state.requests
