import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sentinel.config import Config
from sentinel.engine import Engine
from sentinel.server import make_server


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config(data_dir=Path(tempfile.mkdtemp()), dry_run=True, port=18765)
        cls.engine = Engine(cls.cfg)
        cls.engine.step()
        cls.srv = make_server(cls.engine, cls.cfg.port, cls.cfg.dashboard_dir)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.cfg.port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def post(self, path, body, token=None, host=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["X-Sentinel-Token"] = token
        if host:
            h["Host"] = host
        req = urllib.request.Request(self.base + path, json.dumps(body).encode(), h)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, None

    def test_state_and_static(self):
        s = json.loads(urllib.request.urlopen(self.base + "/api/state").read())
        self.assertTrue(s["ready"])
        self.assertIn("mem_avail_mb", s["metrics"])
        self.assertEqual(urllib.request.urlopen(self.base + "/").status, 200)
        self.assertEqual(urllib.request.urlopen(self.base + "/app.js").status, 200)

    def test_post_without_token_rejected(self):
        self.assertEqual(self.post("/api/terminate", {"pid": 1})[0], 403)

    def test_bad_host_rejected(self):
        self.assertEqual(
            self.post("/api/terminate", {"pid": 1}, "x", host="evil.com")[0], 403)

    def test_path_traversal_blocked(self):
        try:
            urllib.request.urlopen(self.base + "/..%2f..%2fsentinel%2fconfig.py")
            self.fail("traversal served a file")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 404)

    def test_terminate_with_token_goes_through_safety(self):
        tok = json.loads(urllib.request.urlopen(self.base + "/api/session").read())["token"]
        code, body = self.post("/api/terminate", {"pid": os.getpid()}, tok)
        self.assertEqual(code, 200)
        self.assertFalse(body["ok"])


if __name__ == "__main__":
    unittest.main()
