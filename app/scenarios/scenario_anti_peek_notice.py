"""Exercise the three real reminder windows for the notification privacy card."""
from __future__ import annotations

from datetime import date, timedelta
from hashlib import sha256
import json
import re
import time

import app.cards.card_probe as card_probe
import app.devices.fast_clock as fast_clock
from app.devices.phone_ctl import Device, KEY_HOME, KEY_WAKEUP, UiError
from app.infra.runtime_paths import state_path
from app.scenarios.scenario_birthday import Runner, _fast_unlock, _wait_screen_on, goto_launcher_home, restart_brain
from app.scenarios.scenario_life_card import prepare_test_cloud


INTENT = "AITIPS_Anti_Peeping_notice"
CARD_KEYWORDS = ("开启通知防窥", "防止消息被偷看", "anti-peeping", "anti-peek", "prying eyes",
                 "التطفل", "التلصص")
EXPOSURE = f"onCardExposed call Aitips_{INTENT}"
TRIGGER = f"onCardTrigger call Aitips_{INTENT}"
DISPATCH = "sendIntent ruleId=28774"
BLOCKED = re.compile(r"not match:sb=([\d,]+)\s*ruleId=28774\b")
WAIT_SEC = 60


def _weekday(day: date) -> date:
    if day.weekday() >= 5:
        return day + timedelta(days=7 - day.weekday())
    return day


def _progress_path(dev):
    product = dev.shell("getprop ro.product.device").strip()
    android_id = dev.shell("settings get secure android_id").strip().lower()
    if not product or not re.fullmatch(r"[0-9a-f]{16}", android_id):
        raise UiError("无法读取当前手机的系统标识，请重新连接手机后再试")

    # 串号和型号在清数据刷机后可能保持不变，而 Android ID 会重新生成。
    # 不沿用没有系统标识的旧记录。日常重启和调系统时间不影响这个键。
    key = sha256(f"{dev.serial}/{product}/{android_id}".encode()).hexdigest()[:24]
    return state_path(f"anti-peek-{key}.json")


def _save(path, progress):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(progress), encoding="utf-8")
    tmp.replace(path)


def _attempt_logs(dev, epoch):
    out = dev.shell("logcat -d -b main -v epoch -s TAB.RuleManager:I TpkServiceCard:I | "
                    "grep -E 'ruleId=28774|AITIPS_Anti_Peeping_notice'")
    lines = []
    for line in out.splitlines():
        match = re.match(r"\s*(\d+)\.", line)
        if match and epoch <= int(match[1]) < epoch + 120:
            lines.append(line)
    return "\n".join(lines)


def _visible_card(dev):
    nodes = dev.dump()
    widget = card_probe.find_widget(nodes)
    if not widget:
        return None
    for node in nodes:
        if (not node.rid.endswith(":id/atomic_base_card_title")
                or not (widget[0] <= node.center[0] < widget[2]
                        and widget[1] <= node.center[1] < widget[3])):
            continue
        text = node.text or node.desc or ""
        keyword = next((word for word in CARD_KEYWORDS if word in text.casefold()), "")
        if keyword:
            root = next((n for n in nodes if n.rid.endswith(":id/atomic_base_card_root")
                         and widget[0] <= n.bounds[0] <= node.bounds[0]
                         and widget[1] <= n.bounds[1] <= node.bounds[1]
                         and node.bounds[2] <= n.bounds[2] <= widget[2]
                         and node.bounds[3] <= n.bounds[3] <= widget[3]), None)
            box = root.bounds if root else card_probe.card_box(nodes, widget)
            return card_probe.CardHit("home", text, keyword, box=box)
    return None


def _dismiss_previous(dev, r):
    r.step("确认上一张防窥通知已消失")
    hit = _visible_card(dev)
    if hit:
        left, top, right, bottom = hit.box
        dev.tap((left + right) // 2, (top + bottom) // 2)
        # 点击只打开防窥设置页。等 launcher 处理 click，再回桌面验证。
        try:
            dev.wait_focus("PeekProofActivity", timeout=4)
        except UiError:
            r.log("未读到防窥设置页焦点，回桌面复查卡片")
        dev.key(KEY_HOME)
        deadline = time.monotonic() + 12
        while _visible_card(dev):
            r.check()
            if time.monotonic() >= deadline:
                raise UiError("点击后上一张防窥通知仍在桌面，需消失后才能继续下一次")
    r.ok("桌面已无上一张防窥通知")


def _fire(dev, r, day, minute):
    r.step(f"拨到 {day} 11:{minute:02d} 并息屏再解锁")
    if not fast_clock.set_datetime(dev, day, 11, minute, log=r.log, pulse=False):
        raise UiError("无法设置并校验手机系统时间")
    dev.key(223)  # KEYCODE_SLEEP
    if not _wait_screen_on(dev, False):
        raise UiError("手机未息屏，无法验证新的首次解锁")
    time.sleep(1.2)
    dev.key(KEY_WAKEUP)
    if not _wait_screen_on(dev, True):
        raise UiError("手机亮屏失败")
    time.sleep(1.3)
    _fast_unlock(dev, r)
    dev.key(KEY_HOME)
    r.ok("已解锁回桌面")


def _observe(dev, r, epoch, timeout=WAIT_SEC):
    deadline = time.monotonic() + timeout
    exposed = dispatched = False
    while True:
        r.check()
        logs = _attempt_logs(dev, epoch)
        dispatched |= DISPATCH in logs or TRIGGER in logs
        exposed |= EXPOSURE in logs
        if dispatched and exposed:
            if 'launcher' not in dev.focus().casefold():
                dev.key(KEY_HOME)
            hit = _visible_card(dev)
            if hit:
                return hit, None
        blocked = BLOCKED.findall(logs)
        if blocked and not dispatched:
            return None, blocked[-1].rstrip(",").rsplit(",", 1)[-1]
        if time.monotonic() >= deadline:
            return None, "render" if dispatched else None
        time.sleep(1.2)


def run(dev: Device | None = None, emit=None, *, trigger_no=1, control=None,
        confirm_fn=None, ask_fn=None) -> dict:
    target = int(trigger_no)
    if target not in (1, 2, 3):
        raise UiError("第几次触发必须选择 1、2 或 3")
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    path = _progress_path(dev)
    progress = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    last = progress.get("last", 0)
    if not progress:
        r.log("当前系统安装没有本机防窥测试进度，从第 1 次验证手机规则")

    prepare_test_cloud(dev, r, refresh_on_switch=False)
    goto_launcher_home(dev, r)
    if not card_probe.find_widget(dev.dump()):
        raise UiError("桌面没有智慧建议小部件，请先添加")
    if not re.search(r"Active default network:\s*\d+", dev.shell(
            "dumpsys connectivity | grep 'Active default network:'")):
        raise UiError("手机没有联网，请连接 Wi-Fi 或移动数据后再试")
    # LK7k 默认 256 KiB，启动 TPK 时的大量日志会在第一次 UI 检查前冲掉规则记录。
    dev.shell("logcat -G 4M -b main")

    hit = None
    if target <= last:
        if target != last or not (hit := _visible_card(dev)):
            raise UiError(f"本机记录显示当前系统已测到第 {last} 次，无法重跑第 {target} 次。"
                          + (f"可选择第 {last + 1} 次继续。" if last < 3 else "当前安装的三阶段测试已完成。"))
        r.log(f"桌面仍显示第 {target} 次的卡片，将重新采集现有卡面")

    for stage in range(last + 1, target + 1):
        pending = progress.get("pending")
        minute = 29 + stage
        blocked = None
        if pending:
            day = date.fromisoformat(pending["day"])
            old_minute = pending.get("minute", minute)
            epoch = fast_clock.epoch_ms_for(dev, day, 11, old_minute) // 1000
            hit, blocked = _observe(dev, r, epoch, timeout=5)
            if blocked == "render":
                raise UiError(f"第 {stage} 次已由规则派发，等待桌面显示后可再次采集")
        else:
            hit = None
        if hit is None:
            if stage > 1:
                _dismiss_previous(dev, r)
                day = _weekday(date.fromisoformat(progress["first"]) +
                               timedelta(days=(7 if stage == 2 else 30)))
            else:
                now = date.fromisoformat(fast_clock.read_clock_text(dev)[:10])
                day = _weekday(now + timedelta(days=3))
            fallback = (_weekday(date.fromisoformat(progress["latest"]) + timedelta(days=30))
                        if stage == 3 else None)
            if pending:
                tried_day = date.fromisoformat(pending["day"])
                if blocked == "40" and fallback and fallback > tried_day:
                    day = fallback
                    r.log("首次后的 30 天未通过设备频控，改按第 2 次后的 30 天复核")
                elif blocked in (None, "17", "36"):
                    day = max(day, _weekday(tried_day + timedelta(days=1)))
                    if blocked is None:
                        restart_brain(dev, r)
                        goto_launcher_home(dev, r)
                elif day <= tried_day:
                    if old_minute >= 57:
                        raise UiError("该提醒窗口的重试时段已用完")
                    day, minute = tried_day, old_minute + 2
            for attempt in range(3):
                r.log(f"准备第 {stage} 次触发：{day}")
                epoch = fast_clock.epoch_ms_for(dev, day, 11, minute) // 1000
                progress["pending"] = {"day": day.isoformat(), "minute": minute}
                _save(path, progress)
                _fire(dev, r, day, minute)
                r.step(f"验证第 {stage} 次规则派发和桌面卡面")
                hit, blocked = _observe(dev, r, epoch)
                if hit or attempt == 2:
                    break
                if blocked == "40" and fallback and fallback > day:
                    r.log("首次后的 30 天未通过设备频控，改按第 2 次后的 30 天复核")
                    day = fallback
                elif blocked == "36" or (blocked == "17" and stage == 1):
                    r.log("联网时长未达门槛或当天首次解锁已用，顺延到下一个工作日")
                    day = _weekday(day + timedelta(days=1))
                elif blocked is None and attempt == 0:
                    r.log("解锁后未收到防窥规则结果，重启原子感知并用下一工作日复核")
                    restart_brain(dev, r)
                    goto_launcher_home(dev, r)
                    day = _weekday(day + timedelta(days=1))
                else:
                    break
            if not hit:
                causes = {"17": "联网时长不足", "36": "当天首次解锁条件未通过",
                          "58": "请检查通知防窥和金融防窥是否均关闭",
                          "40": "首次提醒日期或设备频控未到期", "15": "设备提醒额度已用完",
                          "render": "已派发，桌面未识别到对应卡面"}
                raise UiError(f"第 {stage} 次未确认出卡：{causes.get(blocked, blocked or '未收到规则派发')}。")
        if stage == 1:
            progress["first"] = day.isoformat()
        progress.update(last=stage, latest=day.isoformat())
        progress.pop("pending", None)
        _save(path, progress)
        r.ok(f"已确认第 {stage} 次在 {day} 出卡")

    r.pre_hit = hit
    if not r.confirm():
        raise UiError("已识别防窥通知，前端采集失败")
    return {"confirmed_ok": True, "trigger_no": target, "first_date": progress["first"],
            "trigger_date": progress["latest"], "summary": f"已验证第 {target} 次防窥通知卡片"}
