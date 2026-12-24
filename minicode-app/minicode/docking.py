"""Opt-in Windows hosting for a window owned by the launched process tree."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import os

if os.name == "nt":
    user = c.WinDLL("user32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    user.SetParent.argtypes = [w.HWND, w.HWND]
    user.SetParent.restype = w.HWND
    user.GetParent.restype = w.HWND
    kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
    kernel.CloseHandle.argtypes = [w.HANDLE]


class ProcessEntry(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
        ("heap", c.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
        ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
        ("name", w.WCHAR * 260),
    ]


def descendants(pid):
    ids = {pid}
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if handle == c.c_void_p(-1).value:
        return ids
    try:
        entry = ProcessEntry()
        entry.size = c.sizeof(entry)
        children = {}
        more = kernel.Process32FirstW(w.HANDLE(handle), c.byref(entry))
        while more:
            children.setdefault(entry.parent, []).append(entry.pid)
            more = kernel.Process32NextW(w.HANDLE(handle), c.byref(entry))
        stack = [pid]
        while stack:
            for child in children.get(stack.pop(), []):
                if child not in ids:
                    ids.add(child)
                    stack.append(child)
    finally:
        kernel.CloseHandle(handle)
    return ids


def owner(hwnd):
    pid = w.DWORD()
    user.GetWindowThreadProcessId(hwnd, c.byref(pid))
    return pid.value


def find_window(pid):
    ids = descendants(pid)
    matches = []

    @c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def visit(hwnd, _):
        if user.IsWindowVisible(hwnd) and owner(hwnd) in ids and not user.GetWindow(hwnd, 4):
            rect = w.RECT()
            user.GetWindowRect(hwnd, c.byref(rect))
            matches.append(((rect.right - rect.left) * (rect.bottom - rect.top), hwnd))
        return True

    user.EnumWindows(visit, 0)
    if not matches:
        raise ValueError("Nincs látható programablak. Várd meg az indulást, majd próbáld újra.")
    return max(matches)[1]


class Dock:
    hwnd = None

    def active(self):
        return bool(self.hwnd and user.IsWindow(self.hwnd) and owner(self.hwnd) == self.pid)

    def attach(self, proc, host, bounds):
        if not host or not proc or proc.poll() is not None:
            raise ValueError("A beágyazáshoz futó program és natív Windows-ablak kell.")
        if not self.active():
            hwnd = find_window(proc.pid)
            self.pid = owner(hwnd)
            if proc.poll() is not None or self.pid not in descendants(proc.pid):
                raise ValueError("A program már kilépett.")
            self.rect = w.RECT()
            user.GetWindowRect(hwnd, c.byref(self.rect))
            self.style = user.GetWindowLongW(hwnd, -16)
            # Convert popup to child, remove caption and resize border.
            user.SetWindowLongW(hwnd, -16, (self.style & ~0x80CF0000) | 0x40000000)
            c.set_last_error(0)
            if not user.SetParent(hwnd, host) and c.get_last_error():
                user.SetWindowLongW(hwnd, -16, self.style)
                raise ValueError("Az alkalmazás nem ágyazható be. Használd a saját ablakát.")
            self.hwnd = hwnd
        try:
            self.move(host, bounds)
        except Exception:
            self.detach()
            raise

    def move(self, host, bounds):
        if not self.active():
            return
        rect = w.RECT()
        user.GetClientRect(host, c.byref(rect))
        x, y, width, height = (max(0, min(1, float(v))) for v in bounds)
        if not user.SetWindowPos(self.hwnd, 0, int(x * rect.right), int(y * rect.bottom),
                                 int(min(width, 1-x) * rect.right), int(min(height, 1-y) * rect.bottom),
                                 0x0060):
            raise ValueError("Nem sikerült átméretezni az ablakot.")

    def detach(self):
        if self.active():
            r = self.rect
            user.SetParent(self.hwnd, None)
            user.SetWindowLongW(self.hwnd, -16, self.style)
            user.SetWindowPos(self.hwnd, 0, r.left, r.top, r.right - r.left, r.bottom - r.top, 0x0060)
        self.hwnd = None
