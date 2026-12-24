"""Discover entry points without importing project code. Execute only an explicit selection."""
from __future__ import annotations

import ast
import codecs
from contextlib import contextmanager
import sys
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import threading
try:
    import tomllib
except ImportError:  # Python 3.10
    tomllib = None

from .docking import Dock

SKIP = {"node_modules", "obj", "bin", "venv", "__pycache__", "target", "vendor", "coverage", "site-packages"}
LANG = {".js": "node", ".mjs": "node", ".cjs": "node", ".php": "php", ".rb": "ruby",
        ".lua": "lua", ".java": "java", ".dart": "dart", ".jar": "java", ".fsx": "dotnet",
        ".ts": "tsx", ".jl": "julia", ".r": "Rscript", ".pl": "perl", ".swift": "swift"}
LIMIT = 256 * 1024


def read(path):
    with path.open("rb") as file:
        return file.read(LIMIT).decode("utf-8-sig", "replace")


def python_score(path, text):
    score, reason = 10, "Python"
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return 1, "Python • ellenőrizd a szintaxist"
    for node in tree.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            test = node.test
            if (len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                    and {ast.unparse(test.left), ast.unparse(test.comparators[0])} == {"__name__", "'__main__'"}):
                score, reason = 85, "Python • __main__"
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            score += 1
        if isinstance(node, ast.While):
            score += 12
    if re.search(r"\b(pygame\.init|mainloop|app\.run|arcade\.run|exec_?)\s*\(", text):
        score += 30
        reason += " • alkalmazásciklus"
    if path.stem.lower() in ("__main__", "main", "game", "app", "run", "start"):
        score += 27
    if path.stem.startswith("test_") or path.stem.endswith("_test") or path.stem in ("setup", "__init__", "conftest"):
        score -= 90
    return score, reason


def candidates(p):
    name, ext = p.name.lower(), p.suffix.lower()
    arg = "./" + p.name
    if name == "minicode.run.json":
        args = json.loads(read(p)).get("argv")
        if isinstance(args, list) and args and all(isinstance(a, str) and "\0" not in a for a in args):
            yield 200, "Egyedi indítás", args
    elif ext in (".html", ".htm"):
        yield 80 if name.startswith("index.") else 25, "HTML • élő előnézet", []
    elif ext == ".py":
        score, reason = python_score(p, read(p))
        if name == "__main__.py" and (p.parent / "__init__.py").is_file() and p.parent.name.isidentifier():
            yield score + 40, "Python • csomag", ["python", "-u", "-m", p.parent.name]
        else:
            yield score, reason, ["python", "-u", arg]
    elif ext in (".csproj", ".fsproj", ".vbproj"):
        text = read(p).lower()
        wpf = bool(re.search(r"<usewpf>\s*true", text))
        app = wpf or "sdk.web" in text or re.search(r"<outputtype>\s*(win)?exe", text)
        yield 125 if app else 15, "WPF" if wpf else ".NET", ["dotnet", "run", "--project", arg]
    elif ext == ".cs" and not any(p.parent.glob("*.csproj")):
        yield 35, "C# • .NET 10+", ["dotnet", "run", "--file", arg]
    elif name == "package.json":
        package = json.loads(read(p))
        for script in ("dev", "start", "serve"):
            if script in package.get("scripts", {}):
                yield 120 if script == "dev" else 115, "npm • " + script, ["npm", "run", script]
        main = package.get("main")
        if isinstance(main, str) and main.endswith((".js", ".cjs", ".mjs")):
            target = (p.parent / main).resolve()
            if target.is_file() and target.is_relative_to(p.parent):
                yield 90, "Node • main", ["node", "./" + target.relative_to(p.parent).as_posix()]
    elif name == "pyproject.toml" and tomllib:
        for key, value in tomllib.loads(read(p)).get("project", {}).get("scripts", {}).items():
            if isinstance(value, str) and re.fullmatch(r"[a-zA-Z_]\w*(\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", value):
                module, func = value.split(":")
                yield 128, "Python • " + key, ["python", "-c", "import sys; sys.path.append('src'); from " + module + " import " + func + "; sys.exit(" + func + "())"]
    elif name == "cargo.toml":
        yield 115, "Rust", ["cargo", "run"]
    elif ext == ".go" and re.search(r"func\s+main\s*\(", read(p)):
        yield 100, "Go", ["go", "run", "." if (p.parent / "go.mod").is_file() else arg]
    elif ext in LANG:
        score = 70 if p.stem.lower() in ("main", "game", "app", "server", "index", "start") else 12
        if ext == ".java" and "static void main" in read(p):
            score += 75
        flags = {".jar": ["-jar"], ".fsx": ["fsi"]}.get(ext, [])
        yield score, LANG[ext], [LANG[ext], *flags, arg]


def discover(root, directory="."):
    root = root.resolve()
    base = (root / directory).resolve()
    if not base.is_dir() or not base.is_relative_to(root):
        raise ValueError("Érvénytelen projektmappa.")
    results, count, warnings = [], 0, []
    for folder, dirs, files in os.walk(base):
        here = Path(folder)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in SKIP
                          and (here / d).resolve() == here / d)
        depth = len(here.relative_to(base).parts)
        count += 1 + len(files)
        if count > 10000:
            warnings.append("Túl nagy projekt. Nyiss meg egy almappát.")
            break
        for filename in sorted(files):
            p = here / filename
            if filename.startswith(".") or p.is_symlink() or not p.is_file():
                continue
            try:
                for score, label, args in candidates(p):
                    score -= depth * 6
                    if any(d.lower() in ("tests", "test", "examples", "samples") for d in here.relative_to(base).parts):
                        score -= 85
                    work = here
                    if label == "Python • csomag":
                        if here == root:
                            args = ["python", "-u", "."]
                        else:
                            work = here.parent
                    results.append(dict(path=p.relative_to(root).as_posix(), label=label, argv=args, score=score,
                                        cwd=work.relative_to(root).as_posix()))
            except (OSError, ValueError, TypeError, AttributeError, RecursionError):
                warnings.append("Nem olvasható: " + p.relative_to(root).as_posix())
    results.sort(key=lambda item: (-item["score"], item["path"]))
    if len(results) > 250:
        warnings.append("Az első 250 találat látszik. Szűkíts almappára.")
    return {"items": results[:250], "warnings": warnings[:4]}


def command(cwd, args):
    tool, *params = args
    if not tool or (not Path(tool).is_absolute() and Path(tool).name != tool):
        raise ValueError("Az indító neve legyen a PATH-on, vagy adj meg teljes elérési utat.")
    if tool == "python":
        if not (cwd / ".venv").is_dir() and os.name == "nt" and shutil.which("py") and not shutil.which("python"):
            return [shutil.which("py"), "-3", *params]
        venv = cwd / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if venv.is_file():
            return [str(venv), *params]
    if tool == "npm" and os.name == "nt":
        node = shutil.which("node")
        if node:
            cli = Path(node).parent / "node_modules/npm/bin/npm-cli.js"
            if cli.is_file():
                return [node, str(cli), *params]
        raise ValueError("Az npm nem található. Telepítsd a Node.js-t npm-mel.")
    exe = shutil.which(tool)
    if not exe or Path(exe).suffix.lower() in (".bat", ".cmd"):
        raise ValueError("Hiányzó futtatókörnyezet vagy nem támogatott indító: " + tool)
    return [str(Path(exe).resolve()), *params]


@contextmanager
def external_runtime():
    """Do not give a different Python/.NET installation PyInstaller's DLL directory."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        yield
        return
    import ctypes
    set_dir = ctypes.windll.kernel32.SetDllDirectoryW
    set_dir(None)
    try:
        yield
    finally:
        set_dir(sys._MEIPASS)


class Runner:
    def __init__(self):
        self.lock = threading.RLock()
        self.dock = Dock()
        self.process = None
        self.output = ""
        self.entry = ""

    def start(self, root, directory, item):
        with self.lock:
            if self.process and self.process.poll() is None:
                raise ValueError("Előbb állítsd le a futó programot.")
            if (not isinstance(item, dict) or item not in discover(root, directory)["items"]
                    or not item["argv"]):
                raise ValueError("A projekt megváltozott. Keress újra.")
            cwd = (root / item["cwd"]).resolve()
            cwd.relative_to(root)
            argv = command(cwd, item["argv"])
            env = {k: v for k, v in os.environ.items()
                   if not re.search(r"API_?KEY|TOKEN|PASSWORD|SECRET|^MINICODE_|^_PYI", k, re.I)}
            env.update(PYTHONIOENCODING="utf-8", DOTNET_NOLOGO="1", DOTNET_CLI_TELEMETRY_OPTOUT="1")
            with external_runtime():
                proc = subprocess.Popen(argv, cwd=cwd, env=env, shell=False, stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                    start_new_session=os.name != "nt")
            self.dock.detach()
            self.process, self.output, self.entry = proc, "", item["path"]
            threading.Thread(target=self._collect, args=(proc,), daemon=True).start()
            return self.status()

    def _collect(self, proc):
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        with proc.stdout:
            while True:
                block = proc.stdout.read1(4096)
                with self.lock:
                    if proc is self.process:
                        self.output = (self.output + decoder.decode(block, final=not block))[-48000:]
                if not block:
                    break
        proc.wait()
        proc.stdin.close()

    def status(self):
        with self.lock:
            code = self.process.poll() if self.process else None
            return dict(running=self.process is not None and code is None, code=code,
                        output=self.output, entry=self.entry, docked=self.dock.active())

    def send(self, line):
        proc = self.process
        if not proc or proc.poll() is not None:
            raise ValueError("Nincs futó program.")
        proc.stdin.write((line[:2000] + "\n").encode())
        proc.stdin.flush()

    def stop(self):
        with self.lock:
            self.dock.detach()
            proc = self.process
            if proc and proc.poll() is None:
                if os.name == "nt":
                    system = Path(os.environ["SystemRoot"]) / "System32"
                    subprocess.run([str(system / "taskkill.exe"), "/PID", str(proc.pid), "/T", "/F"],
                                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=8)
                else:
                    os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            return self.status()
