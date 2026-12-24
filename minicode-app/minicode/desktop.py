"""MiniCode asztali app: helyi HTTP-szerver + app-ablak valódi fájl-toolokkal.

Indítás:  python -m minicode --app  [--root MUNKAKONYVTAR] [--port 8787] [--no-browser]

A szerver csak a 127.0.0.1 címen figyel, a felületet egy app-ablakban (Edge/Chrome --app)
vagy az alapböngészőben nyitja meg. Minden API-kéréshez véletlen munkamenet-token kell,
így más weboldalak nem tudják a helyi szervert használni.
"""
from __future__ import annotations

import json
import mimetypes
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import __version__, local, winapp
from .runner import Runner, discover
from .agent import Agent, build_system_prompt
from .config import APPROVAL_MODES, Config, Provider, load_catalog, save_config

# Nem chat jellegű modellek (kép, videó, hang, embedding, …) szolgáltatónként, névvel együtt.
# Ezekhez külön API-végpont tartozik (nem az OpenAI-kompatibilis chat-úton mennek), ezért csak
# tájékoztatóként jelennek meg a szolgáltató adatlapján.
OTHER_MODELS: dict[str, list[dict[str, str]]] = {
    e["id"]: list(e.get("other_model_list") or []) for e in load_catalog() if e.get("other_model_list")
}
from .llm import LLMError
from .tools import IGNORED_DIRS, TOOLS, ToolBox

WEB_DIR = Path(__file__).with_name("web")
MAX_JSON_BYTES = 1_000_000
MAX_FILE_BYTES = 512_000
APPROVAL_TIMEOUT = 600.0


# ---------------------------------------------------------------------------
# Eseményküldő UI az Agent számára
# ---------------------------------------------------------------------------
class EventUI:
    """Az Agent ui-paramétere: mindent SSE eseményként küld a böngészőnek."""

    def __init__(self, emit):
        self._emit = emit

    def paint(self, text: str, *codes: str) -> str:
        return text

    def bold(self, text: str) -> str:
        return text

    def dim(self, text: str) -> str:
        return text

    def accent(self, text: str) -> str:
        return text

    def say(self, text: str = "") -> None:
        self._emit({"type": "say", "text": text})

    def info(self, text: str) -> None:
        self._emit({"type": "info", "text": text})

    def ok(self, text: str) -> None:
        self._emit({"type": "ok", "text": text})

    def warn(self, text: str) -> None:
        self._emit({"type": "warn", "text": text})

    def err(self, text: str) -> None:
        self._emit({"type": "error", "text": text})

    def status(self, text: str) -> None:
        self._emit({"type": "status", "text": text})

    def clear_status(self) -> None:
        pass

    def stream(self, text: str) -> None:
        if text:
            self._emit({"type": "delta", "text": text})

    def end_stream(self) -> None:
        pass

    def confirm(self, question: str) -> str:
        return "n"


# ---------------------------------------------------------------------------
# Alkalmazás-állapot
# ---------------------------------------------------------------------------
class AppState:
    def __init__(self, cfg: Config, cfg_file: Path, root: Path, mode: str):
        self.cfg = cfg
        self.cfg_file = cfg_file
        self.root = Path(root).resolve()
        self.mode = mode if mode in APPROVAL_MODES else "ask"
        self.preview = None
        self.token = secrets.token_urlsafe(24)
        self.chat_lock = threading.Lock()
        self.emit_fn = None
        self._approve_lock = threading.Lock()
        self._pending: dict[str, dict] = {}

        self.runner = Runner()
        self.refresh_local()

        self.toolbox = ToolBox(self.root, mode=self.mode, approve_fn=self._approve)
        self._apply_image_backend()
        self.agent = Agent(
            self.toolbox, self._chain() or [Provider("offline", "", "")], EventUI(self._emit),
            extra_instructions=cfg.extra_instructions,
        )

    def refresh_local(self):
        local.refresh(self.cfg)
        self.available = []
        for p in self.cfg.providers:
            try:
                endpoint = urllib.parse.urlsplit(p.base_url)
            except ValueError:
                continue
            if endpoint.scheme != "http" or endpoint.hostname not in ("127.0.0.1", "localhost", "::1"):
                continue
            if p.tier and p.tier != "local":
                continue
            if any(tag in p.model.lower() for tag in ("cloud", "remote")) and p.tier != "local":
                continue
            if p.tier == "local":
                p.models = [m for m in p.models if not any(t in m.lower() for t in ("cloud", "embed", "remote"))]
                if not p.models:
                    continue
                if p.model not in p.models:
                    p.model = p.models[0]
            self.available.append(p)
        self.selected_provider = next(iter(self.available), None)
        if hasattr(self, "agent"):
            self.agent.providers = self._chain()
            self._apply_image_backend()

    def _apply_image_backend(self) -> None:
        p = next((x for x in self.available if x.name == self.cfg.image_provider), None)
        ready = p is not None and self.cfg.image_model and (p.has_key() or p.keyless)
        self.toolbox.image_backend = (p, self.cfg.image_model) if ready else None

    def set_instructions(self, text: Any) -> tuple[bool, str]:
        if self.chat_lock.locked():
            return False, "Az agent éppen dolgozik."
        if not isinstance(text, str) or len(text) > 4000:
            return False, "Legfeljebb 4000 karakter lehet."
        self.cfg.extra_instructions = text.strip()
        self.agent.system_message["content"] = build_system_prompt(str(self.root), self.cfg.extra_instructions)
        try:
            save_config(self.cfg, self.cfg_file)
        except OSError as exc:
            return False, f"nem tudtam elmenteni a configot: {exc}"
        return True, ""

    # -- események -----------------------------------------------------------
    def _emit(self, event: dict) -> None:
        fn = self.emit_fn
        if fn is not None:
            try:
                fn(event)
            except Exception:
                pass

    def _approve(self, prompt: str) -> str:
        req_id = secrets.token_hex(4)
        entry = {"event": threading.Event(), "choice": "", "prompt": prompt}
        with self._approve_lock:
            self._pending[req_id] = entry
        self._emit({"type": "approval_request", "id": req_id, "prompt": prompt})
        got = entry["event"].wait(timeout=APPROVAL_TIMEOUT)
        with self._approve_lock:
            self._pending.pop(req_id, None)
        choice = entry["choice"] if got else ""
        return choice if choice in ("y", "n", "a") else "n"

    def resolve_approval(self, req_id: str, choice: str) -> bool:
        if choice not in ("y", "n", "a"):
            return False
        with self._approve_lock:
            entry = self._pending.get(req_id)
            if entry is None:
                return False
            entry["choice"] = choice
            entry["event"].set()
            return True

    def cancel_pending(self) -> None:
        with self._approve_lock:
            for entry in self._pending.values():
                entry["choice"] = "n"
                entry["event"].set()

    # -- szolgáltatók ---------------------------------------------------------
    def _chain(self) -> list[Provider]:
        sel = self.selected_provider
        if sel is None:
            return []
        return [sel]

    def key_source(self, p: Provider) -> str:
        if p.api_key:
            return "config"
        if p.api_key_env and os.environ.get(p.api_key_env):
            return "env"
        if p.keyless:
            return "keyless"
        return ""

    def provider_info(self, p: Provider) -> dict:
        src = self.key_source(p)
        return {
            "id": p.name,
            "label": p.display(),
            "base_url": p.base_url,
            "models": list(p.models),
            "default_model": p.model,
            "other_models": OTHER_MODELS.get(p.name, []),
            "keyless": p.keyless,
            "has_key": bool(src),
            "key_source": src,
            "key_url": p.key_url,
            "tier": p.tier,
            "note": p.note,
            "env": p.api_key_env,
        }

    def snapshot(self) -> dict:
        sel = self.selected_provider
        non_usable = [
            {"id": e["id"], "label": e["label"], "tier": e["tier"], "base_url": e.get("base_url") or "", "key_url": e.get("key_url") or "", "notes": e.get("notes") or ""}
            for e in load_catalog()
            if not e.get("usable")
        ]
        return {
            "version": __version__,
            "root": str(self.root),
            "mode": self.mode,
            "instructions": self.cfg.extra_instructions,
            "busy": self.chat_lock.locked(),
            "selected": {"provider": sel.name if sel else "", "model": sel.model if sel else ""},
            "providers": [self.provider_info(p) for p in self.available],
            "non_usable": non_usable,
            "tools": [{"name": t.name, "mutating": t.mutating, "description": t.description} for t in TOOLS],
        }

    def set_selection(self, provider_id: str, model: Any = None) -> tuple[bool, str]:
        p = next((x for x in self.available if x.name == provider_id and x.base_url), None)
        if p is None:
            return False, "ismeretlen szolgáltató"
        if isinstance(model, str) and model.strip():
            if (p.tier == "local" and model.strip() not in p.models) or any(
                tag in model.lower() for tag in ("cloud", "remote")
            ):
                return False, "Válassz helyben elérhető modellt."
            p.model = model.strip()
        self.selected_provider = p
        self.agent.providers = self._chain()
        return True, ""

    def set_key(self, provider_id: str, key: Any) -> tuple[bool, str]:
        p = next((x for x in self.available if x.name == provider_id and x.base_url), None)
        if p is None:
            return False, "ismeretlen szolgáltató"
        p.api_key = key.strip() if isinstance(key, str) else ""
        self._apply_image_backend()
        try:
            save_config(self.cfg, self.cfg_file)
        except OSError as exc:
            return False, f"nem tudtam elmenteni a configot: {exc}"
        return True, ""

    def set_mode(self, mode: Any) -> bool:
        if mode not in APPROVAL_MODES:
            return False
        self.mode = mode
        self.toolbox.mode = mode
        return True

    # -- munkakönyvtár --------------------------------------------------------
    def set_root(self, path: Any) -> tuple[bool, str]:
        """Munkakönyvtár váltása futás közben (a felületről). A választást megjegyzi a configba."""
        if self.chat_lock.locked():
            return False, "Az agent éppen dolgozik – várd meg, míg befejezi, vagy nyomj az „Új beszélgetés” gombra."
        if not isinstance(path, str) or not path.strip():
            return False, "Adj meg egy mappa útvonalat."
        raw = os.path.expandvars(path.strip().strip('"').strip("'"))
        try:
            target = Path(raw).expanduser().resolve()
        except (OSError, RuntimeError):
            return False, "Érvénytelen útvonal."
        if not target.is_dir():
            return False, f"A mappa nem létezik: {target}"
        with self.runner.lock:
            self.runner.stop()
            self.runner.process = None
            self.runner.output = self.runner.entry = ""
            self.preview = None
            self.root = target
        self.toolbox.root = target
        # az agent rendszerüzenete (a beszélgetés első eleme) is az új mappát írja le
        self.agent.system_message["content"] = build_system_prompt(str(target), self.cfg.extra_instructions)
        self.cfg.last_root = str(target)
        try:
            save_config(self.cfg, self.cfg_file)
        except OSError:
            pass  # a váltás akkor is él, csak a következő indításkor nem emlékszik rá
        return True, ""

    def pick_folder(self) -> dict:
        """Mappaválasztó ablak megnyitása a felületről; a kiválasztott mappát azonnal be is állítja."""
        if self.chat_lock.locked():
            return {"ok": False, "error": "Az agent éppen dolgozik – várd meg, míg befejezi."}
        try:
            opened, chosen = winapp.pick_folder(str(self.root))
        except Exception as exc:
            return {"ok": False, "error": f"Nem sikerült megnyitni a mappaválasztót: {exc}"}
        if not opened:
            return {
                "ok": False,
                "error": "Nem sikerült mappaválasztó ablakot nyitni ezen a gépen. Írd be kézzel a mappa útvonalát, vagy indítsd a MiniCode-ot a --root <mappa> kapcsolóval.",
            }
        if not chosen:
            return {"ok": False, "cancelled": True}
        ok, err = self.set_root(chosen)
        if not ok:
            return {"ok": False, "error": err}
        return {"ok": True, **self.snapshot()}

    # -- fájlok ---------------------------------------------------------------
    def _safe_path(self, rel: str) -> Path | None:
        try:
            p = Path(rel)
            target = p.resolve() if p.is_absolute() else (self.root / p).resolve()
            target.relative_to(self.root)
        except (ValueError, OSError, RuntimeError):
            return None
        return target

    def preview_info(self, rel: str) -> dict:
        root = self.root
        entry = self._safe_path(rel)
        if not entry or not entry.is_file() or entry.suffix.lower() not in (".html", ".htm"):
            return {"error": "Válassz egy létező HTML-fájlt."}
        entry.relative_to(root)
        active = self.preview
        if not active or active[:2] != (root, entry):
            active = (root, entry, secrets.token_urlsafe(24), {})
            self.preview = active
        changed = False
        for file, stamp in active[3].copy().items():
            try:
                current = file.stat().st_mtime_ns
            except OSError:
                current = None
            if current != stamp:
                changed = True
                active[3].clear()
                break
        return {"changed": changed, "url": "/preview/" + active[2] + "/" + urllib.parse.quote(entry.name)}

    def rel_of(self, path: Path) -> str:
        try:
            rel = path.relative_to(self.root)
        except ValueError:
            return str(path)
        return rel.as_posix() or "."

    def list_dir(self, rel: str) -> dict:
        base = self._safe_path(rel or "")
        if base is None:
            return {"error": "Érvénytelen útvonal."}
        if not base.is_dir():
            return {"error": "Nincs ilyen mappa."}
        entries = []
        try:
            children = sorted(base.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower()))
        except OSError as exc:
            return {"error": f"Nem tudom olvasni a mappát: {exc}"}
        for child in children:
            if child.name in IGNORED_DIRS or child.name.startswith("."):
                continue
            if len(entries) >= 400:
                break
            try:
                is_dir = child.is_dir()
                size = 0 if is_dir else child.stat().st_size
            except OSError:
                continue
            entries.append({"name": child.name, "path": self.rel_of(child), "dir": is_dir, "size": size})
        return {"path": self.rel_of(base), "entries": entries}

    def read_file(self, rel: str) -> dict:
        target = self._safe_path(rel)
        if target is None:
            return {"error": "Érvénytelen útvonal."}
        if not target.is_file():
            return {"error": "Nincs ilyen fájl."}
        try:
            size = target.stat().st_size
            with open(target, "rb") as fh:
                raw = fh.read(MAX_FILE_BYTES)
        except OSError as exc:
            return {"error": f"Nem tudom olvasni: {exc}"}
        if b"\x00" in raw[:2048]:
            return {"error": "Bináris fájl, nem jeleníthető meg szövegként.", "path": self.rel_of(target)}
        return {
            "path": self.rel_of(target),
            "content": raw.decode("utf-8", "replace"),
            "size": size,
            "truncated": size > MAX_FILE_BYTES,
        }

    # -- egy kör --------------------------------------------------------------
    def run_turn(self, user_text: str) -> None:
        sel = self.selected_provider
        if sel is None:
            self._emit({"type": "error", "text": "Indíts helyi modellt, majd keress újra."})
            self._emit({"type": "done"})
            return
        if not (sel.has_key() or sel.keyless):
            name = sel.display() if sel else "?"
            self._emit({
                "type": "error",
                "text": f"A(z) {name} szolgáltatónak nincs API-kulcsa. Nyisd meg a Beállításokat, és add meg a kulcsot – vagy válassz egy kulcs nélkül használható szolgáltatót.",
            })
            self._emit({"type": "done"})
            return
        self.agent.providers = self._chain()
        self.toolbox.mode = self.mode
        try:
            final = self.agent.run_turn(user_text)
            self._emit({"type": "done", "final": final, "provider": sel.display(), "model": sel.model})
        except LLMError as exc:
            self._emit({"type": "error", "text": f"Nem sikerült választ kapni: {exc}"})
            self._emit({"type": "done"})
        except Exception as exc:  # az app maradjon életben
            self._emit({"type": "error", "text": f"Váratlan hiba: {type(exc).__name__}: {exc}"})
            self._emit({"type": "done"})


# ---------------------------------------------------------------------------
# HTTP kiszolgáló
# ---------------------------------------------------------------------------
class MiniCodeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_close(self):
        try:
            self.state.runner.stop()
        finally:
            super().server_close()

    def __init__(self, addr, state: AppState):
        self.state = state
        super().__init__(addr, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "MiniCode"
    protocol_version = "HTTP/1.1"

    @property
    def state(self) -> AppState:
        return self.server.state  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    # -- segédek --------------------------------------------------------------
    def _authorized(self) -> bool:
        token = self.headers.get("X-MC-Token", "")
        return bool(token) and secrets.compare_digest(token, self.state.token)

    def _send_json(self, obj: Any, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # Minden JSON-válasz után zárjuk a kapcsolatot: így egy félbehagyott vagy hibás kérés
        # olvasatlan törzse nem keveredhet bele a következő kérésbe ugyanazon a kapcsolaton.
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0 or length > MAX_JSON_BYTES:
            return None
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _unauthorized(self) -> None:
        self._send_json({"error": "Érvénytelen vagy hiányzó munkamenet-token. Nyisd meg újra a MiniCode ablakát."}, 401)

    def _serve_static(self, name: str) -> None:
        path = (WEB_DIR / name).resolve()
        if path.parent != WEB_DIR.resolve() or not path.is_file():
            self._send_json({"error": "not found"}, 404)
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if path.suffix in (".html", ".css", ".js"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    # -- GET ------------------------------------------------------------------
    def _preview_asset(self, path: str) -> None:
        active = self.state.preview
        key, _, name = path.removeprefix("/preview/").partition("/")
        if not active or active[0] != self.state.root or key != active[2]:
            self.send_error(404)
            return
        base = active[1].parent
        try:
            name = urllib.parse.unquote(name)
            if any(c in name for c in ("\\", ":", "\x00")) or any(
                not part or part.startswith(".") for part in name.split("/")
            ):
                raise ValueError
            asset = (base / name).resolve(strict=True)
            rel = asset.relative_to(base)
            if any(part.startswith(".") for part in rel.parts) or not asset.is_file():
                raise ValueError
            ext = asset.suffix.lower()
            if ext not in (
                ".html .htm .js .mjs .css .json .wasm .png .jpg .jpeg .webp .gif .svg "
                ".ico .avif .woff .woff2 .ttf .otf .wav .ogg .mp3 .mp4 .webm .glb .gltf .bin"
            ).split() or asset.name.lower() == "config.json":
                raise ValueError
            stream = asset.open("rb")
        except (ValueError, RuntimeError, OSError):
            self.send_error(404)
            return
        with stream:
            active[3][asset] = os.fstat(stream.fileno()).st_mtime_ns
            mime = {".js": "text/javascript", ".mjs": "text/javascript",
                    ".css": "text/css", ".wasm": "application/wasm"}.get(ext)
            self.send_response(200)
            self.send_header("Content-Type", mime or mimetypes.guess_type(name)[0] or "application/octet-stream")
            self.send_header("Content-Length", str(os.fstat(stream.fileno()).st_size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Access-Control-Allow-Origin", "null")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "sandbox allow-scripts; default-src 'self' data: blob:; "
                             "script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; "
                             "style-src 'self' 'unsafe-inline'; object-src 'none'; "
                             "frame-src 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            shutil.copyfileobj(stream, self.wfile)

    def do_GET(self) -> None:  # noqa: N802
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        if path.startswith("/preview/"):
            self._preview_asset(path)
            return
        if path in ("/", "/index.html"):
            self._serve_static("index.html")
            return
        if path in ("/app.css", "/app.js"):
            self._serve_static(path.lstrip("/"))
            return
        if path.startswith("/api/"):
            if not self._authorized():
                self._unauthorized()
                return
            query = urllib.parse.parse_qs(url.query)
            try:
                if path == "/api/state":
                    self._send_json(self.state.snapshot())
                elif path == "/api/projects":
                    self._send_json(discover(self.state.root, (query.get("path") or ["."])[0]))
                elif path == "/api/run":
                    self._send_json(self.state.runner.status())
                elif path == "/api/preview":
                    self._send_json(self.state.preview_info((query.get("path") or [""])[0]))
                elif path == "/api/files":
                    self._send_json(self.state.list_dir((query.get("path") or [""])[0]))
                elif path == "/api/file":
                    self._send_json(self.state.read_file((query.get("path") or [""])[0]))
                else:
                    self._send_json({"error": "not found"}, 404)
            except Exception as exc:  # ne szálljon el a szerver
                self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)
            return
        self._send_json({"error": "not found"}, 404)

    # -- POST -----------------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        url = urllib.parse.urlsplit(self.path)
        path = url.path
        if not path.startswith("/api/"):
            self._send_json({"error": "not found"}, 404)
            return
        if not self._authorized():
            self._unauthorized()
            return
        st = self.state
        if path == "/api/chat":
            self._handle_chat()
            return
        data = self._read_json()
        if data is None:
            self._send_json({"error": "hibás kérés (JSON kellett)"}, 400)
            return
        try:
            if path == "/api/local":
                if st.chat_lock.locked():
                    self._send_json({"error": "Várd meg a válasz végét."}, 409)
                    return
                st.refresh_local()
                self._send_json(st.snapshot())
            elif path == "/api/run":
                action = data.get("action")
                if action == "stop":
                    self._send_json(st.runner.stop())
                elif action in ("dock", "resize", "detach"):
                    with st.runner.lock:
                        dock = st.runner.dock
                        try:
                            if action == "detach":
                                dock.detach()
                            elif action == "dock":
                                dock.attach(st.runner.process, winapp.native_handle(), data.get("bounds", []))
                            else:
                                dock.move(winapp.native_handle(), data.get("bounds", []))
                        except (ValueError, TypeError, OSError) as exc:
                            self._send_json({"error": str(exc)}, 400)
                            return
                        self._send_json(st.runner.status())
                elif action == "input":
                    st.runner.send(str(data.get("line", "")))
                    self._send_json({"ok": True})
                elif action == "start":
                    with st.runner.lock:
                        if data.get("root") != str(st.root) or st.mode == "readonly":
                            self._send_json({"error": "Ellenőrizd a mappát és a csak olvasás módot."}, 409)
                            return
                        try:
                            result = st.runner.start(st.root, str(data.get("dir", ".")), data.get("item"))
                        except (OSError, ValueError) as exc:
                            self._send_json({"error": str(exc)}, 400)
                            return
                    self._send_json(result)
                else:
                    self._send_json({"error": "Ismeretlen művelet."}, 400)
            elif path == "/api/select":
                if not st.available and not data.get("provider"):
                    st.set_mode(data.get("mode"))
                    self._send_json(st.snapshot())
                    return
                ok, err = st.set_selection(str(data.get("provider") or ""), data.get("model"))
                if "mode" in data:
                    st.set_mode(data.get("mode"))
                self._send_json({"ok": ok, "error": err, **st.snapshot()}, 200 if ok else 400)
            elif path == "/api/key":
                ok, err = st.set_key(str(data.get("provider") or ""), data.get("key") or "")
                self._send_json({"ok": ok, "error": err, **st.snapshot()}, 200 if ok else 400)
            elif path == "/api/instructions":
                ok, err = st.set_instructions(data.get("text"))
                self._send_json({"ok": ok, "error": err, **st.snapshot()}, 200 if ok else 400)
            elif path == "/api/root":
                ok, err = st.set_root(data.get("path"))
                self._send_json({"ok": ok, "error": err, **st.snapshot()}, 200 if ok else 400)
            elif path == "/api/pick-folder":
                self._send_json(st.pick_folder())
            elif path == "/api/approve":
                done = st.resolve_approval(str(data.get("id") or ""), str(data.get("choice") or ""))
                self._send_json({"ok": done})
            elif path == "/api/reset":
                if st.chat_lock.locked():
                    self._send_json({"ok": False, "error": "Az agent éppen dolgozik."}, 409)
                else:
                    st.agent.reset()
                    st.cancel_pending()
                    self._send_json({"ok": True})
            elif path == "/api/ping":
                self._send_json({"ok": True})
            else:
                self._send_json({"error": "not found"}, 404)
        except Exception as exc:
            self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    # -- SSE chat -------------------------------------------------------------
    def _handle_chat(self) -> None:
        data = self._read_json()
        message = (data or {}).get("message")
        if not isinstance(message, str) or not message.strip():
            self._send_json({"error": "Üres üzenet."}, 400)
            return
        st = self.state
        if not st.chat_lock.acquire(blocking=False):
            self._send_json({"error": "Az agent éppen dolgozik. Várd meg az előző választ."}, 409)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            events: queue.Queue = queue.Queue()
            st.emit_fn = events.put
            worker = threading.Thread(target=st.run_turn, args=(message.strip(),), daemon=True)
            worker.start()
            try:
                while True:
                    try:
                        event = events.get(timeout=0.2)
                    except queue.Empty:
                        if not worker.is_alive() and events.empty():
                            break
                        continue
                    chunk = "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
                    self.wfile.write(chunk.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                st.emit_fn = None
                st.cancel_pending()
                worker.join(timeout=10)
        finally:
            st.chat_lock.release()


# ---------------------------------------------------------------------------
# Indítás
# ---------------------------------------------------------------------------
def find_app_browser() -> str | None:
    """Chrome vagy Edge keresése app-ablakhoz (--app mód)."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
            candidates.append(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    elif sys.platform == "darwin":
        candidates += [
            Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
        ]
    else:
        for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable"):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def open_app_window(url: str) -> str:
    """Megnyitja az app-ablakot; visszaadja, milyen módon sikerült."""
    browser = find_app_browser()
    if browser:
        try:
            subprocess.Popen(
                [browser, f"--app={url}", "--window-size=1320,880"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return f"app-ablak ({Path(browser).name})"
        except OSError:
            pass
    try:
        webbrowser.open(url)
        return "böngésző"
    except Exception:
        return "semmi (nyisd meg kézzel a fenti címet)"


def run_app(
    cfg: Config,
    root: Path,
    mode: str = "ask",
    port: int = 0,
    open_window: bool = True,
    cfg_file: Path | None = None,
    native_window: bool = True,
) -> int:
    """Asztali app indítása.

    Ablak típusa (ha open_window):
      1. natív Windows ablak (pywebview + WebView2) – ez kell a MiniCode.exe-hez,
      2. ha az nem indult el: Edge/Chrome app-ablak, végül az alapböngésző.
    open_window=False: csak a helyi szerver fut (a cím kiírva a konzolra).
    """
    from .config import config_path

    root = Path(root).resolve()
    if not root.is_dir():
        winapp.show_error(f"A munkakönyvtár nem létezik: {root}")
        return 2
    if not WEB_DIR.is_dir():
        winapp.show_error(f"Hiányzik a felület mappája: {WEB_DIR}")
        return 2
    state = AppState(cfg, Path(cfg_file) if cfg_file else config_path(), root, mode)
    try:
        server = MiniCodeServer(("127.0.0.1", int(port or 0)), state)
    except OSError as exc:
        winapp.show_error(f"Nem tudom elindítani a helyi szervert a {port} porton: {exc}")
        return 2

    def _endpoints(srv: MiniCodeServer) -> tuple[str, str, int]:
        p = srv.server_address[1]
        b = f"http://127.0.0.1:{p}"
        return b, f"{b}/?t={state.token}", p

    base, url, actual_port = _endpoints(server)
    print(f"MiniCode {__version__} asztali app", flush=True)
    print(f"  Munkakönyvtár: {root}", flush=True)
    if state.selected_provider:
        print(f"  Szolgáltató:   {state.selected_provider.display()} ({state.selected_provider.model})", flush=True)
    print(f"  Felület:       {base}/  (a tokent a megnyíló ablak tartalmazza)", flush=True)
    print("  Leállítás: az ablak bezárása (vagy Ctrl+C a terminálban)", flush=True)

    # 1) Natív Windows ablak (WebView2) – a MiniCode.exe és a pywebview-val telepített gépek útja.
    if open_window and native_window and winapp.available():
        print("  Ablak:         natív Windows ablak (WebView2)", flush=True)
        worker = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.25}, name="minicode-server", daemon=True
        )
        worker.start()
        ok = winapp.run_native(url)
        state.cancel_pending()
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass
        if ok:
            return 0
        # Ha a natív ablak nem indult el (pl. nincs WebView2 futtatókörnyezet), jön a böngészős app-ablak.
        print("  A natív ablak nem indult el – próba az Edge/Chrome app-ablakkal.", flush=True)
        server = None
        for retry_port in (actual_port, 0):
            try:
                server = MiniCodeServer(("127.0.0.1", retry_port), state)
                break
            except OSError:
                continue
        if server is None:
            winapp.show_error("Nem tudom újraindítani a helyi szervert a böngészős ablakhoz.")
            return 2
        base, url, actual_port = _endpoints(server)

    # 2) Edge/Chrome app-ablak (vagy csak a cím kiírása --no-browser esetén).
    if open_window:
        how = open_app_window(url)
        print(f"  Ablak:         {how}", flush=True)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("\nViszlát!", flush=True)
    finally:
        state.cancel_pending()
        server.server_close()
    return 0
