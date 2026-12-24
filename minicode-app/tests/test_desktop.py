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

    def test_other_models_include_media_models(self):
        """A nem chat jellegű modellek (kép, videó, hang, …) névvel együtt a katalógusban vannak."""
        from minicode.desktop import OTHER_MODELS

        cat = {e["id"]: e for e in load_catalog()}
        novai = {m["type"]: m for m in cat["novai"]["other_model_list"]}
        self.assertEqual(novai["video"]["id"], "cogvideox-flash", "videó modell")
        self.assertEqual(novai["image"]["id"], "cogview-3-flash", "kép modell")
        ovh = cat["ovh-ai-endpoints"]["other_model_list"]
        self.assertTrue(any(m["type"] == "image" and m["id"] == "stable-diffusion-xl-base-v10" for m in ovh))
        self.assertTrue(any(m["type"] == "speech" for m in ovh), "TTS (beszéd) modellek")
        self.assertTrue(any(m["type"] == "transcription" for m in cat["groq"]["other_model_list"]), "Whisper átírás")
        self.assertEqual([m["type"] for m in cat["openrouter"]["other_model_list"] if "inkling" in m["id"]], ["video"])
        total = 0
        for e in cat.values():
            chat = set(e["models"])
            total += len(e["other_model_list"])
            for m in e["other_model_list"]:
                self.assertTrue(m["id"] and m["name"], e["id"])
                self.assertNotEqual(m["type"], "chat", e["id"])
                self.assertNotIn(m["id"], chat, f"{e['id']}: a chat-modell nem keveredik az egyéb listába")
        self.assertGreaterEqual(total, 30)
        self.assertEqual(len(OTHER_MODELS), sum(1 for e in cat.values() if e["other_model_list"]))
        # a szolgáltató adatlapjára is bekerül (a felület ebből jeleníti meg)
        with tempfile.TemporaryDirectory() as tmp:
            prov = Provider(name="novai", base_url="https://example.invalid/v1", model="x", api_key="k")
            state = AppState(Config(providers=[prov]), Path(tmp) / "config.json", Path(tmp), "ask")
            info = state.provider_info(prov)
        self.assertEqual({m["type"] for m in info["other_models"]}, {"video", "image"})
        self.assertIn("cogvideox-flash", [m["id"] for m in info["other_models"]])
        self.assertIn("CogVideoX-Flash", [m["name"] for m in info["other_models"]])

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
    def test_preview_access_refresh_and_revocation(self):
        httpd, state, *_ = self._start([])
        port = httpd.server_address[1]
        game = state.root / "game"
        game.mkdir()
        (game / "index.html").write_text("<script src='game.js'></script>")
        script = game / "game.js"
        script.write_text("start()")
        (game / ".hidden.js").write_text("private")
        (state.root / "outside.js").write_text("outside")
        endpoint = "/api/preview?path=game/index.html"
        self.assertEqual(http_json(port, "GET", endpoint)[0], 401)

        def info():
            return json.loads(http_json(port, "GET", endpoint, state.token)[1])

        url = info()["url"]
        self.assertNotIn(state.token, url)
        base = url.rsplit("/", 1)[0] + "/"
        with _OPENER.open(f"http://127.0.0.1:{port}{url}") as response:
            self.assertIn("sandbox allow-scripts", response.headers["Content-Security-Policy"])
        self.assertEqual(http_text(port, base + "game.js"), (200, "start()"))
        for path in (".hidden.js", "%2e%2e/outside.js", "bad%5cname.js", "config.json"):
            self.assertEqual(http_text(port, base + path)[0], 404)
        self.assertFalse(info()["changed"])
        script.unlink()
        self.assertTrue(info()["changed"])
        self.assertTrue(state.set_root(str(game))[0])
        self.assertEqual(http_text(port, url)[0], 404)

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


class WorkspaceTests(unittest.TestCase):
    """A munkakönyvtár választása: /api/root, /api/pick-folder, last_root a configban."""

    def _make(self, mode: str = "ask"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        root = base / "elso"
        root.mkdir()
        (root / "a.txt").write_text("elso", encoding="utf-8")
        other = base / "masodik"
        other.mkdir()
        (other / "b.py").write_text("print('masodik')\n", encoding="utf-8")
        prov = Provider(name="mock", base_url="http://127.0.0.1:9/v1", model="mock-model", api_key="test-key")
        cfg = Config(providers=[prov])
        cfg_path = base / "config.json"
        state = AppState(cfg, cfg_path, root, mode)
        httpd = MiniCodeServer(("127.0.0.1", 0), state)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return httpd, state, root, other, cfg_path

    def test_set_root_switches_everything_and_remembers(self):
        httpd, state, root, other, cfg_path = self._make()
        port = httpd.server_address[1]
        old_prompt = state.agent.system_message["content"]
        self.assertEqual(state.agent.messages[0]["content"], old_prompt)

        status, raw = http_json(port, "POST", "/api/root", token=state.token, payload={"path": str(other)})
        self.assertEqual(status, 200, raw)
        data = json.loads(raw)
        self.assertTrue(data["ok"])
        self.assertEqual(Path(data["root"]), other.resolve())
        self.assertEqual(state.toolbox.root, other.resolve(), "az agent toolboxa is az új mappában dolgozik")
        self.assertIn(str(other.resolve()), state.agent.system_message["content"])
        self.assertNotEqual(state.agent.system_message["content"], old_prompt)
        self.assertIs(state.agent.messages[0], state.agent.system_message, "a beszélgetés rendszerüzenete is frissült")
        # a fájlpanel már az új mappát listázza
        status, raw = http_json(port, "GET", "/api/files?path=.", token=state.token)
        self.assertEqual([e["name"] for e in json.loads(raw)["entries"]], ["b.py"])
        status, raw = http_json(port, "GET", "/api/file?path=b.py", token=state.token)
        self.assertIn("masodik", json.loads(raw)["content"])
        # a régi mappából nem olvasható fájl
        status, raw = http_json(port, "GET", "/api/file?path=a.txt", token=state.token)
        self.assertIn("error", json.loads(raw))
        # a választás a configba mentődött (a következő indítás ezt nyitja meg)
        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(Path(saved["last_root"]), other.resolve())
        self.assertEqual(saved["providers"][0]["api_key"], "test-key", "a kulcs megmarad a configban")

        # üres útvonal nem törli a beállított mappát
        status, raw = http_json(port, "POST", "/api/root", token=state.token, payload={"path": "  "})
        self.assertEqual(status, 400)
        self.assertEqual(state.root, other.resolve())

    def test_set_root_errors_and_busy(self):
        httpd, state, root, other, cfg_path = self._make()
        port = httpd.server_address[1]

        ok, err = state.set_root("")
        self.assertFalse(ok)
        self.assertTrue(err)
        ok, err = state.set_root(str(other / "nincs-ilyen"))
        self.assertFalse(ok)
        self.assertIn("nem létezik", err)
        ok, err = state.set_root(str(other / "b.py"))  # fájl, nem mappa
        self.assertFalse(ok)
        self.assertIn("nem létezik", err)
        self.assertEqual(state.root, root.resolve(), "hibás útvonalnál nem változik a munkakönyvtár")

        status, raw = http_json(port, "POST", "/api/root", token=state.token, payload={"path": str(other / "nincs")})
        self.assertEqual(status, 400)
        self.assertFalse(json.loads(raw)["ok"])
        status, _ = http_json(port, "POST", "/api/root", payload={"path": str(other)})
        self.assertEqual(status, 401)

        # amíg az agent dolgozik, nem lehet váltani
        state.chat_lock.acquire()
        try:
            ok, err = state.set_root(str(other))
            self.assertFalse(ok)
            self.assertIn("dolgozik", err)
            res = state.pick_folder()
            self.assertFalse(res["ok"])
            self.assertIn("dolgozik", res["error"])
        finally:
            state.chat_lock.release()
        self.assertEqual(state.root, root.resolve())
        self.assertFalse(cfg_path.exists(), "hibás/elutasított váltásnál nem írunk configot")

    def test_pick_folder_uses_native_dialog_and_switches_root(self):
        httpd, state, root, other, cfg_path = self._make()
        port = httpd.server_address[1]

        with mock.patch("minicode.desktop.winapp.pick_folder", return_value=(True, str(other))) as pick:
            status, raw = http_json(port, "POST", "/api/pick-folder", token=state.token, payload={})
        self.assertEqual(status, 200, raw)
        data = json.loads(raw)
        self.assertTrue(data["ok"])
        self.assertEqual(Path(data["root"]), other.resolve())
        pick.assert_called_once_with(str(root.resolve()))
        self.assertEqual(state.root, other.resolve())

        # a felhasználó megszakította a dialógust
        with mock.patch("minicode.desktop.winapp.pick_folder", return_value=(True, None)):
            res = state.pick_folder()
        self.assertFalse(res["ok"])
        self.assertTrue(res["cancelled"])
        self.assertEqual(state.root, other.resolve())

        # nincs mappaválasztó ezen a gépen
        with mock.patch("minicode.desktop.winapp.pick_folder", return_value=(False, None)):
            status, raw = http_json(port, "POST", "/api/pick-folder", token=state.token, payload={})
        data = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertFalse(data["ok"])
        self.assertIn("--root", data["error"])

        # a dialógus nem létező mappát adott vissza
        with mock.patch("minicode.desktop.winapp.pick_folder", return_value=(True, str(other / "nincs"))):
            res = state.pick_folder()
        self.assertFalse(res["ok"])
        self.assertIn("nem létezik", res["error"])

        # a mappaválasztó kivételt dob
        with mock.patch("minicode.desktop.winapp.pick_folder", side_effect=RuntimeError("boom")):
            res = state.pick_folder()
        self.assertFalse(res["ok"])
        self.assertIn("boom", res["error"])

        status, _ = http_json(port, "POST", "/api/pick-folder", payload={})
        self.assertEqual(status, 401, "a mappaválasztó is tokennel védett")

    def test_connection_stays_clean_after_error_responses(self):
        """Hibás (400/401) kérés után ugyanazon a kliens-kapcsolaton a következő kérés is rendben lefut."""
        httpd, state, root, other, cfg_path = self._make()
        port = httpd.server_address[1]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.addCleanup(conn.close)
        auth = {"Content-Type": "application/json", "X-MC-Token": state.token}

        conn.request("POST", "/api/root", body=json.dumps({"path": ""}), headers=auth)
        resp = conn.getresponse()
        resp.read()
        self.assertEqual(resp.status, 400)

        # 401 tokennel védett végponton, olvasatlan törzzsel
        conn.request("POST", "/api/root", body=json.dumps({"path": str(other)}), headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        resp.read()
        self.assertEqual(resp.status, 401)

        # utána ugyanezzel a HTTPConnection objektummal: új kapcsolat, tiszta kérés
        conn.request("GET", "/api/state", headers={"X-MC-Token": state.token})
        resp = conn.getresponse()
        data = json.loads(resp.read())
        self.assertEqual(resp.status, 200)
        self.assertEqual(Path(data["root"]), root.resolve())

        with mock.patch("minicode.desktop.winapp.pick_folder", return_value=(True, None)):
            conn.request("POST", "/api/pick-folder", body="{}", headers=auth)
            resp = conn.getresponse()
            data = json.loads(resp.read())
        self.assertEqual(resp.status, 200)
        self.assertTrue(data.get("cancelled"))

        conn.request("POST", "/api/root", body=json.dumps({"path": str(other)}), headers=auth)
        resp = conn.getresponse()
        data = json.loads(resp.read())
        self.assertEqual(resp.status, 200)
        self.assertTrue(data["ok"])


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
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k, v in os.environ.items() if k not in ("MINICODE_WORKSPACE", "MINICODE_HOME")}
            env["MINICODE_CONFIG"] = str(Path(tmp) / "config.json")
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(minicode_app.default_workspace().name, "MiniCode-workspace")

    def test_default_workspace_prefers_saved_last_root(self):
        import minicode_app
        from minicode.config import default_config, save_config

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg_file = base / "config.json"
            chosen = base / "sajat-projekt"
            chosen.mkdir()
            cfg = default_config()
            cfg.last_root = str(chosen)
            save_config(cfg, cfg_file)
            self.assertEqual(load_config(cfg_file)[0].last_root, str(chosen), "a last_root körbejár a configon")

            env = {k: v for k, v in os.environ.items() if k not in ("MINICODE_WORKSPACE", "MINICODE_HOME")}
            env["MINICODE_CONFIG"] = str(cfg_file)
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(minicode_app.default_workspace(), chosen.resolve())
                self.assertEqual(minicode_app.build_args([]), ["--app", "--root", str(chosen.resolve())])
                # ha a mentett mappa eltűnt, visszaesik az alapértelmezett munkakönyvtárra
                chosen.rmdir()
                self.assertEqual(minicode_app.default_workspace().name, "MiniCode-workspace")
                # a MINICODE_WORKSPACE felülírja a mentett mappát
                env["MINICODE_WORKSPACE"] = str(base / "mas")
                with mock.patch.dict(os.environ, env, clear=True):
                    self.assertEqual(minicode_app.default_workspace(), base / "mas")
                self.assertEqual(minicode_app.build_args(["--app", "--root", "X"]), ["--app", "--root", "X"])

    def test_pick_folder_prefers_native_window_dialog(self):
        from minicode import winapp

        calls = {}

        class FakeWindow:
            def create_file_dialog(self, kind, directory=""):
                calls["kind"] = kind
                calls["directory"] = directory
                return ("C:\\projektek\\sajat",)

        fake = types.ModuleType("webview")
        fake.FileDialog = types.SimpleNamespace(FOLDER=20)
        with mock.patch.object(winapp, "_window", FakeWindow()), mock.patch.dict(sys.modules, {"webview": fake}):
            self.assertEqual(winapp.pick_folder("C:\\elozo"), (True, "C:\\projektek\\sajat"))
            self.assertEqual(calls, {"kind": 20, "directory": "C:\\elozo"})

        class CancelWindow:
            def create_file_dialog(self, kind, directory=""):
                return None

        with mock.patch.object(winapp, "_window", CancelWindow()), mock.patch.dict(sys.modules, {"webview": fake}):
            self.assertEqual(winapp.pick_folder(), (True, None), "a megszakítás nem hiba")

        class BrokenWindow:
            def create_file_dialog(self, kind, directory=""):
                raise RuntimeError("nincs dialógus")

        # ha a natív dialógus hibát dob, jön a következő háttér (itt: nincs tkinter → nem elérhető)
        with mock.patch.object(winapp, "_window", BrokenWindow()), mock.patch.object(winapp.sys, "platform", "linux"), \
                mock.patch.dict(sys.modules, {"webview": fake, "tkinter": None}):
            self.assertEqual(winapp.pick_folder(), (False, None))

        # natív ablak nélkül, nem Windows-on: tkinter sincs → nem elérhető
        with mock.patch.object(winapp, "_window", None), mock.patch.object(winapp.sys, "platform", "linux"), \
                mock.patch.dict(sys.modules, {"tkinter": None}):
            self.assertEqual(winapp.pick_folder(), (False, None))

    def test_powershell_pick_folder_script(self):
        from minicode import winapp

        script = winapp._ps_folder_script()
        self.assertIn("FolderBrowserDialog", script)
        self.assertIn("MINICODE_PICK_OUT", script)
        self.assertIn("MINICODE_PICK_INITIAL", script)
        self.assertIn("UTF8Encoding", script, "az útvonal UTF-8-ban megy vissza (ékezetes mappanevek is jók)")
        with mock.patch.object(winapp.sys, "platform", "linux"):
            self.assertEqual(winapp.powershell_pick_folder("x"), (False, None))


if __name__ == "__main__":
    unittest.main()
