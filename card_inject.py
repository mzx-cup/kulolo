"""智慧建议卡片的「mock 直投」公共通道。

背景（真机 + 反编译共同确认）
------------------------------
Transsion 的原子化桌面里，一张卡片出现的完整链路是：

    event → RuleManager 评规则 → IntentFactory 造 intent
          → IntentDispatcher.dataToBrain → TACS-ExternalProvider.receiveIntentList
          → TACS-ServiceDispatchManager.handleCreateOrUpdateIntent
          → handleTpkIntent 取 TPK → ACSDK-CardManager.loadView

前两步（规则 / 原始事件）受一堆运行时状态约束：短信要落在 600 秒新鲜期窗口内、
常住区（County Resident）要对、当天额度没被用掉、末闹 latch 在时间窗内……任一条
不满足就**永远不出卡**，这就是早先「同一条命令时好时坏」的根因。

但 atomicbrain 自带一个调试入口，可以从链路中段直接灌一条 TACS 认的 intent JSON：

    am start-service -n com.transsion.atomicbrain/.debug.DebugService \
        -a brain.intent.action.DISPATCH_EVENT \
        --es action_type mock_json --es data_type MOCK_INTENT \
        --es json_data <base64> --ez json_b64 true

它走 ``RuleActionHandler.handleMockJsonData → DebugUtilsKt.createJsonTestEvent``，
造出 ``MockIntentEvent``，再由 ``IntentDispatcher.sendMockIntentToTCS`` 直接投给
TACS —— **绕开规则引擎和感知器**，只保留 TPK 渲染这一段。真机上验证过快递卡
（03074 / AITIPS_Express_Pickup）、停电卡（64379 / AITIPS_Power_outage）、
智能路况（90819 / AITIPS_Road_conditions）三张都能靠这条通道稳定出卡。

四个必须踩对的坑
----------------
1. **只能 ``am start-service``**。``start-foreground-service`` 会因为 DebugService
   没调 ``startForeground()``，5 秒后抛 ``ForegroundServiceDidNotStartInTimeException``
   并弹「Application Error」抢焦点。
2. **载荷必须 base64**。明文 JSON 里的双引号会被 PowerShell → adb → 设备 sh
   三层解析吃掉，``org.json.JSONException: Unterminated object``。
3. **``json_b64`` 是布尔**，要用 ``--ez``。字节码是 ``Bundle.getBoolean("json_b64")``，
   用 ``--es`` 传字符串永远进不了解码分支（表现是 ``eventData=null``）。
4. **渲染字段放在 ``businessData.data`` 里**。放顶层 ``cardData`` 会被原样透传但
   不参与渲染，卡片退回 TPK 默认占位（快递卡的 ``A1-2345`` 就是这么来的）。

出卡之后还有一层：卡片进了「智慧建议」小部件的轮播队列，但队列里常有更高优先级的
卡（应用文件夹、Ximalaya、早报……），第一屏未必看得见。``find_card_by_swipe``
就是在这个小部件里竖滑找卡 —— 实测 2~8 次必出。
"""

from __future__ import annotations

import base64
import json
import time

from card_probe import find_widget, match_any
from phone_ctl import KEY_HOME, Device, UiError
from scenario_birthday import Runner

# ── 调试入口 ────────────────────────────────────────────────────────
BRAIN_COMPONENT = "com.transsion.atomicbrain/.debug.DebugService"
DISPATCH_ACTION = "brain.intent.action.DISPATCH_EVENT"

# 参与直投的 intents（其余卡片同理，加常量即可）
INTENT_PICKUP = "transsion.intent.aitips.AITIPS_Express_Pickup"
INTENT_OUTAGE = "transsion.intent.aitips.AITIPS_Power_outage"
INTENT_TRAFFIC = "transsion.intent.aitips.AITIPS_Road_conditions"
INTENT_FLIGHT = "transsion.intent.aitips.AITIPS_Flight_Reminder"
INTENT_TRAIN_CN = "transsion.intent.aitips.AITIPS_Train_Reminder_China"
INTENT_TRANSFER_RIDE = "transsion.intent.aitips.AITIPS_Transfer_Ride"
INTENT_AIRPORT_SECURITY = "transsion.intent.aitips.AITIPS_Airport_Security"
INTENT_BAGGAGE = "transsion.intent.aitips.AITIPS_Baggage_Carousel"

# TPK 里对应的 serviceId（日志里用来核对「真的用上了这张 TPK」）
SERVICE_ID = {
    INTENT_PICKUP: "03074",
    INTENT_OUTAGE: "64379",
    INTENT_TRAFFIC: "90819",
    INTENT_FLIGHT: "65376",
    INTENT_TRAIN_CN: "49171",
    INTENT_TRANSFER_RIDE: "40503",
    INTENT_AIRPORT_SECURITY: "01468",
    INTENT_BAGGAGE: "22568",
}

# 变体页（同一张卡的另一种形态）。直投时塞进载荷顶层的 cardData.pageId。
# 出处：TrainChinaCardPublisher.getCardData 里 JSONObject.put("pageId", ...)，
# 宿主按这个名字去 TPK 里取 pages/<pageId>。
PAGE_FLIGHT_DELAY = "index_depart_delay.json"        # 航班延误（65376）
PAGE_FLIGHT_DELAY_NO_CHECKIN = "index_depart_delay_no_checkin.json"
PAGE_FLIGHT_NO_CHECKIN = "index_no_checkin.json"
PAGE_TRAIN_GATE = "index_ticket_gate.json"           # 火车检票口（49171）
PAGE_TRAIN_GATE_CHANGE = "index_ticket_gate_change.json"   # 火车检票口变更

# 清掉这两个包的数据 = 清掉轮播里所有别的卡和曝光计时。
# 只清 launcher 不够：卡片数据在 atomicbrain / atomiccore 里，
# 而曝光计时存在 launcher 的 sp 里，两个都要清。
CLEAR_PACKAGES = ("com.transsion.launcher3", "com.transsion.atomicbrain")

WIDGET_SETTLE_SEC = 2.5      # 回桌面后等小部件渲染出文字节点
SWIPE_SETTLE_SEC = 1.8       # 每滑一次等它换一屏
MAX_SWIPES = 8


# ── 基础工具 ────────────────────────────────────────────────────────

def _run(dev: Device, cmd: str) -> str:
    """跑一条 shell 命令，输出压成一行（判定用，不抛异常）。"""
    try:
        return (dev.shell(cmd) or "").strip()
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


def device_lang(dev: Device) -> str:
    """当前系统语言归成 zh / en / ar（认不出来按 en）。

    ``cmd locale set-device-locale`` 改的是 ``persist.sys.locale``；
    取不到再退 ``ro.product.locale``（部分机型后者不跟着变）。
    """
    tag = (_run(dev, "getprop persist.sys.locale")
           or _run(dev, "getprop ro.product.locale")).strip().lower()
    if tag.startswith("zh"):
        return "zh"
    if tag.startswith("ar"):
        return "ar"
    return "en"


def dispatch_ok(out: str) -> bool:
    """``am start-service`` 有没有真被接住。

    正常输出 ``Starting service: Intent {...}``；组件不存在报
    ``Error: Not found; no service started.``，权限问题报 ``SecurityException``。
    """
    bad = ("Not found" in out or "no service started" in out
           or "Error:" in out or "Exception" in out)
    return not bad


# ── 载荷与直投 ──────────────────────────────────────────────────────

def device_epoch_ms(dev: Device) -> int:
    """读**设备自己的**当前时间（毫秒）。读不到就退回本机时间。

    为什么必须用设备时间：TACS 的 ``handleTpkIntent`` 拿载荷里的
    ``intentTimestamp`` 跟**设备**的 ``System.currentTimeMillis()`` 比
    ``expireTime``（火车卡 1800 秒），差太多就整条丢掉 ——

        handleTpkIntent: filter by expireTime, intentId=..., timestamp=...,
        currentTime=..., expireTime=1800000
        handleReceiveIntent: dispatchServices availableIntentInfoToDispatch=[]

    设备时间被场景拨过（本项目天天拨：2026-12 / 2027-04 / +3 天…），与本机
    时钟能差几个月。早先 ``build_payload`` 用 ``time.time()`` 算戳，结果
    「时间被拨过的机器直投永远不出卡」，而日志只说 filter by expireTime，
    很容易被误判成 TPK 没注册 / 小部件坏了。改成读设备时间后一次就中。

    ``date +%s`` 只到秒，乘 1000 即可 —— TACS 只做区间比较，不需要毫秒精度。
    """
    out = _run(dev, 'date +%s')
    digits = ''.join(ch for ch in out if ch.isdigit())
    if digits:
        return int(digits[:12]) * 1000
    return int(time.time() * 1000)


def build_payload(intent_id: str, data: dict, ts: int | None = None,
                  page_id: str | None = None) -> str:
    """拼一条 TACS 认的 intent JSON（紧凑、UTF-8、不转义中文）。

    ``businessData.data`` 里必须同时有 ``intentID`` 和渲染字段 —— 只有
    ``intentID`` 时卡片会渲染成 TPK 默认占位。

    ``page_id`` 用来**切 TPK 的页面**（同一张卡的另一种形态，比如
    「检票口变更」「航班延误」）。它放在顶层的 ``cardData`` 里而不是
    ``businessData.data`` 里 —— 出处是 ``TrainChinaCardPublisher.getCardData``
    的字节码，它把页面名 ``JSONObject.put("pageId", ...)`` 放进 ``cardData``，
    宿主再按这个名字去取 ``pages/<pageId>``。不传就是 TPK 的默认首页。
    """
    stamp = int(ts if ts is not None else time.time() * 1000)
    payload: dict = {
        "intentId": intent_id,
        "intentTimestamp": stamp,
        "code": 0,
        "serviceInstanceId": intent_id,
        "businessData": {"data": {"intentID": intent_id, **data}},
    }
    if page_id:
        payload["cardData"] = {"pageId": page_id, "updateTime": stamp}
    payload["dataVersion"] = 1
    payload["intentParams"] = {}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def inject(dev: Device, r: Runner, intent_id: str, data: dict, *,
           tag: str = "card", ts: int | None = None,
           page_id: str | None = None,
           tries: int = 4) -> str:
    """把一张卡直投给 atomicbrain 的 DebugService（主路）。

    参数
    ----
    intent_id : 形如 ``transsion.intent.aitips.AITIPS_Power_outage``
    data      : TPK 的渲染字段，键名照抄 TPK ``pages/index.json`` 里的
                ``@data/*``（快递卡是 ``suggestion_title`` 那一套，
                停电卡是 ``tvTitle/tvDate/tvTimeRange/tvSubtitle/tvSource``，
                路况卡是 ``tvTitle/tvTemp/tvWeather/tvMessage``）
    tag       : 只用于 request_id，方便在 logcat 里对上号
    ts        : intentTimestamp，默认**设备**当前时间（见 :func:`device_epoch_ms`）
    page_id   : 切 TPK 页面（见 :func:`build_payload`）。``None`` = 默认首页，
                比如火车检票口变体要传 ``"index_ticket_gate_change.json"``、
                航班延误要传 ``"index_depart_delay.json"``。
    tries     : 重试次数（见下面的「刚 pm clear 完的坑」）

    返回 am 的原始输出，调用方用 :func:`dispatch_ok` 判成败。

    **刚 pm clear 完的坑**：``pm clear com.transsion.atomicbrain`` 会杀掉进程
    并把 uid 记录置成 transient（``bg:+453ms``），紧接着 ``am start-service``
    会失败：``Error: app is in background uid UidRecord{... bg:+453ms ...}``
    （早先还见过 ``Error: app is in background uid null``）。实测等 2 秒就恢复，
    但 ``pm clear launcher3`` + ``pm clear atomicbrain`` 连着跑时窗口会飘，
    所以这里做「失败就等一下重试」，并在连续失败时用 monkey 把包唤醒一次。
    """
    if ts is None:
        ts = device_epoch_ms(dev)
    raw = build_payload(intent_id, data, ts, page_id).encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    rid = f"{tag}{int(time.time() * 1000) % 10 ** 7}"
    cmd = (
        f"am start-service --user 0 -n {BRAIN_COMPONENT} "
        f"-a {DISPATCH_ACTION} "
        "--es action_type mock_json --es data_type MOCK_INTENT "
        f"--es request_id {rid} "
        f"--es json_data {b64} --ez json_b64 true"
    )

    out = ""
    for attempt in range(max(1, int(tries))):
        out = _run(dev, cmd)
        # 「in background uid」是 pm clear 后的短暂状态，值得重试；
        # 组件真不存在（Not found）没什么可等的，直接返回让上层报错。
        if dispatch_ok(out) or "Not found" in out or "no service started" in out:
            return out
        if attempt == 0:
            r.log(f"直投没被接住（{out.splitlines()[-1][:120] if out else '无输出'}），"
                  "等 2 秒重试 —— 多半是刚 pm clear 完的 transient 状态")
        time.sleep(2.0 + attempt)
        if attempt >= 1:
            # 两次都失败就把包唤醒一下（monkey 只发一个 LAUNCHER 事件，
            # 不弹界面也能让 uid 记录回到前台状态）
            _run(dev, "monkey -p com.transsion.atomicbrain "
                      "-c android.intent.category.LAUNCHER 1")
            time.sleep(1.5)
            _run(dev, f"input keyevent {KEY_HOME}")
            time.sleep(1.0)
    return out


def tacs_tail(dev: Device, intent_id: str, lines: int = 3) -> str:
    """读 TACS 侧最近几行派发日志，作为「卡真的下发了」的旁证。

    命中 ``handleTpkIntent`` / ``loadTPK`` 说明 TPK 被取到并渲染，
    比只看桌面控件树可靠（卡常被排进轮播第 2、3 位）。

    **必须 ``grep -v adbd``**：设备上的 adbd 会把「执行过的 shell 命令行」
    本身打进日志缓冲，而那条命令行里就带着 ``handleTpkIntent|loadTPK``
    这些词。不过滤的话，任何一次查询都会命中自己那条回显，把「没出卡」
    硬判成「已派发」—— 实测踩过一次，误报成功比漏报更糟。
    """
    sid = SERVICE_ID.get(intent_id, "")
    pat = "|".join(x for x in (intent_id.rsplit(".", 1)[-1], sid) if x)
    return _run(dev, "logcat -d 2>/dev/null | grep -E "
                     "'handleTpkIntent|loadTPK|withoutBuddy' "
                     "| grep -v adbd "
                     f"| grep -iE '{pat}' | tail -{int(lines)}")


# ── 桌面收口 ────────────────────────────────────────────────────────

def clear_atomic(dev: Device, r: Runner | None = None) -> None:
    """清掉其它卡与曝光计时，让刚投的这张排到轮播前面。

    不清的话实测排在第 2、3 位（``mPriority:820005`` 排在一堆
    ``buddy-suggestions_launcher`` 之后），第一屏永远看不到。
    """
    for pkg in CLEAR_PACKAGES:
        out = _run(dev, f"pm clear {pkg}")
        if r is not None:
            r.log(f"pm clear {pkg} → {out or '（无输出）'}")
    time.sleep(2.0)
    dev.key(KEY_HOME)
    time.sleep(WIDGET_SETTLE_SEC)


def _widget_box(dev: Device) -> tuple[int, int, int, int] | None:
    """拿「智慧建议」小部件的屏幕框；拿不到返回 None。"""
    try:
        nodes = dev.dump()
    except UiError:
        return None
    box = find_widget(nodes)
    if box is None:
        return None
    return (int(box[0]), int(box[1]), int(box[2]), int(box[3]))


def swipe_widget(dev: Device, box: tuple[int, int, int, int] | None = None) -> None:
    """在智慧建议小部件里**竖滑**一次，翻一张卡。

    注意是竖滑不是横滑：实测横滑不翻卡（小部件里只有一张卡时它会整个滑走），
    竖滑才是这个小部件的翻页手势。
    """
    if box is None:
        w, h = dev.screen_size()
        box = (int(w * 0.53), int(h * 0.09), int(w * 0.93), int(h * 0.30))
    left, top, right, bottom = box
    cx = (left + right) // 2
    y1 = top + int((bottom - top) * 0.75)
    y2 = top + int((bottom - top) * 0.25)
    dev.swipe(cx, y1, cx, y2, 300)
    time.sleep(SWIPE_SETTLE_SEC)


def find_card_by_swipe(dev: Device, r: Runner, keywords, *,
                       max_swipes: int = MAX_SWIPES, shot_tag: str | None = None):
    """在智慧建议小部件里竖滑找卡，命中返回 ``(命中文本, 命中关键词, box)``。

    没命中返回 ``(None, None, None)``。``keywords`` 传该语言的卡片文案
    （最具体的排前面）。每滑一次 dump 一次，命中即停 —— 实测中文 2 次、
    英文 5 次、阿语 4 次内必出。
    """
    box = None
    for i in range(max(1, int(max_swipes))):
        r.check()
        try:
            nodes = dev.dump()
        except UiError:
            time.sleep(WIDGET_SETTLE_SEC)
            continue
        texts = [(n.text or "").strip() for n in nodes]
        texts = [t for t in texts if t]
        hit = match_any(texts, keywords)          # -> (命中的文案, 命中的关键词)
        if hit:
            want = box if box is not None else find_widget(nodes)
            if want is not None:
                want = (int(want[0]), int(want[1]), int(want[2]), int(want[3]))
            r.log(f"第 {i} 屏命中卡片文案「{hit[0]}」（关键词「{hit[1]}」）")
            if shot_tag:
                r.shot(shot_tag)
            return hit[0], hit[1], want
        if box is None:
            box = _widget_box(dev)
            if box is None:
                w, h = dev.screen_size()
                box = (int(w * 0.53), int(h * 0.09), int(w * 0.93), int(h * 0.30))
        swipe_widget(dev, box)
    r.log(f"滑了 {max_swipes} 次仍没在智慧建议小部件里认出卡片")
    return None, None, None


def wait_card(dev: Device, r: Runner, intent_id: str, keywords, *,
              wait_sec: int = 20, shot_tag: str | None = None):
    """回桌面后就地等一会儿，再滑小部件找卡。

    先等是为了让小部件把卡渲染出文字节点 —— 刚 ``am start-service`` 完
    那几秒 dump 里小部件常常是空的，这时无论怎么滑都翻不动。

    **先看再滑**：``pm clear`` 之后 launcher 会重建桌面，这时按 HOME 有时会被
    通知栏/抽屉抢走焦点（实测出现过 ``mCurrentFocus=NotificationShade``，之后
    怎么滑都滑不到卡）。所以每轮先确认焦点在 launcher 上，不在就用
    ``KEY_WAKEUP`` → 上滑 → ``cmd statusbar collapse`` → ``KEY_HOME`` 的序列
    把它拉回来，再尝试读卡。

    返回 ``(命中文本, 命中关键词, box)``；桌面滑不出来但日志证明卡已下发时，
    返回 ``("已派发到智慧建议轮播（未在轮播第一屏）", <intent 尾部>, None)``。
    """
    r.step("回桌面并等卡片渲染")
    for attempt in range(3):
        dev.key(KEY_HOME)
        time.sleep(WIDGET_SETTLE_SEC)
        if _is_launcher(dev):
            break
        r.log(f"焦点不在桌面（{_focus(dev)[:80] or '读不到'}），把它拉回来")
        _pull_to_launcher(dev)
    else:
        r.log("连续 3 次没能回到桌面首页（继续尝试读卡）")

    deadline = time.time() + max(3, int(wait_sec))
    while True:
        r.check()
        text, kw, box = find_card_by_swipe(dev, r, keywords, shot_tag=shot_tag)
        if text is not None:
            return text, kw, box
        if time.time() >= deadline:
            break
        time.sleep(1.5)
        if not _is_launcher(dev):
            r.log("读卡过程中焦点跑掉了，拉回桌面再看")
            _pull_to_launcher(dev)
    # 兜底：桌面没看到就用日志证明卡确实下发了
    tail = tacs_tail(dev, intent_id)
    if tail:
        for line in tail.splitlines()[-2:]:
            r.log("TACS：" + line.strip()[:160])
        return "已派发到智慧建议轮播（未在轮播第一屏）", intent_id.rsplit(".", 1)[-1], None
    return None, None, None


def _focus(dev: Device) -> str:
    """当前前台窗口（``mCurrentFocus=...`` 那一行）。"""
    out = _run(dev, "dumpsys window 2>/dev/null | grep mCurrentFocus")
    return out.strip()


def _is_launcher(dev: Device) -> bool:
    """焦点是不是在 launcher 上。"""
    return "launcher3" in _focus(dev) or "Launcher" in _focus(dev)


def _pull_to_launcher(dev: Device) -> None:
    """把焦点从通知栏 / 抽屉 / 锁屏拉回桌面首页。

    实测这几步缺一不可：只按 HOME 在 ``NotificationShade`` 状态下没用；
    只滑不解锁也没用。顺序照抄真机踩出来的那条。
    """
    _run(dev, "input keyevent 224")          # KEYCODE_WAKEUP
    time.sleep(0.6)
    w, h = dev.screen_size()
    _run(dev, f"input swipe {w // 2} {int(h * 0.83)} {w // 2} {int(h * 0.26)} 300")
    time.sleep(0.8)
    _run(dev, "input keyevent 82")           # KEYCODE_MENU（退出锁屏 AOD）
    time.sleep(0.4)
    _run(dev, "cmd statusbar collapse")
    time.sleep(0.4)
    _run(dev, f"input keyevent {KEY_HOME}")
    time.sleep(WIDGET_SETTLE_SEC)
