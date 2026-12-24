from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from minicode.config import Config, Provider
from minicode.desktop import AppState
from minicode.runner import Runner, discover


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.run_app = Runner()
        self.addCleanup(self.run_app.stop)

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def entries(self, folder="."):
        return discover(self.root, folder)["items"]

    def test_find_game_nested(self):
        self.put("helper.py", "# data\n" * 2000)
        self.put("games/first/game.py", "if __name__ == '__main__':\n    start()")
        self.put("games/first/tests/main.py", "if __name__ == '__main__':\n    test()")
        self.put("node_modules/main.js", "")
        self.put("games/second/index.html", "other")
        self.assertEqual(self.entries()[0]["path"], "games/first/game.py")
        self.assertEqual(len(self.entries("games/first")), 2)
        with self.assertRaises(ValueError):
            self.entries("..")

    def test_manifests(self):
        self.put("desktop/App.csproj", "<UseWPF>true</UseWPF>")
        self.put("desktop/Program.cs", "")
        self.put("web/package.json", '{"scripts":{"dev":"vite","start":"node app.js"}}')
        self.put("bad/package.json", "{")
        self.put("other/minicode.run.json", '{"argv":["python","demo.py"]}')
        self.assertEqual(self.entries("desktop")[0]["label"], "WPF")
        self.assertEqual(self.entries("web")[0]["argv"], ["npm", "run", "dev"])
        self.assertEqual(self.entries()[0]["argv"], ["python", "demo.py"])
        self.assertTrue(discover(self.root, "bad")["warnings"])

    def test_execution_selection_and_input(self):
        self.put("teszt mappa/game.py", "import os; print(os.getcwd()); print(input().upper())")
        entry = self.entries()[0]
        with self.assertRaises(ValueError):
            self.run_app.start(self.root, ".", dict(entry, argv=["python", "-V"]))
        self.run_app.start(self.root, ".", entry)
        self.run_app.send("teszt")
        self.run_app.process.wait(timeout=10)
        for _ in range(100):
            if "TESZT" in self.run_app.status()["output"]:
                break
            time.sleep(.02)
        self.assertIn("teszt mappa", self.run_app.status()["output"])
        self.assertIn("TESZT", self.run_app.status()["output"])

    def test_stop(self):
        self.put("main.py", "import time; time.sleep(30)")
        self.run_app.start(self.root, ".", self.entries()[0])
        self.assertTrue(self.run_app.status()["running"])
        self.assertFalse(self.run_app.stop()["running"])

    @patch("minicode.local.refresh")
    def test_no_remote_fallback_or_trial(self, _):
        remote = Provider("trial", "https://example.org", "x", tier="trial", api_key="saved")
        limited = Provider("limited", "https://example.com", "x", tier="permanent", keyless=True)
        local = Provider("local-ollama", "http://127.0.0.1:11434/v1", "x-cloud", tier="local",
                         models=["x-cloud", "local-model", "embed-test"], keyless=True)
        cfg = Config(providers=[remote, limited, local])
        state = AppState(cfg, self.root / "cfg.json", self.root, "ask")
        self.assertEqual(state._chain(), [local])
        self.assertEqual(local.models, ["local-model"])
        self.assertFalse(state.set_selection("trial")[0])
        self.assertFalse(state.set_selection(local.name, "x-cloud")[0])
        self.assertEqual(remote.api_key, "saved")
        cfg.providers = [remote, limited]
        state.refresh_local()
        self.assertEqual(state.snapshot()["providers"], [])
        self.assertEqual(state._chain(), [])

    def test_api_respects_readonly_and_workspace(self):
        from minicode.desktop import MiniCodeServer
        from test_desktop import http_json
        import threading
        self.put("game.py", "print(42)")
        with patch("minicode.local.refresh"):
            state = AppState(Config(providers=[]), self.root / "cfg.json", self.root, "readonly")
        server = MiniCodeServer(("127.0.0.1", 0), state)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_port
        self.assertEqual(http_json(port, "GET", "/api/projects")[0], 401)
        body = {"action": "start", "root": str(self.root), "item": self.entries()[0]}
        self.assertEqual(http_json(port, "POST", "/api/run", state.token, body)[0], 409)
        state.set_mode("ask")
        body["root"] = "previous"
        self.assertEqual(http_json(port, "POST", "/api/run", state.token, body)[0], 409)
        self.assertIsNone(state.runner.process)
