import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_data  # noqa: E402
from worker import DataWorker  # noqa: E402


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    value = None
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError(f"condition not reached before timeout; last value: {value!r}")


def _stop(worker):
    worker.stop()
    worker.join(timeout=3.0)


class DemoFallbackWorkerTests(unittest.TestCase):
    def test_clean_install_shows_labeled_original_demo_without_real_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            profile = root / "empty-profile"
            profile.mkdir()
            project = root / "tools" / "Maa2FrostlineInstalled"
            project.mkdir(parents=True)
            env = {"LOCALAPPDATA": str(profile), "APPDATA": str(profile)}
            # Simulate a machine without any workspace data. Without this seam the
            # local verifier's temp folder can sit inside the developer checkout,
            # where discovering real data would be correct production behavior.
            with patch("progress._find_workspace_root", return_value=None), patch.dict(os.environ, env, clear=False):
                for name in ("MAA2_HOME", "ARK_STAGE_TABLE", "ARK_RUNTIME_DIR", "ARK_MANUAL_STATE"):
                    os.environ.pop(name, None)
                worker = DataWorker(project, interval=0.05)
                worker.start()
                try:
                    snapshot = _wait_for(lambda: (lambda pair: pair[0] if pair[0] else None)(worker.get()))
                    error = worker.get()[1]
                    self.assertIsNone(error)
                    self.assertEqual(snapshot["source_mode"], "demo")
                    self.assertEqual(snapshot["demo_notice"], demo_data.DEMO_NOTICE)
                    self.assertIn("虚构", snapshot["demo_notice"])
                    self.assertEqual(snapshot["chapter"]["chapter"]["title"], "极光航线")
                    self.assertEqual(snapshot["chapter"]["chapter"]["cleared_entries"], 15)
                    self.assertEqual(snapshot["overview"]["current_chapter_key"], "demo_aurora")
                    self.assertIn("stage_table_not_configured", snapshot["real_problem"])
                    self.assertEqual(snapshot["guard_warnings"], [])
                    worker.set_selected("demo_tide")
                    selected = _wait_for(lambda: (lambda s: s if s and s.get("selected_key") == "demo_tide" else None)(worker.get()[0]))
                    self.assertEqual(selected["chapter"]["chapter"]["title"], "潮汐档案")
                    self.assertEqual(selected["overview"]["chapter"]["title"], "极光航线")
                finally:
                    _stop(worker)
                    self.assertFalse(worker.is_alive())

    def test_real_data_appears_automatically_and_replaces_demo_without_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            home = root / "maa2-home"
            home.mkdir()
            (home / "runtime" / "runs").mkdir(parents=True)
            project = root / "installed"
            project.mkdir()
            with patch.dict(os.environ, {"MAA2_HOME": str(home)}, clear=False):
                for name in ("ARK_STAGE_TABLE", "ARK_RUNTIME_DIR", "ARK_MANUAL_STATE"):
                    os.environ.pop(name, None)
                worker = DataWorker(project, interval=0.05)
                worker.start()
                try:
                    demo = _wait_for(lambda: (lambda s: s if s and s.get("source_mode") == "demo" else None)(worker.get()[0]))
                    self.assertIn("stage_table_not_configured", demo["real_problem"])
                    worker.set_selected("demo_frost")
                    _wait_for(lambda: (lambda s: s if s and s.get("selected_key") == "demo_frost" else None)(worker.get()[0]))
                    fixture = {
                        "stages": {
                            "act47side_01": {
                                "stageId": "act47side_01",
                                "code": "FIX-01",
                                "name": "原创测试虚构关卡",
                                "stageType": "ACTIVITY",
                                "difficulty": "NORMAL",
                            }
                        }
                    }
                    (home / "stage_table.json").write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
                    real = _wait_for(lambda: (lambda s: s if s and s.get("source_mode") == "real" else None)(worker.get()[0]))
                    error = worker.get()[1]
                    self.assertIsNone(error)
                    self.assertEqual(real["overview"]["current_chapter_key"], "act47side")
                    self.assertEqual(real["chapter"]["chapter"]["key"], "act47side")
                    self.assertEqual(real["chapter"]["chapter"]["title"], "活动 FIX")
                    self.assertNotIn("demo_notice", real)
                    self.assertEqual(real["selected_requested"], "demo_frost")
                    self.assertNotEqual(real["selected_key"], "demo_frost")
                    self.assertEqual(real["overview"]["overview"]["total_entries"], 1)
                    self.assertEqual(real["overview"]["overview"]["demo"] if "demo" in real["overview"]["overview"] else False, False)
                finally:
                    _stop(worker)
                    self.assertFalse(worker.is_alive())


if __name__ == "__main__":
    unittest.main()
