"""Helyi szerver felderítés, saját utasítások, képgenerálás (álszerverrel)."""
import base64
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from minicode import local
from minicode.agent import build_system_prompt
from minicode.config import Config, Provider, load_config, save_config
from minicode.tools import ToolBox

PNG = b"\x89PNG\r\n\x1a\nteszt"


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send({"data": [{"id": "nomic-embed"}, {"id": "qwen"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self._send({"data": [{"b64_json": base64.b64encode(PNG).decode()}]})


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_local_detected_but_not_saved(self):
        cfg = Config()
        servers = [("local-x", "X", self.url)]
        self.assertEqual(local.refresh(cfg, servers), 1)
        self.assertEqual(local.refresh(cfg, servers), 1)
        self.assertEqual([p.model for p in cfg.providers], ["qwen"])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            cfg.extra_instructions = "rövid"
            save_config(cfg, path)
            self.assertNotIn("local-x", path.read_text())
            self.assertEqual(load_config(path)[0].extra_instructions, "rövid")

    def test_instructions_in_prompt(self):
        self.assertIn("MAGYARUL", build_system_prompt("/x", "MAGYARUL"))

    def test_image_tool(self):
        with tempfile.TemporaryDirectory() as d:
            box = ToolBox(Path(d), mode="auto")
            args = {"prompt": "macska", "path": "k/a.png"}
            self.assertFalse(box.run("generate_image", args)[0])
            box.image_backend = (Provider("x", self.url, "m"), "img")
            self.assertTrue(box.run("generate_image", args)[0])
            self.assertEqual((Path(d) / "k/a.png").read_bytes(), PNG)
            self.assertFalse(box.run("generate_image", args)[0])  # nincs felülírás
            box.mode = "readonly"
            self.assertFalse(box.run("generate_image", {"prompt": "p", "path": "b.png"})[0])


if __name__ == "__main__":
    unittest.main()
