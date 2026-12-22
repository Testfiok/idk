"""Tesztek a szolgáltatói katalógushoz és az asztali app helyi szerveréhez.

Futtatás:
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from mock_server import ScriptedServer  # noqa: E402

from minicode.config import (  # noqa: E402
    PRESETS,
    Config,
    Provider,
    default_config,
    load_catalog,
    load_config,
)
from minicode.desktop import AppState, MiniCodeServer  # noqa: E402

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_json(port: int, method: str, path: str, token: str | None = None, payload=None, timeout: float = 15):
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token is not None:
        req.add_header("X-MC-Token", token)
    try:
        with _OPENER.open(req, timeout=timeout) as res:
            return res.status, res.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def http_text(port: int, path: str, timeout: float = 15):
    try:
        with _OPENER.open(f"http://127.0.0.1:{port}{path}", timeout=timeout) as res:
            return res.status, res.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def chat_stream(port: int, token: str, message: str, on_event=None, timeout: float = 30):
    """POST /api/chat és az SSE események begyűjtése. Visszaad: (status, events, raw)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request(
            "POST",
            "/api/chat",
            body=json.dumps({"message": message}),
            headers={"Content-Type": "application/json", "X-MC-Token": token},
        )
        resp = conn.getresponse()
        if resp.status != 200:
            return resp.status, [], resp.read().decode("utf-8")
        events: list[dict] = []
        while True:
            line = resp.readline()
            if not line:
                break
            text = line.decode("utf-8").strip()
            if not text.startswith("data:"):
                continue
            evt = json.loads(text[5:].strip())
            events.append(evt)
            if on_event is not None:
                on_event(evt)
        return resp.status, events, ""
    finally:
        conn.close()


class CatalogTests(unittest.TestCase):
    def test_catalog_contains_all_repo_providers(self):
        cat = load_catalog()
        self.assertEqual(len(cat), 89, "a repó adataiban 89 szolgáltató van")
        usable = [e for e in cat if e.get("usable")]
        self.assertEqual(len(usable), 82)
        for e in usable:
            self.assertTrue(e["base_url"].startswith("http://") or e["base_url"].startswith("https://"), e["id"])
            self.assertNotIn("{", e["base_url"], e["id"])
            self.assertIsInstance(e["models"], list, e["id"])
        # néhány szolgáltatónál a repó adatában nincs listázott chat-modell (pl. embedding szolgáltatások);
        # ilyenkor a felületen kézzel írható be a modell azonosítója
        with_models = [e for e in usable if e["models"]]
        self.assertGreaterEqual(len(with_models), 75)
        for e in with_models:
            self.assertTrue(e["default_model"], e["id"])
        non_usable = [e["id"] for e in cat if not e.get("usable")]
        self.assertEqual(len(non_usable), 7)
        self.assertIn("replicate", non_usable)

    def test_presets_and_default_config(self):
        self.assertEqual(len(PRESETS), 82)
        self.assertEqual(PRESETS[0]["name"], "groq")
        cfg = default_config()
        self.assertEqual(len(cfg.providers), 82)
        by_name = {p.name: p for p in cfg.providers}
        self.assertEqual(by_name["groq"].api_key_env, "GROQ_API_KEY")
        self.assertEqual(by_name["google-ai-studio"].api_key_env, "GEMINI_API_KEY")
        self.assertEqual(by_name["openrouter"].api_key_env, "OPENROUTER_API_KEY")
        self.assertEqual(by_name["z-ai"].api_key_env, "ZAI_API_KEY")
        self.assertEqual(by_name["nvidia-nim"].api_key_env, "NVIDIA_API_KEY")
        self.assertEqual(by_name["ovh-ai-endpoints"].api_key_env, "OVH_AI_API_KEY")
        keyless = {p.name for p in cfg.providers if p.keyless}
        self.assertEqual(keyless, {"ovh-ai-endpoints", "kilo-ai-gateway", "blockrun", "vlm-run-gateway"})
        # kulcs nélkül egyik szolgáltató sem "elérhető" automatikusan
        self.assertEqual(cfg.available(), [])
        tiers = {p.tier for p in cfg.providers}
        self.assertEqual(tiers, {"permanent", "renewable", "trial"})

    def test_old_config_gets_missing_providers_merged_and_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(
                json.dumps(
                    {
                        "providers": [
                            {"name": "groq", "base_url": "https://api.groq.com/openai/v1", "model": "saját-modell", "api_key": "k"}
                        ],
                        "max_steps": 25,
                        "approval": "ask",
                    }
                ),
                encoding="utf-8",
            )
            cfg, created = load_config(path)
            self.assertFalse(created)
            self.assertEqual(len(cfg.providers), 82)
            self.assertEqual(cfg.providers[0].name, "groq")
            self.assertEqual(cfg.providers[0].api_key, "k")
            self.assertEqual(cfg.providers[0].model, "saját-modell")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["providers"]), 82)


class DesktopServerTests(unittest.TestCase):
    def _start(self, script: list[dict], mode: str = "auto", *, api_key: str | None = "test-key", keyless: bool = False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "work"
        root.mkdir()
        srv = ScriptedServer(script).start()
        self.addCleanup(srv.stop)
        prov = Provider(name="mock", base_url=srv.url("/v1"), model="mock-model", api_key=api_key or "", keyless=keyless)
        cfg = Config(providers=[prov])
        cfg_path = Path(tmp.name) / "config.json"
        state = AppState(cfg, cfg_path, root, mode)
        httpd = MiniCodeServer(("127.0.0.1", 0), state)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        return httpd, state, root, srv, cfg_path

    # -- alap ----------------------------------------------------------------
    def test_static_files_and_token_auth(self):
        httpd, state, *_ = self._start([])
        port = httpd.server_address[1]

        status, html = http_text(port, "/")
        self.assertEqual(status, 200)
        self.assertIn("MiniCode", html)
        self.assertIn("app.js", html)

        status, js = http_text(port, "/app.js")
        self.assertEqual(status, 200)
        self.assertIn("X-MC-Token", js)

        status, _ = http_json(port, "GET", "/api/state")
        self.assertEqual(status, 401)
        status, _ = http_json(port, "GET", "/api/state", token="rossz-token")
        self.assertEqual(status, 401)
        status, _ = http_json(port, "POST", "/api/key", payload={"provider": "mock", "key": "x"})
        self.assertEqual(status, 401)

        status, raw = http_json(port, "GET", "/api/state", token=state.token)
        self.assertEqual(status, 200)
        snap = json.loads(raw)
        self.assertEqual(snap["selected"]["provider"], "mock")
        self.assertEqual(len(snap["non_usable"]), 7)
        self.assertEqual(
            {t["name"] for t in snap["tools"]},
            {"list_files", "read_file", "write_file", "edit_file", "search_files", "run_command"},
        )
        self.assertEqual(snap["providers"][0]["key_source"], "config")
        self.assertNotIn("test-key", raw, "a kulcs értéke soha nem mehet vissza a felületre")

    def test_key_is_saved_to_config_and_never_returned(self):
        httpd, state, root, srv, cfg_path = self._start([])
        port = httpd.server_address[1]

        status, raw = http_json(port, "POST", "/api/key", token=state.token, payload={"provider": "mock", "key": "super-secret-123"})
        self.assertEqual(status, 200)
        self.assertNotIn("super-secret-123", raw)
        snap = json.loads(raw)
        self.assertEqual(snap["providers"][0]["key_source"], "config")
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["providers"][0]["api_key"], "super-secret-123")

        status, raw = http_json(port, "POST", "/api/key", token=state.token, payload={"provider": "mock", "key": ""})
        self.assertEqual(status, 200)
        snap = json.loads(raw)
        self.assertEqual(snap["providers"][0]["key_source"], "")
        self.assertFalse(snap["providers"][0]["has_key"])
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["providers"][0]["api_key"], "")

        status, raw = http_json(port, "POST", "/api/key", token=state.token, payload={"provider": "nincs-ilyen", "key": "x"})
        self.assertEqual(status, 400)

    def test_select_provider_model_and_mode(self):
        httpd, state, *_ = self._start([])
        port = httpd.server_address[1]

        status, raw = http_json(
            port, "POST", "/api/select", token=state.token,
            payload={"provider": "mock", "model": "masik-modell", "mode": "readonly"},
        )
        self.assertEqual(status, 200)
        snap = json.loads(raw)
        self.assertEqual(snap["selected"], {"provider": "mock", "model": "masik-modell"})
        self.assertEqual(snap["mode"], "readonly")
        self.assertEqual(state.toolbox.mode, "readonly")

        # érvénytelen mód nem változtat
        status, raw = http_json(port, "POST", "/api/select", token=state.token, payload={"provider": "mock", "mode": "bármi"})
        self.assertEqual(status, 200)
        self.assertEqual(state.mode, "readonly")

        status, raw = http_json(port, "POST", "/api/select", token=state.token, payload={"provider": "nincs-ilyen"})
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(raw)["ok"])

    # -- fájlok ----------------------------------------------------------------
    def test_file_listing_reading_and_path_traversal_rejected(self):
        httpd, state, root, *_ = self._start([])
        port = httpd.server_address[1]
        (root / "sub").mkdir()
        (root / "sub" / "a.txt").write_text("helló világ", encoding="utf-8")
        (root.parent / "secret.txt").write_text("titkos", encoding="utf-8")

        status, raw = http_json(port, "GET", "/api/files?path=.", token=state.token)
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual([e["name"] for e in data["entries"]], ["sub"])
        self.assertTrue(data["entries"][0]["dir"])

        status, raw = http_json(port, "GET", "/api/files?path=sub", token=state.token)
        self.assertEqual([e["name"] for e in json.loads(raw)["entries"]], ["a.txt"])

        q = urllib.parse.quote("sub/a.txt", safe="")
        status, raw = http_json(port, "GET", f"/api/file?path={q}", token=state.token)
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual(data["content"], "helló világ")
        self.assertFalse(data["truncated"])

        for bad in ("../secret.txt", "..\\secret.txt", str(root.parent / "secret.txt"), "sub/../../secret.txt"):
            q = urllib.parse.quote(bad, safe="")
            status, raw = http_json(port, "GET", f"/api/file?path={q}", token=state.token)
            self.assertEqual(status, 200)
            data = json.loads(raw)
            self.assertIn("error", data, bad)
            self.assertNotIn("titkos", raw, bad)

        q = urllib.parse.quote("../", safe="")
        status, raw = http_json(port, "GET", f"/api/files?path={q}", token=state.token)
        self.assertIn("error", json.loads(raw))

    # -- chat ------------------------------------------------------------------
    def test_chat_streams_events_and_runs_tools(self):
        httpd, state, root, srv, _ = self._start(
            [
                {"tool": "write_file", "args": {"path": "note.txt", "content": "Szia asztali app!\n"}},
                {"text": "Kész, megírtam a note.txt fájlt."},
            ],
            mode="auto",
        )
        port = httpd.server_address[1]
        status, events, raw = chat_stream(port, state.token, "Írj egy note.txt-t")
        self.assertEqual(status, 200, raw)
        types = [e["type"] for e in events]
        self.assertIn("delta", types)
        self.assertIn("info", types)
        self.assertEqual(types[-1], "done")
        answer = "".join(e["text"] for e in events if e["type"] == "delta")
        self.assertEqual(answer, "Kész, megírtam a note.txt fájlt.")
        done = events[-1]
        self.assertEqual(done["final"], answer)
        self.assertEqual(done["provider"], "mock")
        self.assertEqual((root / "note.txt").read_text(encoding="utf-8"), "Szia asztali app!\n")
        self.assertEqual(len(srv.requests), 2)
        self.assertEqual(srv.requests[0]["authorization"], "Bearer test-key")

        # üres üzenet → 400
        status, _, raw = chat_stream(port, state.token, "   ")
        self.assertEqual(status, 400)

    def test_approval_accept_and_reject(self):
        httpd, state, root, srv, _ = self._start(
            [
                {"tool": "write_file", "args": {"path": "ok.txt", "content": "engedve\n"}},
                {"text": "Elkészült."},
                {"tool": "write_file", "args": {"path": "nem.txt", "content": "elutasítva\n"}},
                {"text": "Rendben, nem írom meg."},
            ],
            mode="ask",
        )
        port = httpd.server_address[1]

        # 1) engedélyezés
        def approve(evt):
            if evt["type"] == "approval_request":
                status, raw = http_json(port, "POST", "/api/approve", token=state.token, payload={"id": evt["id"], "choice": "y"})
                self.assertEqual(status, 200)
                self.assertTrue(json.loads(raw)["ok"])

        status, events, raw = chat_stream(port, state.token, "Írd meg az ok.txt-t", on_event=approve)
        self.assertEqual(status, 200, raw)
        self.assertIn("approval_request", [e["type"] for e in events])
        self.assertEqual(events[-1]["type"], "done")
        self.assertTrue((root / "ok.txt").exists())
        self.assertNotIn("ok.txt", [p.name for p in root.iterdir() if p.name == "nem.txt"])

        # 2) elutasítás
        def reject(evt):
            if evt["type"] == "approval_request":
                status, raw = http_json(port, "POST", "/api/approve", token=state.token, payload={"id": evt["id"], "choice": "n"})
                self.assertEqual(status, 200)
                self.assertTrue(json.loads(raw)["ok"])

        status, events, raw = chat_stream(port, state.token, "Írd meg a nem.txt-t", on_event=reject)
        self.assertEqual(status, 200, raw)
        self.assertIn("approval_request", [e["type"] for e in events])
        self.assertEqual(events[-1]["type"], "done")
        self.assertFalse((root / "nem.txt").exists())

        # ismeretlen engedély-kérés azonosító
        status, raw = http_json(port, "POST", "/api/approve", token=state.token, payload={"id": "nincs", "choice": "y"})
        self.assertFalse(json.loads(raw)["ok"])

    def test_missing_key_gives_clean_error_event(self):
        httpd, state, root, srv, _ = self._start([], api_key=None)
        port = httpd.server_address[1]
        status, events, raw = chat_stream(port, state.token, "Szia")
        self.assertEqual(status, 200, raw)
        errors = [e for e in events if e["type"] == "error"]
        self.assertEqual(len(errors), 1)
        self.assertIn("nincs API-kulcsa", errors[0]["text"])
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(srv.requests, [])

    def test_keyless_provider_works_without_key(self):
        httpd, state, root, srv, _ = self._start([{"text": "Ingyen válasz."}], api_key=None, keyless=True)
        port = httpd.server_address[1]
        status, raw = http_json(port, "GET", "/api/state", token=state.token)
        snap = json.loads(raw)
        self.assertEqual(snap["providers"][0]["key_source"], "keyless")
        self.assertTrue(snap["providers"][0]["has_key"])

        status, events, raw = chat_stream(port, state.token, "Szia")
        self.assertEqual(status, 200, raw)
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["final"], "Ingyen válasz.")
        self.assertEqual(srv.requests[0]["authorization"], "")

    def test_reset_clears_conversation_and_exposes_no_key_in_events(self):
        httpd, state, root, srv, _ = self._start([{"text": "első"}, {"text": "második"}], mode="auto")
        port = httpd.server_address[1]
        chat_stream(port, state.token, "egy")
        self.assertEqual(len(state.agent.messages), 3)  # system + user + assistant
        status, raw = http_json(port, "POST", "/api/reset", token=state.token, payload={})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(raw)["ok"])
        self.assertEqual(len(state.agent.messages), 1)
        status, events, _ = chat_stream(port, state.token, "kettő")
        self.assertEqual(events[-1]["final"], "második")
        self.assertEqual([m["role"] for m in srv.requests[1]["body"]["messages"]], ["system", "user"])


class WinAppTests(unittest.TestCase):
    """A Windows .exe (natív ablak) körüli apróságok: mikor használható, belépési pont, ikon, spec."""

    def test_available_needs_windows_and_pywebview(self):
        from minicode import winapp

        fake = types.ModuleType("webview")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MINICODE_WINDOW", None)
            with mock.patch.object(winapp.sys, "platform", "linux"), mock.patch.dict(sys.modules, {"webview": fake}):
                self.assertFalse(winapp.available(), "nem Windows-on nincs natív ablak")
            with mock.patch.object(winapp.sys, "platform", "win32"), mock.patch.dict(sys.modules, {"webview": None}):
                self.assertFalse(winapp.available(), "pywebview nélkül nincs natív ablak")
            with mock.patch.object(winapp.sys, "platform", "win32"), mock.patch.dict(sys.modules, {"webview": fake}):
                self.assertTrue(winapp.available())
                for off in ("browser", "0", "off", "false", "no", "BROWSER"):
                    os.environ["MINICODE_WINDOW"] = off
                    self.assertFalse(winapp.available(), off)
                os.environ["MINICODE_WINDOW"] = "1"
                self.assertTrue(winapp.available())

    def test_show_error_prints_to_stderr(self):
        from minicode import winapp

        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"MINICODE_MSGBOX": "0"}), contextlib.redirect_stderr(buf):
            winapp.show_error("valami baj van")
        self.assertIn("MiniCode hiba: valami baj van", buf.getvalue())

    def test_icon_exists_and_is_valid_ico(self):
        from minicode import winapp

        data = winapp.ICON_PATH.read_bytes()
        self.assertEqual(data[:4], b"\x00\x00\x01\x00", "ICO fejléc")
        count = int.from_bytes(data[4:6], "little")
        self.assertGreaterEqual(count, 4, "több méret az ikonban")

    def test_spec_lists_every_web_asset(self):
        spec = (ROOT / "MiniCode.spec").read_text(encoding="utf-8")
        web = ROOT / "minicode" / "web"
        for name in ("catalog.json", *(f"web/{p.name}" for p in web.iterdir() if p.is_file())):
            leaf = name.split("/")[-1]
            self.assertIn(leaf, spec, f"a MiniCode.spec hiányolja: {name}")
        self.assertIn("console=False", spec, "ablakos .exe, ne villogjon a konzol")
        self.assertIn("minicode_app.py", spec)

    def test_entry_point_build_args(self):
        import minicode_app

        with tempfile.TemporaryDirectory() as tmp:
            work = str(Path(tmp) / "uj-mappa")
            with mock.patch.dict(os.environ, {"MINICODE_WORKSPACE": work}):
                args = minicode_app.build_args([])
                self.assertEqual(args, ["--app", "--root", work])
                self.assertTrue(Path(work).is_dir(), "argumentum nélkül létrehozza a munkakönyvtárat")
                self.assertEqual(minicode_app.build_args(["--app", "--root", "X", "--browser-window"]), ["--app", "--root", "X", "--browser-window"])
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MINICODE_WORKSPACE", None)
            self.assertEqual(minicode_app.default_workspace().name, "MiniCode-workspace")


if __name__ == "__main__":
    unittest.main()
