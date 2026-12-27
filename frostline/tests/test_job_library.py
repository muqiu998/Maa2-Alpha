import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from job_library import DeleteConfirmation, JOB_DELETE_CONFIRM_SECONDS, JobLibrary  # noqa: E402
HAS_IMGUI = importlib.util.find_spec("imgui_bundle") is not None
if HAS_IMGUI:
    import main  # noqa: E402
else:
    main = None


def write_job(path: Path, marker: str = "test"):
    path.write_text(json.dumps({"stage_name": "HE-8", "actions": [{"type": "SkillDaemon"}], "marker": marker}), encoding="utf-8")


class DeleteConfirmationTests(unittest.TestCase):
    def test_first_click_arms_and_second_matching_click_within_window_executes(self):
        confirmation = DeleteConfirmation(timeout=6.0)
        self.assertFalse(confirmation.request("single", "a.json", 100.0))
        self.assertTrue(confirmation.is_pending("single", "a.json", 105.0))
        self.assertTrue(confirmation.request("single", "a.json", 105.0))
        self.assertIsNone(confirmation.pending)
        self.assertFalse(confirmation.is_pending("single", "a.json", 105.0))

    def test_different_target_or_expired_click_rearms_without_executing(self):
        confirmation = DeleteConfirmation(timeout=6.0)
        self.assertFalse(confirmation.request("single", "a.json", 10.0))
        self.assertFalse(confirmation.request("single", "b.json", 11.0))
        self.assertTrue(confirmation.is_pending("single", "b.json", 12.0))
        self.assertFalse(confirmation.is_pending("single", "a.json", 12.0))
        self.assertFalse(confirmation.is_pending("all", "b.json", 12.0))
        self.assertFalse(confirmation.request("single", "b.json", 17.001))
        self.assertTrue(confirmation.is_pending("single", "b.json", 22.0))
        self.assertTrue(confirmation.request("single", "b.json", 22.0))

    def test_bulk_action_is_distinct_and_cancel_clears_pending(self):
        confirmation = DeleteConfirmation(timeout=JOB_DELETE_CONFIRM_SECONDS)
        self.assertFalse(confirmation.request("all", "all", 1.0))
        self.assertFalse(confirmation.is_pending("single", "all", 2.0))
        confirmation.cancel()
        self.assertFalse(confirmation.is_pending("all", "all", 2.0))
        self.assertFalse(confirmation.request("all", "all", 2.0))


@unittest.skipUnless(HAS_IMGUI, "requires imgui-bundle from frostline/requirements.txt")
class SettingsDeletionDefaultTests(unittest.TestCase):
    def test_new_profile_defaults_to_two_click_confirmation(self):
        with tempfile.TemporaryDirectory() as temp:
            settings = main.Settings(Path(temp) / "missing-settings.json")
        self.assertTrue(settings["confirm_job_delete"])
        self.assertEqual(settings["theme"], "nightfall")

    def test_legacy_profile_without_key_preserves_one_click_preference_and_saves_it(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "settings.json"
            path.write_text(json.dumps({"theme": "nightfall", "font_scale": 1.3}), encoding="utf-8")
            settings = main.Settings(path)
            self.assertFalse(settings["confirm_job_delete"])
            self.assertEqual(settings["font_scale"], 1.3)
            settings.save()
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertFalse(saved["confirm_job_delete"])

    def test_explicit_confirmation_preference_is_respected(self):
        for value in (True, False):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "settings.json"
                path.write_text(json.dumps({"confirm_job_delete": value}), encoding="utf-8")
                settings = main.Settings(path)
                self.assertIs(settings["confirm_job_delete"], value)


@unittest.skipUnless(HAS_IMGUI, "requires imgui-bundle from frostline/requirements.txt")
class JobDeleteFooterTests(unittest.TestCase):
    def test_footer_matches_two_click_mode_and_never_claims_immediate_deletion(self):
        footer = main.job_delete_footer(True)
        self.assertIn("6 秒内再次点击确认", footer)
        self.assertIn("才会永久删除", footer)
        self.assertNotIn("直接永久删除", footer)
        self.assertNotIn("点击一次就会", footer)

    def test_footer_explains_opt_out_mode(self):
        footer = main.job_delete_footer(False)
        self.assertIn("已关闭二次确认", footer)
        self.assertIn("点击一次就会永久删除", footer)
        self.assertNotIn("再次点击确认", footer)


class JobLibrarySafetyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        self.library = JobLibrary(self.runtime)

    def tearDown(self):
        self.temporary.cleanup()

    def test_lists_and_permanently_deletes_only_valid_top_level_jobs(self):
        first = self.runtime / "job-one.json"
        second = self.runtime / "job-二.json"
        write_job(first, "one")
        write_job(second, "two")
        non_job = self.runtime / "notes.json"
        non_job.write_text('{"note":"keep"}', encoding="utf-8")
        nested = self.runtime / "runs" / "abc"
        nested.mkdir(parents=True)
        nested_result = nested / "result.json"
        nested_result.write_text('{"executor":"completed"}', encoding="utf-8")
        self.assertEqual({job["name"] for job in self.library.list_jobs(force=True)}, {"job-one.json", "job-二.json"})

        ok, message = self.library.delete_job(str(first))
        self.assertTrue(ok, message)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        ok, _ = self.library.delete_job(str(non_job))
        self.assertFalse(ok)
        self.assertTrue(non_job.exists())
        ok, _ = self.library.delete_job(str(nested_result))
        self.assertFalse(ok)
        self.assertTrue(nested_result.exists())

    def test_delete_all_keeps_results_nonjobs_and_outside_files(self):
        write_job(self.runtime / "a.json")
        write_job(self.runtime / "b.json")
        non_job = self.runtime / "keep.json"
        non_job.write_text("{}", encoding="utf-8")
        outside = self.root / "outside-job.json"
        write_job(outside)
        result_dir = self.runtime / "runs" / "r1"
        result_dir.mkdir(parents=True)
        result_file = result_dir / "copilot.json"
        write_job(result_file)
        deleted, failures = self.library.delete_all_jobs()
        self.assertEqual((deleted, failures), (2, []))
        self.assertEqual(self.library.list_jobs(force=True), [])
        self.assertTrue(non_job.exists())
        self.assertTrue(outside.exists())
        self.assertTrue(result_file.exists())
        ok, _ = self.library.delete_job(str(outside))
        self.assertFalse(ok)
        self.assertTrue(outside.exists())

    def test_active_run_blocks_single_and_bulk_deletion(self):
        job = self.runtime / "active.json"
        write_job(job)
        active = self.runtime / "runs" / "active-run"
        active.mkdir(parents=True)
        result = active / "result.json"
        result.write_text('{"executor":"running"}', encoding="utf-8")
        now = time.time()
        os.utime(result, (now, now))
        self.assertEqual(self.library.active_run(), "active-run")
        ok, message = self.library.delete_job(str(job))
        self.assertFalse(ok)
        self.assertIn("正在运行", message)
        deleted, failures = self.library.delete_all_jobs()
        self.assertEqual(deleted, 0)
        self.assertTrue(failures)
        self.assertTrue(job.exists())

    def test_symlink_job_pointing_to_valid_external_file_is_refused(self):
        outside = self.root / "outside.json"
        write_job(outside, "outside")
        link = self.runtime / "linked.json"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"symlink creation unavailable: {error}")
        ok, message = self.library.delete_job(str(link))
        self.assertFalse(ok)
        self.assertIn("符号链接", message)
        self.assertTrue(outside.exists())
        self.assertTrue(link.is_symlink())

    @unittest.skipUnless(os.name == "nt", "Windows directory junction test")
    def test_windows_junction_is_refused_without_following_it(self):
        import _winapi

        target = self.runtime / "real-jobs"
        target.mkdir()
        outside = target / "outside-valid.json"
        write_job(outside, "outside")
        junction = self.runtime / "junction.json"
        try:
            _winapi.CreateJunction(str(target), str(junction))
        except OSError as error:
            self.skipTest(f"junction creation unavailable: {error}")
        try:
            self.assertTrue(junction.is_junction())
            ok, message = self.library.delete_job(str(junction))
            self.assertFalse(ok)
            self.assertIn("符号链接或目录联接", message)
            self.assertTrue(outside.exists())
            self.assertTrue(junction.exists())
        finally:
            # Remove only the link itself; the target remains for tearDown.
            os.rmdir(junction)


if __name__ == "__main__":
    unittest.main()
