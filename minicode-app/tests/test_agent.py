"""MiniCode tesztek – hamis OpenAI-kompatibilis szerverrel, kulcs és internet nélkül.

Futtatás a workspace gyökeréből:
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from mock_server import ScriptedServer  # noqa: E402

from minicode.agent import Agent, trim_messages  # noqa: E402
from minicode.config import Config, Provider, save_config  # noqa: E402
from minicode.llm import LLMError, chat_with_failover  # noqa: E402
from minicode.tools import ToolBox  # noqa: E402
from minicode.ui import UI  # noqa: E402


class SilentUI(UI):
    """Nem ír a kimenetre, nem kérdez."""

    def __init__(self) -> None:
        super().__init__(color=False)

    def say(self, *a, **k):
        pass

    info = ok = warn = err = say

    def status(self, *a, **k):
        pass

    def clear_status(self):
        pass

    def stream(self, *a, **k):
        pass

    def end_stream(self):
        pass

    def prompt(self, *a, **k):
        raise EOFError

    def confirm(self, *a, **k):
        return "n"


def provider(srv: ScriptedServer, prefix: str = "/v1", name: str = "mock") -> Provider:
    return Provider(name=name, base_url=srv.url(prefix), model="mock-model", api_key="test-key")


def roles(messages: list[dict]) -> list[str]:
    return [m["role"] for m in messages]


class AgentLoopTests(unittest.TestCase):
    def test_agent_tool_call_writes_file_then_replies(self):
        srv = ScriptedServer(
            [
                {"tool": "write_file", "args": {"path": "hello.txt", "content": "Szia, világ!\n"}},
                {"text": "Kész, létrehoztam a hello.txt fájlt."},
            ]
        )
        with srv, tempfile.TemporaryDirectory() as tmp:
            agent = Agent(ToolBox(Path(tmp), mode="auto"), [provider(srv)], SilentUI())
            final = agent.run_turn("Írj egy hello.txt-t")
            self.assertIn("Kész", final)
            self.assertEqual((Path(tmp) / "hello.txt").read_text(encoding="utf-8"), "Szia, világ!\n")

            reqs = srv.requests
            self.assertEqual(len(reqs), 2)
            self.assertTrue(reqs[0]["body"]["stream"])
            self.assertIn("tools", reqs[0]["body"])
            self.assertEqual(reqs[0]["authorization"], "Bearer test-key")
            tool_names = {t["function"]["name"] for t in reqs[0]["body"]["tools"]}
            self.assertEqual(tool_names, {"list_files", "read_file", "write_file", "edit_file", "search_files", "run_command"})

            msgs = reqs[1]["body"]["messages"]
            self.assertEqual(roles(msgs), ["system", "user", "assistant", "tool"])
            self.assertEqual(msgs[2]["tool_calls"][0]["function"]["name"], "write_file")
            self.assertEqual(msgs[3]["tool_call_id"], "call_mock_1")
            self.assertIn("Létrehozva", msgs[3]["content"])

    def test_multiple_tool_calls_in_one_turn(self):
        srv = ScriptedServer(
            [
                {"tool": "write_file", "args": {"path": "a.txt", "content": "alma\n"}},
                {"tool": "read_file", "args": {"path": "a.txt"}},
                {"text": "Megvan."},
            ]
        )
        with srv, tempfile.TemporaryDirectory() as tmp:
            agent = Agent(ToolBox(Path(tmp), mode="auto"), [provider(srv)], SilentUI())
            self.assertEqual(agent.run_turn("csináld"), "Megvan.")
            last_tool = srv.requests[2]["body"]["messages"][-1]
            self.assertEqual(last_tool["role"], "tool")
            self.assertIn("alma", last_tool["content"])
            self.assertIn("a.txt", last_tool["content"])

    def test_invalid_tool_arguments_go_back_to_model_as_error(self):
        srv = ScriptedServer(
            [
                {"tool": "read_file", "raw_args": "{ez nem json"},
                {"text": "Megkaptam a hibaüzenetet."},
            ]
        )
        with srv, tempfile.TemporaryDirectory() as tmp:
            agent = Agent(ToolBox(Path(tmp), mode="auto"), [provider(srv)], SilentUI())
            self.assertEqual(agent.run_turn("olvasd"), "Megkaptam a hibaüzenetet.")
            tool_msg = srv.requests[1]["body"]["messages"][-1]
            self.assertEqual(tool_msg["role"], "tool")
            self.assertIn("nem érvényes JSON", tool_msg["content"])

    def test_max_steps_stops_runaway_loop(self):
        srv = ScriptedServer(
            [{"tool": "list_files", "args": {"path": "."}} for _ in range(5)]
        )
        with srv, tempfile.TemporaryDirectory() as tmp:
            agent = Agent(ToolBox(Path(tmp), mode="auto"), [provider(srv)], SilentUI(), max_steps=3)
            final = agent.run_turn("listázz")
            self.assertEqual(final, "")
            self.assertEqual(len(srv.requests), 3)


class FailoverTests(unittest.TestCase):
    def test_chat_failover_skips_429_and_streams_deltas(self):
        srv = ScriptedServer([{"text": "Szia a másodiktól"}])
        with srv:
            bad = provider(srv, "/limited/v1", name="bad")
            good = provider(srv, "/v1", name="good")
            deltas: list[str] = []
            prov, res = chat_with_failover(
                [bad, good], [{"role": "user", "content": "hi"}], on_delta=deltas.append
            )
            self.assertIs(prov, good)
            self.assertEqual(res.content, "Szia a másodiktól")
            self.assertGreaterEqual(len(deltas), 2)  # tényleg darabokban jött
            self.assertEqual("".join(deltas), res.content)
            self.assertEqual(
                [r["path"] for r in srv.requests],
                ["/limited/v1/chat/completions", "/v1/chat/completions"],
            )

    def test_agent_promotes_working_provider_after_failover(self):
        srv = ScriptedServer([{"text": "Második szolgáltató válaszol"}])
        with srv, tempfile.TemporaryDirectory() as tmp:
            bad = provider(srv, "/limited/v1", name="bad")
            good = provider(srv, "/v1", name="good")
            agent = Agent(ToolBox(Path(tmp), mode="auto"), [bad, good], SilentUI())
            self.assertEqual(agent.run_turn("Szia"), "Második szolgáltató válaszol")
            self.assertIs(agent.active_provider, good)

    def test_all_providers_fail_raises_with_details(self):
        srv = ScriptedServer([])
        with srv:
            bad = provider(srv, "/limited/v1", name="bad")
            broken = provider(srv, "/broken/v1", name="broken")
            with self.assertRaises(LLMError) as ctx:
                chat_with_failover([bad, broken], [{"role": "user", "content": "hi"}])
            text = str(ctx.exception)
            self.assertIn("HTTP 429", text)
            self.assertIn("HTTP 500", text)
            self.assertIn("bad", text)
            self.assertIn("broken", text)

    def test_empty_provider_list_raises(self):
        with self.assertRaises(LLMError):
            chat_with_failover([], [{"role": "user", "content": "hi"}])

    def test_non_stream_json_response_is_supported(self):
        srv = ScriptedServer(
            [
                {"text": "Sima JSON válasz"},
                {"tool": "list_files", "args": {"path": "."}},
            ]
        )
        with srv:
            p = provider(srv, "/json/v1", name="json")
            _, res1 = chat_with_failover([p], [{"role": "user", "content": "hi"}])
            self.assertEqual(res1.content, "Sima JSON válasz")
            _, res2 = chat_with_failover([p], [{"role": "user", "content": "hi"}])
            self.assertEqual(len(res2.tool_calls), 1)
            self.assertEqual(res2.tool_calls[0].name, "list_files")
            self.assertEqual(json.loads(res2.tool_calls[0].arguments), {"path": "."})


class ToolTests(unittest.TestCase):
    def test_path_outside_workspace_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ws"
            root.mkdir()
            tb = ToolBox(root, mode="auto")
            ok, out = tb.run("write_file", {"path": "../evil.txt", "content": "x"})
            self.assertFalse(ok)
            self.assertIn("kívül", out)
            self.assertFalse((Path(tmp) / "evil.txt").exists())
            ok, out = tb.run("read_file", {"path": "../"})
            self.assertFalse(ok)
            ok, out = tb.run("write_file", {"path": ".git/config", "content": "x"})
            self.assertFalse(ok)
            self.assertIn(".git", out)

    def test_write_read_edit_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tb = ToolBox(Path(tmp), mode="auto")
            ok, out = tb.run("write_file", {"path": "src/app.py", "content": "x = 1\nx = 2\n"})
            self.assertTrue(ok, out)
            self.assertIn("Létrehozva", out)
            ok, out = tb.run("edit_file", {"path": "src/app.py", "old_text": "x = 1", "new_text": "x = 10"})
            self.assertTrue(ok, out)
            self.assertIn("1 csere", out)
            self.assertEqual((Path(tmp) / "src" / "app.py").read_text(encoding="utf-8"), "x = 10\nx = 2\n")
            # többes találat: hiba, majd replace_all
            ok, out = tb.run("edit_file", {"path": "src/app.py", "old_text": "x = ", "new_text": "y = "})
            self.assertFalse(ok)
            self.assertIn("2 helyen", out)
            ok, out = tb.run("edit_file", {"path": "src/app.py", "old_text": "x = ", "new_text": "y = ", "replace_all": True})
            self.assertTrue(ok, out)
            ok, out = tb.run("read_file", {"path": "src/app.py"})
            self.assertTrue(ok)
            self.assertIn("1| y = 10", out)
            self.assertIn("2| y = 2", out)

    def test_search_and_list_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pkg").mkdir()
            (root / "pkg" / "a.py").write_text("def alma():\n    return 1\n", encoding="utf-8")
            (root / "pkg" / "b.txt").write_text("alma körte\n", encoding="utf-8")
            (root / "node_modules").mkdir()
            (root / "node_modules" / "x.js").write_text("alma\n", encoding="utf-8")
            tb = ToolBox(root, mode="auto")
            ok, out = tb.run("search_files", {"pattern": r"def\s+alma", "glob": "*.py"})
            self.assertTrue(ok)
            self.assertIn("pkg/a.py:1:", out)
            self.assertNotIn("b.txt", out)
            ok, out = tb.run("search_files", {"pattern": "alma", "glob": "*.js"})
            self.assertIn("Nincs találat", out)
            ok, out = tb.run("list_files", {"path": ".", "max_depth": 2})
            self.assertIn("pkg/a.py", out)
            self.assertNotIn("node_modules", out)

    def test_run_command_success_and_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            tb = ToolBox(Path(tmp), mode="auto")
            ok, out = tb.run("run_command", {"command": 'python -c "print(6*7)"'})
            self.assertTrue(ok, out)
            self.assertIn("42", out)
            ok, out = tb.run("run_command", {"command": 'python -c "import sys; sys.exit(3)"'})
            self.assertFalse(ok)
            self.assertIn("kilépési kód: 3", out)

    def test_readonly_blocks_mutations_but_allows_reads(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.txt").write_text("szia\n", encoding="utf-8")
            tb = ToolBox(Path(tmp), mode="readonly")
            ok, out = tb.run("read_file", {"path": "a.txt"})
            self.assertTrue(ok)
            ok, out = tb.run("write_file", {"path": "b.txt", "content": "x"})
            self.assertFalse(ok)
            self.assertIn("Megtagadva", out)
            ok, out = tb.run("run_command", {"command": "echo hi"})
            self.assertFalse(ok)
            self.assertIn("Megtagadva", out)
            self.assertFalse((Path(tmp) / "b.txt").exists())

    def test_ask_mode_deny_then_always(self):
        with tempfile.TemporaryDirectory() as tmp:
            asked: list[str] = []

            def approve(summary: str) -> str:
                asked.append(summary)
                return "a"  # mindig engedélyezem ezt a fajtát

            tb = ToolBox(Path(tmp), mode="ask", approve_fn=approve)
            ok, _ = tb.run("write_file", {"path": "1.txt", "content": "egy"})
            self.assertTrue(ok)
            ok, _ = tb.run("write_file", {"path": "2.txt", "content": "kettő"})
            self.assertTrue(ok)
            self.assertEqual(len(asked), 1)  # a másodiknál már nem kérdezett
            self.assertIn("1.txt", asked[0])

            tb2 = ToolBox(Path(tmp), mode="ask", approve_fn=lambda s: "n")
            ok, out = tb2.run("write_file", {"path": "3.txt", "content": "három"})
            self.assertFalse(ok)
            self.assertIn("Megtagadva", out)
            self.assertFalse((Path(tmp) / "3.txt").exists())


class TrimTests(unittest.TestCase):
    def test_trim_keeps_system_last_and_tool_pairing(self):
        msgs: list[dict] = [{"role": "system", "content": "S"}]
        for i in range(20):
            msgs.append({"role": "user", "content": f"u{i} " + "x" * 100})
            msgs.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {"id": f"c{i}", "type": "function", "function": {"name": "read_file", "arguments": "{}"}}
                    ],
                }
            )
            msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": "y" * 100})
        trimmed = trim_messages(msgs, max_chars=1500)
        self.assertEqual(trimmed[0]["role"], "system")
        self.assertLess(len(trimmed), len(msgs))
        self.assertIs(trimmed[-1], msgs[-1])
        self.assertNotEqual(trimmed[1]["role"], "tool")
        n_tool = sum(1 for m in trimmed if m["role"] == "tool")
        n_calls = sum(len(m.get("tool_calls", [])) for m in trimmed if m.get("tool_calls"))
        self.assertEqual(n_tool, n_calls)
        self.assertGreater(n_tool, 0)
        self.assertLessEqual(len(json.dumps(trimmed, ensure_ascii=False)), 1500)

    def test_trim_noop_when_small(self):
        msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}]
        self.assertEqual(trim_messages(msgs, max_chars=10_000), msgs)


class CliTests(unittest.TestCase):
    def _run(self, args: list[str], cfg: Config, tmp: Path) -> subprocess.CompletedProcess:
        cfg_file = tmp / "config.json"
        save_config(cfg, cfg_file)
        ws = tmp / "ws"
        ws.mkdir(exist_ok=True)
        env = os.environ.copy()
        env["MINICODE_HOME"] = str(tmp / "home")
        env["PYTHONIOENCODING"] = "utf-8"
        env["NO_COLOR"] = "1"
        return subprocess.run(
            [sys.executable, "-m", "minicode", "--config", str(cfg_file), "--root", str(ws), *args],
            cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60,
        )

    def test_one_shot_task_with_tool_call(self):
        srv = ScriptedServer(
            [
                {"tool": "write_file", "args": {"path": "note.txt", "content": "CLI működik\n"}},
                {"text": "Kész, megírtam a note.txt-t."},
            ]
        )
        with srv, tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            cfg = Config(providers=[provider(srv)], max_steps=5, approval="auto")
            proc = self._run(["Írd meg a note.txt-t"], cfg, tmp)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Kész, megírtam a note.txt-t.", proc.stdout)
            self.assertEqual((tmp / "ws" / "note.txt").read_text(encoding="utf-8"), "CLI működik\n")

    def test_one_shot_reports_llm_error(self):
        srv = ScriptedServer([])
        with srv, tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            cfg = Config(providers=[provider(srv, "/limited/v1")], approval="auto")
            proc = self._run(["Szia"], cfg, tmp)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("429", proc.stderr + proc.stdout)

    def test_missing_keys_prints_setup_help(self):
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            cfg = Config(
                providers=[
                    Provider(
                        name="groq", base_url="https://api.groq.com/openai/v1", model="m",
                        api_key_env="MINICODE_TEST_NINCS_ILYEN_KULCS",
                    )
                ]
            )
            proc = self._run(["Szia"], cfg, tmp)
            self.assertEqual(proc.returncode, 2)
            out = proc.stdout
            self.assertIn("MINICODE_TEST_NINCS_ILYEN_KULCS", out)
            self.assertIn("API-kulcs", out)

    def test_continue_loads_previous_session(self):
        srv = ScriptedServer([{"text": "Első válasz"}, {"text": "Második válasz"}])
        with srv, tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            cfg = Config(providers=[provider(srv)], approval="auto")
            cfg_file = tmp / "config.json"
            save_config(cfg, cfg_file)
            ws = tmp / "ws"
            ws.mkdir()
            env = os.environ.copy()
            env.update({"MINICODE_HOME": str(tmp / "home"), "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1"})
            base = [sys.executable, "-m", "minicode", "--config", str(cfg_file), "--root", str(ws)]
            p1 = subprocess.run(base + ["első kérés"], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
            self.assertEqual(p1.returncode, 0, p1.stderr)
            p2 = subprocess.run(base + ["--continue", "második kérés"], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
            self.assertEqual(p2.returncode, 0, p2.stderr)
            self.assertIn("Második válasz", p2.stdout)
            msgs = srv.requests[1]["body"]["messages"]
            self.assertEqual(roles(msgs), ["system", "user", "assistant", "user"])

    def test_repl_commands_and_eof(self):
        srv = ScriptedServer([{"text": "REPL válasz"}])
        with srv, tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            cfg = Config(providers=[provider(srv), provider(srv, "/v1", name="masodik")], approval="readonly")
            proc = self._run([], cfg, tmp)  # üres stdin -> azonnali EOF, nem szabad hibázni
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("/help", proc.stdout)

            script = "/help\n/model\n/mode auto\n/providers\n/tools\n/config\n/ismeretlen\nSzia REPL\n/exit\n"
            env = os.environ.copy()
            env.update({"MINICODE_HOME": str(tmp / "home"), "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1"})
            p = subprocess.run(
                [sys.executable, "-m", "minicode", "--config", str(tmp / "config.json"), "--root", str(tmp / "ws")],
                cwd=str(ROOT), input=script, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60,
            )
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("REPL válasz", p.stdout)
            self.assertIn("Engedélyezési mód: auto", p.stdout)
            self.assertIn("Ismeretlen parancs", p.stdout)
            self.assertEqual(len(srv.requests), 1)  # csak a "Szia REPL" ment ki LLM-hez


if __name__ == "__main__":
    unittest.main()
