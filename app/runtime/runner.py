"""场景运行器：Session 取设备、调场景 run()、事件落盘、暂停/恢复/取消、云端环境与语言还原、异常与看门狗。"""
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
import app.infra.diagnostics as diagnostics
import app.cards.card_gallery as card_gallery
import app.domain.run_history as run_history
import app.cards.card_probe as card_probe
import app.cards.card_thumbs as card_thumbs
import app.devices.fast_clock as fast_clock
from app.devices.state_ledger import DeviceStateLedger, ledger_scope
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
from app.runtime.registry import SCENARIOS, SCENARIOS_BY_ID, SCENARIO_MAX_SEC, _RULE_CONTROLLED_SCENARIOS, _s
from app.runtime.context import _lock, _peek_session, _session, get_device
from app.runtime.confirm import _ask_impl, _confirm_impl, _module_takes


def _hour_can_shift_pm(sce: dict | None) -> bool:
    """这张卡的 hour 参数允许挪到下午吗（自动重试「挪时辰到 14:10」前问一句）。

    以前重试链里直接把 kwargs["hour"] 改成 14，前提是「只有重要日卡会走到
    这里」。但 freq_control.SCENARIO_FREQ 里还有 smart_traffic 这类带硬时间窗
    的卡：它的规则 2 时间窗是 00:00~11:59，run() 里 `if not (0 <= hour <= 11):
    raise UiError(...)`，注册表也把 hour 的 max 写死成 11。硬挪到 14 会让场景
    在参数校验阶段就抛异常，整轮从「重试失败」变成「error 中止」——比不挪更糟。

    判据只认注册表声明，不维护场景名单（和 _module_takes 一样，新增场景不必
    回来改这里）：number 型 hour 的 max < 14 就当它不接受下午；time 型没有上限，
    照旧允许；没声明 hour 的卡压根不会走到挪时辰那一段。
    """
    if not sce:
        return False
    for p in sce.get("params") or []:
        if str(p.get("key")) != "hour":
            continue
        if str(p.get("type")) == "number":
            try:
                return float(p.get("max")) >= 14
            except (TypeError, ValueError):
                return True
        return True
    return False


class _EmitLogger:
    """把 emit({"t":"log"}) 包成 log(msg)，给场景侧的收尾助手复用。

    scenario_power_outage.restore_region_after_run 等的第二个参数要的是
    「有 .log(msg) 的对象」（Runner 那样），而 main 这边只有 emit。包一层，
    调用点就不用写 lambda；同时实现 __call__，可调用也兼容纯 log 回调的写法。
    """

    def __init__(self, emit) -> None:
        self._emit = emit
        # 关键：_restore_region 读的是 r.log，不是调用 r(...)。少了这行会
        # 在真正还原之前就 AttributeError，等于还原整个没跑。
        self.log = self._log

    def _log(self, msg: str) -> None:
        try:
            self._emit({"t": "log", "no": 0, "msg": str(msg)})
        except Exception:  # noqa: BLE001 —— 日志失败不能影响收尾
            pass

    # locale_switch.switch_locale 这类收尾助手拿到的 r 会被同时当 Runner 用，
    # 它内部会调 r.step(...) / r.ok(...)。以前这里只实现了 log，于是
    # 「跑完自动还原系统语言」在第一次 step 就炸成 AttributeError，
    # 语言根本没切回去（实测踩过：手机停在 ar-EG，日志却写着「还原没成功」）。
    def step(self, msg: str) -> None:
        self._log(msg)

    def ok(self, msg: str) -> None:
        self._log(msg)

    def shot(self, name: str) -> None:
        pass

    def confirm(self) -> bool:
        return True

    def __call__(self, msg: str) -> None:
        self._log(msg)


def _locale_snapshot(serial: str, dev) -> str:
    """跑之前读一次设备语言并记到 Session 上，返回读到的值（可能是空串）。

    必须在 ensure_locale **之前**调：切完再读就是目标语言了，还原时会以为
    「本来就是阿语」，于是永远切不回中文。
    """
    before = ""
    try:
        before = locale_switch.read_locale(dev)
    except Exception:  # noqa: BLE001 —— 读不到就不记，收尾时也就不会乱切
        return ""
    if before:
        sess = _session(serial)
        # 只在「本轮之前没人记过」时记：上一轮如果被看门狗掐掉、没走到收尾，
        # 它留下的那份才是真正的原始语言。这里覆盖掉就会变成「还原成阿语」，
        # 等于永远切不回中文。
        if sess.locale_stash is None:
            sess.locale_stash = {"before": before, "at": time.time()}
    return before


def _restore_locale_after_run(serial: str, dev, r=None) -> dict | None:
    """把本轮切过的系统语言还原回去。幂等：没切过 / 已经还原过时返回 None。

    ⚠️ 自 2026-12-14 起**收尾不再自动调用它**（用户要求出卡后不要还原系统语言）：
    保留函数只为手工兜底与单测（tools/test_trip_frequency.py 会 patch 它）。

    只在「本轮真的切过语言」时才动手（locale_stash 由 _locale_snapshot 记、
    切成功后才有值），否则每轮收尾都白切一次语言 —— 切语言在部分机型会重启，
    那会把每张卡的收尾都拖长 1~2 分钟。
    """
    sess = _peek_session(serial)
    if sess is None:
        return None
    stash = sess.locale_stash
    if not stash:
        return None
    sess.locale_stash = None          # 先取走，避免重入
    before = str(stash.get("before") or "")
    out = None
    try:
        out = locale_switch.restore_locale(dev, before, r)
    except Exception as exc:  # noqa: BLE001 —— 收尾失败不能影响本次结果
        if r:
            r.log(f"提示：还原系统语言失败（{type(exc).__name__}: {exc}）")
    # 还原没成功就把快照放回去：否则下一轮会把「已经变成阿语的设备」记成原始
    # 语言，从此永远还原不回中文（而且下一轮还会以为「本来就是阿语、不用还原」）。
    if not (out and out.get("ok")):
        sess.locale_stash = stash
    return out


def _pause_sec(ctrl: dict, seconds: float) -> None:
    """可被「结束」打断的短等待。

    重试的几档里都要等 2~4 秒（launcher 重建小部件的时间）。直接 time.sleep
    会让用户在这几秒里点「结束」没反应 —— 那是假死感，体验上比等待本身更糟。
    这里按 0.2s 切片，一直盯着 ctrl["stop"]。
    """
    left = float(seconds or 0)
    while left > 0:
        if ctrl.get("stop"):
            raise ScenarioStopped("用户结束场景")
        step = min(0.2, left)
        time.sleep(step)
        left -= step


def _keep_time_after_run(result: dict, ran_ok: bool) -> bool:
    """跑完之后要不要把设备时间留在触发时刻（不恢复自动校时）。

    **只要这张卡真触发成功了就留**（手机上所有卡一视同仁）：卡能看见的前提
    就是「设备时间还在触发时刻」—— 收尾一恢复 auto_time=1，联网 NITZ 几秒内
    把时钟拉回真实时间，带存活期的卡（通用音乐卡 / 视频卡 置顶 15 分钟、
    存在 60 分钟）立刻过期从智慧建议里消失，重要日 / 节日这类按日期定的卡
    也会跟着错位，用户看到的就是「跑完了但没卡」。
    想校正时钟时点设备面板的「恢复自动校时」即可（POST /api/device/restore-time）。

    没出卡（confirmed_ok is False）或场景直接抛异常（ran_ok 为假）时照常恢复：
    把时钟白停在假日期上，只会让后面按真实日期算窗口的卡（航班/火车/节日）
    静默落空，一点收益都没有。
    """
    if not ran_ok or not isinstance(result, dict):
        return False
    # 没走自动识别的卡 confirmed_ok 是 None（不知道出没出卡），按成功算 ——
    # 与结算口径一致（见 sess.prev_run.update(ok=...)）。
    return result.get("confirmed_ok") is not False


def _run_scenario(serial: str, scenario_id: str, params: dict) -> None:
    """在某台设备上跑一个场景（线程体）。

    原来是纯全局的，现在所有状态都从这台设备的 Session 拿：两台机器同时跑，
    各自的进度、日志、暂停、结束、卡片识别互不影响。
    """
    sce = SCENARIOS_BY_ID.get(scenario_id)
    sess = _session(serial)
    # Diagnostics capture only the events emitted after this run starts. The
    # floor is read before any runner/controller event for this attempt.
    _diag_floor = sess.seq
    _error_trace = ""
    emit = sess.emit
    ctrl = sess.ctrl
    with _lock:
        ctrl["owner"] = threading.get_ident()
        sess.confirm_state.update(pending=False, ok=None)
        # 自动识别回调要靠它查「这个场景该认哪几个文案」
        sess.run["scenario"] = scenario_id

    # 循环里会整体重新赋值；先在这里占位，收尾段（finally）要读它判断
    # 「这张卡到底出没出」（见 _keep_time_after_run）。
    result: dict = {}
    # 场景是否正常跑到收尾（没抛异常 / 没被结束）。默认 False：中途挂了就
    # 不能把设备时钟停在半路的假日期上，收尾段照常恢复自动校时。
    _run_ok = False
    # 每次尝试单独一本设备状态账本；Runner 通过 ContextVar ledger_scope 共享，
    # 场景自己登记 restore/keep，运行器在成功和异常路径都兜底 finish。
    ledger: DeviceStateLedger | None = None

    # ── 看门狗：20 分钟后强杀场景，防止卡死后 409 死锁 ──
    _watchdog_fired = threading.Event()
    def _watchdog():
        if _watchdog_fired.is_set():
            return
        _watchdog_fired.set()
        with _lock:
            sess.prev_run.update(id=scenario_id, ok=False)
            sess.run.update(running=False,
                            error=f"场景运行超过 {SCENARIO_MAX_SEC // 60} 分钟，看门狗强制结束",
                            finished_at=time.time())
        emit({"t": "error", "msg": f"场景 {scenario_id} 超时被看门狗终止"})
        traceback.print_stack()
    _wd_timer = threading.Timer(SCENARIO_MAX_SEC, _watchdog)
    _wd_timer.daemon = True
    _wd_timer.start()

    def _reset_watchdog():
        nonlocal _wd_timer
        _wd_timer.cancel()
        _wd_timer = threading.Timer(SCENARIO_MAX_SEC, _watchdog)
        _wd_timer.daemon = True
        _wd_timer.start()

    _preserve_trip = False
    try:
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        if sce is None:
            raise ValueError(f"未知场景 {scenario_id!r}")
        kwargs = dict(params)
        if scenario_id in _RULE_CONTROLLED_SCENARIOS:
            # 听书模块依据规则 21/22 自行顺延，框架不能再跳日或刷新桌面。
            kwargs.pop("trigger_no", None)
            kwargs["auto_retry"] = "0"
        import app.domain.trip_environment as trip_environment
        _preserve_trip = trip_environment.preserves_sms_frequency(scenario_id, kwargs)
        import app.domain.train_quota as train_quota
        _check_train_quota = train_quota.applies(scenario_id, kwargs)
        train_departure = _check_train_quota and scenario_id == "train_first_show"
        if _preserve_trip and scenario_id == "flight_reminder":
            kwargs["mode"] = "sms"  # 旧前端残留 auto 也不能回退直投。
        # retry 是「重新触发」开关，只在这里消费，不往下传给场景 run()。
        # 表单给过来的是字符串，bool("0") 是 True，必须按字面值判。
        is_retry = str(kwargs.pop("retry", "") or "").strip().lower() in (
            "1", "true", "yes", "on")
        # 触发语言只在这里消费（切系统语言 + 可能重启），不下传给场景 run()。
        # 空值表示「不切语言，用手机当前语言」，这是老调用方的行为，保持不变。
        want_locale = str(kwargs.pop("locale", "") or "").strip()
        # ── 频控兜底的两个参数：只在这里消费，同样不下传给场景 run() ──
        #
        # trigger_no = 第几次触发。频控计数（ability 21/22/35/43）存在设备里，
        # 同一张卡一个周期只投一次，而这个「已经用过一次」的状态用户看不见也
        # 清不掉。选「第 2 次」的含义就是：假定这个周期已经用过一次，开局先把
        # 设备日期推过一个周期，让场景算出来的目标日直接落到下一个窗口里。
        # 这样用户不必等到下个月，也不必手工拨手机时间。
        #
        # auto_retry = 没出卡时是否自动顺延 + 清桌面再跑。以前这一步是弹窗问
        # 用户「要不要下个月再试」，等于把重试交回给人；现在默认自动做完，
        # 用户点「一键运行」就得到最终结果（成功，或者带原因的失败）。
        #
        # 但有的场景自己就实现了 trigger_no（目前只有 worship_mode：1=当天、
        # 2=+8 天、3=+38 天、0=自动，每条都对应它自己的三条频控 ability）。
        # 那种情况必须原样下传、由场景自己算顺延，否则这里会把它 pop 掉，
        # 场景退回默认值，用户选的「第 3 次」静默失效。
        native_trigger = sce is not None and _module_takes(sce["module"], "trigger_no")
        default_trigger = "0" if scenario_id == "visha_music_suggest" else "1"
        raw_trigger = str(kwargs.get("trigger_no", default_trigger) or default_trigger).strip()
        try:
            trigger_no = int(float(raw_trigger))
        except (TypeError, ValueError):
            trigger_no = 1
        if not native_trigger:
            kwargs.pop("trigger_no", None)
        else:
            # 场景自己管顺延，这里不能再推一次设备日期（会叠加成双倍顺延）
            trigger_no = 1
        _auto_raw = kwargs.pop("auto_retry", None)
        if scenario_id == "visha_music_suggest":
            # 固定从当天开始。默认仅确认满额才顺延，调用方可要求只测当天。
            trigger_no = 1
            auto_retry = str(_auto_raw).strip().lower() not in ("0", "false", "no", "off")
        else:
            auto_retry = str("1" if _auto_raw is None else _auto_raw or "").strip().lower() in (
                "1", "true", "yes", "on")
        if trigger_no == 0:
            # 「自动」挡：不知道这是第几次，所以开局不动时间，让后端在没出卡时
            # 自己按阶梯顺延。它等价于「第 1 次触发 + 必须自动重试」。
            trigger_no = 1
            auto_retry = True
        freq = freq_control.freq_of(scenario_id)
        if scenario_id == "smart_traffic":
            # 由场景核实 10058 当日额度；旧收藏的次数和通用重试不能提前跳日。
            trigger_no, auto_retry = 1, False
        if _preserve_trip:
            trigger_no, auto_retry, freq = 1, False, None
            note = ("短信触发：检查共享额度，满额时查找下一天的班次"
                    if _check_train_quota else "短信触发：保留缓存、展示状态与当前测试日")
            emit({"t": "log", "no": 0, "msg": note})
        # freq 为 None 的卡片（节日卡）没有可顺延的周期：既不支持「第 N 次」，
        # 也不自动重试 —— 它们的日期是联网拉来的节日窗口，推走就彻底不匹配了。
        max_attempts = 1 if (freq is None or not auto_retry) else max(1, int(freq[2]))
        if scenario_id == "visha_music_suggest":
            kwargs["retry_interval"] = auto_retry
        kwargs["control"] = ctrl
        if scenario_id == "transsion_work":
            kwargs["reset_watchdog"] = _reset_watchdog
        # 闭包把「这台设备」焊死：场景侧签名一个字都不用改
        kwargs["confirm_fn"] = (
            lambda r, _d=serial, _s=scenario_id: _confirm_impl(
                _session(_d).dev, _s, r, emit, ctrl))
        kwargs["ask_fn"] = (
            lambda r, p, _d=serial: _ask_impl(_d, r, p, emit, ctrl))
        dev = get_device(serial)
        # 把「暂停/结束」闸门挂到设备句柄上：长等待/动作前实时响应，
        # 而不是等步骤边界才生效（用户点了暂停但手机还在动的那种假死感）。
        dev.control = ctrl
        if scenario_id in suggestions.IDS:
            suggestions.check_device(dev)
        if scenario_id == "smart_traffic":
            # 在切语言、跳日及清缓存前排除不支持天气注入的设备。
            scenario_smart_traffic.weather_access(dev, scenario_birthday.Runner(dev, emit=emit, control=ctrl))
        import app.domain.trip_environment as trip_environment
        if trip_environment.is_trip_scenario(scenario_id):
            from app.devices.sms_mock import require_root
            require_root(dev)
        if want_locale:
            _label = locale_kit.label_for_locale(want_locale)
            _norm = locale_kit.normalize_locale(want_locale)
            _shown = _label if _label.replace("-", "").lower() == _norm.replace("-", "").lower() \
                else f"{_label}（{_norm}）"
            emit({"t": "log", "no": 0, "msg": f"触发语言：{_shown}"})
            # 先记下跑之前的真实语言，切完再读就是目标语言了，还原时会以为
            # 「本来就是阿语」→ 永远切不回中文（这个顺序不能反）。
            _loc_at = time.time()
            _loc_before = _locale_snapshot(serial, dev)
            # 用真实 Runner 承载语言切换的日志/步骤事件，前端进度条能看见这一段；
            # 重启后 adb transport 会换掉，所以下面重新取一次设备句柄。
            _switched = locale_switch.ensure_locale(
                dev, want_locale,
                scenario_birthday.Runner(dev, emit=emit, control=ctrl),
                timeout=240.0)
            dev = get_device(serial)
            dev.control = ctrl
            if _switched:
                emit({"t": "log", "no": 0,
                      "msg": f"跑完不再自动还原系统语言：手机会一直停在"
                             f"{locale_kit.label_for_locale(want_locale) or want_locale}"
                             f"（跑之前是 {locale_kit.label_for_locale(_loc_before) if _loc_before else '中文'}）"
                             "；想切回去点设备面板的「恢复系统语言」"})
            else:
                # 没切成两种可能：
                #   a) 上一轮被看门狗掐掉、手机还停在别的语言上 —— 那份旧快照
                #      必须留着，收尾时要按它还原（不能覆盖，也不能清）；
                #   b) 这轮选的正是手机当前语言（例如中文机选中文）—— 什么都没
                #      变，把这轮刚记的快照丢掉，免得收尾白读一次 / 白打一行
                #      「不用还原」。
                _stash = _session(serial).locale_stash or {}
                if float(_stash.get("at") or 0) >= _loc_at - 0.001:
                    _session(serial).locale_stash = None
        quota_params = {}
        if _check_train_quota and scenario_id == "train_gate":
            quota_params = train_quota.prepare_run(
                dev, scenario_id, kwargs, lambda msg: emit({"t": "log", "no": 0, "msg": msg}), ctrl)
            if quota_params:
                emit({"t": "log", "no": 0,
                      "msg": f"手机已切换到 {quota_params['travel_date']}",
                      "train_rollover_date": quota_params["travel_date"],
                      "requested_travel_date": kwargs.get("travel_date", "")})
            kwargs.update(quota_params)
        # 上一次同一场景以「未触发 / 报错」收尾 → 这次也算重试，照样先清缓存。
        # 但总结类卡片（monthly/yearly summary，sce["no_cache_clear"]）例外：
        # 它们靠系统定时 + 云端下发渲染，而 pm clear launcher3 会把智慧建议小部件
        # 整个删掉 —— 上一轮失败后再来一次 pre-clear，等于开局就把小部件清空，
        # 后面无论等多久都读不到卡片（实测踩过：第 1 轮后每轮都是空小部件）。
        with _lock:
            prev_failed = (sess.prev_run["id"] == scenario_id
                           and not sess.prev_run["ok"])
        no_cache_clear = bool(sce.get("no_cache_clear")) or _preserve_trip
        if is_retry or prev_failed:
            why = "点了重新触发" if is_retry else "上次没触发成功"
            if no_cache_clear:
                emit({"t": "log", "no": 0,
                      "msg": f"重新触发（{why}）：保留缓存与频控状态，直接执行，不重启桌面"})
            else:
                # 这一支在「上次没触发成功」时会自动触发。以前它清 atomiccore，
                # 后来退成清 launcher3 —— 两种都会把智慧建议小部件打坏（前者
                # cardsCount 归零，后者退化成 2x2 图标格），只能重启手机恢复，
                # 于是「一次失败之后连着几轮全失败」。现在只重启桌面进程：
                # 小部件布局保留，视图重建，卡还能正常渲染。
                emit({"t": "log", "no": 0,
                      "msg": f"重新触发（{why}）：先重启桌面进程刷新小部件"
                             f"（保留布局，不动原子服务）"})
                dev.log = lambda m: emit({"t": "log", "no": 0, "msg": m})
                freq_control.apply_clear(dev, "launcher", log=dev.log)
        # 「第 N 次触发」：开局先把设备日期推过 N-1 个频控周期。
        # 放在 locale 切换和 pre-clear 之后 —— 那两步会重启设备 / 重建小部件，
        # 先把时间推好再去折腾它们，推过的日期会被重启后的校时抹回去。
        if freq is not None and trigger_no >= 2:
            _unit0, _step0, _ = freq
            _jump = _step0 * (trigger_no - 1)
            emit({"t": "log", "no": 0,
                  "msg": f"按「第 {trigger_no} 次触发」起跑：先把设备日期顺延 "
                         f"{freq_control.unit_label(_unit0, _jump)}"
                         f"（等价于这个周期已经用过 {trigger_no - 1} 次）"})
            freq_control.advance(
                dev, _unit0, _jump,
                log=lambda m: emit({"t": "log", "no": 0, "msg": m}))
            _pause_sec(ctrl, 1.0)

        # ── 执行 + 自动重试 ────────────────────────────────────────────
        # 每一轮都完整重跑场景（种事件 → 设时间 → 息屏 → 解锁 → 自动识别），
        # 失败就按 freq_control.RETRY_LADDER 换一档再试：
        #   第 2 次：不顺延，只重新触发一次（很多失败是渲染慢，不是频控）
        #   第 3 次：顺延一个频控周期 + 重启桌面进程
        #   第 4 次：再顺延一个周期（上一次可能撞上早安卡独占的曝光窗口）
        # **绝不 pm clear 任何包**：清 atomiccore 会让 cardsCount 归零；清
        # launcher3 会让智慧建议小部件退化成 2x2 图标格。两者都只能重启手机
        # 恢复（实测见 freq_control 模块注释）。「刷新桌面」只重启进程。
        attempt = 0
        shifted = daily_shifts = 0
        important_refreshed = False
        last_reason = ""
        last_reason_text = ""
        while True:
            attempt += 1
            if attempt > 1:
                # 看门狗按「一轮」计时，不是按「整个重试链」：否则第二轮刚开跑
                # 就被上一轮残留的 40 分钟计时器杀掉。每轮重挂一次。
                _reset_watchdog()
                # 按上一次的原因挑档位：已经判明是频控就跳掉「原地重来」那一档
                # （原因没变，原地再来一次结果也不会变），直接顺延时间。
                rung = freq_control.rung_for(attempt - daily_shifts - 2, last_reason)
                daily = last_reason == "daily_quota"
                if last_reason == "important_mismatch" and not important_refreshed:
                    runner = scenario_birthday.Runner(dev, emit, control=ctrl)
                    runner.check()
                    scenario_birthday.refresh_important_config(dev, runner)
                    important_refreshed = True
                    rung = {"shift": False, "clear": "none", "settle": 1,
                            "why": "按校时后的日期重新触发重要日卡片"}
                if daily:
                    rung = {"shift": True, "clear": "none", "settle": 1,
                            "why": "当日额度已满，保留缓存并切到下一天重试"}
                if (scenario_id in ("storage_saving_img", "storage_saving_video")
                        and last_reason == "freq_quota"):
                    rung = {"shift": True, "clear": "none", "settle": 1,
                            "why": "存储卡频控达上限，保留 PhoneMaster 状态顺延 7 天重试"}
                    # 重试必须保留 PhoneMaster 的频控 sp；否则 reset_freq=1 会
                    # pm clear，看似成功实际清掉了被测的频控状态。
                    kwargs["reset_freq"] = 0
                emit({"t": "log", "no": 0,
                      "msg": f"第 {attempt} 次尝试：{rung['why']}"
                             + (f"（上次没出卡的原因：{last_reason_text}）"
                                if last_reason_text else "")})
                # 小部件被别的卡占着（早安卡 / 使用引导 / 新闻晨报）时，只顺延
                # 日期是徒劳的 —— 场景每次都会把时间设回同一个时辰，还是上午。
                # 必须把场景自己的时辰参数挪到下午才轮得到重要日卡（实测把
                # greeting 放到 14:10 一次就出卡）。
                if last_reason in ("morning_window", "slot_occupied") and "hour" in kwargs:
                    _old = f"{kwargs.get('hour')}:{kwargs.get('minute')}"
                    try:
                        _h = int(float(kwargs.get("hour")))
                    except (TypeError, ValueError):
                        _h = 0
                    # 挪之前先问注册表：这张卡的 hour 允许到下午吗？
                    # smart_traffic 的规则 2 时间窗是 00:00~11:59，run() 里
                    # 硬校验 hour<=11，注册表也写死 max=11。硬挪到 14:10 会让
                    # 它直接 raise UiError，整轮从「重试失败」变成「异常中止」
                    # —— 比不挪更糟。所以按声明判断，不维护场景名单。
                    if not _hour_can_shift_pm(sce):
                        emit({"t": "log", "no": 0,
                              "msg": f"上次小部件被别的卡占着，但这张卡的时辰 "
                                     f"{_old} 有硬上限（挪到下午会被场景直接拒掉），"
                                     "这一轮只换日期/重触发，不改时辰"})
                    elif _h < 14:
                        kwargs["hour"] = 14
                        kwargs["minute"] = 10
                        emit({"t": "log", "no": 0,
                              "msg": f"上次小部件被别的卡占着，这次把目标时辰从 "
                                     f"{_old} 挪到 14:10 再触发"})
                    else:
                        emit({"t": "log", "no": 0,
                              "msg": f"上次小部件被别的卡占着，但目标时辰已经是 "
                                     f"{_old}（下午），不再挪时辰，直接换日期/重触发"})
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                freq_control.apply_clear(
                    dev, str(rung.get("clear") or "none"),
                    log=lambda m: emit({"t": "log", "no": 0, "msg": m}))
                if daily:
                    if train_departure:
                        before = scenario_birthday.device_date(dev)
                    if not freq_control.advance(dev, "day", 1,
                            log=lambda m: emit({"t": "log", "no": 0, "msg": m})):
                        raise UiError("无法将设备时间切到下一天，已停止重试")
                    daily_shifts += 1
                    if train_departure:
                        after = scenario_birthday.device_date(dev)
                        if (after - before).days != 1:
                            raise UiError(f"手机日期未按预期顺延一天（{before} → {after}）")
                        day = after.isoformat()
                        emit({"t": "log", "no": 0, "msg": f"已切到 {day}，重新查询火车班次",
                              "train_rollover_date": day,
                              "requested_travel_date": kwargs.get("travel_date", "")})
                        kwargs["travel_date"] = day
                    if scenario_id == "boomplay_recent_music":
                        kwargs["gap"] = "skip"  # 已顺延一天，不再叠加场景的跳时
                elif rung.get("shift") and freq is not None:
                    if freq_control.advance(dev, freq[0], freq[1],
                            log=lambda m: emit({"t": "log", "no": 0, "msg": m})):
                        shifted += freq[1]
                _pause_sec(ctrl, float(rung.get("settle") or 0))
            with _lock:
                # 每轮开跑前清空：否则上一轮的 ok=True 会让本轮失败被当成成功。
                sess.confirm_state.update(ok=None, reason="", reason_text="")
            # 新的尝试用新账本（上一轮的账本已经收尾，不能重复登记）。
            ledger = DeviceStateLedger(serial=serial, scenario_id=scenario_id, emit=emit)
            try:
                # 火车出发提醒每轮都核对额度。预检满额与下发时被拦截共用逐日重试。
                if train_departure:
                    train_quota.prepare_run(dev, scenario_id, kwargs,
                        lambda msg: emit({"t": "log", "no": 0, "msg": msg}), ctrl)
                with ledger_scope(ledger):
                    result = sce["module"].run(dev, emit=emit, **kwargs)
            except UiError as exc:
                if isinstance(exc, scenario_storage_saving.StorageFreqLimited):
                    reason = "freq_quota"
                elif isinstance(exc, DailyQuotaFull):
                    reason = "daily_quota"
                else:
                    raise
                with _lock:
                    sess.confirm_state.update(ok=False, reason=reason, reason_text=str(exc))
                result = {"ok": False, "summary": str(exc), "freq_blocked": str(exc)}
            with _lock:
                _ok = sess.confirm_state["ok"]
                last_reason = str(sess.confirm_state.get("reason") or "")
                last_reason_text = str(sess.confirm_state.get("reason_text") or "")
            # ok 是 None 表示这个场景根本没走自动识别（例如图像卡没登记文案），
            # 这种情况重试也没意义 —— 按成功结算，保持老行为。
            if _ok is not False:
                break
            if ctrl["stop"]:
                raise ScenarioStopped("用户结束场景")
            if last_reason == "daily_quota":
                continue
            if scenario_id == "visha_music_suggest":
                break
            if attempt - daily_shifts >= max_attempts:
                emit({"t": "log", "no": 0,
                      "msg": f"已经试了 {attempt} 次都没出卡，不再重试。"
                             f"原因：{last_reason_text or '未知'}"})
                break
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        _wd_timer.cancel()
        _watchdog_fired.set()
        # 到这里说明场景本身跑通了（下不下卡另说，看 confirmed_ok）。
        _run_ok = True
        # 场景正常返回时也先收尾账本（事件在 done 之前送达前端）；
        # 已 finish 的账本幂等，异常路径由 finally 兜底。
        ledger.finish()
        # 场景中途是否有过卡片确认（ok=True/False）；没有则为 None
        with _lock:
            result["confirmed_ok"] = sess.confirm_state["ok"]
            if attempt > 1:
                result["retry_rounds"] = attempt - 1
            if shifted:
                result["shifted"] = shifted
                result["shift_unit"] = freq[0] if freq else "day"
            elif daily_shifts:
                result.update(shifted=daily_shifts, shift_unit="day")
            elif quota_params:
                result["shifted"] = 1
                result["shift_unit"] = "day"
            if result["confirmed_ok"] is False:
                result["reason"] = last_reason
                result["reason_text"] = last_reason_text
                _tip = freq_control.unit_label(
                    freq[0] if freq else "day", freq[1] if freq else 1)
                result["summary"] = (
                    f"试了 {attempt} 次都没出卡（{last_reason_text or '原因未知'}）。"
                    + ("这张卡没有自动重试。" if max_attempts <= 1
                       else f"可以把「第几次触发」调到下一次，或隔 {_tip}再试。"))
            sess.prev_run.update(id=scenario_id,
                                 ok=(result["confirmed_ok"] is not False))
            sess.run.update(running=False, result=result, error=None,
                            finished_at=time.time())
        # 出卡成功、且设备时钟确实被钉在了触发时刻（auto_time 已关）时，收尾不会
        # 恢复自动校时（见 _keep_time_after_run），把停住的时钟写进 result 让前端
        # 结果文案能直接说出来。大多数卡压根不碰系统时间、auto_time 一直开着，
        # 那种情况没有「停住的时刻」可报，留空让前端略过。
        if _keep_time_after_run(result, True):
            try:
                if fast_clock.read_auto_time(dev) == "0":
                    result["kept_clock"] = fast_clock.read_clock_text(dev) or ""
            except Exception:  # noqa: BLE001
                result["kept_clock"] = ""
        emit({"t": "done", "result": result})
    except ScenarioStopped as exc:
        _wd_timer.cancel()
        _watchdog_fired.set()
        if ledger is not None:
            ledger.finish()
        with _lock:
            sess.prev_run.update(id=scenario_id, ok=False)
            sess.run.update(running=False, error=str(exc), finished_at=time.time())
        emit({"t": "error", "msg": str(exc)})
    except Exception as exc:
        _wd_timer.cancel()
        _watchdog_fired.set()
        if ledger is not None:
            ledger.finish()
        with _lock:
            sess.prev_run.update(id=scenario_id, ok=False)
            sess.run.update(running=False, error=str(exc), finished_at=time.time())
        _error_trace = traceback.format_exc()
        # 只留 str(exc) 会把真正的出错位置弄丢，排障全靠猜；
        # 这里把完整 traceback 打到 stderr（服务日志里能看）并落盘。
        app_log.exception(f"scenario {scenario_id}", serial=serial)
        traceback.print_exc()
        emit({"t": "error", "msg": f"{type(exc).__name__}: {exc}"})
    finally:
        if ledger is not None:
            try:
                ledger.finish()
            except Exception:  # 账本已逐项捕获；这里只兜住意外的收尾故障
                traceback.print_exc()
        # 运行一结束（不管成败）就把闸门摘掉：它只在运行期间有意义，
        # 留着的话下一次 /api/status 的电量/截图探测会被 _ctl_gate 堵住。
        # 只在「没有新运行顶上」时摘：看门狗杀掉旧线程后用户马上又点运行，
        # 旧线程的 finally 不能把新一轮的闸门也清了。
        s = _peek_session(serial)
        if s is not None and s.dev is not None and not s.run["running"]:
            s.dev.control = None
            # 停电三张卡的真实链路会把设备时区改成 Africa/Nairobi、OOBE 国家改成
            # KE（scenario_power_outage._set_timezone）。场景自己会在 finally 里还原，
            # 但被看门狗掐掉 / 场景中途写代码漏了就不会。这里再兜一次：幂等，
            # 没碰过时区时直接返回 None、不产生日志。
            try:
                scenario_power_outage.restore_region_after_run(
                    s.dev,
                    _EmitLogger(emit),
                    None,
                )
            except Exception as exc:  # noqa: BLE001
                emit({"t": "log", "no": 0,
                      "msg": f"还原设备时区/国家失败（不影响本次结果）："
                             f"{type(exc).__name__}: {exc}"})
            # 收尾是否把「自动设置时间」恢复成开，只看这张卡到底出没出
            # （见 _keep_time_after_run）：出卡成功就把时钟留在触发时刻，
            # 恢复的话联网 NITZ 几秒内拉回真实时间，卡当场就过期 / 错位了。
            # 没出卡、场景抛异常、被停止时照常恢复 —— 把时钟白停在假日期上
            # 只会让后面按真实日期算窗口的卡（航班/火车/节日）静默落空。
            _keep = (_preserve_trip or scenario_id in _RULE_CONTROLLED_SCENARIOS
                     or _keep_time_after_run(result, _run_ok))
            if _keep:
                # 只有「这张卡确实把 auto_time 关掉、把时钟拨到触发时刻」才谈得上
                # 保留；大多数卡（路况、快递、闹钟提示…）压根不碰系统时间，
                # auto_time 一直是 1，这时候什么都不用说，也别谎报「停在某时刻」。
                try:
                    _pinned = fast_clock.read_auto_time(s.dev) == "0"
                except Exception:  # noqa: BLE001
                    _pinned = False
                if _pinned:
                    emit({"t": "log", "no": 0,
                          "msg": ("规则卡验证保留当前系统时间，避免迟到的卡片过期：" if scenario_id in _RULE_CONTROLLED_SCENARIOS
                                  else "短信频控验证，保留当前系统时间：" if _preserve_trip else "出卡成功，先不恢复系统时间：") +
                                 f"设备时间仍停在 {fast_clock.read_clock_text(s.dev) or '触发时刻'}，"
                                 "看完卡再点设备面板的「恢复自动校时」（不点也会一直停在这里）"})
            else:
                try:
                    _r = fast_clock.restore_auto_time(s.dev)
                    _tz_note = ("、自动设置时区也恢复成开了"
                                if str(_r.get("time_zone_before") or "") == "0" else "")
                    if _r.get("ok"):
                        emit({"t": "log", "no": 0,
                              "msg": f"已恢复设备自动校时（auto_time=1{_tz_note}），"
                                     f"当前系统时间 {_r.get('clock') or '未知'}"})
                    else:
                        emit({"t": "log", "no": 0,
                              "msg": f"提示：设备自动设置时间仍是关闭状态"
                                     f"（auto_time 读回 {_r.get('after') or '空'}），"
                                     "可点设备面板的「恢复自动校时」手动恢复"})
                except Exception as exc:  # noqa: BLE001
                    emit({"t": "log", "no": 0,
                          "msg": f"恢复自动校时失败（不影响本次结果）："
                                 f"{type(exc).__name__}: {exc}"})
            # 触发语言不再自动还原（2026-12-14 起按需求取消）：收尾只清掉快照，
            # 手机会一直停在触发语言；想切回去点设备面板的「恢复系统语言」。
            try:
                if s.locale_stash:
                    _before = str(s.locale_stash.get("before") or "")
                    s.locale_stash = None
                    emit({"t": "log", "no": 0,
                          "msg": f"按要求不自动还原系统语言：手机仍停在触发语言（跑之前是 "
                                 f"{locale_kit.label_for_locale(_before) if _before else '未知'}）"
                                 "；想切回去点设备面板的「恢复系统语言」"})
            except Exception as exc:  # noqa: BLE001
                emit({"t": "log", "no": 0,
                      "msg": f"记录系统语言状态失败（不影响本次结果）："
                             f"{type(exc).__name__}: {exc}"})
        if s is not None:
            diag_id = None
            try:
                bundle = diagnostics.save_run_bundle(
                    s.snapshot(), scenario=sce, params=params,
                    events=s.events_after(_diag_floor), trace=_error_trace,
                    serial=serial, app_version=_START_VERSION)
                diag_id = bundle.stem if bundle is not None else None
            except Exception:  # diagnostics must never break scenario settlement
                traceback.print_exc()
            try:
                run_history.record_run(serial, s.snapshot(), SCENARIOS, diagnostic_id=diag_id)
            except Exception:
                traceback.print_exc()
