import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_health  # noqa: E402


def write_result(runtime: Path, name: str, data, mtime: float):
    folder = runtime / "runs" / name
    folder.mkdir(parents=True)
    path = folder / "result.json"
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.utime(path, (mtime, mtime))
    return path


class GuardWarningTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.runtime = Path(self.temporary.name) / "runtime"
        self.runtime.mkdir()

    def tearDown(self):
        self.temporary.cleanup()

    def test_no_runtime_or_warnings_returns_empty(self):
        self.assertEqual(run_health.recent_guard_warnings(self.runtime), [])
        self.assertIsNone(run_health.latest_guard_health(self.runtime))
        write_result(self.runtime, "healthy", {
            "run_id": "a" * 32, "context": {"expected_stage": "HE-EX-7"},
            "attempts": [{"guard": {"health": "protecting", "error_count": 0, "reads": 12, "degraded_events": 0}}],
        }, 100.0)
        self.assertEqual(run_health.recent_guard_warnings(self.runtime), [])

    def test_degraded_versions_are_reported_first_from_newest_runs(self):
        write_result(self.runtime, "old", {
            "run_id": "b" * 32, "context": {"expected_stage": "HE-8"},
            "guard_degraded_attempts": [{"attempt": 1, "health": "degraded", "error_count": 3, "reads": 0}],
        }, 100.0)
        write_result(self.runtime, "new", {
            "run_id": "c" * 32, "context": {"expected_stage": "HE-EX-7"},
            "guard_degraded_attempts": [
                {"attempt": 1, "health": "recovered_after_degraded", "error_count": 4, "reads": 9},
                {"attempt": 2, "health": "awaiting_baseline", "error_count": 0, "reads": 0},
                {"attempt": 3, "health": "healthy-looking-but-not-allowed", "error_count": 0, "reads": 5},
            ],
        }, 200.0)
        warnings = run_health.recent_guard_warnings(self.runtime, report_limit=10)
        self.assertEqual(len(warnings), 3)
        self.assertEqual(warnings[0]["code"], "HE-EX-7")
        self.assertEqual(warnings[0]["run_id"], "c" * 32)
        self.assertEqual(warnings[0]["health"], "recovered_after_degraded")
        self.assertIn("读图曾降级后恢复", warnings[0]["message"])
        self.assertEqual(warnings[1]["health"], "awaiting_baseline")
        self.assertIn("未建立有效生命基线", warnings[1]["message"])
        self.assertEqual(warnings[2]["code"], "HE-8")
        self.assertIn("连续读图失败", warnings[2]["message"])
        self.assertEqual(len(run_health.recent_guard_warnings(self.runtime, report_limit=1)), 1)

    def test_legacy_top_level_warning_is_supported(self):
        write_result(self.runtime, "legacy", {
            "run_id": "d" * 32, "context": {"expected_stage": "14-1"},
            "guard_warning": "guard_degraded: synthetic warning text is not displayed verbatim",
            "after": {"recognized_text": "untrusted OCR must never appear"},
            "guard": {"health": "recovered_after_degraded", "error_count": 3, "reads": 2},
        }, 100.0)
        warnings = run_health.recent_guard_warnings(self.runtime)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["health"], "recovered_after_degraded")
        self.assertIn("14-1", warnings[0]["message"])
        self.assertNotIn("untrusted OCR", warnings[0]["message"])
        self.assertNotIn("synthetic warning text", warnings[0]["message"])

    def test_malformed_and_untrusted_labels_are_skipped_or_sanitized(self):
        write_result(self.runtime, "broken", "{not-json", 300.0)
        write_result(self.runtime, "list", "[]", 250.0)
        write_result(self.runtime, "weird", {
            "run_id": "x" * 80 + "\nINJECT", "context": {"expected_stage": "HE-8\n伪造行" + "超长" * 30},
            "guard": "not-a-dict", "guard_warning": "guard_degraded",
        }, 220.0)
        warnings = run_health.recent_guard_warnings(self.runtime)
        self.assertEqual(len(warnings), 1)
        self.assertNotIn("\n", warnings[0]["message"])
        self.assertNotIn("INJECT", warnings[0]["run_id"])
        self.assertEqual(warnings[0]["run_id"], "x" * 64)
        self.assertLessEqual(len(warnings[0]["code"]), 32)

    def test_latest_guard_health_reads_newest_attempt_only(self):
        write_result(self.runtime, "first", {
            "run_id": "e" * 32, "context": {"expected_stage": "HE-8"},
            "attempts": [{"guard": {"health": "degraded", "error_count": 3, "reads": 0, "degraded_events": 1}},
                         {"guard": {"health": "protecting", "error_count": 0, "reads": 20, "degraded_events": 0}}],
        }, 100.0)
        latest = run_health.latest_guard_health(self.runtime)
        self.assertEqual(latest, {"run_id": "e" * 32, "code": "HE-8", "health": "protecting", "degraded_events": 0, "error_count": 0, "reads": 20})
        self.assertEqual(run_health.recent_guard_warnings(self.runtime), [])


if __name__ == "__main__":
    unittest.main()
