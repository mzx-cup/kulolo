"""HTTP 服务：ThreadingHTTPServer + 路由/静态资源 + 桌面宿主保活 + CLI 入口（cli）。"""
from __future__ import annotations


import argparse
import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import Counter
import time
import traceback
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import app.cards.card_art_worker as card_art_worker

import adbutils
import app.infra.app_version as app_version
_START_VERSION = app_version.VERSION
import app.infra.github_update as github_update
import app.infra.updater as updater
import app.infra.app_log as app_log
import app.cards.card_gallery as card_gallery
import app.domain.run_history as run_history
import app.cards.card_probe as card_probe
import app.cards.card_thumbs as card_thumbs
import app.devices.fast_clock as fast_clock
import app.cards.freq_control as freq_control
import app.domain.locale_kit as locale_kit
import app.devices.locale_switch as locale_switch
import app.infra.runtime_paths as runtime_paths
import app.scenarios.scenario_alarm as scenario_alarm
import app.scenarios.scenario_airport_security as scenario_airport_security
import app.scenarios.scenario_alarm_close as scenario_alarm_close
import app.scenarios.scenario_alarm_prompt as scenario_alarm_prompt
import app.scenarios.scenario_app_suggest as scenario_app_suggest
import app.scenarios.scenario_transsion_work as scenario_transsion_work
import app.scenarios.scenario_baggage_carousel as scenario_baggage_carousel
import app.scenarios.scenario_birthday as scenario_birthday
import app.scenarios.scenario_boomplay_music as scenario_boomplay_music
import app.scenarios.scenario_visha_music as scenario_visha_music
import app.scenarios.scenario_courier as scenario_courier
import app.scenarios.scenario_cross_region as scenario_cross_region
import app.scenarios.scenario_festival as scenario_festival
import app.scenarios.scenario_flight as scenario_flight
import app.scenarios.scenario_greeting as scenario_greeting
import app.scenarios.scenario_life_card as scenario_life_card
import app.scenarios.scenario_anti_peek_notice as scenario_anti_peek_notice
import app.scenarios.scenario_app_lock as scenario_app_lock
import app.scenarios.scenario_train_card as scenario_train_card
import app.scenarios.scenario_power_outage as scenario_power_outage
import app.scenarios.scenario_power_outage_171 as scenario_power_outage_171
import app.scenarios.scenario_suggestion_171 as suggestions
import app.scenarios.scenario_power_outage_171_24 as scenario_power_outage_171_24
import app.scenarios.scenario_power_outage_restore_171 as scenario_power_outage_restore_171
import app.scenarios.scenario_traffic_warning_171 as scenario_traffic_warning_171
import app.scenarios.scenario_traffic_restore_171 as scenario_traffic_restore_171
import app.scenarios.scenario_water_outage_warning_171 as scenario_water_outage_warning_171
import app.scenarios.scenario_water_outage_restore_171 as scenario_water_outage_restore_171
import app.scenarios.scenario_power_restore as scenario_power_restore
import app.scenarios.scenario_power_saving as scenario_power_saving
import app.scenarios.scenario_satellite as scenario_satellite
import app.scenarios.scenario_smart_traffic as scenario_smart_traffic
import app.scenarios.scenario_storage_saving as scenario_storage_saving
import app.scenarios.scenario_storage_saving_video as scenario_storage_saving_video
import app.scenarios.scenario_abnormal_weather as scenario_abnormal_weather
import app.scenarios.scenario_summary_report as scenario_summary_report
import app.scenarios.scenario_personal_knowledge as scenario_personal_knowledge
import app.scenarios.scenario_dual_system as scenario_dual_system
import app.scenarios.scenario_worship_mode as scenario_worship_mode
import app.scenarios.scenario_battery as scenario_battery
import app.scenarios.scenario_transfer_ride as scenario_transfer_ride
import app.scenarios.scenario_train_transfer as scenario_train_transfer
import app.scenarios.scenario_train_gate as scenario_train_gate
from app.devices.phone_ctl import DailyQuotaFull
from app.devices.phone_ctl import Device, UiError, ScenarioStopped
from app.runtime.registry import SCENARIOS_BY_ID, _s
from app.runtime.context import Session, _ADB, _CAPS_TTL, _STATUS_PROBE_TIMEOUT, _adb_devs, _all_sessions, _allowed_params, _caps_cache, _caps_for, _device_country, _device_entries, _device_fans, _device_model_info, _device_root, _err_name, _find_scrcpy, _find_scrcpy_async, _last_devs_seen, _lock, _peek_session, _resolve_serial, _running_serials, _scenarios_json, _selected, _serial_pending, _session, _sn_warning, _split_devices, _warm_caps_async, get_device
from app.runtime.runner import _run_scenario


HOST = "127.0.0.1"
PORT = 8765
FALLBACK_PORT = 18765
_START_TIME = time.time()
# 前端产物是只读资源：源码直跑时在工作目录，打包后在 exe 的解包目录里。
WEB = runtime_paths.resource_path("web")

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}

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


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "PhoneRemote/1.0"

    def log_message(self, fmt, *args):
        # 以前整条 pass 掉，出问题后没有任何请求记录可查。现在落盘，但轮询接口
        # （/api/status、/api/events…）每秒都在打，只在出错时才记。
        try:
            code = int(args[1]) if len(args) > 1 else 0
        except (TypeError, ValueError):
            code = 0
        app_log.http(self.path, code, args[2] if len(args) > 2 else "")

    # ---------- 工具 ----------
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, "application/json; charset=utf-8", body)

    def _bytes(self, data: bytes, mime: str, code=200, cache=False, cache_control=""):
        self._send(code, mime, data, cache, cache_control)

    def _send(self, code, mime, body, cache=False, cache_control=""):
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

    # ---------- GET ----------
    def do_GET(self):
        # 兜住一切异常：以前 handler 里一旦抛错，连接会被直接掐断，
        # 前端只看到 RemoteDisconnected，真正的原因全丢。现在统一回 JSON 500。
        try:
            self._route_get()
        except Exception as exc:  # noqa: BLE001
            app_log.exception("GET " + self.path)
            traceback.print_exc()
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def _route_get(self):
        url = urlparse(self.path)
        path = url.path
        q = parse_qs(url.query)
        serial = (q.get("serial", [""])[0] or "").strip()
        # 缩略图宽度：场景中心 30px / 最近栏 38px / 舞台卡 62px，按 2 倍屏给够
        # 没带 ?w= 就是 0 = 要原图（灯箱走这条），带了一律夹到合法区间
        raw_w = (q.get("w", [""])[0] or "").strip()
        thumb_w = 0
        if raw_w or "w" in q:
            try:
                thumb_w = card_thumbs.clamp_width(int(raw_w or card_thumbs.DEFAULT_WIDTH))
            except ValueError:
                thumb_w = card_thumbs.DEFAULT_WIDTH
        if path == "/api/status":
            return self._status()
        if path == "/api/version":
            if not runtime_paths.is_frozen():
                # 源码版长期运行时，版本文件可能已被更新；不要返回 import 时的旧值。
                import importlib
                importlib.reload(app_version)
            return self._json({"version": app_version.VERSION,
                               "runtime_version": _START_VERSION,
                               "frozen": runtime_paths.is_frozen(),
                               "install_root": str(updater.install_root())})
        if path == "/api/update/check":
            return self._json(github_update.check((q.get("source", ["github"])[0] or "github").strip()))
        if path == "/api/update/status":
            return self._json(updater.snapshot())
        if path == "/api/health":
            # scenario 只在真正跑着的时候才回填：run["scenario"] 跑完不清，
            # 直接把原值返回会让「场景是否收尾」的判断永远为假。
            _cur = ""
            for _s in _all_sessions():
                if _s.run["running"]:
                    _cur = str(_s.run["scenario"] or "")
                    break
            return self._json({"ok": True, "uptime": time.time() - _START_TIME,
                               "scenario": _cur, "running": _running_serials()})
        if path == "/api/scenarios":
            return self._json({"scenarios": _scenarios_json()})
        if path == "/api/run-history":
            return self._json({"records": run_history.list_records()})
        if path == "/api/events":
            return self._events_after(q.get("after", ["0"])[0], serial)
        if path == "/api/screenshot":
            return self._screenshot(serial)
        if path == "/api/cards":
            return self._json({"cards": card_gallery.list_all(),
                               "bySerial": card_gallery.list_by_serial()})
        if path.startswith("/api/cards/"):
            return self._card_image(path[len("/api/cards/"):], serial, thumb_w)
        if path.startswith("/cards/") and ".." not in path:
            # 前端素材图（web/cards/*.png）带 ?w= 时同样走缩略图派生。
            # 注意这是**静态文件路由**，跟上面按场景 id 取实拍图的那条是两回事：
            # 静态素材随仓库走（换机器 / 清缓存都还在），实拍图只在本机状态目录。
            if q.get("w"):
                name = path.lstrip("/")
                if ".." not in name and (WEB / name).is_file():
                    return self._static_thumb(name, thumb_w)
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path.startswith("/") and ".." not in path:
            name = path.lstrip("/")
            if (WEB / name).is_file():
                return self._static(name)
        self._json({"error": "not found"}, 404)

    def _card_image(self, rest: str, serial: str = "", width: int = 0):
        """按场景 id 取卡片截图（自动识别时存下来的那张）。

        多设备下同一张卡在不同手机上各有一张实拍图，所以两种写法都认：
        /api/cards/<scenario_id>.png?serial=<串号> 或
        /api/cards/<scenario_id>@<串号>.png。
        不带串号就取这张卡最新的一张（老前端的调用方式，行为保持不变）。
        ?ts= 是前端加的时间戳，服务端不看它。

        **?w=<像素宽>**（=缩略图）：把原图缩成那一档再看，参数和宽高一起进
        URL —— 所以它自然就是缓存 key，同名同宽永远是同一张图。
        缩略图给强缓存：滚动时同一个 URL 不会重复下载；原图上一次跑场景就
        覆盖成新图，仍旧 no-store，不会让灯箱看到上一轮的旧卡。
        """
        sid = rest[:-4] if rest.endswith(".png") else rest
        if not sid or ".." in sid or "/" in sid or "\\" in sid:
            return self._json({"error": "bad id"}, 400)
        # ?w= 只给缩略图用：场景中心一份 30px 的小图，没必要把 2MB 的实拍图搬下来
        if width:
            thumb = card_thumbs.thumb(card_gallery.find_png(sid, serial=serial or None), width)
            if thumb is not None:
                data, etag = thumb
                return self._bytes(data, "image/webp",
                                   cache_control='public, max-age=31536000, immutable')
        png = card_gallery.read_png(sid, serial=serial or None)
        if png is None:
            return self._json({"error": "not found"}, 404)
        # 卡片图按 id 覆盖写（同一场景重跑就换一张），所以不能让浏览器缓存：
        # 前端每次带 ?ts=，但 no-store 更保险，也省得记 URL 版本。
        self._bytes(png, "image/png")

    def _static(self, name: str):
        try:
            data = (WEB / name).read_bytes()
        except OSError:
            return self._json({"error": "not found"}, 404)
        self._bytes(data, MIME.get(Path(name).suffix, "application/octet-stream"))

    def _static_thumb(self, name: str, width: int):
        """静态素材图的缩略图版本（web/cards/*.png + ?w=）。

        缩不出来就原样退回原图 —— 缩略图是优化，不该变成「能不能看」的问题。
        """
        src = WEB / name
        thumb = card_thumbs.thumb(src, width)
        if thumb is not None:
            data, _etag = thumb
            return self._bytes(data, "image/webp",
                               cache_control="public, max-age=31536000, immutable")
        self._static(name)

    def _status(self):
        """状态总览。

        老字段（connected / serial / model / run / country / root / fans /
        modelInfo …）描述的都是「当前正在看的那台」，行为完全不变，老前端
        照旧能用。多设备新增三样：

        * runs    —— 每个串号一份运行快照（谁在跑、跑的是哪张、暂停没）；
        * caps    —— 每个串号一份「能跑哪些卡」的能力快照（国家 / root /
                     FANS / 型号），前端据此给每台设备分别置灰「一键运行」；
        * targets —— 每个串号当前的 adb 状态（device / offline / unauthorized）。

        三者都只对在线设备求值；正在跑场景的设备直接复用上次的能力快照，
        不去打扰它（root / fans / modelInfo 各自都要一次 adb shell）。
        """
        global _last_devs_seen
        info = {"connected": False, "scrcpy": _find_scrcpy_async()}
        devs = _adb_devs()   # 实时列表，前端每 3~5 秒拉一次，插线/换机自动识别
        if not devs and time.time() - _last_devs_seen < 60:
            # 插第二台（尤其同型号）时 adb 会把 transport 全部重注册一遍，这一瞬
            # device_list() 可能返回空。空列表会把整页翻成「未检测到设备」、
            # 截图接口同时开始 500，用户看到的就是「识别不到 + 报错」。
            # 只在「刚才还有设备」的 60 秒内补采一次（正常插拔/重注册窗口），
            # 真正没插手机的用户不会因此每次轮询都白等。
            time.sleep(0.25)
            devs = _adb_devs()
        if devs:
            _last_devs_seen = time.time()
        devs, conflicts = _split_devices(devs)
        info["snWarning"] = _sn_warning(conflicts)
        good = [s for s, st in devs if st == "device"]
        info["devices"] = _device_entries(devs)
        info["selected"] = _selected
        info["targets"] = {s: st for s, st in devs}

        # 每台一份运行快照：两台同时跑时前端靠它分别渲染各自的进度。
        runs: dict[str, dict] = {}
        for sess in _all_sessions():
            runs[sess.serial] = sess.snapshot()
        for s in good:
            runs.setdefault(s, _session(s).snapshot())
        info["runs"] = runs
        info["running"] = _running_serials()

        # 老前端的单一 run：给「当前查看的那台」；它没在跑就退回任意在跑的。
        cur = _selected if (_selected and _selected in good) else (good[0] if good else "")
        # selected 报「当前正在看的那台」，不是裸 _selected：单机、没人显式挑过机器
        # 时 _selected 是 None，前端拿去当「正在看的机器」就是 null，「一键运行」会
        # 误报「没有在线设备」——明明状态栏都认出机型了。跟下面 view_run 用同一个 cur。
        info["selected"] = cur or None
        view_run = _session(cur).full_run()
        if not view_run["running"]:
            for sess in _all_sessions():
                if sess.run["running"]:
                    view_run = sess.full_run()
                    break
        info["run"] = view_run
        # 已采集到的卡片索引：前端左侧每张卡片据此显示「实拍图」缩略图。
        # 单独一个 /api/cards 也有，但这条和状态同发，首屏就能拿到，省一次请求。
        # cards 是「每个场景取最新一张」（跨设备，老前端兼容）；
        # cardsBySerial 按串号分开，多机时前端要各显示各的实拍。
        info["cards"] = card_gallery.list_all()
        info["cardsBySerial"] = card_gallery.list_by_serial()
        if conflicts and not good:
            info["error"] = info["snWarning"]
            return self._json(info)
        if not devs:
            # 到这里说明没有一台设备处在任何状态（online / offline / unauthorized
            # 都没有）。再按「刚才还看得见吗」分两种：
            #   * 60 秒内见过 = USB 正在重新枚举 / adb transport 重注册（插第二台
            #     同型号机时最常见），几十秒内自己会好，别让用户以为要重插线；
            #   * 一直没见过 = 真没插线。这时才提示他检查连接。
            # 两种情况 connected 都是 false，只是文案与前端姿态不同。
            if time.time() - _last_devs_seen < 60:
                info["error"] = "设备连接中断，正在自动重连…（USB 重新枚举通常几秒内恢复）"
                info["transient"] = True
            else:
                info["error"] = ("未检测到设备。请确认 USB 已连接、已在开发者选项开启 USB 调试，"
                                 "并在手机弹窗点「允许」——正在自动重连。")
            return self._json(info)
        if not good:
            serial, st = devs[0]
            info["serial"] = serial
            info["error"] = (f"{_err_name(serial)} 状态异常（{st}）："
                             f"请在手机上点击「允许 USB 调试」后自动重连。")
            return self._json(info)

        # 先把每台设备的能力快照备齐。当前查看的那台同步算（首屏就要用），
        # 其余的交后台线程预热，避免设备一多状态接口就被 adb 拖慢。
        caps: dict[str, dict] = {}
        try:
            caps[cur] = _caps_for(cur, get_device(cur))
        except Exception:  # noqa: BLE001 —— 单台取不到就跳过，别拖垮整条状态
            pass
        for s in good:
            if s in caps:
                continue
            hit = _caps_cache.get(s)
            if hit and time.time() - hit[0] < _CAPS_TTL:
                caps[s] = hit[1]
        _warm_caps_async([s for s in good if s not in caps])
        info["caps"] = caps
        try:
            d = get_device(cur or None)
            T = _STATUS_PROBE_TIMEOUT
            w, h = d.screen_size(timeout=T)
            # model 用显示名（同型号两台也不会都叫 XYZ），label 是这一批里的唯一名
            _dl = next((x for x in info["devices"] if x["serial"] == d.serial), {})
            # 焦点与锁屏合并成一次 dumpsys；两者都是导航栏要用的状态。
            _focus, _kg = d.window_info(timeout=T)
            info.update(connected=True, serial=d.serial,
                        model=_dl.get("model") or d.model(timeout=T),
                        label=_dl.get("label") or "",
                        width=w, height=h, focus=_focus,
                        keyguard=_kg)
            # 电量与系统版本：读不到就给 -1 / 空串，前端据此隐藏对应显示。
            # 这两项各自一次 adb 往返，失败不影响其它字段。
            try:
                info["battery"] = d.battery_level(timeout=T)
                info["battery_status"] = d.battery_status(timeout=T)
            except Exception:
                info["battery"] = -1
                info["battery_status"] = ""
            try:
                info["android"] = d.android_version(timeout=T)
            except Exception:
                info["android"] = ""
            # 能力四项优先用刚算好的快照，省掉重复探测。
            cap = caps.get(d.serial) or {}
            # OOBE 国家：前端据此把「一键运行」置灰（节日卡片要求中国）
            info["country"] = cap.get("country") or _device_country(d)
            # root 检测：停电建议三张卡要求 root 版设备
            info["root"] = cap.get("root") or _device_root(d)
            # FANS 版检测：出行卡（接驳/检票口/航班）要求国内管线
            info["fans"] = cap.get("fans") or _device_fans(d)
            # 型号检测：NOTE 系列上纪念日策划案卡不出卡
            info["modelInfo"] = cap.get("modelInfo") or _device_model_info(d)
            # 插拔 SIM 不需要等型号缓存过期。当前设备和多机面板共用本次探测。
            if info["modelInfo"].get("is_17_1") and not _session(d.serial).run["running"]:
                states = d.shell_timeout("getprop gsm.sim.state", timeout=T) or ""
                info["modelInfo"] = dict(info["modelInfo"], has_sim=suggestions.has_sim(states))
                caps[d.serial] = dict(cap, modelInfo=info["modelInfo"])
        except Exception as exc:
            info["error"] = str(exc)
        self._json(info)

    def _events_after(self, after: str, serial: str = ""):
        """返回 id > after 的事件（可只取某一台设备的）。

        事件 id 在进程内全局递增，每条都带 serial 字段：前端可以用一条游标
        同时跟所有设备，也可以按串号只看一台。

        注意：done 事件里带着完整 result，serialize 时必须排除，否则会把整个
        历史回放一遍、前端看到的永远是旧场景的 done。
        """
        try:
            after_id = int(after)
        except ValueError:
            after_id = 0
        want = str(serial or "").strip()
        if want:
            out = _session(want).events_after(after_id)
        else:
            out = []
            for sess in _all_sessions():
                out.extend(sess.events_after(after_id))
            out.sort(key=lambda e: e.get("id") or 0)
        # 只报「真的有内容或真在线」的会话：_session() 是懒建的，
        # 空串会话（没指定设备时 _resolve_serial 给的默认）不该出现在 runs 里，
        # 否则前端会拿一个 serial="" 的幽灵设备去渲染浮层。
        runs = {sess.serial: sess.snapshot() for sess in _all_sessions() if sess.serial}
        key = want or _selected or ""
        view = _peek_session(key)
        run = view.full_run() if view else Session("").full_run()
        # 只有没指定设备时才做「谁在跑就给谁」的兜底（老前端的单设备语义）；
        # 指定了设备就必须老老实实回那台的，否则前端会把别人的进度画到自己头上。
        if not want and not run["running"]:
            for sess in _all_sessions():
                if sess.run["running"]:
                    run = sess.full_run()
                    break
        # 回放历史事件时不带完整 result（可能很大且已经通过 done 事件给过）
        slim = []
        for e in out:
            if e.get("t") == "done" and isinstance(e.get("result"), dict):
                e = {k: v for k, v in e.items() if k != "result"}
            slim.append(e)
        self._json({"events": slim, "run": run, "runs": runs})

    def _screenshot(self, serial: str = ""):
        # 插拔/授权弹窗那一瞬 adb transport 会重新注册，这期间 device_list()
        # 短暂变空，get_device() 就抛「未检测到设备」。截图默认 5 秒轮一次、
        # 多机时几台一起轮，撞上这个窗口的概率不低，用户看到的就是一张红字报错。
        # 这里对失败分支重试一次（正常路径零额外延迟），抖动窗口通常几百毫秒就过去了。
        last: Exception | None = None
        for attempt in range(2):
            try:
                png = get_device(_resolve_serial(serial) or None).screenshot_png()
                return self._bytes(png, "image/png")
            except Exception as exc:  # noqa: BLE001
                last = exc
                if attempt == 0:
                    time.sleep(0.4)
        return self._json({"error": str(last)}, 500)

    # ---------- POST ----------
    def do_POST(self):
        try:
            self._route_post()
        except Exception as exc:  # noqa: BLE001
            app_log.exception("POST " + self.path)
            traceback.print_exc()
            self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def _post_serial(self, body: dict) -> str:
        """POST 里的设备串号：body.serial 优先，其次 ?serial=，都没有交给兜底。"""
        raw = str(body.get("serial") or "").strip()
        if raw:
            return raw
        q = parse_qs(urlparse(self.path).query)
        return str((q.get("serial", [""])[0] or "")).strip()

    def _route_post(self):
        path = urlparse(self.path).path
        if path == "/api/run-history":
            try:
                rows = run_history.merge(self._body().get("records"))
            except ValueError as exc:
                return self._json({"error": str(exc)}, 400)
            return self._json({"records": rows})
        if path == "/api/scenario/pause":
            return self._ctrl_action("pause")
        if path == "/api/scenario/resume":
            return self._ctrl_action("resume")
        if path == "/api/scenario/stop":
            return self._ctrl_action("stop")
        if path == "/api/scenario/confirm":
            return self._confirm_answer()
        if path == "/api/scenario/ask":
            return self._ask_answer()
        if path.startswith("/api/scenario/"):
            return self._start(path[len("/api/scenario/"):])
        if path == "/api/scrcpy":
            return self._scrcpy()
        if path == "/api/device":
            return self._set_device()
        if path == "/api/device/restore-time":
            return self._restore_time()
        if path == "/api/device/restore-locale":
            return self._restore_locale()
        if path == "/api/update/apply":
            return self._download_update()
        if path == "/api/update/download":
            return self._download_update()
        if path == "/api/update/prepare":
            return self._prepare_update()
        if path == "/api/update/restart":
            return self._restart_update()
        self._json({"error": "not found"}, 404)

    def _ctrl_action(self, action: str):
        """运行中的场景控制：暂停 / 继续 / 结束（按设备）。"""
        body = self._body()
        serial = _resolve_serial(self._post_serial(body))
        sess = _session(serial)
        with _lock:
            if not sess.run["running"]:
                return self._json({"error": "当前没有运行中的任务"}, 400)
            if action == "pause":
                sess.ctrl["paused"] = True
            elif action == "resume":
                sess.ctrl["paused"] = False
            elif action == "stop":
                sess.ctrl.update(stop=True, paused=False)
            paused = bool(sess.ctrl["paused"])
        # emit 内部还要拿 _lock，必须在锁外面发（_lock 不是可重入锁）
        sess.emit({"t": action, "no": 0})
        self._json({"ok": True, "paused": paused, "serial": serial})

    def _confirm_answer(self):
        """前端对「卡片是否已触发」的答复。ok: true=已触发 / false=未触发。"""
        body = self._body()
        if "ok" not in body:
            return self._json({"error": "缺少 ok 字段（true=已触发 / false=未触发）"}, 400)
        # 没带串号就找那台正在等答复的：两台同时跑到确认环节时不能答错设备
        serial = _resolve_serial(self._post_serial(body)
                                 or _serial_pending("confirm"))
        sess = _session(serial)
        with _lock:
            if not sess.confirm_state["pending"]:
                return self._json({"error": "当前没有等待中的卡片确认"}, 400)
            sess.confirm_state["ok"] = bool(body["ok"])
        sess.confirm_evt.set()
        self._json({"ok": True, "serial": serial})

    def _ask_answer(self):
        """前端对触发前询问（如 OOBE 国家是否为中国）的答复。ok: true=是 / false=否。"""
        body = self._body()
        if "ok" not in body:
            return self._json({"error": "缺少 ok 字段（true=是 / false=否）"}, 400)
        serial = _resolve_serial(self._post_serial(body) or _serial_pending("ask"))
        sess = _session(serial)
        with _lock:
            if not sess.ask_state["pending"]:
                return self._json({"error": "当前没有等待中的询问"}, 400)
            sess.ask_state["ok"] = bool(body["ok"])
        sess.ask_evt.set()
        self._json({"ok": True, "serial": serial})

    def _set_device(self):
        """多设备时指定「当前正在看」的设备串号。只接受当前在线（state=device）的串号。"""
        global _selected
        body = self._body()
        serial = str(body.get("serial") or "").strip()
        devs, conflicts = _split_devices(_adb_devs())
        if serial in conflicts:
            return self._json({"error": _sn_warning(conflicts)}, 409)
        good = [s for s, st in devs if st == "device"]
        if serial not in good:
            return self._json(
                {"error": f"{_err_name(serial)} 不在可用列表中"
                          f"（当前可用：{'、'.join(_err_name(s) for s in good) or '无'}）"}, 400)
        _selected = serial
        self._json({"selected": _selected, "devices": good})

    def _restore_time(self):
        """把设备「自动设置日期和时间」开关恢复成开（auto_time=1）。

        为什么需要这个端点
        ------------------
        后端所有走 `fast_clock.set_datetime` 的卡（重要日 8 卡、个人知识、
        频控顺延）都会先 `settings put global auto_time 0`，把设备时间跳到
        触发那一刻；出卡成功后收尾**故意不恢复**（见 _keep_time_after_run，
        一恢复联网就把时钟拉回真实时间，带存活期的卡当场过期）。于是这台
        设备的系统时间会一直停在触发时刻、而且自动校时是关的 —— 想回到真实
        时间只能点这里。

        以前这件事只能手工 `adb shell settings put global auto_time 1`，
        前端没有任何入口，等于后端有能力、界面调不出来。
        """
        body = self._body()
        serial = _resolve_serial(self._post_serial(body))
        sess = _session(serial)
        if sess.run["running"]:
            # 跑场景时改系统开关会打架（场景可能正处在设时间的中途）
            return self._json({"error": "场景运行中，等它跑完再恢复设备时间"}, 409)
        try:
            dev = get_device(serial)
        except UiError as exc:
            return self._json({"error": str(exc)}, 400)
        try:
            out = fast_clock.restore_auto_time(dev)
        except Exception as exc:
            return self._json({"error": f"恢复失败：{type(exc).__name__}: {exc}"}, 500)
        self._json({"serial": serial, **out})

    def _restore_locale(self):
        """把设备语言恢复成中文（或请求里指定的 target）。

        为什么需要这个端点
        ------------------
        前端「触发语言」可以选英语 / 阿拉伯语，后端会真的调
        `cmd locale set-device-locale` 把整台手机的语言切过去，然后**不还原**。
        跑过一次阿语卡，桌面、系统弹窗、所有按中文认卡的场景（card_probe
        是纯子串匹配）就全跟着变 —— 而且界面上完全看不出是上一张卡留下的。

        **跑完不再自动还原**（2026-12-14 起按需求取消）：收尾 finally 只清掉
        locale_stash，手机会一直停在触发语言。所以这个端点现在是**唯一的还原入口**，
        和「恢复自动校时」同构：前端设备面板上的「恢复系统语言」按钮。
        """
        body = self._body()
        serial = _resolve_serial(self._post_serial(body))
        target = str(body.get("target", "") or "").strip()
        sess = _session(serial)
        if sess.run["running"]:
            return self._json({"error": "场景运行中，等它跑完再恢复设备语言"}, 409)
        try:
            dev = get_device(serial)
        except UiError as exc:
            return self._json({"error": str(exc)}, 400)
        try:
            out = locale_switch.restore_locale(dev, target)
        except Exception as exc:
            return self._json(
                {"error": f"恢复失败：{type(exc).__name__}: {exc}"}, 500)
        # 手工点过之后快照就没意义了，清掉，免得下一轮 finally 又切一次
        sess.locale_stash = None
        self._json({"serial": serial, **out})

    def _apply_update(self):
        """开始更新：立刻返回，真正的下载/替换在后台线程里做。

        为什么不在请求里同步做完
        ------------------------
        更新要下载几 MB 再重启进程，同步做的话前端那条 fetch 会一直挂着，
        而且重启会把连接掐断、前端只看到网络错误、不知道到底成没成。所以
        这里立刻回 `{"started": true}`，进度由前端轮询 /api/update/status。

        有设备正在跑场景时拒绝更新：替换 exe/资源会打断正在跑的卡。
        """
        self._body()
        with _lock:
            if any(s.run["running"] for s in _all_sessions()):
                return self._json({"error": "有场景正在运行，等它跑完再更新"}, 409)
            rejection = github_update.reserve()
            if rejection:
                return self._json({"error": rejection}, 409)
        threading.Thread(target=github_update.apply, name="github-updater", daemon=True).start()
        self._json({"ok": True, "started": True})

    def _download_update(self):
        source = str(self._body().get("source") or "github").strip()
        with _lock:
            rejection = github_update.reserve(source)
            if rejection:
                return self._json({"error": rejection}, 409)
        threading.Thread(target=github_update.download, args=(source,),
                         name="update-downloader", daemon=True).start()
        self._json({"ok": True, "started": True})

    def _prepare_update(self):
        self._body()
        if updater.snapshot()["state"] != "downloaded":
            return self._json({"error": "请先下载更新"}, 409)
        updater._set(state="applying", detail="正在校验安装包…")
        threading.Thread(target=github_update.prepare_install, name="github-preparer", daemon=True).start()
        self._json({"ok": True, "started": True})

    def _restart_update(self):
        self._body()
        with _lock:
            if any(s.run["running"] for s in _all_sessions()):
                return self._json({"error": "有场景正在运行，请结束后再重启"}, 409)
            rejection = github_update.restart()
            if rejection:
                return self._json({"error": rejection}, 409)
        self._json({"ok": True, "started": True})

    def _start(self, scenario_id: str):
        sce = SCENARIOS_BY_ID.get(scenario_id)
        if sce is None:
            return self._json({"error": f"未知场景 {scenario_id!r}"}, 404)
        body = self._body()
        want = str(body.pop("serial", "") or "").strip()
        serial = _resolve_serial(want)
        _, conflicts = _split_devices(_adb_devs())
        if serial in conflicts or (not serial and conflicts):
            return self._json({"error": _sn_warning(conflicts)}, 409)
        sess = _session(serial)
        with _lock:
            # 下载安装包只占用网络和磁盘，不触碰正在运行的场景；只有安装/重启才阻止运行。
            if updater.snapshot()["state"] in ("applying", "restarting"):
                return self._json({"error": "正在安装更新，请完成后再运行场景"}, 409)
            if sess.run["running"]:
                return self._json({"error": "已有任务在运行"}, 409)
            sess.ctrl.update(paused=False, stop=False)
            sess.run.update(running=True, result=None, error=None,
                            started_at=time.time(), finished_at=None)
        try:
            allowed = _allowed_params(sce, body)
            if (sce.get("module") is scenario_life_card
                    and allowed.get("card") in scenario_life_card.MUSIC_HEADSET_RULES
                    and allowed.get("headset") == "connected"):
                scenario_life_card.require_music_headset(get_device(serial or None))
        except UiError as exc:
            with _lock:
                sess.run.update(running=False, error=str(exc), finished_at=time.time())
            return self._json({"error": str(exc)}, 400)
        sess.thread = threading.Thread(target=_run_scenario,
                                       args=(serial, scenario_id, allowed),
                                       daemon=True)
        sess.thread.start()
        self._json({"started": True, "scenario": scenario_id,
                    "params": allowed, "serial": serial})

    def _scrcpy(self):
        exe = _find_scrcpy()
        if not exe:
            return self._json({
                "error": "未找到 scrcpy.exe。请到 GitHub 的 Genymobile/scrcpy releases "
                         "下载 Windows 版解压到 D:\\tools\\scrcpy\\，或用 --scrcpy 指定路径，"
                         "或设置环境变量 SCRCPY_PATH。"}, 404)
        try:
            body = self._body()
            d = get_device(_resolve_serial(self._post_serial(body)) or None)
            subprocess.Popen([exe, "-s", d.serial],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        except Exception as exc:
            return self._json({"error": str(exc)}, 500)
        self._json({"launched": exe})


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
