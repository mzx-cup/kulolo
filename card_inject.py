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

# 参与直投的三个 intents（其余卡片同理，加常量即可）
INTENT_PICKUP = "transsion.intent.aitips.AITIPS_Express_Pickup"
INTENT_OUTAGE = "transsion.intent.aitips.AITIPS_Power_outage"
INTENT_TRAFFIC = "transsion.intent.aitips.AITIPS_Road_conditions"

# TPK 里对应的 serviceId（日志里用来核对「真的用上了这张 TPK」）
SERVICE_ID = {
    INTENT_PICKUP: "03074",
    INTENT_OUTAGE: "64379",
    INTENT_TRAFFIC: "90819",
}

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

def build_payload(intent_id: str, data: dict, ts: int | None = None) -> str:
    """拼一条 TACS 认的 intent JSON（紧凑、UTF-8、不转义中文）。

    ``businessData.data`` 里必须同时有 ``intentID`` 和渲染字段 —— 只有
    ``intentID`` 时卡片会渲染成 TPK 默认占位。
    """
    stamp = int(ts if ts is not None else time.time() * 1000)
    payload = {
        "intentId": intent_id,
        "intentTimestamp": stamp,
        "code": 0,
        "serviceInstanceId": intent_id,
        "businessData": {"data": {"intentID": intent_id, **data}},
        "dataVersion": 1,
        "intentParams": {},
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def inject(dev: Device, r: Runner, intent_id: str, data: dict, *,
           tag: str = "card", ts: int | None = None) -> str:
    """把一张卡直投给 atomicbrain 的 DebugService（主路）。

    参数
    ----
    intent_id : 形如 ``transsion.intent.aitips.AITIPS_Power_outage``
    data      : TPK 的渲染字段，键名照抄 TPK ``pages/index.json`` 里的
                ``@data/*``（快递卡是 ``suggestion_title`` 那一套，
                停电卡是 ``tvTitle/tvDate/tvTimeRange/tvSubtitle/tvSource``，
                路况卡是 ``tvTitle/tvTemp/tvWeather/tvMessage``）
    tag       : 只用于 request_id，方便在 logcat 里对上号
    ts        : intentTimestamp，默认当前时间

    返回 am 的原始输出，调用方用 :func:`dispatch_ok` 判成败。
    """
    raw = build_payload(intent_id, data, ts).encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    rid = f"{tag}{int(time.time() * 1000) % 10 ** 7}"
    cmd = (
        f"am start-service --user 0 -n {BRAIN_COMPONENT} "
        f"-a {DISPATCH_ACTION} "
        "--es action_type mock_json --es data_type MOCK_INTENT "
        f"--es request_id {rid} "
        f"--es json_data {b64} --ez json_b64 true"
    )
    return _run(dev, cmd)


def tacs_tail(dev: Device, intent_id: str, lines: int = 3) -> str:
    """读 TACS 侧最近几行派发日志，作为「卡真的下发了」的旁证。

    命中 ``handleTpkIntent`` / ``loadTPK`` 说明 TPK 被取到并渲染，
    比只看桌面控件树可靠（卡常被排进轮播第 2、3 位）。
    """
    sid = SERVICE_ID.get(intent_id, "")
    pat = "|".join(x for x in (intent_id.rsplit(".", 1)[-1], sid) if x)
    return _run(dev, "logcat -d 2>/dev/null | grep -E "
                     "'handleTpkIntent|loadTPK|withoutBuddy' "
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

    返回 ``(命中文本, 命中关键词, box)``；桌面滑不出来但日志证明卡已下发时，
    返回 ``("已派发到智慧建议轮播（未在轮播第一屏）", <intent 尾部>, None)``。
    """
    r.step("回桌面并等卡片渲染")
    dev.key(KEY_HOME)
    time.sleep(WIDGET_SETTLE_SEC)
    deadline = time.time() + max(3, int(wait_sec))
    while True:
        r.check()
        text, kw, box = find_card_by_swipe(dev, r, keywords, shot_tag=shot_tag)
        if text is not None:
            return text, kw, box
        if time.time() >= deadline:
            break
        time.sleep(1.5)
    # 兜底：桌面没看到就用日志证明卡确实下发了
    tail = tacs_tail(dev, intent_id)
    if tail:
        for line in tail.splitlines()[-2:]:
            r.log("TACS：" + line.strip()[:160])
        return "已派发到智慧建议轮播（未在轮播第一屏）", intent_id.rsplit(".", 1)[-1], None
    return None, None, None
