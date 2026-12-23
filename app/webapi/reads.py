"""Read-only HTTP routes: status, events, screenshots, cards and static assets.

Mixed into app.server.Handler. Device/session state is owned by app.runtime.context
and is always accessed through that module object so monkeypatches hit one owner.
"""
from __future__ import annotations

import time
import traceback
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import app.cards.card_gallery as card_gallery
import app.cards.card_thumbs as card_thumbs
import app.domain.run_history as run_history
import app.infra.app_log as app_log
import app.infra.app_version as app_version
import app.infra.diagnostics as diagnostics
import app.infra.github_update as github_update
import app.infra.runtime_paths as runtime_paths
import app.infra.updater as updater
import app.runtime.context as context
import app.scenarios.scenario_suggestion_171 as suggestions


HOST = "127.0.0.1"
WEB = runtime_paths.resource_path("web")
_START_TIME = time.time()
_START_VERSION = app_version.VERSION
MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


class ReadRoutesMixin:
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
            for _s in context._all_sessions():
                if _s.run["running"]:
                    _cur = str(_s.run["scenario"] or "")
                    break
            return self._json({"ok": True, "uptime": time.time() - _START_TIME,
                               "scenario": _cur, "running": context._running_serials()})
        if path == "/api/scenarios":
            return self._json({"scenarios": context._scenarios_json()})
        if path == "/api/run-history":
            return self._json({"records": run_history.list_records()})
        if path.startswith("/api/diagnostics/"):
            name = path[len("/api/diagnostics/"):]
            bundle = diagnostics.read_bundle(name[:-4]) if name.endswith(".zip") else None
            if bundle is None:
                return self._json({"error": "诊断包不存在"}, 404)
            return self._send(200, "application/zip", bundle, extra_headers=(
                ("Content-Disposition", f'attachment; filename="phone-remote-diag-{name[:-4]}.zip"'),
                ("X-Content-Type-Options", "nosniff"),
            ))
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
        info = {"connected": False, "scrcpy": context._find_scrcpy_async()}
        devs = context._adb_devs()   # 实时列表，前端每 3~5 秒拉一次，插线/换机自动识别
        if not devs and time.time() - context._last_devs_seen < 60:
            # 插第二台（尤其同型号）时 adb 会把 transport 全部重注册一遍，这一瞬
            # device_list() 可能返回空。空列表会把整页翻成「未检测到设备」、
            # 截图接口同时开始 500，用户看到的就是「识别不到 + 报错」。
            # 只在「刚才还有设备」的 60 秒内补采一次（正常插拔/重注册窗口），
            # 真正没插手机的用户不会因此每次轮询都白等。
            time.sleep(0.25)
            devs = context._adb_devs()
        if devs:
            context._last_devs_seen = time.time()
        devs, conflicts = context._split_devices(devs)
        info["snWarning"] = context._sn_warning(conflicts)
        good = [s for s, st in devs if st == "device"]
        info["devices"] = context._device_entries(devs)
        info["selected"] = context._selected
        info["targets"] = {s: st for s, st in devs}

        # 每台一份运行快照：两台同时跑时前端靠它分别渲染各自的进度。
        runs: dict[str, dict] = {}
        for sess in context._all_sessions():
            runs[sess.serial] = sess.snapshot()
        for s in good:
            runs.setdefault(s, context._session(s).snapshot())
        info["runs"] = runs
        info["running"] = context._running_serials()

        # 老前端的单一 run：给「当前查看的那台」；它没在跑就退回任意在跑的。
        cur = context._selected if (context._selected and context._selected in good) else (good[0] if good else "")
        # selected 报「当前正在看的那台」，不是裸 _selected：单机、没人显式挑过机器
        # 时 _selected 是 None，前端拿去当「正在看的机器」就是 null，「一键运行」会
        # 误报「没有在线设备」——明明状态栏都认出机型了。跟下面 view_run 用同一个 cur。
        info["selected"] = cur or None
        view_run = context._session(cur).full_run()
        if not view_run["running"]:
            for sess in context._all_sessions():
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
            if time.time() - context._last_devs_seen < 60:
                info["error"] = "设备连接中断，正在自动重连…（USB 重新枚举通常几秒内恢复）"
                info["transient"] = True
            else:
                info["error"] = ("未检测到设备。请确认 USB 已连接、已在开发者选项开启 USB 调试，"
                                 "并在手机弹窗点「允许」——正在自动重连。")
            return self._json(info)
        if not good:
            serial, st = devs[0]
            info["serial"] = serial
            info["error"] = (f"{context._err_name(serial)} 状态异常（{st}）："
                             f"请在手机上点击「允许 USB 调试」后自动重连。")
            return self._json(info)

        # 先把每台设备的能力快照备齐。当前查看的那台同步算（首屏就要用），
        # 其余的交后台线程预热，避免设备一多状态接口就被 adb 拖慢。
        caps: dict[str, dict] = {}
        try:
            caps[cur] = context._caps_for(cur, context.get_device(cur))
        except Exception:  # noqa: BLE001 —— 单台取不到就跳过，别拖垮整条状态
            pass
        for s in good:
            if s in caps:
                continue
            hit = context._caps_cache.get(s)
            if hit and time.time() - hit[0] < context._CAPS_TTL:
                caps[s] = hit[1]
        context._warm_caps_async([s for s in good if s not in caps])
        info["caps"] = caps
        try:
            d = context.get_device(cur or None)
            T = context._STATUS_PROBE_TIMEOUT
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
            info["country"] = cap.get("country") or context._device_country(d)
            # root 检测：停电建议三张卡要求 root 版设备
            info["root"] = cap.get("root") or context._device_root(d)
            # FANS 版检测：出行卡（接驳/检票口/航班）要求国内管线
            info["fans"] = cap.get("fans") or context._device_fans(d)
            # 型号检测：NOTE 系列上纪念日策划案卡不出卡
            info["modelInfo"] = cap.get("modelInfo") or context._device_model_info(d)
            # 插拔 SIM 不需要等型号缓存过期。当前设备和多机面板共用本次探测。
            if info["modelInfo"].get("is_17_1") and not context._session(d.serial).run["running"]:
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
            out = context._session(want).events_after(after_id)
        else:
            out = []
            for sess in context._all_sessions():
                out.extend(sess.events_after(after_id))
            out.sort(key=lambda e: e.get("id") or 0)
        # 只报「真的有内容或真在线」的会话：_session() 是懒建的，
        # 空串会话（没指定设备时 _resolve_serial 给的默认）不该出现在 runs 里，
        # 否则前端会拿一个 serial="" 的幽灵设备去渲染浮层。
        runs = {sess.serial: sess.snapshot() for sess in context._all_sessions() if sess.serial}
        key = want or context._selected or ""
        view = context._peek_session(key)
        run = view.full_run() if view else context.Session("").full_run()
        # 只有没指定设备时才做「谁在跑就给谁」的兜底（老前端的单设备语义）；
        # 指定了设备就必须老老实实回那台的，否则前端会把别人的进度画到自己头上。
        if not want and not run["running"]:
            for sess in context._all_sessions():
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
                png = context.get_device(context._resolve_serial(serial) or None).screenshot_png()
                return self._bytes(png, "image/png")
            except Exception as exc:  # noqa: BLE001
                last = exc
                if attempt == 0:
                    time.sleep(0.4)
        return self._json({"error": str(last)}, 500)
