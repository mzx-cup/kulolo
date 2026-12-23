"""Trigger the three app-lock reminder windows using the allowlisted Wave app.

真实链路：打开白名单里的金融类应用（com.wave.personal = Wave - Mobile Money）会
在 atomicbrain 里产生 `AppForegroundEvent: pay-protect app detected, trigger
APP_LOCK_STATE`，随后规则 28773 被评估；命中就派发 AITIPS_Application_Lock。

按用户要求（2026-12-09）：默认**只走真实规则链路**，失败就换日期重试，三次额度用完
直接报错提示重置手机；**不再自动直投**。前端另有「触发方式 = 直投渲染」的独立选项，
选中时只做 TPK 直投（不改时间、不消耗额度），见 scenario_privacy_common.run_stages。
"""
from __future__ import annotations

import time

from app.devices.phone_ctl import Device, UiError
from app.scenarios.scenario_birthday import Runner
from app.scenarios.scenario_privacy_common import run_stages

CARD_KEYWORDS = (
    "开启应用锁", "应用锁", "App Lock", "Lock your apps", "Protect your apps",
    "lock apps", "قفل التطبيقات",
)
# 卡片 TPK 的 intentId（也是直投选项用的那个）；rule 28773 就是这张卡。
INTENT_ID = "transsion.intent.aitips.AITIPS_Application_Lock"
INTENT_NAME = "AITIPS_Application_Lock"
RULE_ID = 28773
PACKAGE = "com.wave.personal"
ACTIVITY = "com.wave.personal/com.wave.customer.RootActivity"


def _launch_wave(dev: Device, r: Runner) -> None:
    """把 Wave 拉到前台，触发 APP_LOCK_STATE 前台事件。"""
    if not dev.shell(f"pm path {PACKAGE}").strip():
        raise UiError(
            f"未安装白名单金融应用 {PACKAGE}。请先安装 Wave（Mobile Money）后再运行"
        )
    dev.shell(f"am force-stop {PACKAGE}")
    time.sleep(0.6)
    # am start 比 monkey 可靠：休眠态下 monkey 会静默失败、焦点停在通知栏。
    out = dev.shell(f"am start -W -n {ACTIVITY}")
    if "Error" in out or "does not exist" in out:
        raise UiError(f"无法启动 {PACKAGE}：{out.strip()[:180]}")
    # 前台事件是包级的，落到登录页也算；这里只做尽力等待，不因焦点未确认而失败。
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        r.check()
        if PACKAGE in (dev.focus() or ""):
            r.log(f"已启动白名单金融应用 {PACKAGE}")
            return
        time.sleep(0.5)
    r.log(f"未确认 {PACKAGE} 进入前台，继续观察规则派发日志")


def run(dev: Device | None = None, emit=None, *, trigger_no=1, mode="real",
        control=None, confirm_fn=None, ask_fn=None) -> dict:
    try:
        raw_target = float(trigger_no)
        if not raw_target.is_integer():
            raise ValueError("触发次数必须是整数")
        target = int(raw_target)
    except (TypeError, ValueError) as exc:
        raise UiError("第几次触发必须选择 1、2 或 3") from exc
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    if str(mode or "").strip().lower() in ("mock", "direct", "inject", "直投", "直投渲染"):
        # 直投选项不需要真的装 Wave，也不启动它 —— 它只渲染卡片。
        return run_stages(dev, r, scenario_id="enable_app_lock", trigger_no=target,
                          keywords=CARD_KEYWORDS, intent_id=INTENT_ID,
                          intent_name=INTENT_NAME, rule_id=RULE_ID,
                          activate=_launch_wave, mode=mode)
    if not dev.shell(f"pm path {PACKAGE}").strip():
        raise UiError(
            f"未安装白名单金融应用 {PACKAGE}。请先安装 Wave（Mobile Money）后再运行"
        )
    return run_stages(dev, r, scenario_id="enable_app_lock", trigger_no=target,
                      keywords=CARD_KEYWORDS, intent_id=INTENT_ID,
                      intent_name=INTENT_NAME, rule_id=RULE_ID,
                      activate=_launch_wave, mode=mode)
