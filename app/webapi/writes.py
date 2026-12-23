"""Mutating HTTP routes: controls, answers, device state and update actions.

Mixed into app.server.Handler. These handlers validate input and dispatch work;
the long-running scenario runner and updater remain owned by their modules.
"""
from __future__ import annotations

import subprocess
import threading
import time
import traceback
from urllib.parse import parse_qs, urlparse

import app.devices.fast_clock as fast_clock
import app.devices.locale_switch as locale_switch
import app.domain.run_history as run_history
import app.infra.app_log as app_log
import app.infra.github_update as github_update
import app.infra.updater as updater
import app.runtime.context as context
import app.runtime.runner as runner
import app.scenarios.scenario_life_card as scenario_life_card
from app.devices.phone_ctl import UiError
from app.runtime.registry import SCENARIOS_BY_ID


class WriteRoutesMixin:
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
        serial = context._resolve_serial(self._post_serial(body))
        sess = context._session(serial)
        with context._lock:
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
        serial = context._resolve_serial(self._post_serial(body)
                                 or context._serial_pending("confirm"))
        sess = context._session(serial)
        with context._lock:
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
        serial = context._resolve_serial(self._post_serial(body) or context._serial_pending("ask"))
        sess = context._session(serial)
        with context._lock:
            if not sess.ask_state["pending"]:
                return self._json({"error": "当前没有等待中的询问"}, 400)
            sess.ask_state["ok"] = bool(body["ok"])
        sess.ask_evt.set()
        self._json({"ok": True, "serial": serial})

    def _set_device(self):
        """多设备时指定「当前正在看」的设备串号。只接受当前在线（state=device）的串号。"""
        body = self._body()
        serial = str(body.get("serial") or "").strip()
        devs, conflicts = context._split_devices(context._adb_devs())
        if serial in conflicts:
            return self._json({"error": context._sn_warning(conflicts)}, 409)
        good = [s for s, st in devs if st == "device"]
        if serial not in good:
            return self._json(
                {"error": f"{context._err_name(serial)} 不在可用列表中"
                          f"（当前可用：{'、'.join(context._err_name(s) for s in good) or '无'}）"}, 400)
        context._selected = serial
        self._json({"selected": context._selected, "devices": good})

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
        serial = context._resolve_serial(self._post_serial(body))
        sess = context._session(serial)
        if sess.run["running"]:
            # 跑场景时改系统开关会打架（场景可能正处在设时间的中途）
            return self._json({"error": "场景运行中，等它跑完再恢复设备时间"}, 409)
        try:
            dev = context.get_device(serial)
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
        serial = context._resolve_serial(self._post_serial(body))
        target = str(body.get("target", "") or "").strip()
        sess = context._session(serial)
        if sess.run["running"]:
            return self._json({"error": "场景运行中，等它跑完再恢复设备语言"}, 409)
        try:
            dev = context.get_device(serial)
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
        with context._lock:
            if any(s.run["running"] for s in context._all_sessions()):
                return self._json({"error": "有场景正在运行，等它跑完再更新"}, 409)
            rejection = github_update.reserve()
            if rejection:
                return self._json({"error": rejection}, 409)
        threading.Thread(target=github_update.apply, name="github-updater", daemon=True).start()
        self._json({"ok": True, "started": True})

    def _download_update(self):
        source = str(self._body().get("source") or "github").strip()
        with context._lock:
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
        with context._lock:
            if any(s.run["running"] for s in context._all_sessions()):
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
        serial = context._resolve_serial(want)
        _, conflicts = context._split_devices(context._adb_devs())
        if serial in conflicts or (not serial and conflicts):
            return self._json({"error": context._sn_warning(conflicts)}, 409)
        sess = context._session(serial)
        with context._lock:
            # 下载安装包只占用网络和磁盘，不触碰正在运行的场景；只有安装/重启才阻止运行。
            if updater.snapshot()["state"] in ("applying", "restarting"):
                return self._json({"error": "正在安装更新，请完成后再运行场景"}, 409)
            if sess.run["running"]:
                return self._json({"error": "已有任务在运行"}, 409)
            sess.ctrl.update(paused=False, stop=False)
            sess.run.update(running=True, result=None, error=None,
                            started_at=time.time(), finished_at=None)
        try:
            allowed = context._allowed_params(sce, body)
            if (sce.get("module") is scenario_life_card
                    and allowed.get("card") in scenario_life_card.MUSIC_HEADSET_RULES
                    and allowed.get("headset") == "connected"):
                scenario_life_card.require_music_headset(context.get_device(serial or None))
        except UiError as exc:
            with context._lock:
                sess.run.update(running=False, error=str(exc), finished_at=time.time())
            return self._json({"error": str(exc)}, 400)
        sess.thread = threading.Thread(target=runner._run_scenario,
                                       args=(serial, scenario_id, allowed),
                                       daemon=True)
        sess.thread.start()
        self._json({"started": True, "scenario": scenario_id,
                    "params": allowed, "serial": serial})

    def _scrcpy(self):
        exe = context._find_scrcpy()
        if not exe:
            return self._json({
                "error": "未找到 scrcpy.exe。请到 GitHub 的 Genymobile/scrcpy releases "
                         "下载 Windows 版解压到 D:\\tools\\scrcpy\\，或用 --scrcpy 指定路径，"
                         "或设置环境变量 SCRCPY_PATH。"}, 404)
        try:
            body = self._body()
            d = context.get_device(context._resolve_serial(self._post_serial(body)) or None)
            subprocess.Popen([exe, "-s", d.serial],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
        except Exception as exc:
            return self._json({"error": str(exc)}, 500)
        self._json({"launched": exe})
