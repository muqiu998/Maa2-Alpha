from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_data  # noqa: E402


class OriginalDemoDataTests(unittest.TestCase):
    NOW = datetime(2026, 1, 15, 12, 0, tzinfo=timezone.utc).timestamp()

    def test_demo_is_explicitly_labeled_and_deterministic_for_a_given_time(self):
        first = demo_data.build_demo_snapshot(now=self.NOW)
        second = demo_data.build_demo_snapshot(now=self.NOW)
        self.assertEqual(first, second)
        self.assertEqual(first["source_mode"], "demo")
        self.assertEqual(first["demo_notice"], demo_data.DEMO_NOTICE)
        self.assertIn("虚构", first["demo_notice"])
        self.assertTrue(first["overview"]["overview"]["demo"])
        self.assertEqual(first["generated_at"], "2026-01-15T12:00:00Z")
        self.assertEqual(first["loaded_at"], self.NOW)

    def test_overview_counts_are_derived_consistently_from_fictional_stages(self):
        state = demo_data.build_demo_state(now=self.NOW)
        overview = state["overview"]
        summaries = state["chapters"]["events"] + state["chapters"]["mainline"]
        self.assertEqual(overview["total_chapters"], len(summaries))
        self.assertEqual(overview["total_entries"], sum(item["entry_count"] for item in summaries))
        self.assertEqual(overview["activity_chapters"], 3)
        self.assertEqual(overview["mainline_chapters"], 2)
        self.assertEqual(state["current_chapter_key"], "demo_aurora")
        self.assertEqual(state["chapter"]["key"], "demo_aurora")
        for key in ("demo_aurora", "demo_tide", "demo_frost", "demo_main_01", "demo_main_02"):
            chapter = demo_data.build_demo_state(key, self.NOW)["chapter"]
            self.assertEqual(chapter["key"], key)
            variants = []
            for section in chapter["sections"]:
                for stage in section["stages"]:
                    variants.extend(v for v in (stage["normal"], stage["raid"], stage["hard"]) if v)
                    variants.extend(stage["extras"])
            self.assertEqual(chapter["entry_count"], len(variants))
            self.assertEqual(chapter["cleared_entries"], sum(bool(v["cleared"]) for v in variants))
            self.assertEqual(sum(c["total"] for c in chapter["categories"]), len(variants))
            self.assertEqual(sum(c["cleared"] for c in chapter["categories"]), chapter["cleared_entries"])
        aurora = demo_data.build_demo_state(now=self.NOW)["chapter"]
        self.assertEqual((aurora["cleared_entries"], aurora["entry_count"]), (15, 17))
        self.assertEqual(aurora["current"]["code"], "AUR-EX-04")
        self.assertEqual(aurora["current"]["mode"], "normal")
        self.assertTrue(aurora["current"]["cleared"])
        self.assertEqual(aurora["current"]["stars"], 3)

    def test_ready_install_experience_covers_cleared_failed_unknown_and_empty(self):
        overview = demo_data.build_demo_state(now=self.NOW)
        states = set()
        for group in overview["chapters"].values():
            for summary in group:
                chapter = demo_data.build_demo_state(summary["key"], self.NOW)["chapter"]
                for section in chapter["sections"]:
                    for stage in section["stages"]:
                        for mode in ("normal", "raid", "hard"):
                            variant = stage[mode]
                            if variant:
                                states.add("cleared" if variant["cleared"] else variant["last_attempt_status"] or "pending")
        self.assertTrue({"cleared", "failed", "unknown", "pending"} <= states)
        self.assertTrue(any(not item["has_records"] for item in overview["chapters"]["mainline"]))

    def test_all_demo_records_are_synthetic_and_do_not_point_to_local_files(self):
        state = demo_data.build_demo_state(now=self.NOW)
        allowed_prefixes = ("AUR-", "TID-", "FRM-", "LUM-")
        self.assertTrue(state["sources"]["stage_table"].startswith("内置原创演示"))
        self.assertIn("未读取本机", state["sources"]["runtime"])
        for group in state["chapters"].values():
            for summary in group:
                chapter = demo_data.build_demo_state(summary["key"], self.NOW)["chapter"]
                current = chapter.get("current")
                if current:
                    self.assertTrue(current["code"].startswith(allowed_prefixes))
                    self.assertTrue(current["run_id"].startswith("demo-"))
                    self.assertEqual(current["cleared_source"] if current["cleared"] else None, demo_data.DEMO_SOURCE if current["cleared"] else None)
                for section in chapter["sections"]:
                    for stage in section["stages"]:
                        self.assertTrue(stage["code"].startswith(allowed_prefixes))
                        self.assertNotIn(":", stage["name"])
                        for mode in ("normal", "raid", "hard"):
                            variant = stage[mode]
                            if variant and variant["source"] is not None:
                                self.assertEqual(variant["source"], demo_data.DEMO_SOURCE)
                                self.assertTrue(variant["stage_id"].startswith("demo_"))
                        self.assertNotIn("/", str(stage))

    def test_selection_is_validated_and_returned_values_are_not_shared_between_calls(self):
        selected = demo_data.build_demo_snapshot("demo_tide", "real unavailable", self.NOW)
        self.assertEqual(selected["overview"]["current_chapter_key"], "demo_aurora")
        self.assertEqual(selected["chapter"]["chapter"]["key"], "demo_tide")
        self.assertEqual(selected["selected_requested"], "demo_tide")
        self.assertEqual(selected["selected_key"], "demo_tide")
        self.assertEqual(selected["real_problem"], "real unavailable")
        self.assertNotEqual(selected["overview"]["chapter"]["key"], selected["chapter"]["chapter"]["key"])
        fallback = demo_data.build_demo_snapshot("not-a-demo-chapter", None, self.NOW)
        self.assertEqual(fallback["selected_key"], "demo_aurora")
        fallback["overview"]["chapter"]["title"] = "mutated"
        self.assertEqual(demo_data.build_demo_snapshot(now=self.NOW)["overview"]["chapter"]["title"], "极光航线")


if __name__ == "__main__":
    unittest.main()
