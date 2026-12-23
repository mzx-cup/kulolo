"""Trigger the three dual-system (xhide/vault) reminder windows.

真实链路：打开 xhide/vault 会在 atomicbrain 里产生
`AppForegroundEvent: dual/xhide detected, trigger XHIDE_STATE`，随后规则
10222 被评估；命中就派发 AITIPS_DUAL_SYSTEM。

按用户要求（2026-12-09）：默认**只走真实规则链路**，失败换日期重试，额度用完直接报错
提示重置手机；**不再自动直投**。前端另有「触发方式 = 直投渲染」的独立选项，见
scenario_privacy_common.run_stages。
"""
from __future__ import annotations

import time

from app.devices.phone_ctl import Device, UiError
from app.scenarios.scenario_birthday import Runner
from app.scenarios.scenario_privacy_common import run_stages

CARD_KEYWORDS = (
    "开启双系统", "双系统", "Dual system", "XHide", "Vault", "Second space",
    "Private space", "隐私空间", "إخفاء",
)
INTENT_ID = "transsion.intent.aitips.AITIPS_DUAL_SYSTEM"
INTENT_NAME = "AITIPS_DUAL_SYSTEM"
RULE_ID = 10222
PACKAGE = "com.xui.xhide"
ACTIVITY = "com.xui.xhide/.SecBoxActivity"


def _open_vault(dev: Device, r: Runner) -> None:
    """打开 vault / 双系统入口，触发 XHIDE_STATE 前台事件。

    实测：启动后焦点会被 com.transsion.zahooc 的隐私锁页面接管（已初始化过密码
    的机器还会弹忘记密码层），但 XHIDE_STATE 事件照样正确产生，无需操作密码页。
    """
    if not dev.shell(f"pm path {PACKAGE}").strip():
        raise UiError(f"未找到双系统组件 {PACKAGE}，该机型可能不支持 xhide/vault")
    out = dev.shell(f"am start -W -n {ACTIVITY}")
    if "Error" in out or "does not exist" in out:
        raise UiError(f"无法打开 vault：{out.strip()[:180]}")
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        r.check()
        focus = dev.focus() or ""
        if PACKAGE in focus or "zahooc" in focus:
            r.log(f"已打开 vault（焦点：{focus.split()[0] if focus else '未知'}）")
            # 留出时间让 BrainEventManager 派发 XHIDE_STATE 并完成规则评估。
            time.sleep(6.0)
            return
        time.sleep(0.5)
    r.log("未确认 vault 进入前台，继续观察规则派发日志")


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
        # 直投选项不需要真的打开 vault —— 它只渲染卡片。
        return run_stages(dev, r, scenario_id="enable_dual_system", trigger_no=target,
                          keywords=CARD_KEYWORDS, intent_id=INTENT_ID,
                          intent_name=INTENT_NAME, rule_id=RULE_ID,
                          activate=_open_vault, mode=mode)
    if not dev.shell(f"pm path {PACKAGE}").strip():
        raise UiError(f"未找到双系统组件 {PACKAGE}，该机型可能不支持 xhide/vault")
    return run_stages(dev, r, scenario_id="enable_dual_system", trigger_no=target,
                      keywords=CARD_KEYWORDS, intent_id=INTENT_ID,
                      intent_name=INTENT_NAME, rule_id=RULE_ID,
                      activate=_open_vault, mode=mode)
