"""Visha 音乐建议：先配置 4×2 宿主，再投递真实规则事件。

每天最多 3 次；置顶 / 有效曝光 / 存在时间为 15 / 30 / 60 分钟。
频控、账号、版本和习惯由设备判断，事件送达不等于出卡成功。
"""
from __future__ import annotations

import re
import time

import card_inject
import card_probe
import locale_kit
from phone_ctl import KEY_BACK, KEY_HOME, Device, UiError, is_transport_down
from scenario_app_suggest import dispatch_app_suggest
from scenario_birthday import Runner, _prepare
from scenario_boomplay_music import _dispatch_event

PACKAGE = "com.transsion.magicshow"
# 设计稿中的独有文字。不能用裸 Visha / 音乐 / Music，以免把应用图标
# 或通用音乐卡误判为本卡。实际中 / 阿文案待真机采样，不杜撰翻译。
CARD_KEYWORDS = ("Reopen the Moments Time Remembered", "Songs & Shows",
                 "Visha 音乐建议", "Visha音乐建议")
_ANY_SIZE = re.compile(r"(?<!\d)(\d+)\s*[x×*✕]\s*(\d+)(?!\d)", re.I)
_WIDGETS = ("小部件", "Widgets", "الأدوات", "الأدوات المصغرة")
_ADD = ("添加到桌面", "添加到主屏幕", "Add to home screen", "Add to Home",
        "إضافة إلى الشاشة الرئيسية")
MAX_PAGES = 8


def _pause(r, seconds=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        r.check()
        time.sleep(min(0.1, max(0, end - time.monotonic())))


def _label(node):
    return f"{node.text} {node.desc}".strip()


def _smart(text):
    return any(t.casefold() in text.casefold() for t in card_probe.WIDGET_TEXTS)


def _contains(outer, inner):
    a, b, c, d = outer
    x, y, z, w = inner
    return a <= x < z <= c and b <= y < w <= d


def wide_widgets(nodes, width, height=None):
    """识别宽型智慧建议宿主，不把标题或整页 Workspace 当小部件。

    无障碍树通常不暴露 spanX / spanY；用宿主身份、智慧建议标签和宽高
    共同排除 2×2。新添加时还必须在选择器中确认明确的 4×2 尺寸。
    """
    labels = [n for n in nodes if _smart(_label(n))]
    boxes = set()
    for node in nodes:
        box = node.bounds
        a, b, c, d = box
        w, h = c - a, d - b
        host = "appwidgethostview" in node.cls.casefold()
        named_container = card_probe.is_widget_label(node.desc)
        if not (host or named_container):
            continue
        if a < 0 or c > width or b < 0 or (height is not None and d > height):
            continue
        if w < width * 0.70 or h <= 100 or w / h < 1.35:
            continue
        if any(_contains(box, n.bounds) for n in labels):
            boxes.add(box)
    return sorted(boxes)


def _fingerprint(nodes):
    return tuple(sorted((n.short_id, n.text, n.desc, n.bounds)
                        for n in nodes if n.text or n.desc))


def _find_desktop_widget(dev, r):
    """先看当前页，再查两侧分页；不依赖首页专属控件或 page_indicator。"""
    width, height = dev.screen_size()
    if dev.launcher_visible():
        nodes = dev.dump()
        boxes = [] if card_probe.in_app_drawer(nodes) else wide_widgets(nodes, width, height)
        if boxes:
            r.log(f"当前桌面页已找到 4×2 智慧建议 {boxes[0]}")
            return boxes[0]
    for direction in (1, -1):
        dev.key(KEY_HOME)
        _pause(r)
        for page in range(MAX_PAGES):
            r.check()
            nodes = dev.dump()
            if not dev.launcher_visible() or card_probe.in_app_drawer(nodes):
                break
            boxes = wide_widgets(nodes, width, height)
            if boxes:
                side = "右" if direction == 1 else "左"
                r.log(f"找到 4×2 智慧建议（从起始页向{side}翻 {page} 次）：{boxes[0]}，保留当前页")
                return boxes[0]
            # 不因文案指纹重复提前停止：相邻空白页、相同图标布局也可能
            # 有相同控件树，后面的第三页仍可能放着目标小部件。
            a, b = (0.85, 0.15) if direction == 1 else (0.15, 0.85)
            # 靠下方横滑桌面分页，避开上方已有小部件。
            dev.swipe(int(width * a), int(height * 0.78),
                      int(width * b), int(height * 0.78), 350)
            _pause(r)
    dev.key(KEY_HOME)
    _pause(r)
    return None


def _pick(nodes, labels):
    return next((n for n in nodes if n.attrs.get("enabled") != "false" and any(
        v.casefold() == t.strip().casefold()
        for v in labels for t in (n.text, n.desc))), None)


def _selected_wide(nodes, width, height):
    # 某些 ViewPager 会把离屏预览也放进控件树，不能看到任意 4×2 就添加。
    sizes = set()
    for n in nodes:
        if _contains((0, 0, width, height), n.bounds):
            sizes.update(_ANY_SIZE.findall(locale_kit.to_ascii_digits(_label(n))))
    return sizes == {("4", "2")}


def _open_widgets(dev, r):
    width, height = dev.screen_size()
    nodes = dev.dump()
    occupied = [n.bounds for n in nodes if
                ("appwidgethostview" in n.cls.casefold() or
                 n.clickable or n.text or n.desc)
                and 0 < (n.bounds[2] - n.bounds[0]) *
                (n.bounds[3] - n.bounds[1]) < width * height * 0.65]
    # 根据实际控件占位找空白，不长按图标，也不删除已有布局腾位置。
    for fy in (0.72, 0.62, 0.82, 0.45, 0.32):
        for fx in (0.5, 0.25, 0.75):
            x, y = int(width * fx), int(height * fy)
            if any(a - 12 <= x <= c + 12 and b - 12 <= y <= d + 12
                   for a, b, c, d in occupied):
                continue
            r.check()
            dev.swipe(x, y, x, y, 1100)
            _pause(r)
            button = _pick(dev.dump(), _WIDGETS)
            if button:
                dev.tap_node(button)
                return
            dev.key(KEY_BACK)
            _pause(r)
    raise UiError("找不到可长按的桌面空白处或小部件入口；请留出空白后重试")


def _try_ensure_wide_widget(dev, r):
    r.step("检查桌面是否已有 4×2 智慧建议")
    box = _find_desktop_widget(dev, r)
    if box:
        r.ok(f"已找到宽型智慧建议宿主 {box}")
        return box
    r.log("未找到 4×2，进入桌面小部件选择器添加")
    _open_widgets(dev, r)
    width, height = dev.screen_size()
    seen = set()
    for _ in range(12):
        r.check()
        nodes = dev.dump()
        target = next((n for n in nodes if _smart(_label(n))), None)
        if target:
            dev.tap_node(target)
            break
        mark = _fingerprint(nodes)
        if mark in seen:
            raise UiError("小部件列表中没有智慧建议，当前桌面可能不支持")
        seen.add(mark)
        dev.swipe(width // 2, int(height * 0.8), width // 2,
                  int(height * 0.3), 350)
        _pause(r)
    else:
        raise UiError("在小部件列表中找不到智慧建议")
    for _ in range(5):
        r.check()
        nodes = dev.dump()
        if _selected_wide(nodes, width, height):
            button = _pick(nodes, _ADD)
            if not button:
                raise UiError("已选到 4×2，但找不到“添加到桌面”按钮")
            dev.tap_node(button)
            _pause(r, 1)
            dev.key(KEY_HOME)
            box = _find_desktop_widget(dev, r)
            if box:
                r.ok(f"已添加并验证宽型智慧建议宿主 {box}")
                return box
            raise UiError("点击添加后未找到 4×2 智慧建议；请检查桌面空间或添加确认弹窗")
        # 向左划动预览，切到右边的下一种尺寸。
        dev.swipe(int(width * 0.85), height // 2,
                  int(width * 0.15), height // 2, 350)
        _pause(r)
    raise UiError("未找到明确标为 4×2 的智慧建议预览，未添加其他尺寸")


def ensure_wide_widget(dev, r):
    try:
        return _try_ensure_wide_widget(dev, r)
    except UiError as exc:
        r.check()  # 用户主动结束时不弹“手动添加”，也不把断连误报为缺小部件。
        if is_transport_down(str(exc)):
            raise
        prompt = ("请先在手机桌面手动添加 4×2 智慧建议小部件：长按桌面空白处 → "
                  "小部件 → 智慧建议 → 切换到 4×2 → 添加到桌面。"
                  "放在第二页、第三页也可以。添加完成后再点击“一键运行”，程序会自动翻页查找。")
        r.emit({"t": "widget_setup_required", "no": r._no,
                "prompt": prompt, "detail": str(exc)})
        raise UiError(f"需要手动添加 4×2 智慧建议后重新运行：{exc}") from exc


def _card_box(nodes, box):
    """宽卡独立裁切，不能复用 card_probe 为 2×2 写的正方形算法。"""
    a, b, c, d = box
    for n in nodes:
        if card_probe.is_widget_label(n.text) and _contains(box, n.bounds):
            if n.bounds[1] > b + (d - b) * 0.65:
                d = min(d, n.bounds[1])
    return a, b, c, d


def cutout_card(png, box):
    """保持宽卡比例；公共抠图器会向下重复边缘填满正方形，不适合 4×2。"""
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


def _watch(dev, r, wait_sec):
    deadline = time.monotonic() + wait_sec
    width, height = dev.screen_size()
    while True:
        r.check()
        nodes = dev.dump()
        if not dev.launcher_visible() or card_probe.in_app_drawer(nodes):
            raise UiError("找卡时离开了桌面，请关闭遮挡弹窗后重试")
        boxes = wide_widgets(nodes, width, height)
        for box in boxes:
            texts = card_probe.card_area_texts(nodes, box)
            match = card_probe.match_any(texts, CARD_KEYWORDS)
            if match:
                return card_probe.CardHit(where="home", text=match[0],
                                          keyword=match[1], texts=texts,
                                          box=_card_box(nodes, box))
        if time.monotonic() >= deadline:
            return None
        # 只在有内容的宽型小部件内竖滑轮播，不横滑离开当前桌面页。
        for box in boxes:
            if card_probe.card_area_texts(nodes, box):
                a, b, c, d = box
                dev.swipe((a + c) // 2, b + (d - b) * 3 // 4,
                          (a + c) // 2, b + (d - b) // 4, 300)
                break
        _pause(r)


def run(dev: Device | None = None, emit=None, *, headset="connected",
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
        raise UiError(f"请先安装支持音乐建议的 Visha APK（{PACKAGE}），并登录账号")
    r.ok("已安装；登录状态、最低版本及使用习惯仍须满足设备规则")
    _prepare(dev, r)
    dev.stayon(True)
    try:
        ensure_wide_widget(dev, r)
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
        r.step(f"在 4×2 智慧建议内查找 Visha 音乐卡（{wait_sec} 秒）")
        hit = _watch(dev, r, wait_sec)
        if not hit:
            r.shot("Visha 未识别诊断")
            raise UiError("未识别到 Visha 音乐卡。请检查账号登录、APK 版本、使用习惯 / "
                          "习惯时段、耳机条件及每天 3 次额度；实际卡面文案也可能与设计稿不同。")
        r.pre_hit = hit
        r.ok(f"已识别：{hit.text}")
        # 保留当前分页和卡片供公共回调截图入库；点击卡片会让它消失。
        if not r.confirm():
            raise UiError("Visha 卡片入库确认失败")
        return {"ok": True, "app_package": PACKAGE, "headset": headset,
                "wait_sec": wait_sec, "steps": r._no,
                "summary": "已识别 4×2 智慧建议中的 Visha 音乐卡片"}
    finally:
        dev.stayon(False)
