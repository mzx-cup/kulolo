"""Visha 音乐建议：投递真实规则事件，并在现有 2×2 智慧建议中找卡。

需求频控写为每天最多 3 次；当前设备预置规则观察到日上限为 2，且卡存在 60 分钟。
频控、版本和习惯由设备判断，事件送达不等于出卡成功。
"""
from __future__ import annotations

import re
import time

import card_inject
import card_probe
from phone_ctl import KEY_HOME, Device, UiError
from scenario_app_suggest import dispatch_app_suggest
from scenario_birthday import Runner, _prepare
from scenario_boomplay_music import _dispatch_event

PACKAGE = "com.transsion.magicshow"
MUSIC_PROVIDER = "content://com.transsion.magicshow.smartcard"
# 真机当前下发的是 2×2 中文卡面；资源 ID 和宿主身份还会一起校验，
# 不会仅凭这些通用文案误认其他卡片。
CARD_KEYWORDS = ("音乐与视频", "尽享精彩时刻")
ACTUAL_KEYWORDS = CARD_KEYWORDS


def _pause(r, seconds=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r.check()
        time.sleep(min(0.1, max(0, end - time.monotonic())))


def _contains(outer, inner):
    a, b, c, d = outer
    x, y, z, w = inner
    return a <= x < z <= c and b <= y < w <= d


def cutout_card(png, box):
    """按真机识别框裁切，并保留卡片实际比例。"""
    from io import BytesIO
    from PIL import Image, ImageDraw

    image = Image.open(BytesIO(png)).convert("RGBA")
    a, b, c, d = box
    a, b, c, d = max(0, a), max(0, b), min(image.width, c), min(image.height, d)
    if c <= a or d <= b:
        raise ValueError("卡片裁切区域不在截图内")
    image = image.crop((a, b, c, d))
    w, h = image.size
    mask = Image.new("L", (w * 3, h * 3), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, w * 3 - 1, h * 3 - 1), radius=min(w, h) * 0.12 * 3, fill=255)
    image.putalpha(mask.resize((w, h), Image.Resampling.LANCZOS))
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def query_music_eligibility(dev):
    """Visha 自身的音乐卡资格快照；缺字段时保留未知，交给手机规则判定。"""
    out = dev.shell(f"content call --uri {MUSIC_PROVIDER} --method query --arg music_reactivate")
    flag = re.search(r"\bis_can_show_music=(true|false)\b", out, re.I)
    reason = re.search(r"\bhit_reasons=([^,}\]]*)", out)
    return {"can_show": flag.group(1).lower() == "true" if flag else None,
            "hit_reasons": reason.group(1).strip() if reason else "",
            "raw": out.strip()[:1000]}


def diagnose_rule_miss(dev):
    """从本轮原子服务日志提取 Visha 10104 的明确拦截原因。"""
    try:
        out = dev.shell(
            "logcat -d -v brief -t 500 | grep -E "
            "'ruleId=10104|DayCountAbility|AppInstallCheckAbility|HeadsetStateAbility'"
        )
    except Exception:
        return ""
    if re.search(r"DayCountAbility.*value=2 count=2", out):
        return "设备日志显示 Visha 规则 10104 的每日额度为 2，当前 count=2，今天已用满"
    if "ruleId=10104" in out and "filter by intentDefinition" in out:
        return "设备日志显示 Visha 规则已命中，但渲染服务按 intentDefinition 过滤"
    return ""


def day_quota_exhausted(dev) -> bool:
    """判断最近日志是否明确显示 Visha 当天 2 次额度已满。"""
    try:
        out = dev.shell_timeout("logcat -d -v brief -t 180", timeout=15)
    except Exception:
        try:
            out = dev.shell("logcat -d -v brief -t 180")
        except Exception:
            return False
    return bool(re.search(r"DayCountAbility.*value=2\s+count=2", out or "", re.I))


def actual_card_on_page(nodes, width, height):
    """识别真机 2×2 卡；必须命中 Visha 资源 ID 和智慧建议宿主。"""
    titles = [n for n in nodes if n.rid == f"{PACKAGE}:id/smart_suggest_title"
              and card_probe.match_any([n.text], ACTUAL_KEYWORDS)]
    hosts = [n.bounds for n in nodes if card_probe.is_widget_label(n.desc)
             and _contains((0, 0, width, height), n.bounds)]
    for title in titles:
        boxes = [b for b in hosts if _contains(b, title.bounds)]
        if boxes:
            box = min(boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
            children = [n.bounds for n in nodes if _contains(box, n.bounds)
                        and _contains(n.bounds, title.bounds)
                        and n.bounds[2] - n.bounds[0] >= (box[2] - box[0]) * .7
                        and n.bounds[3] - n.bounds[1] >= (box[3] - box[1]) * .6
                        and not card_probe.is_widget_label(n.desc)]
            if children:
                box = min(children, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
            texts = card_probe.card_area_texts(
                [n for n in nodes if _contains(box, n.bounds)], box)
            return card_probe.CardHit(where="home", text=title.text, keyword=title.text,
                                      texts=texts, box=box)
    return None


def _smart_suggest_host(nodes, width, height):
    """返回当前桌面可见的 2×2 智慧建议宿主，不横向切换桌面页。"""
    screen = (0, 0, width, height)
    candidates = []
    for n in nodes:
        if not card_probe.is_widget_label(n.desc) or not _contains(screen, n.bounds):
            continue
        a, b, c, d = n.bounds
        w, h = c - a, d - b
        if w > 0 and h > 0 and 0.70 <= w / h <= 1.40:
            candidates.append(n.bounds)
    return min(candidates, key=lambda box: (box[2] - box[0]) * (box[3] - box[1])) if candidates else None


def _find_actual_card(dev, r):
    """只检查当前桌面页；宿主内部的堆叠轮播由等待函数上下滑动。"""
    width, height = dev.screen_size()
    dev.key(KEY_HOME)
    _pause(r)
    nodes = dev.dump()
    if not dev.launcher_visible() or card_probe.in_app_drawer(nodes):
        return None
    if not _smart_suggest_host(nodes, width, height):
        return None
    return actual_card_on_page(nodes, width, height)


def _watch_actual_card(dev, r, wait_sec):
    """等待规则渲染，只上下轮播当前 2×2 宿主，不左右翻桌面。"""
    deadline = time.monotonic() + wait_sec
    width, height = dev.screen_size()
    dev.key(KEY_HOME)
    _pause(r)
    direction = -1
    while True:
        r.check()
        nodes = dev.dump()
        if not dev.launcher_visible() or card_probe.in_app_drawer(nodes):
            raise UiError("找卡时离开了桌面，请关闭遮挡弹窗后重试")
        host = _smart_suggest_host(nodes, width, height)
        if not host:
            return None
        hit = actual_card_on_page(nodes, width, height)
        if hit:
            return hit
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        a, b, c, d = host
        y1 = b + int((d - b) * (0.78 if direction < 0 else 0.25))
        y2 = b + int((d - b) * (0.25 if direction < 0 else 0.78))
        dev.swipe((a + c) // 2, y1, (a + c) // 2, y2, 300)
        direction *= -1
        _pause(r, min(1, remaining))


def run(dev: Device | None = None, emit=None, *, headset="disconnected",
        wait_sec=60, control=None, confirm_fn=None, ask_fn=None) -> dict:
    wait_sec = int(wait_sec)
    if headset not in ("connected", "disconnected", "keep"):
        raise UiError("headset 必须为 connected / disconnected / keep")
    if not 5 <= wait_sec <= 300:
        raise UiError("wait_sec 必须在 5~300 秒之间")
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    r.card_hint = CARD_KEYWORDS[0]
    r.step("检查 Visha 已安装")
    if "package:" not in dev.shell(f"pm path {PACKAGE}"):
        raise UiError(f"请先安装支持音乐建议的 Visha APK（{PACKAGE}）")
    r.ok("已安装；当前实测版本通过本地使用记录判定音乐卡资格，无需登录")
    _prepare(dev, r)
    dev.stayon(True)
    try:
        r.step("检查 Visha 自身是否允许展示音乐卡")
        eligibility = query_music_eligibility(dev)
        r.log(f"Visha 音乐卡资格：{eligibility['raw']}")
        if eligibility["can_show"] is False:
            raise UiError("Visha 自身返回 is_can_show_music=false。当前实测 APK 要求近 30 天内"
                          "收藏、分享、搜索任意一类累计至少 3 次，并能生成有效播放跳转地址。"
                          "可进入 Visha 音乐页，打开搜索再返回，重复 3 次后重跑；无需登录。"
                          "该接口还要求系统版本至少 17.1（以 ro.tranos.version 为准）。")
        r.ok(f"已通过：{eligibility['hit_reasons'] or '使用资格满足'}" if eligibility["can_show"]
             else "接口未返回明确资格字段，继续交由手机规则判断")
        r.step("发送 Visha 应用推荐与耳机状态事件")
        # 未戴耳机测试须先断开，再发推荐，避免沿用上轮连接状态误出卡。
        # 戴耳机分支先缓存推荐列表，再发插入事件供耳机规则评估。
        if headset == "disconnected":
            out = _dispatch_event(dev, "HEADSET_PLUG", {
                "state": 0, "type": 1})
            if not card_inject.dispatch_ok(out):
                raise UiError(f"HEADSET_PLUG 投递失败：{out[:300]}")
        out = dispatch_app_suggest(dev, PACKAGE)
        if not card_inject.dispatch_ok(out):
            raise UiError(f"AppSuggestEvent 投递失败：{out[:300]}")
        if headset == "connected":
            out = _dispatch_event(dev, "HEADSET_PLUG", {"state": 1, "type": 1})
            if not card_inject.dispatch_ok(out):
                raise UiError(f"HEADSET_PLUG 投递失败：{out[:300]}")
        r.ok("推荐列表仅包含 Visha，排名 1；TOP2 / TOP8 由手机端规则判断")
        r.step(f"在现有 2×2 智慧建议内查找 Visha 音乐卡（{wait_sec} 秒）")
        hit = _watch_actual_card(dev, r, wait_sec)
        if not hit:
            reason = diagnose_rule_miss(dev)
            if reason:
                r.log(reason)
            r.shot("Visha 未识别诊断")
            if reason:
                raise UiError(f"未识别到 Visha 音乐卡：{reason}。请隔天再试，或在测试环境清理原子服务频控后重试。")
            raise UiError("未识别到 Visha 音乐卡。请检查原子服务是否包含 AITIPS_Visha_Music "
                          "意图定义及卡片包、耳机 / 习惯时段和设备频控。Visha 资格通过仍可能被"
                          "渲染服务过滤；若日志为 filter by intentDefinition，需补齐对应服务配置。"
                          "实际卡面文案也可能与设计稿不同。")
        r.pre_hit = hit
        layout = "2×2"
        r.ok(f"已识别：{hit.text}；实际卡面 {layout}")
        # 保留当前分页和卡片供公共回调截图入库；点击卡片会让它消失。
        if not r.confirm():
            raise UiError("Visha 卡片入库确认失败")
        return {"ok": True, "app_package": PACKAGE, "headset": headset,
                "music_eligibility": eligibility,
                "actual_layout": layout,
                "wait_sec": wait_sec, "steps": r._no,
                "summary": f"已识别 Visha 音乐卡片，实际卡面 {layout}"}
    finally:
        dev.stayon(False)
