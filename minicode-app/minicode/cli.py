"""Parancssori felület: one-shot feladat vagy interaktív REPL, session mentéssel."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from . import __version__
from .agent import Agent
from .config import (
    APPROVAL_MODES,
    Config,
    Provider,
    config_dir,
    config_path,
    load_config,
)
from .llm import LLMError
from .tools import TOOLS, ToolBox
from .ui import UI, ensure_utf8

HELP_TEXT = """\
/help                       ez a lista
/model                      szolgáltatók listája; /model 2  váltás;  /model 2 <model-id>  modell csere
/mode [ask|auto|readonly]   engedélyezési mód (mit csinálhat az agent engedély nélkül)
/providers                  az összes beállított szolgáltató és a kulcs állapota
/tools                      elérhető eszközök
/config                     config helye, aktív beállítások
/clear                      a beszélgetés törlése (az agent memóriája)
/exit                       kilépés"""


def session_path() -> Path:
    return config_dir() / "sessions" / "last.json"


def save_session(agent: Agent) -> None:
    path = session_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "root": str(agent.toolbox.root),
            "provider": agent.providers[0].name,
            "mode": agent.toolbox.mode,
            "saved": datetime.now().isoformat(timespec="seconds"),
            "messages": agent.messages[1:],
        }
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def load_session(agent: Agent) -> bool:
    path = session_path()
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    messages = data.get("messages")
    if not isinstance(messages, list) or not messages:
        return False
    if Path(data.get("root", "")) != agent.toolbox.root and data.get("root"):
        # más munkakönyvtárban mentett session: nem keverjük össze
        return False
    agent.load_messages(messages)
    name = data.get("provider")
    for i, p in enumerate(agent.providers):
        if p.name == name:
            _move_front(agent, i)
            break
    if data.get("mode") in APPROVAL_MODES:
        agent.toolbox.mode = data["mode"]
    return True


def _move_front(agent: Agent, index: int) -> None:
    if 0 <= index < len(agent.providers):
        p = agent.providers.pop(index)
        agent.providers.insert(0, p)


def print_providers(ui: UI, cfg: Config, active_name: str = "") -> None:
    for i, p in enumerate(cfg.providers, start=1):
        if p.has_key():
            source = f"környezeti változó: {p.api_key_env}" if not p.api_key else "kulcs a configban"
            mark = "  ← aktív" if p.name == active_name else ""
            ui.info(f"{i:>2}. {ui.bold(p.display())} ({p.name}) – {p.model}  {ui.dim('[' + source + ']')}{ui.accent(mark)}")
        else:
            env = p.api_key_env or "(nincs megadva)"
            ui.say(f"{i:>2}. {p.display()} ({p.name}) – nincs kulcsa; állítsd be: {env}")


SETUP_HIGHLIGHT = ["groq", "google-ai-studio", "openrouter", "z-ai", "nvidia-nim", "ovh-ai-endpoints"]


def print_setup(ui: UI, cfg: Config, cfg_file: Path, created: bool) -> None:
    if created:
        ui.info(f"Létrehoztam az alap configot: {cfg_file}")
    ui.warn("Még egy szolgáltatónak sincs API-kulcsa, így nem tudok válaszolni.")
    print(f"  A config {len(cfg.providers)} ingyenes szolgáltatót tartalmaz (a teljes lista: /providers).")
    print("  Szerezz ingyenes kulcsot az alábbiak egyikétől (a részletek a README-ben):\n")
    shown = 0
    for p in cfg.providers:
        if not (p.keyless or p.name in SETUP_HIGHLIGHT):
            continue
        shown += 1
        env = p.api_key_env or "(nem kell kulcs)"
        print(f"   {ui.bold(f'{p.name:<20}')} {env:<22} {ui.dim(p.display() + ' – ' + p.note)}")
        print(f"   {'':<20} {ui.accent(p.key_url or '-')}")
    rest = len(cfg.providers) - shown
    if rest > 0:
        print(f"   … és további {rest} szolgáltató a config.json-ban.")
    keyless = [p.name for p in cfg.providers if p.keyless]
    if keyless:
        print(f"\n  Kulcs nélkül azonnal kipróbálható (regisztráció nélkül):  python -m minicode --provider {keyless[0]}")
    print("\n  Asztali app (saját gépen, valódi fájlokkal):  python -m minicode --app")
    print("     – ott a beállításokban kattintásra megadhatod bármelyik szolgáltató kulcsát.")
    print("\n  Windows PowerShell (csak erre az ablakra):")
    print('     $env:GROQ_API_KEY = "a_kulcsod"')
    print("  Windows PowerShell (tartósan, új terminálablak kell hozzá):")
    print('     [Environment]::SetEnvironmentVariable("GROQ_API_KEY", "a_kulcsod", "User")')
    print("  cmd.exe (csak erre az ablakra):")
    print("     set GROQ_API_KEY=a_kulcsod")
    print("\n  Vagy írd be közvetlenül a config.json-ba a szolgáltatóhoz:  \"api_key\": \"a_kulcsod\"")
    print(f"  Config: {cfg_file}")
    print("  Utána indítsd újra:  python -m minicode")
    print("  (A kulcsot soha ne írd be chatbe és ne commitold gitbe.)")


def handle_command(line: str, agent: Agent, cfg: Config, ui: UI, cfg_file: Path) -> str | None:
    parts = line.split()
    cmd = parts[0].lower()
    args = parts[1:]
    if cmd in ("/exit", "/quit", "/q"):
        return "exit"
    if cmd == "/help":
        ui.info("Parancsok:")
        for row in HELP_TEXT.splitlines():
            print("   " + row)
        return None
    if cmd == "/clear":
        agent.reset()
        ui.ok("Beszélgetés törölve.")
        return None
    if cmd == "/providers":
        print_providers(ui, cfg, agent.active_provider.name)
        return None
    if cmd == "/model":
        if not args:
            ui.info("Elérhető szolgáltatók (a számokkal tudsz váltani):")
            for i, p in enumerate(agent.providers, start=1):
                active = "  ← aktív" if i == 1 else ""
                ui.say(f"{i}. {ui.bold(p.display())} ({p.name}) – {p.model}{ui.accent(active)}")
                if p.models:
                    ui.say("     modellek: " + ", ".join(p.models))
            ui.say("Váltás: /model <szám>   ·   modell csere: /model <szám> <model-id>")
            return None
        try:
            idx = int(args[0]) - 1
        except ValueError:
            ui.warn("A szolgáltató száma kell: /model 2")
            return None
        if not (0 <= idx < len(agent.providers)):
            ui.warn(f"Nincs ilyen számú szolgáltató (1–{len(agent.providers)}).")
            return None
        if len(args) >= 2:
            agent.providers[idx].model = args[1]
            ui.ok(f"{agent.providers[idx].display()} modellje most: {args[1]}")
        _move_front(agent, idx)
        ui.ok(f"Aktív szolgáltató: {agent.active_provider.display()} – {agent.active_provider.model}")
        return None
    if cmd == "/mode":
        if not args:
            ui.info(f"Engedélyezési mód: {agent.toolbox.mode}  (lehet: ask, auto, readonly)")
            ui.say("ask = minden íráshoz/parancshoz kérdez · auto = mindent engedélyez · readonly = csak olvas")
            return None
        mode = args[0].lower()
        if mode not in APPROVAL_MODES:
            ui.warn("Ismeretlen mód. Lehet: ask, auto, readonly")
            return None
        agent.toolbox.mode = mode
        ui.ok(f"Engedélyezési mód: {mode}")
        return None
    if cmd == "/tools":
        for t in TOOLS:
            flag = "engedélyköteles" if t.mutating else "szabad"
            ui.say(f"{t.name:<13} {ui.dim('[' + flag + ']')} {t.description.split('.')[0]}.")
        return None
    if cmd == "/config":
        ui.info(f"Config: {cfg_file}")
        ui.say(f"Munkakönyvtár: {agent.toolbox.root}")
        ui.say(f"Engedélyezés: {agent.toolbox.mode} · max lépés: {agent.max_steps}")
        for p in agent.providers:
            source = "config" if p.api_key else f"env: {p.api_key_env}"
            ui.say(f"{p.display()} – {p.base_url} – {p.model} – kulcs: {source}")
        return None
    ui.warn(f"Ismeretlen parancs: {cmd}. Írd be: /help")
    return None


def repl(agent: Agent, cfg: Config, ui: UI, cfg_file: Path) -> None:
    ui.info(f"{ui.bold('MiniCode')} {__version__} – munkakönyvtár: {agent.toolbox.root}")
    ui.say("Szolgáltatók (failover sorrend): " + " → ".join(f"{p.display()} ({p.model})" for p in agent.providers))
    ui.say(f"Engedélyezés: {agent.toolbox.mode} · Kilépés: /exit · Súgó: /help")
    while True:
        try:
            line = ui.prompt("›").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line.startswith("/"):
            if handle_command(line, agent, cfg, ui, cfg_file) == "exit":
                break
            continue
        try:
            agent.run_turn(line)
            save_session(agent)
        except LLMError as exc:
            ui.end_stream()
            ui.err(f"Nem sikerült választ kapni: {exc}")
        except KeyboardInterrupt:
            ui.end_stream()
            ui.warn("Megszakítva.")
        except Exception as exc:  # a REPL maradjon életben
            ui.end_stream()
            ui.err(f"Váratlan hiba: {type(exc).__name__}: {exc}")
    ui.say("Viszlát!")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="minicode",
        description="MiniCode – ingyenes AI API-kra épülő, OpenCode-szerű kódoló agent terminálba és Windows asztali appként.",
    )
    p.add_argument("task", nargs="*", help="A feladat szövege. Ha megadod, egy körben lefut és kilép.")
    p.add_argument("--config", type=Path, help="Config fájl helye (alap: ~/.minicode/config.json)")
    p.add_argument("--provider", help="Ezzel a szolgáltatóval kezdj (pl. groq, google, openrouter)")
    p.add_argument("--model", help="Felülírja a kiválasztott szolgáltató modelljét")
    p.add_argument("--root", type=Path, default=Path.cwd(), help="Munkakönyvtár (alap: az aktuális mappa)")
    p.add_argument("-y", "--yes", action="store_true", help="Minden írást és parancsot engedélyezés nélkül")
    p.add_argument("--readonly", action="store_true", help="Az agent csak olvashat, nem módosíthat")
    p.add_argument("--max-steps", type=int, help="Max. LLM-kör egy feladaton belül (alap: 25)")
    p.add_argument("-c", "--continue", dest="continue_", action="store_true", help="Az utolsó beszélgetés folytatása")
    p.add_argument("--init", action="store_true", help="Alap config létrehozása és kilépés")
    p.add_argument("--providers", action="store_true", help="Szolgáltatók és kulcsok állapota, majd kilépés")
    p.add_argument("--app", action="store_true", help="Asztali app indítása (helyi felület, valódi fájlokkal a munkakönyvtárban)")
    p.add_argument("--port", type=int, default=0, help="Az asztali app portja (alap: automatikus, szabad port)")
    p.add_argument("--no-browser", action="store_true", help="Az asztali app ne nyisson ablakot (csak a helyi szerver indul)")
    p.add_argument("--browser-window", action="store_true", help="Az asztali app böngészős app-ablakát használja a natív Windows ablak helyett")
    p.add_argument("--no-color", action="store_true", help="Színek kikapcsolása")
    p.add_argument("--version", action="version", version=f"minicode {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    ensure_utf8()
    args = build_parser().parse_args(argv)
    ui = UI(color=False if args.no_color else None)
    cfg_file = args.config or config_path()
    cfg, created = load_config(cfg_file)

    if not args.app:
        from . import local

        local.refresh(cfg)

    if args.init:
        ui.ok(f"Config: {cfg_file}")
        print_providers(ui, cfg)
        return 0
    if args.providers:
        print_providers(ui, cfg)
        return 0

    root = args.root.resolve()
    if not root.is_dir():
        ui.err(f"A munkakönyvtár nem létezik: {root}")
        return 2

    if args.yes and args.readonly:
        ui.err("A --yes és a --readonly nem használható egyszerre.")
        return 2
    if args.yes:
        mode = "auto"
    elif args.readonly:
        mode = "readonly"
    else:
        mode = cfg.approval

    if args.app:
        from .desktop import run_app

        return run_app(
            cfg,
            root=root,
            mode=mode,
            port=args.port,
            open_window=not args.no_browser,
            cfg_file=cfg_file,
            native_window=not args.browser_window,
        )

    available = cfg.available()
    if args.provider:
        wanted = args.provider.lower()
        # kulcs nélkül is használható szolgáltatók (keyless) explicit választhatók
        pool = [p for p in cfg.providers if p.has_key() or p.keyless]
        match = [p for p in pool if p.name.lower() == wanted or p.display().lower() == wanted]
        if not match:
            with_key = [p.name for p in cfg.providers if p.has_key()]
            keyless = [p.name for p in cfg.providers if p.keyless and not p.has_key()]
            ui.err(
                f"A(z) '{args.provider}' szolgáltató nem létezik, vagy nincs kulcsa. "
                f"Kulccsal beállítottak: {', '.join(with_key) or '(nincs)'}. "
                f"Kulcs nélkül használható: {', '.join(keyless) or '(nincs)'}."
            )
            return 2
        available = match + [p for p in available if p is not match[0]]
    if not available:
        print_setup(ui, cfg, cfg_file, created)
        return 2
    if created and not args.task:
        ui.info(f"Létrehoztam az alap configot: {cfg_file}")

    if args.model:
        available[0].model = args.model

    toolbox = ToolBox(root, mode=mode, approve_fn=ui.confirm)
    agent = Agent(
        toolbox,
        available,
        ui,
        max_steps=args.max_steps or cfg.max_steps,
        extra_instructions=cfg.extra_instructions,
    )

    if args.continue_:
        if load_session(agent):
            ui.ok(f"Előző beszélgetés folytatása betöltve ({len(agent.messages) - 1} üzenet).")
        else:
            ui.say("Nem találtam folytatható beszélgetést ehhez a munkakönyvtárhoz.")

    image = next((p for p in cfg.providers if p.name == cfg.image_provider), None)
    if image and cfg.image_model and (image.has_key() or image.keyless):
        toolbox.image_backend = (image, cfg.image_model)

    task = " ".join(args.task).strip()
    if task:
        try:
            agent.run_turn(task)
            save_session(agent)
            return 0
        except LLMError as exc:
            ui.end_stream()
            ui.err(f"Nem sikerült választ kapni: {exc}")
            return 1

    repl(agent, cfg, ui, cfg_file)
    return 0
