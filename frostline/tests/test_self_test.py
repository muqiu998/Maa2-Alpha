from pathlib import Path
import importlib.util
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
HAS_IMGUI = importlib.util.find_spec("imgui_bundle") is not None
if HAS_IMGUI:
    import main  # noqa: E402
else:
    main = None


@unittest.skipUnless(HAS_IMGUI, "requires imgui-bundle from frostline/requirements.txt")
class FirstRunStateTests(unittest.TestCase):
    def test_initial_loading_only_before_first_result_or_error(self):
        self.assertTrue(main.is_initial_loading(None, None))
        self.assertFalse(main.is_initial_loading(None, "stage_table_not_configured: missing"))
        self.assertFalse(main.is_initial_loading({"overview": {}}, None))
        self.assertFalse(main.is_initial_loading({"overview": {}}, "temporary error"))


@unittest.skipUnless(HAS_IMGUI, "requires imgui-bundle from frostline/requirements.txt")
class PackagedSelfTest(unittest.TestCase):
    def test_self_test_checks_original_assets_without_writing_settings(self):
        settings = main.SETTINGS_PATH
        before = settings.stat().st_mtime_ns if settings.exists() else None
        report = main.self_test()
        after = settings.stat().st_mtime_ns if settings.exists() else None
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["version"], main.VERSION)
        self.assertEqual(report["themes"][0], "nightfall")
        self.assertTrue(report["theme_assets_present"])
        self.assertTrue(report["icon_present"])
        self.assertTrue(report["confirm_job_delete_default"])
        self.assertTrue(report["demo"]["available"])
        self.assertFalse(report["demo"]["requires_network"])
        self.assertFalse(report["demo"]["is_real_progress"])
        self.assertIn("虚构", report["demo"]["notice"])
        self.assertEqual(report["demo"]["current_code"], "AUR-EX-04")
        self.assertEqual(report["ai"]["providers"], ["openai_compatible", "dsh"])
        self.assertTrue(report["ai"]["direct_chat"])
        self.assertEqual(report["ai"]["readonly_tools"], ["get_progress_overview", "list_chapters", "get_current_chapter_stages"])
        self.assertEqual(report["ai"]["approval_gated_tools"], ["maa_start_copilot"])
        self.assertFalse(report["ai"]["write_tools_without_approval"])
        self.assertTrue(report["ai"]["approval_required_for_start"])
        self.assertIn("maa_agent_available_in_runtime", report["ai"])
        self.assertEqual((report["demo"]["cleared"], report["demo"]["total"]), (15, 17))
        self.assertEqual(before, after)
        self.assertEqual(report["settings_existed_before_test"], settings.exists())


if __name__ == "__main__":
    unittest.main()
