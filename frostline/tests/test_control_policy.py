from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import maa_control  # noqa: E402
from maa_control import MaaAgentBackend, MaaControlTools, _sanitize_backend_error  # noqa: E402


class ControlPolicyTests(unittest.TestCase):
    def _fixture(self, temp, job=None):
        root = Path(temp)
        calls = []

        def runner(args, timeout):
            calls.append(list(args))
            return {"run_id": "run12345", "executor": "queued", "next": "poll_same_run"}

        backend = MaaAgentBackend(root, None, root, runner=runner)
        tools = MaaControlTools(backend)
        content = job if job is not None else {"stage_name": "AUR-EX-01", "actions": [{"type": "SkillDaemon"}]}
        (root / "demo-job.json").write_text(json.dumps(content), encoding="utf-8")
        args = {"job_file": "demo-job.json", "expected_stage": "AUR-EX-01", "mode": "normal", "abort_on_leak": True, "max_attempts": 1, "current_formation": True, "timeout": 600}
        return tools, root, calls, args

    def test_cli_errors_redact_windows_unc_and_posix_local_paths(self):
        # Build fixtures at runtime so public source contains no literal
        # user-profile paths that history scanners would mistake for real data.
        bs = chr(92)
        user = "fixture" + "_user_42"
        host = "fixture" + "_host"
        samples = [
            "No such file or directory: 'D:" + bs + "Users" + bs + user + bs + "AppData" + bs + "Local" + bs + "Temp" + bs + "runtime" + bs + "runs" + bs + "abc" + bs + "result.json'",
            "cannot open C:" + "/Users/" + user + "/private/config.json for reading",
            "failed under " + bs + bs + host + bs + "profiles" + bs + user + bs + "secret.txt",
            "permission denied opening " + "/home/" + user + "/.config/maa/profile.json",
            "ordinary upstream message without paths",
        ]
        for sample in samples:
            cleaned = _sanitize_backend_error(sample)
            self.assertNotIn(user, cleaned)
            self.assertNotIn(host, cleaned)
            self.assertNotIn("AppData", cleaned)
            if sample.startswith("ordinary"):
                self.assertEqual(cleaned, sample)
        self.assertIn("<local-path>", _sanitize_backend_error(samples[0]))
        self.assertLessEqual(len(_sanitize_backend_error("x" * 500)), 240)

    def test_cli_mapping_for_missing_run_never_returns_local_path(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "maa_agent").mkdir()
            (root / "maa_agent" / "__main__.py").write_text("", encoding="utf-8")
            (root / "python.exe").write_bytes(b"fixture")
            backend = MaaAgentBackend(root, root / "python.exe", root / "runtime")
            run_id = "0" * 32
            raw_error = f"[Errno 2] No such file or directory: '{root}\\runtime\\runs\\{run_id}\\result.json'"
            completed = subprocess.CompletedProcess([], 1, stdout=json.dumps({"error": raw_error}).encode(), stderr=b"")
            with patch.object(maa_control.subprocess, "run", return_value=completed) as invoked:
                result = backend.poll(run_id)
            self.assertEqual(result, {"ok": False, "error": {"code": "maa_run_not_found", "message": "未找到该 Maa-Agent run_id 的记录；请核对任务编号，不会自动创建任务"}})
            self.assertNotIn(str(root), json.dumps(result, ensure_ascii=False))
            self.assertNotIn("result.json", json.dumps(result, ensure_ascii=False))
            self.assertEqual(invoked.call_args.args[0][-2:], ["poll", run_id])
            self.assertFalse((root / "runtime").exists())

    def test_other_real_cli_errors_are_sanitized_and_limited_before_model_sees_them(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "maa_agent").mkdir()
            (root / "maa_agent" / "__main__.py").write_text("", encoding="utf-8")
            (root / "python.exe").write_bytes(b"fixture")
            backend = MaaAgentBackend(root, root / "python.exe", root / "runtime")
            user = "fixture" + "_user_42"
            raw_error = "Cannot read " + "/home/" + user + "/private/profile.json: " + "detail " * 100
            completed = subprocess.CompletedProcess([], 1, stdout=json.dumps({"error": raw_error}).encode(), stderr=b"")
            with patch.object(maa_control.subprocess, "run", return_value=completed):
                result = backend.cancel("a" * 32)
            self.assertEqual(result["error"]["code"], "maa_cli_error")
            message = result["error"]["message"]
            self.assertNotIn(user, message)
            self.assertNotIn("/home", message)
            self.assertIn("<local-path>", message)
            self.assertLessEqual(len(message), 240)

    def test_prepare_is_side_effect_free_and_describes_actions_and_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            tools, _, calls, args = self._fixture(temp)
            plan = tools.prepare_start(json.dumps(args))
            self.assertTrue(plan["ok"])
            self.assertTrue(plan["approval_required"])
            self.assertEqual(calls, [])
            text = "\n".join(plan["details"])
            self.assertIn("SkillDaemon×1", text)
            self.assertIn(plan["job_sha256"][:12], text)
            self.assertIn("SHA-256", text)

    def test_rejects_wrong_shape_stage_mismatch_unsupported_action_and_oversize(self):
        with tempfile.TemporaryDirectory() as temp:
            tools, root, calls, args = self._fixture(temp, {})
            self.assertEqual(tools.prepare_start(json.dumps(args))["error"]["code"], "job_stage_mismatch")
            for job, code in [
                ({"stage_name": "AUR-EX-02", "actions": [{"type": "SkillDaemon"}]}, "job_stage_mismatch"),
                ({"stage_name": "AUR-EX-01", "actions": []}, "invalid_job_actions"),
                ({"stage_name": "AUR-EX-01", "actions": [{"type": "Command"}]}, "invalid_job_actions"),
                ({"stage_name": "AUR-EX-01", "actions": ["Deploy"]}, "invalid_job_actions"),
                ({"stage_name": "AUR-EX-01", "actions": [{"type": "Deploy"}] * 1001}, "invalid_job_actions"),
                ({"stage_name": "../x", "actions": [{"type": "Deploy"}]}, "job_stage_mismatch"),
            ]:
                (root / "demo-job.json").write_text(json.dumps(job), encoding="utf-8")
                self.assertFalse(tools.prepare_start(json.dumps(args))["ok"], job)
            (root / "demo-job.json").write_bytes(b" " * 2_000_001)
            self.assertEqual(tools.prepare_start(json.dumps(args))["error"]["code"], "invalid_job_file")
            self.assertEqual(calls, [])

    def test_screen_actions_are_flagged_for_human_review_but_not_executed_by_prepare(self):
        with tempfile.TemporaryDirectory() as temp:
            tools, _, calls, args = self._fixture(temp, {"stage_name": "aur-ex-01", "actions": [{"type": "Click", "x": 1, "y": 2}, {"type": "Deploy"}]})
            plan = tools.prepare_start(json.dumps(args))
            self.assertTrue(plan["ok"])
            self.assertIn("Click/Swipe", "\n".join(plan["details"]))
            self.assertIn("Click×1", "\n".join(plan["details"]))
            self.assertEqual(calls, [])

    def test_unchanged_job_executes_once_only_with_explicit_approval_and_matching_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            tools, _, calls, args = self._fixture(temp)
            plan = tools.prepare_start(json.dumps(args))
            self.assertFalse(tools.execute_approved_start(plan["arguments"], approved=False, expected_sha256=plan["job_sha256"])["ok"])
            denied = tools.execute_approved_start(plan["arguments"], approved="yes", expected_sha256=plan["job_sha256"])
            self.assertEqual(denied["error"]["code"], "approval_denied")
            self.assertEqual(calls, [])
            self.assertEqual(tools.execute_approved_start(plan["arguments"], approved=True, expected_sha256="0" * 64)["error"]["code"], "job_changed_after_approval")
            self.assertEqual(calls, [])
            result = tools.execute_approved_start(plan["arguments"], approved=True, expected_sha256=plan["job_sha256"])
            self.assertTrue(result["ok"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0], "run-copilot")

    def test_job_replaced_or_deleted_after_approval_never_executes(self):
        with tempfile.TemporaryDirectory() as temp:
            tools, root, calls, args = self._fixture(temp)
            plan = tools.prepare_start(json.dumps(args))
            (root / "demo-job.json").write_text(json.dumps({"stage_name": "AUR-EX-01", "actions": [{"type": "Retreat"}]}), encoding="utf-8")
            changed = tools.execute_approved_start(plan["arguments"], approved=True, expected_sha256=plan["job_sha256"])
            self.assertEqual(changed["error"]["code"], "job_changed_after_approval")
            self.assertEqual(calls, [])
            (root / "demo-job.json").unlink()
            deleted = tools.execute_approved_start(plan["arguments"], approved=True, expected_sha256=plan["job_sha256"])
            self.assertEqual(deleted["error"]["code"], "invalid_job_file")
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
