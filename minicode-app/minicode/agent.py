"""Az agent ciklus: LLM hívás -> tool call-ok végrehajtása -> ismétlés, amíg kész válasz jön."""
from __future__ import annotations

import json
import platform
from datetime import date

from .config import Provider
from .llm import LLMError, ToolCall, chat_with_failover
from .tools import ToolBox

CONTEXT_CHAR_BUDGET = 180_000


def build_system_prompt(root: str, extra: str = "") -> str:
    shell = "cmd.exe (shell=True alatt fut; PowerShellhez: powershell -NoProfile -Command \"...\")" if platform.system() == "Windows" else "/bin/sh"
    custom = f"\nUser's custom instructions:\n{extra.strip()}\n" if extra.strip() else ""
    return f"""You are MiniCode, a pragmatic coding agent running in the user's terminal.

Environment:
- Workspace root (your current directory): {root}
- OS: {platform.system()} {platform.release()}; run_command uses {shell}
- Today: {date.today().isoformat()}

How to work:
- Inspect the workspace with list_files / read_file / search_files before changing anything. Do not guess file contents.
- Use write_file to create new files and edit_file for small, targeted changes to existing files. Keep changes minimal and consistent with the existing code style.
- Use run_command to run tests, linters, builds or git. Prefer non-destructive commands; never run destructive commands (deleting many files, force pushes, formatting whole drives) unless the user explicitly asked.
- All paths are relative to the workspace root; you cannot and must not touch files outside it.
- After making changes, verify them when a quick check is available (run the script, tests, or a syntax check) and report what you actually observed.
- Never invent tool output or claim something works without checking, unless you clearly say it is unverified.
- Never print API keys, tokens or other secrets.
- When you are done, give a short, concrete summary in the same language as the user (Hungarian by default): what you changed, how to try it, and any remaining issue.
""" + custom


def trim_messages(messages: list[dict], max_chars: int = CONTEXT_CHAR_BUDGET) -> list[dict]:
    """Ha a beszélgetés túl nagy, a legrégebbi üzeneteket dobja el.

    Az assistant(tool_calls) + hozzá tartozó tool üzenetek egy egységként mennek,
    így nem marad árva tool message a historyban.
    """
    msgs = list(messages)

    def size() -> int:
        return len(json.dumps(msgs, ensure_ascii=False))

    while size() > max_chars and len(msgs) > 2:
        first = msgs[1]
        if first.get("role") == "assistant" and first.get("tool_calls"):
            end = 2
            while end < len(msgs) and msgs[end].get("role") == "tool":
                end += 1
            del msgs[1:end]
        else:
            del msgs[1]
    while len(msgs) > 1 and msgs[1].get("role") == "tool":
        del msgs[1]
    return msgs


def _tool_summary(name: str, args: dict) -> str:
    if not isinstance(args, dict):
        return ""
    if name == "generate_image":
        return str(args.get("path", ""))
    if name == "run_command":
        return str(args.get("command", ""))[:160]
    if name in ("read_file", "write_file", "edit_file"):
        extra = ""
        if name == "read_file" and (args.get("start_line") or args.get("end_line")):
            extra = f" [{args.get('start_line', 1)}-{args.get('end_line', 'vég')}]"
        return str(args.get("path", "")) + extra
    if name == "list_files":
        return f"{args.get('path', '.')} (mélység: {args.get('max_depth', 2)})"
    if name == "search_files":
        return f"/{args.get('pattern', '')}/ itt: {args.get('path', '.')}"
    return ""


def _preview(text: str, limit: int = 240) -> str:
    text = (text or "").strip()
    if len(text) > limit:
        text = text[:limit] + "…"
    return text.replace("\n", "\n    ")


class Agent:
    def __init__(
        self,
        toolbox: ToolBox,
        providers: list[Provider],
        ui,
        max_steps: int = 25,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout: float = 120.0,
        extra_instructions: str = "",
    ):
        if not providers:
            raise ValueError("legalább egy elérhető szolgáltató kell")
        self.toolbox = toolbox
        self.providers = list(providers)
        self.ui = ui
        self.max_steps = max(1, int(max_steps))
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.system_message = {"role": "system", "content": build_system_prompt(str(toolbox.root), extra_instructions)}
        self.messages: list[dict] = [self.system_message]

    # -- session ----------------------------------------------------------
    def reset(self) -> None:
        self.messages = [self.system_message]

    def load_messages(self, messages: list[dict]) -> None:
        if messages and messages[0].get("role") == "system":
            self.messages = list(messages)
            self.messages[0] = self.system_message
        else:
            self.messages = [self.system_message] + list(messages)

    @property
    def active_provider(self) -> Provider:
        return self.providers[0]

    def _promote(self, provider: Provider) -> None:
        if self.providers and self.providers[0] is provider:
            return
        self.providers = [provider] + [p for p in self.providers if p is not provider]

    def _on_attempt(self, provider: Provider, index: int, total: int) -> None:
        suffix = f" ({index + 1}/{total})" if total > 1 else ""
        self.ui.status(f"  {provider.display()} – {provider.model} válaszol…{suffix}")

    # -- egy kör ------------------------------------------------------------
    def run_turn(self, user_text: str) -> str:
        self.messages.append({"role": "user", "content": user_text})
        final = ""
        ui = self.ui
        try:
            for _step in range(self.max_steps):
                payload = trim_messages(self.messages)
                try:
                    provider, result = chat_with_failover(
                        self.providers,
                        payload,
                        tools=self.toolbox.schemas(),
                        on_delta=ui.stream,
                        on_attempt=self._on_attempt,
                        timeout=self.timeout,
                        temperature=self.temperature,
                        max_tokens=self.max_tokens,
                    )
                finally:
                    ui.clear_status()
                    ui.end_stream()

                if provider is not self.providers[0]:
                    ui.warn(f"Átváltottam erre: {provider.display()} ({provider.model})")
                    self._promote(provider)

                assistant_msg: dict = {"role": "assistant", "content": result.content or ""}
                if result.tool_calls:
                    assistant_msg["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.name, "arguments": tc.arguments},
                        }
                        for tc in result.tool_calls
                    ]
                self.messages.append(assistant_msg)

                if not result.tool_calls:
                    final = result.content or ""
                    if not final.strip():
                        final = "(a modell üres választ adott)"
                        ui.warn(final)
                    return final

                for call in result.tool_calls:
                    self._execute_tool(call)
            ui.warn(
                f"Megálltam: elértem a maximális lépésszámot ({self.max_steps}). "
                "Írd be, hogy 'folytasd', vagy növeld a max_steps értékét a configban."
            )
            final = ""
            return final
        except LLMError as exc:
            raise

    def _execute_tool(self, call: ToolCall) -> None:
        ui = self.ui
        try:
            args = json.loads(call.arguments or "{}")
        except json.JSONDecodeError as exc:
            args = None
            ok, output = False, f"Hiba: a(z) {call.name} argumentumai nem érvényes JSON ({exc})."
        else:
            if not isinstance(args, dict):
                ok, output = False, f"Hiba: a(z) {call.name} argumentumai nem JSON objektumok."
            else:
                ui.info(f"{ui.bold(call.name)} {ui.dim(_tool_summary(call.name, args))}")
                ok, output = self.toolbox.run(call.name, args)
        if args is None or not isinstance(args, dict):
            ui.info(f"{ui.bold(call.name)}")
        if ok:
            ui.say("→ " + _preview(output))
        else:
            ui.warn("→ " + _preview(output))
        self.toolbox.log.append((call.name, _tool_summary(call.name, args if isinstance(args, dict) else {}), ok))
        self.messages.append({"role": "tool", "tool_call_id": call.id, "name": call.name, "content": output})
