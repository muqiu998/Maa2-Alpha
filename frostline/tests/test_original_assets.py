import importlib.util
import shutil
import struct
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
HAS_IMGUI = importlib.util.find_spec("imgui_bundle") is not None
if HAS_IMGUI:
    import main  # noqa: E402
else:
    main = None


@unittest.skipUnless(HAS_IMGUI, "requires imgui-bundle from frostline/requirements.txt")
class OriginalThemeAssetTests(unittest.TestCase):
    def test_public_default_is_an_original_built_in_theme(self):
        self.assertEqual(main.DEFAULT_SETTINGS["theme"], "nightfall")
        self.assertEqual(list(main.BUILTIN_THEMES), ["nightfall"])
        meta = main.BUILTIN_THEMES["nightfall"]
        self.assertNotIn("pramanix", meta["asset"].lower())
        self.assertNotIn("frostline.jpg", meta["asset"].lower())
        for key in ("asset", "preview"):
            path = main.ASSETS / meta[key]
            self.assertTrue(path.is_file(), key)
            self.assertGreater(path.stat().st_size, 5000, key)

    def test_original_png_and_ico_assets_are_valid_containers(self):
        assets = main.ASSETS
        for name, expected in (("app_icon.png", 256), ("app_icon_small.png", 64)):
            data = (assets / name).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack(">II", data[16:24])
            self.assertEqual((width, height), (expected, expected), name)
            self.assertGreater(len(data), 1000)
        icon = (assets / "app_icon.ico").read_bytes()
        reserved, kind, count = struct.unpack("<HHH", icon[:6])
        self.assertEqual((reserved, kind), (0, 1))
        self.assertGreaterEqual(count, 7, "ICO should include small through large sizes")
        self.assertGreater(len(icon), 10000)

    def test_discover_themes_without_local_overrides_exposes_original_first(self):
        with tempfile.TemporaryDirectory() as temp:
            assets = Path(temp) / "assets"
            (assets / "backgrounds").mkdir(parents=True)
            original = main.BUILTIN_THEMES["nightfall"]
            shutil.copyfile(main.ASSETS / original["asset"], assets / original["asset"])
            (assets / "backgrounds" / "my_winter.png").write_bytes(b"\x89PNG\r\n\x1a\nplaceholder")
            with patch.object(main, "ASSETS", assets), \
                 patch.object(main, "LOCAL_THEMES_PATH", Path(temp) / "themes.local.json"):
                themes = main.discover_themes()
        self.assertEqual(themes[0]["id"], "nightfall")
        self.assertIn("my_winter", [item["id"] for item in themes])
        for item in themes:
            if item["id"] != "nightfall":
                self.assertEqual(item["subtitle"], "CUSTOM")
                self.assertIsNone(item["preview"])


if __name__ == "__main__":
    unittest.main()
