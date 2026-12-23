"""Visha 音乐建议：投递真实规则事件，并在现有 2×2 智慧建议中找卡。

需求频控写为每天最多 3 次；当前设备预置规则观察到日上限为 2，且卡存在 60 分钟。
频控、版本和习惯由设备判断，事件送达不等于出卡成功。
"""
from __future__ import annotations

import re
import time
import io
import math
import struct
import wave
import shlex
from datetime import datetime, timedelta

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
import app.devices.fast_clock as fast_clock
import app.devices.locale_switch as locale_switch
from app.devices.phone_ctl import DailyQuotaFull
from app.devices.phone_ctl import KEY_HOME, Device, UiError
from app.scenarios.scenario_app_suggest import dispatch_app_suggest, ensure_rule_switch
from app.scenarios.scenario_birthday import Runner, _prepare
from app.scenarios.scenario_boomplay_music import _dispatch_event

PACKAGE = "com.transsion.magicshow"
MUSIC_PROVIDER = "content://com.transsion.magicshow.smartcard"
# 中文关键词用于场景元数据；真机识别按 Visha 资源 ID 和 2×2 宿主验证。
CARD_KEYWORDS = ("音乐与视频", "尽享精彩时刻")


class VishaQuotaError(DailyQuotaFull):
    """本轮 Visha 规则明确达到日上限；供入口决定是否顺延。"""


class VishaIntervalError(UiError):
    """原生规则明确命中最小触发间隔。"""

    def __init__(self, message, retry_at=None):
        super().__init__(message)
        self.retry_at = retry_at


def _allow_first_launch_dialog(dev, r, nodes):
    """只处理 Visha 的首次说明和系统授权，不盲点其它应用的按钮。"""
    for rid in ("permission_allow_all_button", "permission_allow_button",
                "permission_allow_foreground_only_button", "permission_allow_always_button"):
        button = next((n for n in nodes if n.short_id == rid
                       and n.pkg in ("com.android.permissioncontroller", "com.google.android.permissioncontroller")), None)
        if button:
            r.log(f"自动允许 Visha 首次权限：{button.text or button.short_id}")
            dev.tap_node(button)
            return True
    for rid in ("tv_start", "os_auto_aj_right_btn"):
        button = next((n for n in nodes if n.short_id == rid and n.pkg == PACKAGE), None)
        if button and button.text in ("开始", "Start", "同意", "Agree", "同意并继续", "Agree and continue"):
            r.log(f"处理 Visha 首次启动：{button.text}")
            dev.tap_node(button)
            return True
    return False


def _startup_nodes(dev, r):
    for attempt in range(3):
        try:
            return dev.dump()
        except UiError:
            if attempt == 2:
                raise
            r.log("Visha 启动页面或 USB 连接尚未稳定，亮屏后重试读取")
            dev.key(224)
            _pause(r, 1)


def _on_visha_home(nodes):
    ids = {n.short_id for n in nodes if n.pkg == PACKAGE}
    return "tv_logo_text" in ids or {"main_local_player", "os_foot_opt_bar_container"} <= ids


def prepare_first_launch(dev, r):
    r.step("打开 Visha 并允许首次启动权限")
    dev.stayon(True)
    dev.key(224)
    _pause(r, .5)
    if "NotificationShade" in dev.focus():
        dev.shell("wm dismiss-keyguard")
        dev.shell("cmd statusbar collapse")
        _pause(r, .5)
        if "NotificationShade" in dev.focus():
            w, h = dev.screen_size()
            dev.swipe(w // 2, int(h * .97), w // 2, int(h * .3), 300)
    dev.shell(f"monkey -p {PACKAGE} -c android.intent.category.LAUNCHER 1")
    _pause(r, 1)
    for _ in range(12):
        r.check()
        nodes = _startup_nodes(dev, r)
        if _allow_first_launch_dialog(dev, r, nodes):
            _pause(r, .5)
            continue
        if _on_visha_home(nodes):
            break
        _pause(r, .5)
    else:
        raise UiError("Visha 首次启动尚未完成，请检查当前弹窗；已保留应用数据和频控")
    # 该版本使用所有文件访问读取本地音视频；按用户授权开启，已开启则保持。
    dev.shell(f"am start -a android.settings.MANAGE_APP_ALL_FILES_ACCESS_PERMISSION -d package:{PACKAGE}")
    _pause(r, .4)
    if not any(name in dev.focus() for name in ("AppManageExternalStorageActivity", "ManageExternalStorageDetailsActivity")):
        raise UiError("未能打开 Visha 的文件访问权限页，停止自动操作")
    nodes = _startup_nodes(dev, r)
    switch = next((n for n in nodes if n.cls.endswith("Switch")
                   and n.short_id in ("switchWidget", "switch_widget")), None)
    if switch is None:
        raise UiError("未找到 Visha 文件访问权限开关")
    if switch.attrs.get("checked") != "true":
        dev.tap_node(switch)
        if not any(n.short_id == switch.short_id and n.attrs.get("checked") == "true" for n in dev.dump()):
            raise UiError("Visha 文件访问权限未成功开启")
        r.log("已允许 Visha 访问本地音视频文件")
    dev.key(4)
    dev.shell(f"monkey -p {PACKAGE} -c android.intent.category.LAUNCHER 1")
    _pause(r, .5)
    r.ok("首次弹窗已处理，文件访问权限已确认；保留缓存和频控")


def _deliver(dev, r, send):
    out = send()
    # 系统跳时后服务可能短暂不可启动；仅对明确未启动重试，不重发已送达事件。
    if "Error: Not found; no service started." in out:
        r.log("事件服务暂时不可用，等待 2 秒后重新投递；不清缓存")
        _pause(r, 2)
        out = send()
    return out


def prepare_music_eligibility(dev, r):
    """通过正常播放和搜索补足资格，不改应用数据、频控或系统日期。"""
    version = dev.shell("getprop ro.tranos.version").strip()
    match = re.search(r"(\d+)\.(\d+)", version)
    if match and tuple(map(int, match.groups())) < (17, 1):
        raise UiError(f"Visha 音乐卡要求系统至少 17.1，当前 {version}")
    r.step("自动准备本地音频与音乐搜索记录")
    remote = "/sdcard/Music/Visha_Music_Test.wav"
    if dev.shell(f"test -s {remote} && echo ready").strip() != "ready":
        audio = io.BytesIO()
        with wave.open(audio, "wb") as wav:
            wav.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
            wav.writeframes(b"".join(struct.pack("<h", int(
                1800 * math.sin(2 * math.pi * 440 * i / 22050)
                * min(1, i / 1100, (44099 - i) / 1100))) for i in range(44100)))
        audio.seek(0)
        dev.shell("mkdir -p /sdcard/Music")
        dev.d.sync.push(audio, remote)
    dev.shell("am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE "
              f"-d file://{remote}")
    dev.shell(f"monkey -p {PACKAGE} -c android.intent.category.LAUNCHER 1")
    _pause(r, 1)
    nodes = dev.dump()
    if dev.find_opt(nodes=nodes, rid="tv_announcement"):
        raise UiError("请先在 Visha 确认用户协议，再运行自动补足资格")
    music = next((n for n in nodes if n.pkg == PACKAGE
                  and n.short_id == "os_foot_opt_bar_item_text"
                  and n.text.strip().casefold() in ("音乐", "music", "موسيقى", "الموسيقى")), None)
    if music:
        dev.tap_node(music)
    song = dev.wait_node(rid="tv_item_name", text="Visha_Music_Test", timeout=15)
    dev.tap_node(song)
    _pause(r, 3)
    # 播放器持续动画导致控件树为空；返回音乐库后再读取控件。
    dev.key(4)
    _pause(r, .5)
    for i in range(3):
        r.check()
        since = dev.shell("date '+%m-%d %H:%M:%S.%3N'").strip()
        dev.tap_by(rid="iv_search")
        # 资格记录器在打开音乐搜索时记 SEARCH，无需再调键盘、输入或提交。
        _pause(r, .5)
        dev.tap_by(rid="img_btn_back")
        _pause(r, .5)
        eligibility = query_music_eligibility(dev)
        if eligibility.get("provider_protected"):
            recomputed = dev.shell("logcat -d -v threadtime -T " + shlex.quote(since)
                                   + " -s MusicVideoReactivateEvaluator:I | tail -15")
            match = re.search(r"recompute canShow=true hit=(.*?) deepLink=(visha://\S+)", recomputed)
            if match:
                eligibility = {"can_show": True, "hit_reasons": match[1],
                               "raw": match[0], "source": "visha_recompute"}
        r.log(f"音乐搜索 {i + 1}/3：{eligibility['raw']}")
        if eligibility["can_show"] is True:
            r.ok("音乐卡资格已通过，保留已有频控")
            return eligibility
    if eligibility.get("provider_protected"):
        r.ok("已完成本地播放和 3 次搜索，新版资格接口由原子服务验证")
        return eligibility
    raise UiError("已准备本地音频并搜索 3 次，但 Visha 仍未通过音乐卡资格："
                  + eligibility["raw"] + "。请检查本地音频权限及应用版本；未清缓存或换日。")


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
    if "Permission Denial" in out and "ACCESS_SMARTCARD" in out:
        return {"can_show": None, "hit_reasons": "", "provider_protected": True,
                "raw": "新版 Visha 卡片接口受签名权限保护，将通过原子服务日志验证资格"}
    flag = re.search(r"\bis_can_show_music=(true|false)\b", out, re.I)
    reason = re.search(r"\bhit_reasons=([^,}\]]*)", out)
    return {"can_show": flag.group(1).lower() == "true" if flag else None,
            "hit_reasons": reason.group(1).strip() if reason else "",
            "raw": out.strip()[:1000]}


def query_native_eligibility(dev, since):
    out = dev.shell("logcat -d -v threadtime -T " + shlex.quote(since)
                    + " | grep 'SmartCardProvider' | tail -30")
    matches = list(re.finditer(r"query ok pkg=com\.transsion\.atomicbrain arg=music_reactivate "
                              r"canShow=(true|false) hit=(.*?) deepLink=([^\r\n]*)", out))
    if not matches:
        return None
    match = matches[-1]
    return {"can_show": match[1] == "true", "hit_reasons": match[2].strip(),
            "source": "atomicbrain", "raw": match[0][:1000]}


def renderer_failure(dev, since):
    out = dev.shell("logcat -d -v threadtime -T " + shlex.quote(since)
                    + " | grep 'AITIPS_Visha_Music' | tail -40")
    for line in reversed(out.splitlines()):
        if "filter by service not found" in line:
            return "手机渲染服务缺少 Visha 的 WidgetService 配置（filter by service not found）"
        if "filter by intentDefinition" in line:
            return "手机渲染服务缺少 AITIPS_Visha_Music 意图定义（filter by intentDefinition）"
    return ""


def _find_cloud_control(dev, r, rid, width, height, *, scrolls=4):
    """在原子化模拟器 CloudActivity 里找控件；按钮可能在首屏下方，需要上滑。

    CloudActivity 是单个 ScrollView，且会记住上次停留的滚动位置，所以当前
    没看到目标时先滚回顶部再从顶部往下逐屏找。
    """
    nodes = dev.dump()
    node = dev.find_opt(nodes=nodes, rid=rid)
    if node is not None:
        return nodes, node
    for _ in range(2):
        r.check()
        dev.swipe(width // 2, height * 25 // 100, width // 2, height * 85 // 100, 300)
        _pause(r, .3)
    nodes = dev.dump()
    node = dev.find_opt(nodes=nodes, rid=rid)
    if node is not None:
        return nodes, node
    for _ in range(scrolls):
        r.check()
        dev.swipe(width // 2, height * 83 // 100, width // 2, height * 20 // 100, 300)
        _pause(r, .4)
        nodes = dev.dump()
        node = dev.find_opt(nodes=nodes, rid=rid)
        if node is not None:
            return nodes, node
    return nodes, None


def _usable_bottom(dev, height):
    """滚动内容可用底边：优先取导航栏顶边，避免点到系统导航栏。"""
    insets = dev.shell_timeout("dumpsys window displays", timeout=3) or ""
    nav = re.search(r"type=navigationBars frame=\[0,(\d+)\]\[\d+,(\d+)\] visible=true", insets)
    if nav and int(nav[2]) == height:
        return int(nav[1])
    return height * 94 // 100


def refresh_cloud_config(dev, r, *, required=None):
    """按当前语言通过原子化模拟器更新正式环境配置。"""
    r.step("自动更新 Visha 正式环境云端配置")
    card_inject.ensure_demo_host(dev, r)
    dev.shell(f"am start -W -n {card_inject.DEMO_HOST_ACTIVITY}")
    dev.wait_focus("CloudActivity", timeout=12)
    width, height = dev.screen_size()
    usable_bottom = _usable_bottom(dev, height)
    _, production = _find_cloud_control(dev, r, "rb_prod", width, height)
    if production is None:
        raise UiError("原子化模拟器 CloudActivity 中找不到正式环境选项")
    if production.attrs.get("checked") != "true":
        if production.center[1] >= usable_bottom:
            raise UiError("正式环境选项落在系统导航栏内，无法点击，停止刷新 Visha 配置")
        dev.tap_node(production)
        _pause(r, 1)
        _, production = _find_cloud_control(dev, r, "rb_prod", width, height)
    if production is None or production.attrs.get("checked") != "true":
        raise UiError("未能切换到正式环境，停止刷新 Visha 配置")
    _, button = _find_cloud_control(dev, r, "btn_update_tcs_cloud_data", width, height)
    if button is None:
        r.ok("当前原子化模拟器版本没有「触发TCS更新云端数据」按钮，跳过刷新，继续用设备已有配置验证")
        return False
    if button.center[1] >= usable_bottom:
        raise UiError("更新按钮落在系统导航栏内，无法点击，停止刷新 Visha 配置")
    since = dev.shell("date '+%m-%d %H:%M:%S.%3N'").strip()
    dev.tap_node(button)
    wanted = (required,) if required else ("getIntentDefinition", "getWidgetService")
    deadline = time.monotonic() + 50
    while time.monotonic() < deadline:
        _pause(r, 1.5)
        out = dev.shell_timeout(
            "logcat -d -T " + shlex.quote(since)
            + " -s TACS-CloudIntentDefinitionDownloader:* TACS-CloudWidgetServiceDownloader:*",
            timeout=4,
        ) or ""
        if all(re.search(rf"{name} response=.*?\bcode=0\b", out) for name in wanted):
            r.ok("正式环境配置接口已响应，将重新核对设备规则与渲染")
            return True
    r.ok("正式配置请求未成功完成，继续用设备已有配置验证")
    return False


def min_interval_blocker(dev, since):
    """只使用本轮、同一规则线程的最小间隔记录。"""
    out = dev.shell_timeout(
        "logcat -d -v threadtime -T " + shlex.quote(since)
        + " -s TAB.MinTimeIntervalAbility:I TAB.RuleManager:I", timeout=5,
    ) or ""
    if re.search(r"sendIntent ruleId=1010[34]\b", out):
        return None
    lines = out.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index]
        if not re.search(r"not match:sb=[\d,]*\b21\s*,\s*ruleId=1010[34]\b", line):
            continue
        thread = line.split()[2:4]
        last_hit = None
        hours = None
        for prev in reversed(lines[max(0, index - 30):index]):
            if prev.split()[2:4] != thread:
                continue
            if "ruleId=" in prev:
                break
            if "MinTimeIntervalAbility:" not in prev:
                continue
            value = re.search(r"\bvalue=(\d+)\s+type=HOUR", prev)
            stamp = re.search(r"formatStr=(\d{4}-\d\d-\d\d \d\d_\d\d_\d\d)", prev)
            if value:
                hours = int(value[1])
            if stamp:
                last_hit = datetime.strptime(stamp[1], "%Y-%m-%d %H_%M_%S")
            if last_hit is not None and hours:
                next_time = last_hit + timedelta(hours=hours)
                return VishaIntervalError(
                    f"Visha 触发间隔未满（{hours} 小时），设备时间到 {next_time:%m月%d日 %H:%M:%S} 后可重试",
                    next_time,
                )
        return VishaIntervalError("Visha 原生规则仍处于最小触发间隔，日志未提供可验证的重试时间")
    return None


def day_quota_exhausted(dev, since=None) -> bool:
    """判断最近日志是否明确显示 Visha 当天 2 次额度已满。"""
    try:
        cmd = ("logcat -d -v threadtime -T " + shlex.quote(since)
               if since else "logcat -d -v threadtime -t 500")
        out = dev.shell_timeout(cmd, timeout=15)
    except Exception:
        try:
            out = dev.shell(cmd)
        except Exception:
            return False
    lines = (out or "").splitlines()
    for i, line in enumerate(lines):
        count = re.search(r"DayCountAbility.*value=(\d+)\s+count=(\d+)", line)
        if not count or int(count[1]) <= 0 or int(count[2]) < int(count[1]):
            continue
        # 同一规则执行线程中紧邻的失败行，避免其它卡的频控导致误换日。
        thread = re.match(r"\S+\s+\S+\s+(\d+\s+\d+)\s", line)
        for following in lines[i + 1:i + 9]:
            if thread and not re.search(r"\s" + r"\s+".join(thread[1].split()) + r"\s", following):
                continue
            if "ruleId=" in following:
                if re.search(r"ruleId=10104\b", following) and "not match" in following:
                    return True
                break
    return False


def actual_card_on_page(nodes, width, height):
    """识别真机 2×2 卡；必须命中 Visha 资源 ID 和智慧建议宿主。"""
    titles = [n for n in nodes if n.rid == f"{PACKAGE}:id/smart_suggest_title" and n.text.strip()]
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


def _locate_suggest_page(dev, r):
    """先检查当前桌面页，必要时有限次翻页寻找现有 2×2 小部件。"""
    width, height = dev.screen_size()
    if not dev.launcher_visible():
        dev.key(KEY_HOME)
        _pause(r, .7)
    # HOME 可能回到上一次的分页；优先回首页，再补查右侧的桌面页。
    for action in (None, "home", "previous", "previous", "next", "next", "next"):
        r.check()
        if action == "home":
            dev.key(KEY_HOME)
        elif action:
            left, right = width // 5, width * 4 // 5
            start, end = (left, right) if action == "previous" else (right, left)
            dev.swipe(start, height // 2, end, height // 2, 320)
        if action:
            _pause(r, .7)
        nodes = dev.dump()
        if not dev.launcher_visible() or card_probe.in_app_drawer(nodes):
            if action is None:
                continue
            raise UiError("无法进入桌面查找 2×2 智慧建议，请关闭遮挡弹窗")
        if _smart_suggest_host(nodes, width, height):
            return nodes
    raise UiError("桌面未找到 2×2 智慧建议小部件")


def _watch_actual_card(dev, r, wait_sec, *, since=None):
    """等待规则渲染，只上下轮播当前 2×2 宿主，不左右翻桌面。"""
    deadline = time.monotonic() + wait_sec
    width, height = dev.screen_size()
    if not dev.launcher_visible():
        dev.key(KEY_HOME)
        _pause(r)
    swipes = 0
    relocated = False
    while True:
        r.check()
        nodes = dev.dump()
        if not dev.launcher_visible() or card_probe.in_app_drawer(nodes):
            raise UiError("找卡时离开了桌面，请关闭遮挡弹窗后重试")
        host = _smart_suggest_host(nodes, width, height)
        if not host:
            if relocated:
                raise UiError("找卡时 2×2 智慧建议小部件已离开当前桌面页")
            nodes = _locate_suggest_page(dev, r)
            host = _smart_suggest_host(nodes, width, height)
            relocated = True
        hit = actual_card_on_page(nodes, width, height)
        if hit:
            return hit
        if since:
            rendering = renderer_failure(dev, since)
            if rendering:
                raise VishaConfigError(rendering)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        a, b, c, d = host
        # 连续翻过多张后再反向，兼容不循环的堆叠，避免一直在相邻两张间往返。
        upward = (swipes // 4) % 2 == 0
        y1 = b + int((d - b) * (0.78 if upward else 0.25))
        y2 = b + int((d - b) * (0.25 if upward else 0.78))
        dev.swipe((a + c) // 2, y1, (a + c) // 2, y2, 300)
        swipes += 1
        _pause(r, min(1, remaining))


class VishaConfigError(UiError):
    """当前轮渲染缺失云端配置。"""


def _trigger_and_watch(dev, r, headset, wait_sec, eligibility):
    r.step("定位桌面上的 2×2 智慧建议")
    _locate_suggest_page(dev, r)
    r.ok("已定位，出卡后只在小部件内上下轮播")
    r.step("发送 Visha 应用推荐与耳机状态事件")
    component, _ = card_inject.resolve_channel(dev, r)
    if component.startswith(card_inject.DEMO_HOST_PKG + "/"):
        # 从桌面发送时，系统可能拦截后台 DemoHost，即使 am 打印 Starting service。
        dev.shell(f"am start -n {card_inject.DEMO_HOST_ACTIVITY}")
        dev.wait_focus(card_inject.DEMO_HOST_PKG, timeout=8)
    since = dev.shell("date '+%m-%d %H:%M:%S.%3N'").strip()
    # 未戴耳机测试须先断开，再发推荐，避免沿用上轮连接状态误出卡。
    # 戴耳机分支先缓存推荐列表，再发插入事件供耳机规则评估。
    if headset == "disconnected":
        out = _deliver(dev, r, lambda: _dispatch_event(dev, "HEADSET_PLUG", {
            "state": 0, "type": 1}))
        if not card_inject.dispatch_ok(out):
            raise UiError(f"HEADSET_PLUG 投递失败：{out[:300]}")
    out = _deliver(dev, r, lambda: dispatch_app_suggest(dev, PACKAGE))
    if not card_inject.dispatch_ok(out):
        raise UiError(f"AppSuggestEvent 投递失败：{out[:300]}")
    if headset == "connected":
        out = _deliver(dev, r, lambda: _dispatch_event(dev, "HEADSET_PLUG", {"state": 1, "type": 1}))
        if not card_inject.dispatch_ok(out):
            raise UiError(f"HEADSET_PLUG 投递失败：{out[:300]}")
    r.ok("推荐列表仅包含 Visha，排名 1；TOP2 / TOP8 由手机端规则判断")
    _pause(r, 1)
    native = query_native_eligibility(dev, since)
    if native:
        eligibility = native
        r.log(f"原子服务实际资格查询：{native['raw']}")
    # 同一轮可能有多个推荐事件。原生已查询到可展示资格时先找卡，
    # 避免并发事件随后记录的频控盖过这次已经通过的触发。
    native_passed = bool(native and native["can_show"] is True)
    if not native_passed and day_quota_exhausted(dev, since):
        raise VishaQuotaError("未识别到 Visha 音乐卡：本轮规则 10104 的 DayCountAbility 已达当日上限")
    interval = min_interval_blocker(dev, since)
    if interval and not native_passed:
        # 调时产生的系统事件有时早于这次显式推荐。先确认堆叠里是否已出卡。
        hit = _watch_actual_card(dev, r, min(wait_sec, 8), since=since)
        if hit:
            return hit, eligibility
        raise interval
    rendering = renderer_failure(dev, since)
    if rendering:
        raise VishaConfigError(rendering)
    r.step(f"在现有 2×2 智慧建议内查找 Visha 音乐卡（{wait_sec} 秒）")
    hit = _watch_actual_card(dev, r, wait_sec, since=since)
    if not hit:
        native = query_native_eligibility(dev, since)
        if native and native["can_show"] is False:
            raise UiError("Visha 仍未允许出卡，原子服务实际返回：" + native["raw"]
                          + "；已保留缓存和频控，未回退直投")
        if day_quota_exhausted(dev, since):
            raise VishaQuotaError("未识别到 Visha 音乐卡：本轮规则 10104 的 DayCountAbility 已达当日上限")
        rendering = renderer_failure(dev, since)
        if rendering:
            raise VishaConfigError(rendering)
        interval = min_interval_blocker(dev, since)
        if interval:
            raise interval
        r.shot("Visha 未识别诊断")
        raise UiError(f"已检查 2×2 智慧建议 {wait_sec} 秒，未看到 Visha 卡片。"
                      "本轮日志未确认频控或配置缺失，已保留桌面诊断截图。")
    return hit, eligibility


def run(dev: Device | None = None, emit=None, *, headset="disconnected",
        wait_sec=60, retry_interval=True, control=None, confirm_fn=None, ask_fn=None) -> dict:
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
        prepare_first_launch(dev, r)
        r.step("检查 Visha 自身是否允许展示音乐卡")
        eligibility = query_music_eligibility(dev)
        r.log(f"Visha 音乐卡资格：{eligibility['raw']}")
        if eligibility["can_show"] is False or eligibility.get("provider_protected"):
            eligibility = prepare_music_eligibility(dev, r)
        r.ok(f"已通过：{eligibility['hit_reasons'] or '使用资格满足'}" if eligibility["can_show"]
             else "接口未返回明确资格字段，继续交由手机规则判断")
        if locale_switch.read_locale(dev).split("-", 1)[0] in ("en", "ar"):
            refresh_cloud_config(dev, r)
        refreshed = False
        interval_retry_at = None
        rule_switch = True
        while True:
            # 规则总开关被关成 0 时 brain 的 RuleSetting 会直接 isRuleSkip 跳过
            # 整条 10104（日志只有一行 isRuleSkip…value=0），发事件也不会做能力判定、
            # 不会出卡，更不会留下渲染/频控日志。每轮发事件前都确认它是 1。
            rule_switch = ensure_rule_switch(dev, r, PACKAGE)
            try:
                hit, eligibility = _trigger_and_watch(dev, r, headset, wait_sec, eligibility)
                break
            except VishaIntervalError as error:
                if not retry_interval or interval_retry_at or error.retry_at is None:
                    raise
                # 越过固件按秒计算的门槛，且避免经过前一天。
                target = error.retry_at + timedelta(seconds=2)
                current = fast_clock.read_clock_text(dev)
                if not current:
                    raise UiError(f"{error}。无法确认设备当前时间，停止自动调时") from error
                r.log(f"{error}。自动推进到 {target:%m月%d日 %H:%M:%S} 重试")
                if datetime.fromisoformat(current) < target and not fast_clock.set_datetime(
                        dev, target.date(), target.hour, target.minute, r.log,
                        second=target.second, pulse=False):
                    raise UiError(f"{error}。自动调时失败") from error
                interval_retry_at = target.isoformat(sep=" ", timespec="seconds")
                _pause(r, 1)
            except VishaConfigError as error:
                if refreshed:
                    raise UiError(f"{error}。自动刷新后配置仍不可用") from error
                r.log(str(error))
                required = "getWidgetService" if "WidgetService" in str(error) else "getIntentDefinition"
                if not refresh_cloud_config(dev, r, required=required):
                    raise UiError(f"{error}。已自动请求正式环境更新，但没有收到成功响应") from error
                refreshed = True
                r.log("已请求更新，按原生规则重试一次")
        r.pre_hit = hit
        layout = "2×2"
        r.ok(f"已识别：{hit.text}；实际卡面 {layout}")
        # 保留当前分页和卡片供公共回调截图入库；点击卡片会让它消失。
        if not r.confirm():
            raise UiError("Visha 卡片入库确认失败")
        return {"ok": True, "app_package": PACKAGE, "headset": headset,
                "music_eligibility": eligibility, "rule_switch": rule_switch,
                "actual_layout": layout, "interval_retry_at": interval_retry_at,
                "wait_sec": wait_sec, "steps": r._no,
                "summary": f"已识别 Visha 音乐卡片，实际卡面 {layout}"}
    finally:
        dev.stayon(False)
