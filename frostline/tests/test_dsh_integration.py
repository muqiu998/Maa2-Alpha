from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chat_worker import BRIDGE_FILENAME  # noqa: E402
from dsh_integration import DSHIntegration, probe_dsh, public_dsh_snapshot  # noqa: E402


class _BridgeHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        self.server.paths.append(self.path)
        token = self.headers.get("x-frostline-token")
        if self.path != "/api/arknights-progress/chat/state":
            self.send_response(404)
            self.end_headers()
            return
        if token == "denied-token":
            self.send_response(401)
            self.end_headers()
            return
        if token == "redirect-token":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()
            return
        body = {"ready": token == "ready-token", "sessionId": "fixture", "token": token}
        raw = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def _wait(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.01)
    raise AssertionError("condition not met")


class DSHIntegrationTests(unittest.TestCase):
    def _clean_env(self, home):
        return {"PATH": "", "DSH_HOME": str(Path(home) / "missing-dsh-home")}

    def _descriptor(self, project, base, token):
        (project / BRIDGE_FILENAME).write_text(json.dumps({"baseUrl": base, "token": token}), encoding="utf-8")

    def test_not_installed_and_installed_without_bridge_are_distinct(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "frostline"
            project.mkdir()
            home = root / "home"
            home.mkdir()
            missing = probe_dsh(project, env=self._clean_env(home), home=home)
            self.assertEqual(missing["state"], "not_installed")
            self.assertFalse(missing["installed_hint"])
            (home / ".dsh" / "profiles" / "desktop").mkdir(parents=True)
            hint = probe_dsh(project, env=self._clean_env(home), home=home)
            self.assertEqual(hint["state"], "installed_no_bridge")
            self.assertTrue(hint["installed_hint"])
            self.assertIn("不影响自选直连", hint["detail"])
            self.assertEqual(DSHIntegration(project, env=self._clean_env(home), home=home).snapshot()["state"], "installed_no_bridge")
            self.assertFalse(DSHIntegration(project, env=self._clean_env(home), home=home).start_verify())

    def test_hostile_or_nonlocal_descriptor_is_rejected_without_token_exposure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "frostline"
            project.mkdir()
            marker = "bridge" + "-fixture-never-render"
            for descriptor in (
                "not-json",
                json.dumps({"baseUrl": "http://192.168.1.9:4321", "token": marker}),
                json.dumps({"baseUrl": "http://user:pass@127.0.0.1:4321", "token": marker}),
                json.dumps({"baseUrl": "http://127.0.0.1:4321", "token": ""}),
            ):
                (project / BRIDGE_FILENAME).write_text(descriptor, encoding="utf-8")
                result = probe_dsh(project, env={"PATH": "", "DSH_HOME": str(root / "none")}, home=root)
                self.assertEqual(result["state"], "invalid_bridge")
                self.assertFalse(result["can_select"])
                self.assertNotIn(marker, json.dumps(result))
            (project / BRIDGE_FILENAME).write_text("x" * 70000, encoding="utf-8")
            self.assertEqual(probe_dsh(project, env={"PATH": "", "DSH_HOME": str(root / "none")}, home=root)["state"], "invalid_bridge")

    def test_filesystem_scan_does_not_contact_bridge_until_verify(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "frostline"
            project.mkdir()
            self._descriptor(project, "http://127.0.0.1:1", "secret-value")

            def bomb(**kwargs):
                raise AssertionError("filesystem probe must not contact bridge")

            result = probe_dsh(project, env={"PATH": "", "DSH_HOME": str(root / "none")}, home=root)
            self.assertEqual(result["state"], "bridge_unverified")
            self.assertFalse(result["verified"])
            self.assertNotIn("secret-value", json.dumps(result))
            # Injecting a probe that raises is isolated; it never propagates raw details.
            manager = DSHIntegration(project, probe=bomb)
            self.assertEqual(manager.snapshot()["state"], "unreachable")
            self.assertNotIn("secret", json.dumps(manager.snapshot()))

    def test_background_verify_ready_not_ready_denied_and_redirect_never_expose_token(self):
        with _Server() as server, tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "frostline"
            project.mkdir()
            env = {"PATH": "", "DSH_HOME": str(root / "none")}
            cases = [("ready-token", "ready", True), ("late-token", "bridge_not_ready", False), ("denied-token", "unreachable", False), ("redirect-token", "unreachable", False)]
            for token, expected, can_select in cases:
                self._descriptor(project, server.base, token)
                manager = DSHIntegration(project, env=env, home=root, timeout=1.5)
                initial = manager.snapshot()
                self.assertEqual(initial["state"], "bridge_unverified")
                self.assertNotIn(token, json.dumps(initial))
                generation = initial["generation"]
                self.assertTrue(manager.start_verify())
                result = _wait(lambda: (lambda s: s if s["generation"] > generation and not s["verifying"] else None)(manager.snapshot()))
                self.assertEqual(result["state"], expected, token)
                self.assertEqual(result["can_select"], can_select)
                self.assertNotIn(token, json.dumps(result))
                self.assertNotIn(token, json.dumps(public_dsh_snapshot(result)))
            self.assertNotIn("/elsewhere", server.httpd.paths)

    def test_public_snapshot_whitelist_drops_unknown_token_fields(self):
        public = public_dsh_snapshot({"state": "ready", "label": "ok", "detail": "x", "verified": True, "verifying": False, "token": "secret", "extra": "drop"})
        self.assertEqual(set(public), {"state", "label", "detail", "verified", "verifying"})
        self.assertNotIn("secret", json.dumps(public))


class _Server:
    def __enter__(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _BridgeHandler)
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
