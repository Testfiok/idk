"""Az agent eszközei: fájlkezelés, keresés, parancsfuttatás – a munkakönyvtárra zárva."""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .media import generate_image

IGNORED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env",
    "dist", "build", ".minicode", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".idea", ".vscode", ".next", ".nuxt", "target", "coverage", ".tox",
}
MAX_READ_LINES = 400
MAX_READ_CHARS = 30_000
MAX_OUTPUT_CHARS = 12_000
MAX_LIST_ENTRIES = 300
MAX_SEARCH_MATCHES = 60


class ToolError(Exception):
    pass


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    mutating: bool  # True: engedélyköteles (írás, parancs)


TOOLS: list[Tool] = [
    Tool(
        "list_files",
        "Kilistázza a fájlokat és mappákat egy könyvtárban (rekurzívan, megadott mélységig). "
        "A .git, node_modules, venv stb. mappákat kihagyja.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Könyvtár a munkakönyvtárhoz képest (alap: '.')"},
                "max_depth": {"type": "integer", "description": "Mélység (alap: 2, max: 6)"},
            },
        },
        False,
    ),
    Tool(
        "read_file",
        "Beolvassa egy szövegfájl tartalmát sorszámozva. Nagy fájloknál használd a "
        "start_line/end_line paramétereket.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Fájl útvonala a munkakönyvtárhoz képest"},
                "start_line": {"type": "integer", "description": "Első sor (1-től számozva)"},
                "end_line": {"type": "integer", "description": "Utolsó sor (beleértve)"},
            },
            "required": ["path"],
        },
        False,
    ),
    Tool(
        "write_file",
        "Létrehoz egy új fájlt vagy felülír egy meglévőt a teljes tartalommal. "
        "Meglévő fájl módosításához inkább az edit_file-t használd.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Fájl útvonala a munkakönyvtárhoz képest"},
                "content": {"type": "string", "description": "A teljes új tartalom"},
            },
            "required": ["path", "content"],
        },
        True,
    ),
    Tool(
        "edit_file",
        "Kicserél egy pontos szövegrészt egy fájlban. Az old_text-nek pontosan egyszer "
        "kell szerepelnie a fájlban (különben hibát ad).",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Fájl útvonala a munkakönyvtárhoz képest"},
                "old_text": {"type": "string", "description": "A pontosan keresett, meglévő szöveg"},
                "new_text": {"type": "string", "description": "Az új szöveg"},
                "replace_all": {"type": "boolean", "description": "Minden előfordulás cseréje (alap: false)"},
            },
            "required": ["path", "old_text", "new_text"],
        },
        True,
    ),
    Tool(
        "search_files",
        "Reguláris kifejezéssel keres szöveget a munkakönyvtár fájljaiban (mint a grep).",
        {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Python regex minta"},
                "path": {"type": "string", "description": "Könyvtár vagy fájl (alap: '.')"},
                "glob": {"type": "string", "description": "Fájlnév szűrő, pl. '*.py' (alap: '*')"},
            },
            "required": ["pattern"],
        },
        False,
    ),
    Tool(
        "run_command",
        "Lefuttat egy shell parancsot a munkakönyvtárban, és visszaadja a kimenetét. "
        "Windowson cmd.exe-ben fut (PowerShellhez: powershell -NoProfile -Command \"...\").",
        {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "A futtatandó parancs"},
                "timeout": {"type": "integer", "description": "Időkorlát másodpercben (alap: 60, max: 300)"},
            },
            "required": ["command"],
        },
        True,
    ),
]

IMAGE_TOOL = Tool(
    "generate_image",
    "Képet generál szöveges leírásból, és a munkakönyvtárba menti.",
    {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "A kép leírása"},
            "path": {"type": "string", "description": "Célfájl, pl. kepek/logo.png (nem írhat felül meglévőt)"},
        },
        "required": ["prompt", "path"],
    },
    True,
)

TOOL_SCHEMAS: list[dict] = [
    {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
    for t in TOOLS
]
MUTATING_TOOLS = {t.name for t in TOOLS if t.mutating}


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… [lerövidítve: {len(text) - limit} karakter maradt ki]"


class ToolBox:
    def __init__(self, root: Path, mode: str = "ask", approve_fn=None):
        self.root = Path(root).resolve()
        self.mode = mode  # ask | auto | readonly
        self.approve_fn = approve_fn
        self.always_ok: set[str] = set()
        self.log: list[tuple[str, str, bool]] = []  # (tool, summary, ok)
        self.image_backend: tuple | None = None  # (Provider, modell)

    def schemas(self) -> list[dict]:
        if not self.image_backend:
            return TOOL_SCHEMAS
        t = IMAGE_TOOL
        fn = {"name": t.name, "description": t.description, "parameters": t.parameters}
        return TOOL_SCHEMAS + [{"type": "function", "function": fn}]

    # -- engedélyezés ---------------------------------------------------
    def _authorize(self, tool: str, summary: str) -> bool:
        if self.mode == "auto":
            return True
        if self.mode == "readonly":
            return False
        if tool in self.always_ok:
            return True
        if not self.approve_fn:
            return False
        choice = self.approve_fn(f"{tool}: {summary}")
        if choice == "a":
            self.always_ok.add(tool)
            return True
        return choice == "y"

    # -- útvonalak --------------------------------------------------------
    def _resolve(self, rel: str, for_write: bool = False) -> Path:
        if not isinstance(rel, str) or not rel.strip():
            raise ToolError("üres útvonal")
        p = Path(rel)
        target = p.resolve() if p.is_absolute() else (self.root / p).resolve()
        try:
            inner = target.relative_to(self.root)
        except ValueError:
            raise ToolError(f"az útvonal a munkakönyvtáron kívülre mutat: {rel}") from None
        if for_write and ".git" in inner.parts:
            raise ToolError("a .git mappában nem módosítok fájlt")
        return target

    def _rel(self, path: Path) -> str:
        try:
            rel = path.relative_to(self.root)
        except ValueError:
            return str(path)
        return rel.as_posix() or "."

    # -- futtatás ---------------------------------------------------------
    def run(self, name: str, args: dict) -> tuple[bool, str]:
        if not isinstance(args, dict):
            return False, "Hiba: az argumentumok nem JSON objektumok."
        handler = getattr(self, "_tool_" + name, None)
        if handler is None or name not in MUTATING_TOOLS | {"generate_image", "list_files", "read_file", "search_files"}:
            return False, f"Hiba: ismeretlen eszköz: {name}"
        try:
            ok, output = handler(args)
        except ToolError as exc:
            ok, output = False, f"Hiba: {exc}"
        except Exception as exc:  # az agent lássa a hibát, ne omoljon össze a ciklus
            ok, output = False, f"Hiba: {type(exc).__name__}: {exc}"
        return ok, _clip(output)

    # -- eszközök -----------------------------------------------------------
    def _tool_list_files(self, args: dict) -> tuple[bool, str]:
        base = self._resolve(args.get("path") or ".")
        if not base.exists():
            raise ToolError(f"nincs ilyen útvonal: {args.get('path')}")
        if base.is_file():
            return True, self._rel(base)
        depth_max = max(1, min(int(args.get("max_depth") or 2), 6))
        entries: list[str] = []
        truncated = False
        for current, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and not d.startswith("."))
            cur = Path(current)
            depth = len(cur.relative_to(base).parts)
            if depth >= depth_max:
                dirs[:] = []
            for d in dirs:
                if len(entries) >= MAX_LIST_ENTRIES:
                    truncated = True
                    break
                entries.append(self._rel(cur / d) + "/")
            for f in sorted(files):
                if len(entries) >= MAX_LIST_ENTRIES:
                    truncated = True
                    break
                entries.append(self._rel(cur / f))
            if truncated:
                break
        if not entries:
            return True, "(üres)"
        if truncated:
            entries.append("… (több elem, növeld a max_depth-et vagy szűkítsd a path-ot)")
        return True, "\n".join(entries)

    def _tool_read_file(self, args: dict) -> tuple[bool, str]:
        path = self._resolve(args.get("path", ""))
        if not path.exists():
            raise ToolError(f"nincs ilyen fájl: {args.get('path')}")
        if path.is_dir():
            raise ToolError(f"ez egy könyvtár, nem fájl: {args.get('path')}")
        data = path.read_bytes()
        if b"\x00" in data[:2048]:
            raise ToolError(f"bináris fájl, nem olvasható szövegként: {args.get('path')}")
        text = data.decode("utf-8", "replace")
        lines = text.splitlines()
        total = len(lines)
        start = max(1, int(args.get("start_line") or 1))
        end = int(args.get("end_line") or total)
        end = min(total, max(end, start))
        if start > total:
            return True, f"(a fájlnak csak {total} sora van)"
        chunk = lines[start - 1 : end]
        out: list[str] = []
        used = 0
        shown_end = start - 1
        for i, line in enumerate(chunk, start=start):
            row = f"{i:>5}| {line}"
            if len(out) >= MAX_READ_LINES or used + len(row) > MAX_READ_CHARS:
                break
            out.append(row)
            used += len(row) + 1
            shown_end = i
        header = f"[{self._rel(path)} – {start}-{shown_end}. sor a {total}-ból]"
        body = "\n".join(out)
        if shown_end < end:
            body += f"\n… [folytatás a {shown_end + 1}. sortól: read_file(start_line={shown_end + 1})]"
        return True, header + "\n" + body

    def _tool_write_file(self, args: dict) -> tuple[bool, str]:
        path = self._resolve(args.get("path", ""), for_write=True)
        content = args.get("content")
        if not isinstance(content, str):
            raise ToolError("a 'content' kötelező és szöveg kell legyen")
        if path.exists() and path.is_dir():
            raise ToolError(f"ez egy könyvtár: {args.get('path')}")
        existed = path.exists()
        summary = f"{self._rel(path)} ({len(content)} karakter{' , felülírás' if existed else ', új fájl'})"
        if not self._authorize("write_file", summary):
            return False, "Megtagadva: a felhasználó nem engedélyezte a fájl írását."
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        lines = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
        return True, f"{'Felülírva' if existed else 'Létrehozva'}: {self._rel(path)} ({lines} sor, {len(content)} karakter)"

    def _tool_edit_file(self, args: dict) -> tuple[bool, str]:
        path = self._resolve(args.get("path", ""), for_write=True)
        if not path.exists() or path.is_dir():
            raise ToolError(f"nincs ilyen fájl: {args.get('path')}")
        old = args.get("old_text")
        new = args.get("new_text")
        if not isinstance(old, str) or not old:
            raise ToolError("az 'old_text' kötelező és nem üres szöveg kell legyen")
        if not isinstance(new, str):
            raise ToolError("a 'new_text' kötelező és szöveg kell legyen")
        replace_all = bool(args.get("replace_all", False))
        text = path.read_bytes().decode("utf-8", "replace")
        count = text.count(old)
        if count == 0:
            raise ToolError("az old_text nem található a fájlban (pontos egyezés kell, beleértve az indentálást)")
        if count > 1 and not replace_all:
            raise ToolError(
                f"az old_text {count} helyen szerepel; add meg pontosabban (több környező sor), "
                "vagy állítsd a replace_all-t true-ra"
            )
        if not self._authorize("edit_file", f"{self._rel(path)} ({count} csere)"):
            return False, "Megtagadva: a felhasználó nem engedélyezte a fájl módosítását."
        if replace_all:
            text = text.replace(old, new)
        else:
            text = text.replace(old, new, 1)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        return True, f"Szerkesztve: {self._rel(path)} ({count if replace_all else 1} csere)"

    def _tool_generate_image(self, args: dict) -> tuple[bool, str]:
        if not self.image_backend:
            raise ToolError("nincs beállítva képgenerálás (image_provider, image_model a config.json-ban)")
        prompt = args.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ToolError("a 'prompt' kötelező")
        path = self._resolve(args.get("path", ""), for_write=True)
        if path.exists():
            raise ToolError("a célfájl már létezik, adj másik nevet")
        provider, model = self.image_backend
        if not self._authorize("generate_image", f"{self._rel(path)} – {model}: {prompt[:120]}"):
            return False, "Megtagadva: a felhasználó nem engedélyezte a képgenerálást."
        image = generate_image(provider, model, prompt)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image)
        return True, f"Kép mentve: {self._rel(path)} ({len(image)} bájt)"

    def _iter_candidate_files(self, base: Path):
        if base.is_file():
            yield base
            return
        for current, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS and not d.startswith("."))
            for f in sorted(files):
                yield Path(current) / f

    def _tool_search_files(self, args: dict) -> tuple[bool, str]:
        pattern = args.get("pattern") or ""
        try:
            regex = re.compile(pattern)
        except re.error as exc:
            raise ToolError(f"hibás regex: {exc}") from None
        base = self._resolve(args.get("path") or ".")
        if not base.exists():
            raise ToolError(f"nincs ilyen útvonal: {args.get('path')}")
        glob = args.get("glob") or "*"
        matches: list[str] = []
        scanned = 0
        for file in self._iter_candidate_files(base):
            if not fnmatch.fnmatch(file.name, glob):
                continue
            try:
                if file.stat().st_size > 1_500_000:
                    continue
                raw = file.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw[:2048]:
                continue
            scanned += 1
            text = raw.decode("utf-8", "replace")
            for no, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    snippet = line.strip()
                    if len(snippet) > 220:
                        snippet = snippet[:220] + "…"
                    matches.append(f"{self._rel(file)}:{no}: {snippet}")
                    if len(matches) >= MAX_SEARCH_MATCHES:
                        break
            if len(matches) >= MAX_SEARCH_MATCHES:
                break
        if not matches:
            return True, f"Nincs találat ({scanned} fájl átnézve)."
        tail = f"\n… [csak az első {MAX_SEARCH_MATCHES} találat]" if len(matches) >= MAX_SEARCH_MATCHES else ""
        return True, "\n".join(matches) + tail

    def _tool_run_command(self, args: dict) -> tuple[bool, str]:
        command = args.get("command")
        if not isinstance(command, str) or not command.strip():
            raise ToolError("a 'command' kötelező")
        try:
            timeout = max(1, min(int(args.get("timeout") or 60), 300))
        except (TypeError, ValueError):
            timeout = 60
        if not self._authorize("run_command", command):
            return False, "Megtagadva: a felhasználó nem engedélyezte a parancs futtatását."
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(self.root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return False, f"Hiba: a parancs nem fejeződött be {timeout} másodpercen belül."
        parts: list[str] = []
        if proc.stdout and proc.stdout.strip():
            parts.append(proc.stdout.rstrip())
        if proc.stderr and proc.stderr.strip():
            parts.append("[stderr]\n" + proc.stderr.rstrip())
        out = "\n".join(parts) if parts else "(nincs kimenet)"
        if proc.returncode != 0:
            out += f"\n[kilépési kód: {proc.returncode}]"
        return proc.returncode == 0, out
