"""Belépési pont a Windows .exe-hez (PyInstaller).

Dupla klikk / argumentum nélküli indítás: az asztali app nyílik meg natív ablakban, a
`%USERPROFILE%\\MiniCode-workspace` munkakönyvtárral (ha még nincs, létrejön).
Argumentumokkal ugyanúgy működik, mint a `python -m minicode`:

    MiniCode.exe --app --root D:\\projektek\\sajatom
    MiniCode.exe --app --port 8787 --browser-window
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _fix_streams() -> None:
    """Ablakos (console nélküli) exe-nél a stdout/stderr None lehet – ne dobjon hibát a print."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            try:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            except OSError:
                pass
    os.environ.setdefault("MINICODE_MSGBOX", "1")


def default_workspace() -> Path:
    """A munkakönyvtár argumentum nélküli indításkor: MINICODE_WORKSPACE, különben a legutóbb
    választott mappa (a config `last_root` mezője), végül a `%USERPROFILE%\\MiniCode-workspace`."""
    override = os.environ.get("MINICODE_WORKSPACE", "").strip()
    if override:
        return Path(override).expanduser()
    try:
        from minicode.config import load_config

        cfg, _ = load_config()
        last = (getattr(cfg, "last_root", "") or "").strip()
        if last:
            candidate = Path(last).expanduser()
            if candidate.is_dir():
                # feloldva (a rövid 8.3-as útvonalakat, pl. RUNNER~1, is hosszúra bontja – így ugyanaz
                # az útvonal lesz, mint amit a set_root mentett)
                return candidate.resolve()
    except Exception:
        pass
    return Path.home() / "MiniCode-workspace"


def build_args(argv: list[str]) -> list[str]:
    if argv:
        return argv
    work = default_workspace()
    try:
        work.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return ["--app", "--root", str(work)]


def main(argv: list[str] | None = None) -> int:
    _fix_streams()
    args = build_args(list(sys.argv[1:] if argv is None else argv))
    from minicode.cli import main as cli_main

    return cli_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
