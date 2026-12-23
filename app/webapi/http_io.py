"""Thin HTTP transport helpers shared by the route mixins.

Only response framing lives here; route policy lives in reads.py / writes.py.
"""
from __future__ import annotations

import json

import app.infra.app_log as app_log


class ResponseMixin:
    def log_message(self, fmt, *args):
        # 以前整条 pass 掉，出问题后没有任何请求记录可查。现在落盘，但轮询接口
        # （/api/status、/api/events…）每秒都在打，只在出错时才记。
        try:
            code = int(args[1]) if len(args) > 1 else 0
        except (TypeError, ValueError):
            code = 0
        app_log.http(self.path, code, args[2] if len(args) > 2 else "")

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, "application/json; charset=utf-8", body)

    def _bytes(self, data: bytes, mime: str, code=200, cache=False, cache_control=""):
        self._send(code, mime, data, cache, cache_control)

    def _send(self, code, mime, body, cache=False, cache_control="", extra_headers=()):
        try:
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            if cache_control:
                # 缩略图例外：文件名里带内容指纹（源图一改就换名），
                # 所以可以放心让浏览器长期缓存 —— 滚动时不再重复下载。
                self.send_header("Cache-Control", cache_control)
            elif not cache:
                # 静态页完全不缓存：改前端代码后刷新即生效，
                # 也避免页面还拿着旧的 app.js 跑（老 JS 不会带 retry=1）
                self.send_header("Cache-Control", "no-store, must-revalidate")
            for key, value in extra_headers or ():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionError, BrokenPipeError, ConnectionAbortedError):
            pass  # 客户端提前断开，忽略

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}
