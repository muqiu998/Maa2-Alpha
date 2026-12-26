from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_log import AuditLog  # noqa: E402


class AuditLogTests(unittest.TestCase):
    def test_records_only_whitelisted_metadata_and_never_messages_or_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            log = AuditLog(Path(temp) / "ai_audit.jsonl")
            self.assertTrue(log.record("tool_call", tool="maa_start_copilot", ok=True, approval="approved", approval_id="abc", round=1, scope="control", api_key="sk-never-write", messages=["private chat"], result="private tool output", path="C:/private/file.json"))
            raw = (Path(temp) / "ai_audit.jsonl").read_text(encoding="utf-8")
            item = json.loads(raw)
            self.assertEqual(item["event"], "tool_call")
            self.assertEqual(item["tool"], "maa_start_copilot")
            self.assertIs(item["ok"], True)
            self.assertEqual(item["approval"], "approved")
            self.assertEqual(item["round"], 1)
            self.assertEqual(set(item), {"ts", "event", "tool", "ok", "approval", "approval_id", "round", "scope"})
            for forbidden in ("sk-never-write", "private chat", "private tool output", "C:/private"):
                self.assertNotIn(forbidden, raw)

    def test_bad_event_or_nonfinite_values_are_rejected_or_dropped(self):
        with tempfile.TemporaryDirectory() as temp:
            log = AuditLog(Path(temp) / "audit.jsonl")
            self.assertFalse(log.record("bad event with spaces", tool="x"))
            self.assertTrue(log.record("tool_call", tool="x", ok=False, round=float("nan"), nested={"secret": "nope"}))
            item = log.read()[-1]
            self.assertNotIn("round", item)
            self.assertNotIn("nested", item)
            self.assertIs(item["ok"], False)

    def test_rotation_keeps_bounded_local_files_and_read_skips_bad_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "audit.jsonl"
            log = AuditLog(path, max_bytes=4096)
            for index in range(90):
                self.assertTrue(log.record("tool_call", tool="get_progress_overview", ok=True, round=index))
            self.assertTrue(path.exists())
            self.assertTrue(path.with_name("audit.jsonl.1").exists())
            self.assertLessEqual(path.stat().st_size, 4096)
            self.assertGreater(len(log.read()), 0)
            with path.open("a", encoding="utf-8") as handle:
                handle.write("not-json\n")
            self.assertTrue(all(isinstance(item, dict) for item in log.read()))
            self.assertGreaterEqual(len(log.read()), 1)

    def test_unwritable_audit_target_never_raises(self):
        with tempfile.TemporaryDirectory() as temp:
            blocker = Path(temp) / "not-a-directory"
            blocker.write_text("x", encoding="utf-8")
            log = AuditLog(blocker / "audit.jsonl")
            self.assertFalse(log.record("tool_call", tool="x", ok=True))
            self.assertEqual(log.read(), [])


if __name__ == "__main__":
    unittest.main()
