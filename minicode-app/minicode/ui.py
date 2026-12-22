"""Terminalos megjelenites: szinek, streamelt szoveg, engedelykeres."""
from __future__ import annotations

import os
import sys


def _enable_vt() -> None:
    """Windows konzolon bekapcsolja az ANSI szinkodokat."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


def ensure_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


class UI:
    def __init__(self, color: bool | None = None):
        if color is None:
            color = (
                sys.stdout.isatty()
                and not os.environ.get("NO_COLOR")
                and os.environ.get("TERM") != "dumb"
            )
        if color:
            _enable_vt()
        self.color = bool(color)
        self._streamed = False
        self._status_on = False

    # -- szinek ---------------------------------------------------------
    def paint(self, text: str, *codes: str) -> str:
        if not self.color or not codes:
            return text
        return "\x1b[" + ";".join(codes) + "m" + text + "\x1b[0m"

    def bold(self, text: str) -> str:
        return self.paint(text, "1")

    def dim(self, text: str) -> str:
        return self.paint(text, "2")

    def accent(self, text: str) -> str:
        return self.paint(text, "36")

    # -- uzenetek -------------------------------------------------------
    def say(self, text: str = "") -> None:
        self.clear_status()
        print(self.paint("  " + text, "2") if text else "")

    def info(self, text: str) -> None:
        self.clear_status()
        print(self.paint("• ", "36") + text)

    def ok(self, text: str) -> None:
        self.clear_status()
        print(self.paint("✓ ", "32") + text)

    def warn(self, text: str) -> None:
        self.clear_status()
        print(self.paint("! ", "33") + text)

    def err(self, text: str) -> None:
        self.clear_status()
        print(self.paint("✗ ", "31") + text, file=sys.stderr)

    # -- allapotsor -----------------------------------------------------
    def status(self, text: str) -> None:
        """Egy soros, felulirt allapotszoveg (csak interaktiv terminalon)."""
        if not self.color:
            return
        sys.stdout.write("\r\x1b[2K" + self.paint(text, "2"))
        sys.stdout.flush()
        self._status_on = True

    def clear_status(self) -> None:
        if self._status_on:
            sys.stdout.write("\r\x1b[2K")
            sys.stdout.flush()
            self._status_on = False

    # -- streamelt valasz -----------------------------------------------
    def stream(self, text: str) -> None:
        if not text:
            return
        if self._status_on:
            self.clear_status()
        if not self._streamed:
            sys.stdout.write("\n")
            self._streamed = True
        sys.stdout.write(text)
        sys.stdout.flush()

    def end_stream(self) -> None:
        if self._streamed:
            sys.stdout.write("\n\n")
            sys.stdout.flush()
            self._streamed = False

    # -- bemenet ---------------------------------------------------------
    def prompt(self, text: str) -> str:
        self.clear_status()
        return input("\n" + self.paint(text, "1", "36") + " ")

    def confirm(self, question: str) -> str:
        """Visszateres: 'y' (igen), 'n' (nem), 'a' (mindig engedelyezem ezt a fajtat)."""
        while True:
            try:
                answer = input(self.paint("  " + question + " [i/N/m] ", "33"))
            except EOFError:
                return "n"
            answer = answer.strip().lower()
            if answer in ("i", "y", "igen"):
                return "y"
            if answer in ("m", "a", "mindig"):
                return "a"
            if answer in ("", "n", "nem", "no"):
                return "n"
            print("  Válasz: i (igen), N (nem) vagy m (mindig).")
