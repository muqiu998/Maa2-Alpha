import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import progress  # noqa: E402


class ProgressConfigTests(unittest.TestCase):
    def test_maa2_home_supplies_all_portable_defaults(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"MAA2_HOME": temp}, clear=False):
            for name in ("ARK_STAGE_TABLE", "ARK_RUNTIME_DIR", "ARK_MANUAL_STATE"):
                os.environ.pop(name, None)
            paths = progress.default_data_paths()
            root = Path(temp).resolve()
            self.assertEqual(Path(paths["stage_table_path"]), root / "stage_table.json")
            self.assertEqual(Path(paths["runtime_dir"]), root / "runtime")
            self.assertEqual(Path(paths["manual_state_path"]), root / "ark-progress-state.json")
            self.assertEqual(Path(paths["chapter_titles_file"]), root / "chapter-titles.json")
            store = progress.ProgressStore({})
            self.assertEqual(Path(store.config["runtime_dir"]), root / "runtime")
            self.assertEqual(Path(store.config["manual_state_path"]), root / "ark-progress-state.json")
            with self.assertRaisesRegex(FileNotFoundError, "stage_table_not_configured") as missing:
                store.get_state()
            self.assertIn("ARK_STAGE_TABLE", str(missing.exception))
            self.assertIn("MAA2_HOME", str(missing.exception))

    def test_individual_environment_overrides_win_over_maa2_home(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
            "MAA2_HOME": temp,
            "ARK_STAGE_TABLE": os.path.join(temp, "custom-stages.json"),
            "ARK_RUNTIME_DIR": os.path.join(temp, "custom-runtime"),
            "ARK_MANUAL_STATE": os.path.join(temp, "custom-manual.json"),
        }, clear=False):
            paths = progress.default_data_paths()
            self.assertEqual(paths["stage_table_path"], os.path.join(temp, "custom-stages.json"))
            self.assertEqual(paths["runtime_dir"], os.path.join(temp, "custom-runtime"))
            self.assertEqual(paths["manual_state_path"], os.path.join(temp, "custom-manual.json"))
            self.assertEqual(paths["chapter_titles_file"], str(Path(temp).resolve() / "chapter-titles.json"))

    def test_source_checkout_layout_is_discovered_relative_to_workspace(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp).resolve()
            project = workspace / "frostline"
            (workspace / "data").mkdir()
            (workspace / "data" / "stage_table.json").write_text("{}", encoding="utf-8")
            (workspace / "maa-agent" / ".runtime").mkdir(parents=True)
            project.mkdir()
            with patch.dict(os.environ, {}, clear=False):
                for name in ("MAA2_HOME", "ARK_STAGE_TABLE", "ARK_RUNTIME_DIR", "ARK_MANUAL_STATE"):
                    os.environ.pop(name, None)
                paths = progress.default_data_paths(project)
            expected = {
                "stage_table_path": workspace / "data" / "stage_table.json",
                "runtime_dir": workspace / "maa-agent" / ".runtime",
                "manual_state_path": workspace / "ark-progress-state.json",
                "chapter_titles_file": workspace / "arknights-progress" / "data" / "chapter-titles.json",
            }
            # Compare structured paths. The old substring assertion was vacuous
            # on Windows because JSON escaping hides backslashes and Unicode.
            self.assertEqual({key: Path(value) for key, value in paths.items()}, expected)

    def test_nested_portable_copy_discovers_complete_workspace_layout(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp).resolve()
            (workspace / "data").mkdir()
            (workspace / "data" / "stage_table.json").write_text("{}", encoding="utf-8")
            (workspace / "maa-agent" / ".runtime" / "runs").mkdir(parents=True)
            project = workspace / "release" / "out" / "Maa2FrostlineInstalled"
            project.mkdir(parents=True)
            with patch.dict(os.environ, {}, clear=False):
                for name in ("MAA2_HOME", "ARK_STAGE_TABLE", "ARK_RUNTIME_DIR", "ARK_MANUAL_STATE"):
                    os.environ.pop(name, None)
                paths = progress.default_data_paths(project)
            self.assertEqual(Path(paths["stage_table_path"]), workspace / "data" / "stage_table.json")
            self.assertEqual(Path(paths["runtime_dir"]), workspace / "maa-agent" / ".runtime")

    def test_nested_copy_without_complete_workspace_does_not_claim_local_data(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp).resolve()
            (workspace / "data").mkdir()
            (workspace / "data" / "stage_table.json").write_text("{}", encoding="utf-8")
            project = workspace / "release" / "out" / "Maa2FrostlineInstalled"
            project.mkdir(parents=True)
            fallback = workspace / "empty-user-profile"
            # The nearest workspace has a stage table but no runtime: it must not
            # qualify. Bound the lookup to that candidate so a developer checkout
            # that happens to contain the test temp folder cannot be discovered.
            nested = workspace / "release" / "out" / "Maa2FrostlineInstalled"
            self.assertIsNone(progress._find_workspace_root(nested, max_levels=1))
            with patch.object(progress, "_find_workspace_root", return_value=None), patch.dict(os.environ, {"LOCALAPPDATA": str(fallback)}, clear=False):
                for name in ("MAA2_HOME", "ARK_STAGE_TABLE", "ARK_RUNTIME_DIR", "ARK_MANUAL_STATE"):
                    os.environ.pop(name, None)
                paths = progress.default_data_paths(project)
            fallback_root = fallback / "Maa2"
            self.assertEqual(
                {key: Path(value) for key, value in paths.items()},
                {
                    "stage_table_path": fallback_root / "stage_table.json",
                    "runtime_dir": fallback_root / "runtime",
                    "manual_state_path": fallback_root / "ark-progress-state.json",
                    "chapter_titles_file": fallback_root / "chapter-titles.json",
                },
            )

    def test_packaged_install_falls_back_to_per_user_data_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            project = base / "installed" / "frostline"
            project.mkdir(parents=True)
            local = base / "localappdata"
            with patch.object(progress, "_find_workspace_root", return_value=None), patch.dict(os.environ, {"LOCALAPPDATA": str(local)}, clear=False):
                for name in ("MAA2_HOME", "ARK_STAGE_TABLE", "ARK_RUNTIME_DIR", "ARK_MANUAL_STATE"):
                    os.environ.pop(name, None)
                paths = progress.default_data_paths(project)
            root = local / "Maa2"
            self.assertEqual(Path(paths["stage_table_path"]), root / "stage_table.json")
            self.assertEqual(Path(paths["runtime_dir"]), root / "runtime")
            self.assertEqual(Path(paths["manual_state_path"]), root / "ark-progress-state.json")
            self.assertEqual(Path(paths["chapter_titles_file"]), root / "chapter-titles.json")

    def test_no_bundled_activity_title_table(self):
        self.assertEqual(progress.DEFAULT_CHAPTER_TITLES, {})
        self.assertEqual(progress.load_title_map("/definitely/missing/chapter-titles.json"), {})
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"MAA2_HOME": temp}, clear=False):
            os.environ.pop("ARK_STAGE_TABLE", None)
            store = progress.ProgressStore()
            self.assertEqual(store.config["chapter_titles"], {})
            store_with_user_mapping = progress.ProgressStore({"chapter_titles": {"act26side": "用户导入名称"}})
            self.assertEqual(store_with_user_mapping.config["chapter_titles"], {"act26side": "用户导入名称"})

    def test_explicit_store_paths_override_discovery(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"MAA2_HOME": temp}, clear=False):
            explicit = {
                "stage_table_path": os.path.join(temp, "chosen-stage.json"),
                "runtime_dir": os.path.join(temp, "chosen-runtime"),
                "manual_state_path": os.path.join(temp, "chosen-manual.json"),
                "chapter_titles_file": os.path.join(temp, "chosen-titles.json"),
                "fallback_chapter": "act26side",
            }
            store = progress.ProgressStore(explicit)
            self.assertEqual(store.config["stage_table_path"], explicit["stage_table_path"])
            self.assertEqual(store.config["runtime_dir"], explicit["runtime_dir"])
            self.assertEqual(store.config["manual_state_path"], explicit["manual_state_path"])
            self.assertEqual(store.config["chapter_titles_file"], explicit["chapter_titles_file"])
            self.assertEqual(store.config["fallback_chapter"], "act26side")


if __name__ == "__main__":
    unittest.main()
