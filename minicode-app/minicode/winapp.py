"""Natív Windows ablak a MiniCode asztali apphoz (pywebview + Edge WebView2).

A `MiniCode.exe` (PyInstaller) ezt használja: a helyi szerver egy háttérszálon fut, a felületet
pedig egy saját natív ablakban (beágyazott Edge WebView2) jeleníti meg – nincs külön böngészőablak,
nincs konzol, nem kell Python a gépre.

Ha a pywebview nincs telepítve (pl. forrásból: `python -m minicode --app`), a `desktop.run_app`
a régi módon, Edge/Chrome app-ablakkal indul.

Környezeti változók:
  MINICODE_WINDOW=browser           a natív ablak kihagyása (Edge/Chrome app-ablak)
  MINICODE_WEBVIEW_DEBUG_PORT=PORT  a WebView2 távoli hibakeresése (CDP) a tesztekhez
  MINICODE_MSGBOX=1                 hibaüzenet natív MessageBoxban is (ablakos .exe)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ICON_PATH = Path(__file__).with_name("web") / "icon.ico"
TITLE = "MiniCode"
BACKGROUND = "#14110f"
WINDOW_SIZE = (1280, 840)
MIN_SIZE = (940, 600)


def available() -> bool:
    """Használható-e a natív ablak ezen a gépen (Windows + pywebview telepítve)?"""
    if sys.platform != "win32":
        return False
    if os.environ.get("MINICODE_WINDOW", "").strip().lower() in ("browser", "0", "off", "false", "no"):
        return False
    try:
        import webview  # noqa: F401
    except Exception:
        return False
    return True


def show_error(message: str) -> None:
    """Hibaüzenet: konzolba (ha van) és ablakos .exe-nél natív MessageBoxba is."""
    stream = sys.stderr
    if stream is not None:
        try:
            print(f"MiniCode hiba: {message}", file=stream, flush=True)
        except Exception:
            pass
    if sys.platform == "win32" and (stream is None or os.environ.get("MINICODE_MSGBOX") == "1"):
        try:
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)
        except Exception:
            pass


def run_native(url: str) -> bool:
    """Megnyitja a natív ablakot a helyi felülettel. Addig tér vissza, amíg az ablak nyitva van.

    True: az ablak rendben lefutott (bezáráskor); False: a natív ablak nem indult el.
    """
    try:
        import webview
    except Exception as exc:  # nincs pywebview
        show_error(f"A natív ablakhoz szükséges pywebview nem érhető el: {exc}")
        return False

    debug_port = os.environ.get("MINICODE_WEBVIEW_DEBUG_PORT", "").strip()
    if debug_port.isdigit():
        try:
            webview.settings["REMOTE_DEBUGGING_PORT"] = int(debug_port)
        except Exception:
            pass
    try:
        # a külső linkek (pl. kulcs-oldalak) az alapböngészőben nyíljanak meg
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    except Exception:
        pass

    try:
        webview.create_window(
            TITLE,
            url,
            width=WINDOW_SIZE[0],
            height=WINDOW_SIZE[1],
            min_size=MIN_SIZE,
            background_color=BACKGROUND,
            text_select=True,
            zoomable=False,
            confirm_close=False,
        )
        kwargs: dict = {"private_mode": True}
        if ICON_PATH.is_file():
            kwargs["icon"] = str(ICON_PATH)
        webview.start(**kwargs)
    except Exception as exc:
        show_error(f"A natív ablak nem indult el ({type(exc).__name__}: {exc}).")
        return False
    return True
