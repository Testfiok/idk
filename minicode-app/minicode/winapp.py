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

import base64
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ICON_PATH = Path(__file__).with_name("web") / "icon.ico"
TITLE = "MiniCode"
BACKGROUND = "#14110f"
WINDOW_SIZE = (1280, 840)
MIN_SIZE = (940, 600)
PICK_TITLE = "Válaszd ki a munkakönyvtárat, ahol a MiniCode dolgozzon"

# A futó natív ablak (a run_native állítja be) – a mappaválasztó dialógushoz kell.
_window = None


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

    global _window
    try:
        _window = webview.create_window(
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
    finally:
        _window = None
    return True


# ---------------------------------------------------------------------------
# Mappaválasztó dialógus
# ---------------------------------------------------------------------------
def _ps_folder_script() -> str:
    """PowerShell-szkript: modern mappaválasztó (FolderBrowserDialog), a kiválasztott útvonalat fájlba írja."""
    return (
        "$ErrorActionPreference = 'Stop'\n"
        "Add-Type -AssemblyName System.Windows.Forms\n"
        "$owner = New-Object System.Windows.Forms.Form\n"
        "$owner.TopMost = $true; $owner.ShowInTaskbar = $false; $owner.FormBorderStyle = 'None'\n"
        "$owner.Opacity = 0; $owner.Size = New-Object System.Drawing.Size(1, 1)\n"
        "$owner.StartPosition = 'Manual'; $owner.Location = New-Object System.Drawing.Point(-2000, -2000)\n"
        "$owner.Show()\n"
        "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog\n"
        "$dlg.Description = $env:MINICODE_PICK_TITLE\n"
        "$dlg.ShowNewFolderButton = $true\n"
        "$init = $env:MINICODE_PICK_INITIAL\n"
        "if ($init -and (Test-Path -LiteralPath $init -PathType Container)) { $dlg.SelectedPath = $init }\n"
        "if ($dlg.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) {\n"
        "  [IO.File]::WriteAllText($env:MINICODE_PICK_OUT, $dlg.SelectedPath, (New-Object System.Text.UTF8Encoding($false)))\n"
        "}\n"
        "$owner.Dispose()\n"
    )


def powershell_pick_folder(initial_dir: str = "") -> tuple[bool, str | None]:
    """Mappaválasztó a Windows beépített PowerShelljével (böngészős app-ablakhoz és tartalékként).

    Visszaad: (sikerült-e megnyitni, kiválasztott útvonal vagy None ha megszakította).
    """
    if sys.platform != "win32":
        return False, None
    out = Path(tempfile.gettempdir()) / f"minicode-pick-{secrets.token_hex(6)}.txt"
    env = dict(os.environ)
    env["MINICODE_PICK_INITIAL"] = str(initial_dir or "")
    env["MINICODE_PICK_OUT"] = str(out)
    env["MINICODE_PICK_TITLE"] = PICK_TITLE
    encoded = base64.b64encode(_ps_folder_script().encode("utf-16-le")).decode("ascii")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            env=env,
            creationflags=flags,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=1800,
        )
    except (OSError, subprocess.SubprocessError):
        out.unlink(missing_ok=True)
        return False, None
    try:
        if result.returncode != 0:
            return False, None
        chosen = out.read_text(encoding="utf-8", errors="replace").strip() if out.is_file() else ""
        return True, (chosen or None)
    except OSError:
        return False, None
    finally:
        out.unlink(missing_ok=True)


def _tk_pick_folder(initial_dir: str = "") -> tuple[bool, str | None]:
    """Tartalék mappaválasztó tkinterrel (nem Windows-on, illetve ha elérhető)."""
    try:
        import tkinter
        from tkinter import filedialog
    except Exception:
        return False, None
    try:
        root = tkinter.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.askdirectory(initialdir=str(initial_dir or "") or None, title=PICK_TITLE)
        root.destroy()
        return True, (str(path) if path else None)
    except Exception:
        return False, None


def pick_folder(initial_dir: str = "") -> tuple[bool, str | None]:
    """Natív mappaválasztó ablak megnyitása.

    Sorrend: a futó natív ablak (pywebview) saját dialógusa → PowerShell (Windows) → tkinter.
    Visszaad: (sikerült-e megnyitni, a kiválasztott mappa vagy None, ha a felhasználó megszakította).
    """
    win = _window
    if win is not None:
        try:
            import webview

            kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or getattr(webview, "FOLDER_DIALOG", None)
            result = win.create_file_dialog(kind, directory=str(initial_dir or ""))
            if isinstance(result, (list, tuple)):
                result = result[0] if result else None
            return True, (str(result) if result else None)
        except Exception:
            pass
    if sys.platform == "win32":
        ok, path = powershell_pick_folder(initial_dir)
        if ok:
            return True, path
    return _tk_pick_folder(initial_dir)


def native_handle() -> int:
    form = getattr(_window, "native", None)
    if form is None or not form.IsHandleCreated:
        return 0
    return form.Handle.ToInt64()
