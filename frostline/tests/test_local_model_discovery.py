from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_model_discovery import LOCAL_MODEL_CANDIDATES, LocalModelDiscovery, choose_discovered_model, probe_local_models  # noqa: E402


def _wait(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition not met")


class _ModelsHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        self.server.paths.append(self.path)
        if self.path == "/v1/models":
            raw = json.dumps({"object": "list", "data": [{"id": "local-alpha"}, {"id": "local-beta"}, {"id": "local-alpha"}, {"id": 3}, {"id": "x" * 250}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif self.path == "/bad/models":
            raw = b"<html>not json</html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif self.path == "/deny/models":
            self.send_response(401)
            self.end_headers()
        elif self.path == "/redirect/models":
            self.send_response(302)
            self.send_header("Location", "/v1/models")
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()


class LocalModelDiscoveryTests(unittest.TestCase):
    def test_default_candidates_are_fixed_numeric_loopback_only(self):
        self.assertEqual(len(LOCAL_MODEL_CANDIDATES), 4)
        for name, url in LOCAL_MODEL_CANDIDATES:
            self.assertTrue(url.startswith("http://127.0.0.1:"), name)
            self.assertTrue(url.endswith("/v1"), name)
            self.assertNotIn("localhost", url)

    def test_loopback_mock_models_are_filtered_validated_and_redirects_rejected(self):
        with _Server() as server:
            good = probe_local_models([("Mock", server.base + "/v1")], timeout=1.0)
            self.assertEqual(len(good), 1)
            self.assertEqual(good[0]["name"], "Mock")
            self.assertEqual(good[0]["base_url"], server.base + "/v1")
            self.assertEqual(good[0]["models"], ["local-alpha", "local-beta"])
            self.assertTrue(all(len(m) <= 200 for m in good[0]["models"]))
            self.assertEqual(probe_local_models([("HTML", server.base + "/bad")], timeout=1.0), [])
            self.assertEqual(probe_local_models([("Denied", server.base + "/deny")], timeout=1.0), [])
            before = server.httpd.paths.count("/v1/models")
            self.assertEqual(probe_local_models([("Redirect", server.base + "/redirect")], timeout=1.0), [])
            self.assertEqual(server.httpd.paths.count("/v1/models"), before)
            self.assertNotIn("/v1/models", server.httpd.paths[before:])

    def test_injected_probe_skips_failed_candidates_and_invalid_entries(self):
        calls = []

        def fake(name, url):
            calls.append((name, url))
            if name == "Empty":
                return []
            if name == "Broken":
                raise TimeoutError("must be swallowed")
            return ["model-a", "", 5, "model-a", "model-b"]

        results = probe_local_models([("Empty", "http://127.0.0.1:1/v1"), ("Broken", "http://127.0.0.1:2/v1"), ("Good", "http://127.0.0.1:3/v1")], probe=fake)
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "Good")
        self.assertEqual(results[0]["models"], ["model-a", "model-b"])

    def test_background_discovery_is_user_triggered_and_reports_found_empty_error(self):
        for outcome in ("found", "empty", "error"):
            gate = threading.Event()
            calls = []

            def fake():
                calls.append(1)
                gate.wait(timeout=2)
                if outcome == "error":
                    raise RuntimeError("probe failed")
                return [{"name": "Mock", "base_url": "http://127.0.0.1:12345/v1", "models": ["local-alpha"]}] if outcome == "found" else []

            manager = LocalModelDiscovery(probe=fake)
            idle = manager.snapshot()
            self.assertEqual(idle["status"], "idle")
            self.assertEqual(calls, [])
            self.assertTrue(manager.start())
            self.assertEqual(manager.snapshot()["status"], "searching")
            self.assertFalse(manager.start())
            gate.set()
            snapshot = _wait(lambda: (lambda s: s if s["status"] != "searching" else None)(manager.snapshot()))
            self.assertEqual(snapshot["status"], outcome)
            self.assertEqual(snapshot["generation"], 1)
            if outcome == "found":
                self.assertEqual(snapshot["results"][0]["models"], ["local-alpha"])
                self.assertIn("发现 1 个", snapshot["message"])
            elif outcome == "empty":
                self.assertEqual(snapshot["results"], [])
                self.assertIn("未在常见回环端口发现", snapshot["message"])
            else:
                self.assertEqual(snapshot["results"], [])
                self.assertIn("没有更改配置", snapshot["message"])
            self.assertEqual(len(calls), 1)

    def test_choose_only_trusted_loopback_http_v1_results(self):
        good = {"name": "Mock", "base_url": "http://127.0.0.1:43210/v1", "models": ["local-alpha"]}
        self.assertEqual(choose_discovered_model([good]), ("Mock", "http://127.0.0.1:43210/v1", "local-alpha"))
        for base in (
            "http://localhost:11434/v1",
            "http://192.168.1.2:11434/v1",
            "https://127.0.0.1:11434/v1",
            "http://user@127.0.0.1:11434/v1",
            "http://127.0.0.1:11434/evil",
            "http://127.0.0.1:11434/v1?target=x",
            "http://127.0.0.1:99999/v1",
        ):
            self.assertIsNone(choose_discovered_model([{**good, "base_url": base}]), base)
        self.assertIsNone(choose_discovered_model([{**good, "models": []}]))
        self.assertIsNone(choose_discovered_model([None, "bad"]))


class _Server:
    def __enter__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _ModelsHandler)
        self.httpd.paths = []
        self.httpd.daemon_threads = True
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
