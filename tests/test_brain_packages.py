"""按卡片选包测试，无需连接设备或共享盘。"""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import zipfile

import app.devices.brain_packages as brain


class BrainTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.dict(brain._cache, clear=True))
        self.enterContext(patch.object(brain.apk_share, "axml_package", return_value=brain.PACKAGE))
        self.enterContext(patch.object(brain.apk_share, "_string_pool", return_value=(
            [".debug.Test", ".debug.DebugService"], 0)))

    def apk(self, name, weather=False):
        path = self.root / name
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("AndroidManifest.xml", b"fixture")
            for rule in set(brain.RULES.values()):
                z.writestr("assets/rule/" + rule + ".json", "{}")
            if weather:
                z.writestr("classes.dex", b"simulate_weather_memory\0target_date\0")
                z.writestr("classes2.dex", b"abnormal_type\0")
            else:
                z.writestr("resources.arsc", " ".join(brain.KPLC | {brain.BUTTONS["open"]}))
        return path

    def test_features_not_filename(self):
        self.assertEqual(brain.inspect_apk(self.apk("signed.apk")), {"restore", "open"})
        self.assertEqual(brain.inspect_apk(self.apk("任意名称.apk", True)), {"traffic"})

    def test_theme_needs_handler_and_rule_but_not_debug_activity(self):
        path = self.apk("theme.apk")
        self.assertNotIn("theme", brain.inspect_apk(path))
        with zipfile.ZipFile(path, "a") as z:
            z.writestr("classes2.dex", b"ThemeIntent\0")
        self.assertTrue(brain._usable(Mock(), "theme", brain.inspect_apk(path), None))

    def test_reuse_offline(self):
        brain._cache["x"] = {"traffic"}
        with patch.object(brain, "_current", return_value=("base.apk", "x")), \
             patch.object(brain, "_available", return_value=True), patch.object(brain, "candidates") as scan:
            self.assertEqual(brain.ensure_installed(Mock(), Mock(), "traffic"), "x")
            scan.assert_not_called()

    def test_skip_broken_incompatible_and_rejected(self):
        bad = self.root / "broken.apk"
        bad.write_bytes(b"partial")
        other = self.apk("other.apk")
        first = self.apk("first.apk", True)
        second = self.apk("second.apk", True)
        with zipfile.ZipFile(second, "a") as z:
            z.writestr("extra", "updated")
        digest = brain._digest(second)
        with patch.object(brain, "candidates", return_value=[bad, other, first, second]), \
             patch.object(brain, "_current", side_effect=[("", ""), ("base.apk", digest)]), \
             patch.object(brain, "_available", return_value=True), \
             patch.object(brain, "_adb", side_effect=[(1, "signature mismatch"), (0, "Success")]) as adb:
            self.assertEqual(brain.ensure_installed(Mock(), Mock(), "traffic"), digest)
            self.assertEqual(adb.call_count, 2)
            self.assertTrue(all(call.args[1] == "install" for call in adb.call_args_list))

    def test_wrong_package(self):
        with patch.object(brain.apk_share, "axml_package", return_value="other"):
            self.assertFalse(brain.inspect_apk(self.apk("brain.apk", True)))
