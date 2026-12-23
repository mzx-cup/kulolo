"""HTTP server lifecycle and Handler composition.

Only process lifecycle (port binding, desktop keep-alive, CLI) lives here.
Response framing is in app/webapi/http_io.py; GET/POST routes are mixed in from
app/webapi/reads.py and app/webapi/writes.py. Session/device state remains owned
by app.runtime.context, and scenarios execute via app.runtime.runner.
"""
from __future__ import annotations

import argparse
import errno
import json
import os
import subprocess  # noqa: F401 - compatibility facade used by tests/tools
import sys
import threading
import time
import traceback
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import app.cards.card_gallery as card_gallery  # noqa: F401 - compatibility facade
import app.cards.card_thumbs as card_thumbs
import app.devices.fast_clock as fast_clock  # noqa: F401 - compatibility facade
import app.devices.locale_switch as locale_switch  # noqa: F401 - compatibility facade
import app.domain.run_history as run_history  # noqa: F401 - compatibility facade
import app.infra.app_log as app_log
import app.infra.app_version as app_version
import app.infra.github_update as github_update
import app.infra.runtime_paths as runtime_paths
import app.infra.updater as updater
from app.runtime.context import _ADB, _find_scrcpy
from app.runtime.registry import SCENARIOS_BY_ID  # noqa: F401 - compatibility facade
from app.webapi.http_io import ResponseMixin
from app.webapi.reads import MIME, WEB, ReadRoutesMixin, _START_TIME, _START_VERSION
from app.webapi.writes import WriteRoutesMixin


HOST = "127.0.0.1"
PORT = 8765
FALLBACK_PORT = 18765

class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 的 SO_REUSEADDR 允许两个实例同时监听同一地址，前端可能打到旧代码。
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        """浏览器关标签页时的 ConnectionAborted/BrokenPipe 不是错误，别刷屏。"""
        import sys
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, BrokenPipeError, ConnectionAbortedError)):
            return
        app_log.exception("http handler", client=str(client_address))
        super().handle_error(request, client_address)


class Handler(ResponseMixin, ReadRoutesMixin, WriteRoutesMixin, BaseHTTPRequestHandler):
    """Threaded HTTP/1.1 handler composed from small, focused mixins."""


def _phone_remote_is_listening(host: str, port: int) -> bool:
    conn = HTTPConnection(host, port, timeout=0.5)
    try:
        conn.request("GET", "/api/version")
        response = conn.getresponse()
        if response.status != 200:
            return False
        info = json.loads(response.read(8192))
        return (
            isinstance(info, dict)
            and isinstance(info.get("version"), str)
            and info.get("runtime_version", info.get("version")) == _START_VERSION
            and info.get("frozen") is runtime_paths.is_frozen()
            and isinstance(info.get("install_root"), str)
            and Path(info["install_root"]) == updater.install_root()
        )
    except (OSError, ValueError, HTTPException):
        return False
    finally:
        conn.close()


def _open_remote_browser(url: str) -> None:
    try:
        if webbrowser.open(url, new=2):
            return
    except (OSError, webbrowser.Error):
        pass
    print(f"未能自动打开浏览器，请在浏览器中访问 {url}", flush=True)


def _open_when_ready(host: str, port: int) -> None:
    url = f"http://{host}:{port}"
    for _ in range(25):
        if _phone_remote_is_listening(host, port):
            _open_remote_browser(url)
            return
        time.sleep(0.1)
    print(f"未能确认网页已就绪，请在浏览器中访问 {url}", flush=True)


def main():
    global _scrcpy
    ap = argparse.ArgumentParser(description="手机遥控台")
    ap.add_argument("--host", choices=(HOST,), default=HOST)
    ap.add_argument("--port", type=int, default=None,
                    help=f"指定端口（默认 {PORT}，不可用时尝试 {FALLBACK_PORT}）")
    ap.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    ap.add_argument("--desktop-child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--scrcpy", default=None, help="手动指定 scrcpy.exe 路径")
    args = ap.parse_args()

    if args.scrcpy:
        if Path(args.scrcpy).is_file():
            _scrcpy = str(Path(args.scrcpy))
        else:
            print(f"警告：--scrcpy 指定的路径不存在，改为自动查找：{args.scrcpy}")

    if args.port is not None and not 0 <= args.port <= 65535:
        ap.error("--port 必须在 0 到 65535 之间")

    # 更新重启时旧进程还没完全退出，新进程抢端口会直接失败，而旧进程随后
    # 也退出了 —— 结果是「更新完程序就没了」。所以带 PHONE_REMOTE_RESTARTING
    # 启动时先等旧进程放手（最多 20 秒）；正常双击启动不等待。
    wait_s = 20.0 if os.environ.get("PHONE_REMOTE_RESTARTING") else 0.0
    deadline = time.monotonic() + wait_s
    port = PORT if args.port is None else args.port
    while True:
        try:
            srv = Server((args.host, port), Handler)
            break
        except OSError as exc:
            if exc.errno not in (errno.EADDRINUSE, errno.EACCES) and getattr(
                exc, "winerror", None
            ) not in (10013, 10048):
                raise
            if time.monotonic() < deadline:
                time.sleep(0.4)
                continue
            if port and _phone_remote_is_listening(args.host, port):
                url = f"http://{args.host}:{port}"
                print(f"手机遥控台已在运行: {url}")
                if args.desktop_child:
                    print(f"PHONE_REMOTE_REUSE {url}", flush=True)
                elif not args.no_open:
                    _open_remote_browser(url)
                return
            if args.port is None and port == PORT:
                port = FALLBACK_PORT
                # 更新前的实例也可能正在释放备用端口。
                deadline = time.monotonic() + wait_s
                continue
            if args.port is None and port == FALLBACK_PORT:
                port = 0
                continue
            raise OSError(f"无法绑定端口 {port}（{exc}），请用 --port 指定其他本地端口。") from exc

    url = f"http://{args.host}:{srv.server_port}"

    # 上一次更新可能留下 手机遥控台.exe.old-<pid> 之类的备份；现在新的已经
    # 跑起来了，把它们清掉（占用中的文件删不掉会静默跳过，不影响启动）。
    updater.cleanup_old()
    github_update.restore_result()
    github_update.restore_pending()

    app_log.install_thread_hook()
    app_log.startup(version=app_version.VERSION, url=url, pid=os.getpid(),
                    frozen=runtime_paths.is_frozen(),
                    state=str(runtime_paths.state_dir()),
                    log=str(app_log.dir()))

    print(f"手机遥控台 v{app_version.VERSION} 已启动: {url}", flush=True)
    print(f"scrcpy: {_find_scrcpy() or '未找到（网页上对应按钮会置灰）'}")
    print(f"adb: {_ADB or '未找到（请确认已安装 adb 并在 PATH 里）'}")
    print(f"状态目录: {runtime_paths.state_dir()}")
    print("只监听 127.0.0.1，局域网不可访问。Ctrl+C 退出。")

    if args.desktop_child:
        # 桌面宿主独占 stdin 写端。宿主退出时读到 EOF，后台不留孤儿进程。
        print(f"PHONE_REMOTE_READY {url}", flush=True)

        def stop_on_host_exit():
            sys.stdin.read()
            srv.shutdown()

        threading.Thread(target=stop_on_host_exit, name="desktop-lifetime", daemon=True).start()
    elif not args.no_open:
        threading.Thread(target=_open_when_ready, args=(args.host, srv.server_port),
                         name="open-browser", daemon=True).start()

    # 缩略图预热：场景中心首屏要几十张小图，冷启动时现缩大约 10ms/张。
    # 丢进后台线程慢慢烧，不挡启动、也不挡第一次请求（谁先到谁先算）。
    def _warm_thumbs():
        try:
            src_dir = WEB / "cards"
            files = sorted(src_dir.glob("*.png")) if src_dir.is_dir() else []
            card_thumbs.warm(files, widths=(96, 192))
        except Exception:  # noqa: BLE001 — 预热是纯优化，出错不该影响服务
            pass

    threading.Thread(target=_warm_thumbs, name="card-thumb-warm", daemon=True).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出")
        app_log.shutdown("keyboard-interrupt")
    finally:
        srv.server_close()
        app_log.shutdown("serve_forever 返回")


def cli() -> None:
    # --version / --check-update：给安装器和「命令行查更新」用，不起服务器
    if "--version" in sys.argv or "--check-update" in sys.argv:
        if "--check-update" in sys.argv:
            print(json.dumps(github_update.check(), ensure_ascii=False))
        else:
            print(app_version.VERSION)
        raise SystemExit(0)
    try:
        main()
    except Exception:
        # 打包成 exe 双击运行时没有父终端，异常一抛窗口就关掉了，
        # 用户只看到黑框一闪。停在这儿让报错留在屏幕上。
        app_log.exception("main 启动失败")
        traceback.print_exc()
        if runtime_paths.is_frozen():
            try:
                input("\n出错了，按回车关闭窗口…")
            except Exception:
                pass
        raise


if __name__ == "__main__":
    cli()
