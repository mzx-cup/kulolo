"""离线验证卡片处理与 HTTP 服务隔离，不操作手机。"""
import io
import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from unittest.mock import patch

from PIL import Image

import card_art_worker
import main


class CardArtWorkerTests(unittest.TestCase):
    def setUp(self):
        buf = io.BytesIO()
        Image.new("RGB", (480, 640), "pink").save(buf, "PNG")
        self.png = buf.getvalue()
        self.box = (20, 30, 220, 330)

    def test_normal_worker(self):
        with patch("app_log.warn") as warn:
            data = card_art_worker.crop(self.png, self.box, "train")
            warn.assert_not_called()
        with Image.open(io.BytesIO(data)) as art:
            self.assertEqual(art.size, (512, 512))
            self.assertEqual(art.getpixel((0, 0))[3], 0)

    def test_hung_worker_does_not_block_new_http_connections(self):
        entered = threading.Event()
        original = card_art_worker.subprocess.run

        def stall(cmd, **kwargs):
            entered.set()
            return original([cmd[0], "-c", "import time; time.sleep(30)"], **kwargs)

        with main.Server((main.HOST, 0), main.Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.object(card_art_worker, "TIMEOUT", 2), \
                     patch.object(card_art_worker.subprocess, "run", stall), \
                     patch("app_log.warn") as warn, ThreadPoolExecutor(1) as pool:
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
