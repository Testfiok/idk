# -*- mode: python ; coding: utf-8 -*-
# PyInstaller-leírás a MiniCode.exe-hez (Windows asztali app, egy fájl, natív WebView2 ablak).
#
# Fordítás a minicode-app mappából:
#   python -m pip install pyinstaller pywebview
#   pyinstaller MiniCode.spec --noconfirm
# Az eredmény: dist/MiniCode.exe (nem kell hozzá Python a gépre, ahol fut).
from pathlib import Path

APP = Path(SPECPATH).resolve()
WEB = APP / "minicode" / "web"

DATAS = [
    (str(APP / "minicode" / "catalog.json"), "minicode"),
    (str(WEB / "index.html"), "minicode/web"),
    (str(WEB / "app.css"), "minicode/web"),
    (str(WEB / "app.js"), "minicode/web"),
    (str(WEB / "icon.ico"), "minicode/web"),
]

a = Analysis(
    [str(APP / "minicode_app.py")],
    pathex=[str(APP)],
    binaries=[],
    datas=DATAS,
    hiddenimports=[
        "webview.platforms.edgechromium",
        "webview.platforms.winforms",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "pydoc", "doctest", "lib2to3"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="MiniCode",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(WEB / "icon.ico"),
)
