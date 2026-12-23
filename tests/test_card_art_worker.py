"""离线验证卡片处理与 HTTP 服务隔离，不操作手机。"""
import io
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

import app.cards.card_art_worker as card_art_worker
import app.cards.card_probe as card_probe
from app.devices.phone_ctl import Node
from app import server as srv
from app.runtime import confirm
from app.cards import card_gallery


class CardArtWorkerTests(unittest.TestCase):
    def setUp(self):
        buf = io.BytesIO()
        Image.new("RGB", (480, 640), "pink").save(buf, "PNG")
        self.png = buf.getvalue()
        self.box = (20, 30, 220, 330)

    def test_normal_worker(self):
        with patch("app.infra.app_log.warn") as warn:
            data = card_art_worker.crop(self.png, self.box, "train")
            warn.assert_not_called()
        with Image.open(io.BytesIO(data)) as art:
            self.assertEqual(art.size, (512, 512))
            self.assertEqual(art.getpixel((0, 0))[3], 0)

    def test_launcher_geometry_with_or_without_label(self):
        widget = (545, 194, 1033, 722)
        container = Node({"resource-id": "launcher:id/container", "bounds": "[562,209][1014,661]"})
        label = Node({"text": "智慧建议", "bounds": "[572,653][1006,722]"})
        self.assertEqual(card_probe.card_box([container], widget), (562, 209, 1014, 661))
        self.assertEqual(card_probe.card_box([label], widget), (572, 219, 1006, 653))

    def test_edges_exclude_wallpaper_and_adjacent_widget(self):
        for fill in ("white", "#161628", "#1d70ab"):
            screen = Image.new("RGB", (720, 680), "#e97616")
            draw = ImageDraw.Draw(screen)
            draw.rectangle((0, 55, 164, 506), fill="white")
            draw.rounded_rectangle((209, 55, 660, 506), radius=70, fill=fill)
            draw.rectangle((336, 260, 470, 304), fill="green")
            buf = io.BytesIO()
            screen.save(buf, "PNG")
            for box in ((192, 68, 680, 556), (209, 55, 661, 507)):
                with self.subTest(fill=fill, box=box):
                    data = card_art_worker.render(buf.getvalue(), box)
                    with Image.open(io.BytesIO(data)) as art:
                        self.assertEqual(art.getpixel((256, 256)), (0, 128, 0, 255))
                        self.assertEqual(art.getpixel((0, 0))[3], 0)
                        self.assertFalse(any(r > g + 35 and alpha > 8
                                             for _, (r, g, b, alpha) in art.getcolors(512 * 512)))

    @patch("time.sleep")
    def test_wait_for_stable_frame(self, _sleep):
        other = io.BytesIO()
        Image.new("RGB", (480, 640), "blue").save(other, "PNG")
        frames = iter([self.png, other.getvalue(), other.getvalue()])
        self.assertEqual(card_art_worker.stable_capture(frames.__next__, self.box), other.getvalue())
        frames = iter([self.png, other.getvalue()] * 2)
        with self.assertRaises(ValueError):
            card_art_worker.stable_capture(frames.__next__, self.box)

    def test_unverified_edges_do_not_fall_back_to_raw_box(self):
        with patch("app.infra.app_log.warn") as warn, self.assertRaises(ValueError):
            card_art_worker.crop(self.png, (20, 30, 220, 230), "future_card")
        warn.assert_not_called()

    @patch("time.sleep")
    def test_stable_but_wrong_card_is_not_saved(self, _sleep):
        dev = Mock()
        widget = Node({"content-desc": "智慧建议", "bounds": "[20,30][220,260]"})
        target = Node({"text": "目标卡", "bounds": "[60,90][180,140]"})
        other = Node({"text": "另一张卡", "bounds": "[60,90][180,140]"})
        dev.dump.side_effect = [[widget, target], [widget, other]]
        dev.screenshot_png.return_value = self.png
        hit = card_probe.CardHit("home", "目标卡", "目标卡")
        with patch.object(card_gallery, "record") as record:
            log = Mock()
            confirm._save_hit_card_art(dev, "future_card", {}, hit, log)
            record.assert_not_called()
            self.assertIn("轮播已切换", log.call_args.args[0])

    def test_hung_worker_does_not_block_new_http_connections(self):
        entered = threading.Event()
        original = card_art_worker.subprocess.run

        def stall(cmd, **kwargs):
            entered.set()
            return original([cmd[0], "-c", "import time; time.sleep(30)"], **kwargs)

        with srv.Server((srv.HOST, 0), srv.Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.object(card_art_worker, "TIMEOUT", 2), \
                     patch.object(card_art_worker.subprocess, "run", stall), \
                     patch("app.infra.app_log.warn") as warn, ThreadPoolExecutor(1) as pool:
                    result = pool.submit(card_art_worker.crop, self.png, self.box, "train")
                    self.assertTrue(entered.wait(2))
                    for _ in range(10):
                        conn = HTTPConnection(*server.server_address, timeout=1)
                        try:
                            conn.request("GET", "/api/health")
                            self.assertTrue(json.loads(conn.getresponse().read())["ok"])
                        finally:
                            conn.close()
                    self.assertFalse(result.done())
                    with Image.open(io.BytesIO(result.result(timeout=5))) as art:
                        self.assertEqual(art.size, (200, 300))
                        self.assertEqual(art.getpixel((0, 0))[3], 0)
                    warn.assert_called_once()
            finally:
                server.shutdown()
                thread.join()
