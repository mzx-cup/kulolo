"""Shared execution helpers for the app-lock and dual-system privacy cards.

出卡政策（2026-12-09 按用户明确要求调整，原文）：

    「当前卡片触发不要走直投，失败了就换日期自动重试，若三次机会都被消耗，
      则直接报错，告诉用户额度已用完，请重置手机，失败了不要走直投，
      可以另外加个直投的选项，这个选项专门直投」

所以本模块分成两个互斥的通道（2026-12-09 再次确认：真实通道里
**不回退、不兜底、不直投**）：

* **真实规则触发（默认，mode=real）**：把设备时间拨到目标节点的傍晚 ->
  执行场景自己的触发动作 -> 读 logcat 判定规则引擎是否真实派发。
  * 没派发就**自动换到下一天再试**（默认连续 3 天），对应「当日已达上限就换时间重试」；
  * 全部日期都没派发就抛错，错误文案里列出试过的日期和最后阻塞的 ability；
  * 检测到 ability 15（max trigger count 3）拦截，或本机进度已跑满 3 次，
    直接抛「额度已用完，请重置手机」；
  * **这条通道里没有任何直投/兜底分支**。
* **直投渲染（mode=mock，前端「触发方式」里的另一个选项）**：不拨时间、
  不过规则引擎、不消耗设备端额度，只把同一 intentId 的官方 TPK 投进 TACS。
  只有用户显式选它才会走。

关于 ability 40 的历史结论（保留给维护者，别重复推导）：
  * ability 40 = ReminderCountAbility，rule 里写 EQUAL 1，实测不是简单计数；
  * 2026-12-08 17:58、12-15 20:10、2027-01-14 20:30 三次走通过真实派发；
  * 上午 10:30 一定失败，傍晚 20:10 之后才有机会；
  * 设备端提醒次数用光后再怎么改日期都不会放行（2027-06-01 实测仍被 ability=40
    拦在 sb 列表末尾），这正是「请重置手机」的由来。
"""
from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
import json
import re
import time

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
import app.devices.fast_clock as fast_clock
from app.devices.phone_ctl import Device, KEY_HOME, UiError
from app.infra.runtime_paths import state_path
from app.scenarios.scenario_birthday import (
    Runner, _fast_unlock, _wait_screen_on, goto_launcher_home,
)

STAGE_OFFSETS = {1: 3, 2: 7, 3: 30}

# 真实链路只在当天傍晚之后命中 ability 40（三次实测成功都在 17:58~20:30）。
REAL_HOUR = 20
REAL_MINUTE = 10
REAL_WAIT_SEC = 20       # 单个日期等规则引擎真实派发（实测派发在动作后 0~2 秒内）
CARD_WAIT_SEC = 40       # 等卡面渲染并认卡
MOCK_WAIT_SEC = 25       # 直投后等卡面
REAL_DATE_ATTEMPTS = 3   # 每次节点最多连续试几个日期（当天没放行就换下一天）
SCREEN_OFF_TIMEOUT_MS = 1800000
DEFAULT_SCREEN_OFF_TIMEOUT_MS = 60000   # 读不到用户原值时退回的默认超时

KEYCODE_SLEEP = 223
KEYCODE_WAKEUP = 224

QUOTA_EXHAUSTED_MSG = (
    "设备端三次隐私提醒额度已用完（规则 ability 15 的上限是 3 次），"
    "继续改日期也不会再出卡，请重置手机后再试。"
    "如果手机已经恢复出厂/重置过，本机还留着「三次已完成」的进度，"
    "把 %APPDATA%\\phone-remote\\ 下文件名以场景 id 开头的 json 删掉再跑即可。"
    "只想在这台机器上把卡片渲染出来看效果，请把「触发方式」切成「直投渲染」"
    "——那个选项不消耗额度，也不用重置手机。"
)

_MOCK_MODES = ("mock", "direct", "inject", "直投", "直投渲染")


def stage_date(base: date, stage: int) -> date:
    if stage not in STAGE_OFFSETS:
        raise UiError("第几次触发必须选择 1、2 或 3")
    return base + timedelta(days=STAGE_OFFSETS[stage])


def normalize_mode(mode) -> str:
    """把前端传过来的触发方式收敛成 real / mock 两种。"""
    text = str(mode or "").strip().lower()
    return "mock" if text in _MOCK_MODES else "real"


def progress_path(dev: Device, scenario_id: str):
    product = dev.shell("getprop ro.product.device").strip()
    android_id = dev.shell("settings get secure android_id").strip().lower()
    if not product or not re.fullmatch(r"[0-9a-f]{16}", android_id):
        raise UiError("无法读取当前手机的系统标识，请重新连接手机后再试")
    key = sha256(f"{dev.serial}/{product}/{android_id}".encode()).hexdigest()[:24]
    return state_path(f"{scenario_id}-{key}.json")


def _save(path, progress: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(progress), encoding="utf-8")
    tmp.replace(path)


def _load(path) -> dict:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise UiError("本机场景进度文件格式异常，拒绝继续以免重复消耗触发次数")
    return value


def _require_ready(dev: Device, r: Runner, require_network: bool = True) -> str:
    """跑前自检，返回**修改前的** screen_off_timeout，供调用方在 finally 里还原。

    直投通道（mode=mock）只渲染卡片、不依赖联网判定，所以那里传 require_network=False。
    """
    if fast_clock.read_auto_time(dev) != "1":
        # 上一次运行若在中途被打断，可能把 auto_time 留在 0；先尝试自愈。
        try:
            fast_clock.restore_auto_time(dev, log=r.log)
        except Exception as exc:  # noqa: BLE001
            r.log(f"尝试恢复自动校时失败：{exc}")
    if fast_clock.read_auto_time(dev) != "1":
        raise UiError("手机未开启自动校时。请先打开「自动设置日期和时间」，再运行场景")
    if require_network and not re.search(r"Active default network:\s*\d+", dev.shell(
            "dumpsys connectivity | grep 'Active default network:'")):
        raise UiError("手机没有联网，请连接 Wi-Fi 或移动数据后再试")
    # 手机可能还在息屏：先亮屏、清通知栏、解锁，否则 goto_launcher_home 会因为
    # mCurrentFocus=null 直接失败（实测点击「一键运行」时设备多半是黑的）。
    _prepare_screen(dev, r)
    try:
        goto_launcher_home(dev, r)
    except UiError:
        # 冷启动/息屏后第一次回桌面偶尔抢不到焦点，再叫一次。
        _prepare_screen(dev, r)
        goto_launcher_home(dev, r)
    if not card_probe.find_widget(dev.dump()):
        raise UiError("桌面没有智慧建议小部件，请先添加")
    dev.shell("logcat -G 4M -b main")
    # 整个场景要反复亮屏/息屏/改时间，别让屏幕中途睡过去。
    # 先记下用户原来的超时值，跑完必须还原 —— 不能把设备留在 30 分钟常亮。
    try:
        original = dev.shell("settings get system screen_off_timeout").strip()
    except Exception:  # noqa: BLE001
        original = ""
    try:
        dev.shell(f"settings put system screen_off_timeout {SCREEN_OFF_TIMEOUT_MS}")
        dev.stayon(True)
    except Exception as exc:  # noqa: BLE001
        r.log(f"设置常亮失败（不影响主流程）：{exc}")
    return original


def _restore_screen(dev: Device, r: Runner, original: str) -> None:
    """还原屏幕超时与常亮设置。任何分支退出场景都必须走这里。"""
    text = (original or "").strip()
    usable = bool(re.fullmatch(r"[1-9][0-9]{2,9}", text))
    # 原值恰好是「本场景自己留下的 30 分钟」时不能照抄，否则泄漏会一代代传下去。
    if usable and int(text) < SCREEN_OFF_TIMEOUT_MS:
        value = text
    else:
        value = str(DEFAULT_SCREEN_OFF_TIMEOUT_MS)
    try:
        dev.shell(f"settings put system screen_off_timeout {value}")
    except Exception as exc:  # noqa: BLE001
        r.log(f"还原屏幕超时失败（不影响结果）：{exc}")
    try:
        dev.stayon(False)
    except Exception as exc:  # noqa: BLE001
        r.log(f"取消常亮失败（不影响结果）：{exc}")


_LOG_GREP = r"not match:|onCardTrigger|onCardExposed|sendIntent ruleId="


def _read_logs(dev: Device) -> str:
    """只取与规则判定/派发/曝光相关的行。

    不能用 tail -N 截断全文：双系统打开 vault 时 logcat 十几秒就有近 2000 行，
    规则判定那几行在很早就被挤出了窗口，导致 blocked ability 读成「未知」、
    真实派发也认不出来（实测踩过）。
    """
    return dev.shell(
        f"logcat -d -b main | grep -v adbd | grep -E '{_LOG_GREP}' | tail -200") or ""


def _blocked_id(logs: str, rule_id: int) -> str:
    """从 `not match:sb=...` 里取最后一个编号 = 真正失败的那个 ability。

    README 第 545 行明确：sb 列表里最后一个编号才是失败项，前面的都是已通过。
    """
    found = re.findall(rf"not match:sb=([0-9,]+)\s*ruleId={rule_id}\b", logs)
    if not found:
        return ""
    return found[-1].rstrip(",").rsplit(",", 1)[-1].strip()


def _prepare_screen(dev: Device, r: Runner) -> None:
    dev.shell(f"input keyevent {KEYCODE_WAKEUP}")
    time.sleep(0.6)
    dev.shell("wm dismiss-keyguard")
    time.sleep(0.5)
    if dev.locked():
        _fast_unlock(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.8)


def _find_card(dev: Device, r: Runner, keywords, tries: int = 4):
    for attempt in range(max(1, tries)):
        r.check()
        try:
            hit = card_probe.find_card_fast(dev, keywords, log=r.log, flips=2)
        except Exception as exc:  # noqa: BLE001 —— 认卡抖动不该直接判失败
            r.log(f"认卡第 {attempt + 1} 次异常：{exc}")
            hit = None
        if hit is not None:
            return hit
        time.sleep(1.6)
    return None


def _attempt_real(dev: Device, r: Runner, day: date, activate, hit_re,
                  rule_id: int, stage: int):
    """拨到黄昏窗口执行触发动作，返回 (是否真实派发, 失败的 ability 编号, 日志)。"""
    r.step(f"第 {stage} 次：把日期拨到 {day} 傍晚并执行触发动作")
    if not fast_clock.set_datetime(dev, day, REAL_HOUR, REAL_MINUTE, log=r.log):
        raise UiError("无法设置并校验手机系统时间")
    # 规则引擎对「当天首次亮屏/解锁」敏感，息屏再亮一次更接近真人使用。
    try:
        dev.key(KEYCODE_SLEEP)
        _wait_screen_on(dev, False, timeout=3.0)
        time.sleep(1.0)
        dev.key(KEYCODE_WAKEUP)
        _wait_screen_on(dev, True, timeout=3.0)
        time.sleep(1.2)
    except Exception as exc:  # noqa: BLE001
        r.log(f"息屏/亮屏节奏跳过：{exc}")
    if dev.locked():
        _fast_unlock(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.8)

    dev.shell("logcat -c -b main")
    activate(dev, r)

    deadline = time.monotonic() + REAL_WAIT_SEC
    blocked = ""
    while time.monotonic() < deadline:
        r.check()
        logs = _read_logs(dev)
        if hit_re.search(logs):
            return True, "", logs
        blocked = _blocked_id(logs, rule_id) or blocked
        time.sleep(1.5)
    return False, blocked, _read_logs(dev)


def _wait_exposure(dev: Device, r: Runner, exposure_re, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        r.check()
        if exposure_re.search(_read_logs(dev)):
            return True
        time.sleep(1.2)
    return False


def _candidate_days(stage: int, prev: date):
    """这个节点要依次试哪几天。

    节点日 = 上一次真实提醒日 + 3/7/30 天。设备端当天达到上限（或这天的窗口
    没放行）时就往后挪一天再试，所以这里返回「节点日 + 连续 REAL_DATE_ATTEMPTS 天」。
    """
    day = stage_date(prev, stage)
    return [day + timedelta(days=i) for i in range(max(1, REAL_DATE_ATTEMPTS))]


def _failure_message(stage: int, tried, blocked: str) -> str:
    days = "、".join(str(d) for d in tried)
    tail = (f"规则引擎最后一项阻塞 ability={blocked}。"
            if blocked else "规则引擎没有评估这条规则（可能已被设备端频控摘掉）。")
    extra = ("第 3 次已经是最后一次提醒额度，这次也没出卡，基本可以判定"
             "设备端三次额度已用完，请重置手机后再试。") if stage == 3 else \
            ("如果这台手机此前已经触发过 3 次提醒，说明设备端额度已用完，请重置手机后再试。")
    return (
        f"第 {stage} 次隐私提醒没有触发：已把时间拨到 {days} 共 {len(tried)} 天，"
        f"每天傍晚都执行了触发动作，都没有等到规则引擎真实派发（{tail}）"
        f"{extra}"
        "只想渲染卡片看效果，可以把「触发方式」切换成「直投渲染」，那个选项不消耗额度。"
    )


def _run_mock(dev: Device, r: Runner, *, intent_id: str, keywords,
              exposure_re, trigger_no: int) -> dict:
    """专用直投通道：不拨时间、不过规则引擎、不消耗设备端额度。"""
    r.step("直投渲染：把官方卡片 TPK 直接投到桌面（不改时间、不消耗额度）")
    card_inject.ensure_demo_host(dev, r)
    out = card_inject.inject(dev, r, intent_id, {}, tag="privacy-mock")
    if not card_inject.dispatch_ok(out):
        raise UiError(f"卡片直投没有成功：{(out or '').strip()[:200]}")
    _wait_exposure(dev, r, exposure_re, MOCK_WAIT_SEC)
    hit = _find_card(dev, r, keywords, tries=5)
    if hit is None:
        raise UiError("直投已下发，但桌面上没有识别到卡片，请检查智慧建议小部件是否正常")
    r.pre_hit = hit
    if not r.confirm():
        raise UiError("已找到目标卡片，但前端未能采集确认")
    r.ok("直投渲染完成")
    return {
        "confirmed_ok": True,
        "trigger_no": trigger_no,
        "trigger_date": "",
        "route": "mock",
        "summary": "已用「直投渲染」方式呈现隐私提醒卡片（不改设备时间、不消耗三次额度）",
    }


def run_stages(dev: Device, r: Runner, *, scenario_id: str, trigger_no: int,
               keywords, intent_id: str, intent_name: str, rule_id: int,
               activate, mode="real") -> dict:
    """跑第 trigger_no 次提醒。

    mode=real（默认）：只走真实规则链路，失败换日期重试，额度用完直接报错。
    mode=mock：专用直投通道，不改时间、不消耗额度。
    """
    if trigger_no not in (1, 2, 3):
        raise UiError("第几次触发必须选择 1、2 或 3")
    mode = normalize_mode(mode)
    original_timeout = _require_ready(dev, r, require_network=(mode != "mock"))

    hit_re = re.compile(
        rf"(sendIntent ruleId={rule_id}\b|onCardTrigger call Aitips_{re.escape(intent_name)})")
    exposure_re = re.compile(rf"onCardExposed call Aitips_{re.escape(intent_name)}")

    time_touched = False
    result = None
    failure = None
    restore_error = None
    route = "real"
    # 注意：所有分支（包括路径推导失败、以及下面「重新呈现」的提前返回）都必须
    # 经过这个 finally，否则 _require_ready 设下的 30 分钟亮屏 + stayon 会留在设备上。
    try:
        path = progress_path(dev, scenario_id)
        progress = _load(path)
        if mode == "mock":
            return _run_mock(dev, r, intent_id=intent_id, keywords=keywords,
                             exposure_re=exposure_re, trigger_no=trigger_no)
        if progress:
            try:
                base = date.fromisoformat(progress["base"])
                last = int(progress.get("last", 0))
            except (KeyError, TypeError, ValueError) as exc:
                raise UiError("本机场景进度信息不完整，拒绝继续以免重复消耗触发次数") from exc
            if last not in (0, 1, 2, 3):
                raise UiError("本机场景进度超出三次额度，拒绝继续")
        else:
            clock = fast_clock.read_clock_text(dev)
            if not clock:
                raise UiError("无法读取手机日期，不能计算三次触发节点")
            base = date.fromisoformat(clock[:10])
            last = 0
            progress = {"base": base.isoformat(), "last": last}

        if progress.get("quota_exhausted") or last >= 3:
            # 三次提醒额度已经全部用掉：按用户要求直接报错并提示重置手机，
            # 不再尝试改日期（设备端不会再放行）。
            raise UiError(QUOTA_EXHAUSTED_MSG)

        if trigger_no <= last:
            # 这次节点之前已经跑过：不重新推进设备时间，也不再消耗设备端额度，
            # 只检查那张卡是不是还留在桌面上（真实通道不再自动补直投）。
            r.step(f"第 {trigger_no} 次节点此前已完成，检查桌面是否仍显示该卡片")
            hit = _find_card(dev, r, keywords, tries=4)
            if hit is None:
                raise UiError(
                    f"第 {trigger_no} 次节点此前已完成，但桌面上已经找不到那张卡了。"
                    "真实通道不会补发卡片；只想重新渲染出来看效果，"
                    "请把「触发方式」切换成「直投渲染」后再运行。")
            route = "cached"
            r.pre_hit = hit
            if not r.confirm():
                raise UiError("已找到目标隐私卡，但前端未能采集确认")
            recorded = (progress.get("stages") or {}).get(str(trigger_no), {})
            return {"confirmed_ok": True, "trigger_no": trigger_no,
                    "trigger_date": recorded.get("date") or progress.get("latest", ""),
                    "route": route,
                    "summary": f"已重新确认第 {trigger_no} 次隐私提醒卡片（不再占用设备端三次提醒额度）"}

        for stage in range(last + 1, trigger_no + 1):
            # 节点按「上一次**真实**提醒日」递推（ability 40 只认真实派发）。
            anchor = progress.get("real_latest") or progress.get("latest") or base.isoformat()
            prev = date.fromisoformat(anchor)
            candidates = _candidate_days(stage, prev)

            dispatched = False
            blocked = ""
            tried = []
            for candidate in candidates:
                r.check()
                tried.append(candidate)
                progress["pending"] = {"stage": stage, "day": candidate.isoformat()}
                _save(path, progress)
                _prepare_screen(dev, r)
                time_touched = True
                dispatched, blocked, _logs = _attempt_real(
                    dev, r, candidate, activate, hit_re, rule_id, stage)
                if dispatched:
                    day = candidate
                    break
                r.log(f"{candidate} 未派发（规则最后阻塞项 ability={blocked or '未知'}）")
                if blocked == "22":
                    # 满额不占普通未放行的重试次数。
                    candidates.append(candidates[-1] + timedelta(days=1))
                if blocked == "15":
                    # ability 15 = max trigger count，设备端三次额度已经用完。
                    progress["quota_exhausted"] = True
                    progress.pop("pending", None)
                    _save(path, progress)
                    raise UiError(QUOTA_EXHAUSTED_MSG)

            if not dispatched:
                progress.pop("pending", None)
                _save(path, progress)
                raise UiError(_failure_message(stage, tried, blocked))

            r.ok("规则引擎已真实派发")
            _wait_exposure(dev, r, exposure_re, CARD_WAIT_SEC)
            hit = _find_card(dev, r, keywords, tries=4)
            if hit is None:
                raise UiError(
                    f"规则引擎已在 {day} 真实派发，但桌面上没有识别到卡面。"
                    "请确认智慧建议小部件正常后重试；只想尽快看到卡片可改用「直投渲染」。")
            progress["real_latest"] = day.isoformat()
            progress["stages"] = {**progress.get("stages", {}),
                                  str(stage): {"date": day.isoformat(), "route": "real"}}
            progress.update(last=stage, latest=day.isoformat(), route="real")
            progress.pop("pending", None)
            _save(path, progress)
            r.ok(f"已确认第 {stage} 次隐私提醒卡片（{day}）")

        r.pre_hit = hit
        if not r.confirm():
            raise UiError("已找到目标隐私卡，但前端未能采集确认")
        result = {
            "confirmed_ok": True,
            "trigger_no": trigger_no,
            "first_date": stage_date(base, 1).isoformat(),
            "trigger_date": progress["latest"],
            "route": route,
            "summary": f"已按 3/7/30 天节点真实触发并确认第 {trigger_no} 次隐私提醒卡片",
        }
    except Exception as exc:
        failure = exc
    finally:
        _restore_screen(dev, r, original_timeout)
        # 出卡成功后**不恢复自动校时**（用户 2026-12-14 要求）：一恢复，联网 NITZ
        # 几秒内把时钟拉回真实时间，刚出的卡当场过期 / 错位，用户看到的就是
        # 「跑完了但没卡」。只有失败（failure 非空）才恢复，避免把后续场景留在
        # 错误日期上。想校正时钟点设备面板的「恢复自动校时」。
        if (time_touched and failure is not None
                and fast_clock.read_auto_time(dev) == "0"):
            try:
                restored = fast_clock.restore_auto_time(dev, log=r.log)
                if not restored.get("ok"):
                    restore_error = "恢复自动校时失败，请在设备面板点击「恢复自动校时」"
            except Exception as exc:  # noqa: BLE001
                restore_error = f"恢复自动校时失败：{type(exc).__name__}: {exc}"

    if failure:
        if restore_error:
            raise UiError(f"{failure}；另外，{restore_error}") from failure
        raise failure
    if restore_error:
        raise UiError(restore_error)
    return result