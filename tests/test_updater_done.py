"""`_consume_done` 的回归测试 —— 重启后「更新已完成」怎么告诉前端。

背景：更新流程是「替换文件 → 退出 → 拉起新进程」。进程一退，`_progress`
就没了，前端轮询只能看到新进程的 `idle`，会一直转到 5 分钟超时才放弃。
所以替换完成、重启之前会写一个 `.update-done.json`，新进程启动时读一次
把它翻成 `done`。这组用例锁住几条容易写错的边：
* 版本对不上时不能谎报成功（否则失败也会显示「已更新」）；
* 标记过期（重启没成功、隔天再打开）要忽略；
* 坏文件也要删掉，别每次启动都白读一遍。
"""
import json
import tempfile
import time
import unittest
from pathlib import Path

import app.infra.app_version as app_version
import app.infra.updater as updater


class ConsumeDoneTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.marker = self.root / updater.DONE_NAME
        self._ver = app_version.VERSION
        updater._set(state="idle", detail="", target="")

    def tearDown(self):
        app_version.VERSION = self._ver
        updater._set(state="idle", detail="", target="")
        for p in self.root.iterdir():
            p.unlink()
        self.root.rmdir()

    def _write(self, version: str, age: float = 0.0, raw: str | None = None) -> None:
        if raw is not None:
            self.marker.write_text(raw, encoding="utf-8")
        else:
            self.marker.write_text(
                json.dumps({"version": version, "at": time.time() - age}),
                encoding="utf-8")

    def test_matching_version_reports_done(self):
        self._write(app_version.VERSION)
        updater._consume_done(self.root)
        st = updater.snapshot()
        self.assertEqual(st["state"], "done")
        self.assertFalse(self.marker.exists(), "读完要删掉，避免下次启动重复报")

    def test_older_marker_still_counts_as_done(self):
        # 只改了前端、exe 字节没变时，新进程读到的还是旧版本号；用 >= 判定
        # 才不会白白空转 5 分钟。
        self._write("1.0.0")
        updater._consume_done(self.root)
        self.assertEqual(updater.snapshot()["state"], "done")

    def test_newer_marker_is_rejected(self):
        # 标记说要升到 999.0.0，实际进程还是老版本 → 替换没成功，不能报成功。
        self._write("999.0.0")
        updater._consume_done(self.root)
        self.assertEqual(updater.snapshot()["state"], "idle")
        self.assertFalse(self.marker.exists())

    def test_expired_marker_is_ignored(self):
        self._write(app_version.VERSION, age=601)
        updater._consume_done(self.root)
        self.assertEqual(updater.snapshot()["state"], "idle")

    def test_corrupt_marker_is_removed(self):
        self._write("", raw="{not json")
        updater._consume_done(self.root)
        self.assertEqual(updater.snapshot()["state"], "idle")
        self.assertFalse(self.marker.exists(), "坏文件也要删，否则会挡住下次写标记")

    def test_missing_marker_is_a_noop(self):
        updater._consume_done(self.root)
        self.assertEqual(updater.snapshot()["state"], "idle")


class VersionCompareTest(unittest.TestCase):
    def test_segment_compare(self):
        self.assertTrue(app_version.is_newer("1.8", "1.7.2"))
        self.assertFalse(app_version.is_newer("1.7.2", "1.7.2"))
        self.assertFalse(app_version.is_newer("1.7.1", "1.7.2"))
        self.assertTrue(app_version.is_newer("1.7.10", "1.7.9"))

    def test_prerelease_is_older_than_release(self):
        # beta 必须能被同一数字段的正式版覆盖，否则同事装了 beta 就永远
        # 收不到 1.7.3 正式版（数字段相等会被当成「已是最新」）。
        self.assertTrue(app_version.is_newer("1.7.3", "1.7.3beta"))
        self.assertFalse(app_version.is_newer("1.7.3beta", "1.7.3"))
        self.assertFalse(app_version.is_newer("1.7.3beta", "1.7.3beta"))

    def test_prerelease_still_beats_older_release(self):
        self.assertTrue(app_version.is_newer("1.7.3beta", "1.7.2"))
        self.assertTrue(app_version.is_newer("1.7.4beta", "1.7.3"))

    def test_garbage_is_old(self):
        self.assertTrue(app_version.is_newer("1.7.2", "not-a-version"))


class NumericVersionTest(unittest.TestCase):
    def test_strips_suffix_and_pads_to_four(self):
        # Inno 的 VersionInfoVersion 只认 x.x.x.x 纯数字
        self.assertEqual(app_version.numeric_version("1.7.3beta"), "1.7.3.0")
        self.assertEqual(app_version.numeric_version("1.7.2"), "1.7.2.0")
        self.assertEqual(app_version.numeric_version("1.7.2.1"), "1.7.2.1")
        self.assertEqual(app_version.numeric_version("2.0"), "2.0.0.0")


if __name__ == "__main__":
    unittest.main()
