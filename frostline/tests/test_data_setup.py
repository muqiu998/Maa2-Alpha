import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import data_setup  # noqa: E402
from worker import DataWorker  # noqa: E402


class DataSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.stage = self.root / "data" / "stage_table.json"
        self.stage.parent.mkdir()
        self.stage.write_text(json.dumps({"stages": {"main_01-07": {"stageId": "main_01-07"}}}), encoding="utf-8")
        self.runtime = self.root / "maa-agent" / ".runtime"
        (self.runtime / "runs").mkdir(parents=True)
        self.manual = self.root / "ark-progress-state.json"
        self.manual.write_text(json.dumps({"verified": {}}), encoding="utf-8")
        self.config = self.root / "installed" / "config.json"

    def tearDown(self):
        self.temporary.cleanup()

    def test_validate_resolves_existing_paths_and_optional_manual(self):
        result = data_setup.validate_selection(f' "{self.stage}" ', self.runtime, self.manual)
        self.assertEqual(Path(result["stage_table_path"]), self.stage.resolve())
        self.assertEqual(Path(result["runtime_dir"]), self.runtime.resolve())
        self.assertEqual(Path(result["manual_state_path"]), self.manual.resolve())
        self.assertNotIn("manual_state_path", data_setup.validate_selection(self.stage, self.runtime))

    def test_save_creates_atomic_config_and_preserves_unrelated_options(self):
        self.config.parent.mkdir()
        self.config.write_text(json.dumps({"chapter_titles_file": "C:/titles.json", "fallback": "act1"}), encoding="utf-8")
        saved = data_setup.save_selection(self.config, self.stage, self.runtime, self.manual)
        self.assertEqual(saved["chapter_titles_file"], "C:/titles.json")
        loaded = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(Path(loaded["stage_table_path"]), self.stage.resolve())
        self.assertEqual(Path(loaded["runtime_dir"]), self.runtime.resolve())
        self.assertEqual(Path(loaded["manual_state_path"]), self.manual.resolve())
        leftovers = list(self.config.parent.glob("*.tmp"))
        self.assertEqual(leftovers, [])

    def test_update_without_manual_keeps_existing_manual_mapping(self):
        data_setup.save_selection(self.config, self.stage, self.runtime, self.manual)
        data_setup.save_selection(self.config, self.stage, self.runtime, None)
        loaded = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual(Path(loaded["manual_state_path"]), self.manual.resolve())

    def test_invalid_inputs_fail_without_writing_or_replacing_config(self):
        cases = [
            (None, self.runtime, None, "请选择关卡表"),
            (self.stage, None, None, "请选择 MAA 运行目录"),
            (self.root / "missing.json", self.runtime, None, "关卡表文件不存在"),
            (self.stage, self.root / "missing-runtime", None, "MAA 运行目录不存在"),
            (self.stage, self.runtime, self.root / "missing-manual.json", "手动补录文件不存在"),
        ]
        for stage, runtime, manual, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, message):
                    data_setup.save_selection(self.config, stage, runtime, manual)
                self.assertFalse(self.config.exists())
        self.config.parent.mkdir(exist_ok=True)
        self.config.write_text('{"keep": true}', encoding="utf-8")
        invalid = self.root / "invalid.json"
        invalid.write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "关卡表不是有效 JSON"):
            data_setup.save_selection(self.config, invalid, self.runtime)
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8")), {"keep": True})
        self.assertEqual(list(self.config.parent.glob("*.tmp")), [])

    def test_empty_or_non_object_stage_and_bad_manual_are_rejected(self):
        for content, message in [("[]", "顶层应为非空对象"), ("{}", "顶层应为非空对象")]:
            self.stage.write_text(content, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, message):
                data_setup.validate_selection(self.stage, self.runtime)
        self.stage.write_text('{"stages": {}}', encoding="utf-8")
        bad_manual = self.root / "bad-manual.json"
        bad_manual.write_text('"just a string"', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "对象或数组"):
            data_setup.validate_selection(self.stage, self.runtime, bad_manual)


class NativeDialogBindingTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows dialog ABI test")
    def test_shell_pidl_return_is_pointer_sized(self):
        import ctypes

        self.assertIs(data_setup._shell32.SHBrowseForFolderW.restype, ctypes.c_void_p)
        self.assertEqual(len(data_setup._shell32.SHBrowseForFolderW.argtypes), 1)


class WorkerReloadTests(unittest.TestCase):
    def test_worker_can_stop_join_and_report_not_alive_for_reload(self):
        import time

        with tempfile.TemporaryDirectory() as temp:
            runtime = Path(temp) / "runtime"
            runtime.mkdir()
            worker = DataWorker(Path(temp) / "installed", interval=10.0, runtime_dir=runtime)
            worker.start()
            time.sleep(0.2)
            self.assertTrue(worker.is_alive())
            worker.stop()
            worker.join(timeout=3.0)
            self.assertFalse(worker.is_alive())
            self.assertTrue(worker._stop_event.is_set())


if __name__ == "__main__":
    unittest.main()
