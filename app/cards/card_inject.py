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
import os
import re
import shutil
import subprocess
import tempfile
import time

from app.cards.card_probe import card_box, find_widget, match_any
from app.devices.phone_ctl import DailyQuotaFull
from app.devices.phone_ctl import KEY_HOME, Device, UiError, is_transport_down
from app.scenarios.scenario_birthday import Runner

# ── 调试入口 ────────────────────────────────────────────────────────
BRAIN_COMPONENT = "com.transsion.atomicbrain/.debug.DebugService"
DISPATCH_ACTION = "brain.intent.action.DISPATCH_EVENT"

# 参与直投的 intents（其余卡片同理，加常量即可）
INTENT_PICKUP = "transsion.intent.aitips.AITIPS_Express_Pickup"
INTENT_OUTAGE = "transsion.intent.aitips.AITIPS_Power_outage"
INTENT_TRAFFIC = "transsion.intent.aitips.AITIPS_Road_conditions"
INTENT_FLIGHT = "transsion.intent.aitips.AITIPS_Flight_Reminder"
INTENT_TRAIN = "transsion.intent.aitips.AITIPS_Train_Reminder"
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
    INTENT_TRAIN: "36092",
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

# 通用版火车 TPK（36092 · AITIPS_Train_Reminder）的六个页面。
# 这个 TPK 有 9 个 page（另有 3 个 *_nodest 无到达站变体），
# 前六个是实机上真的会出现的 UI 形态，见 scenario_train_variant.py。
PAGE_TRAIN_V_INDEX = "index.json"                       # 竖排四段（首次展示）
PAGE_TRAIN_V_2INFO = "index_2info.json"                 # 同版式，发车时间行改黑字
PAGE_TRAIN_V_3WORD = "index_3word.json"                 # 三站名同行 + 「发车」灰字
PAGE_TRAIN_V_DEPART_TIME = "index_depart_time.json"     # 发车时间紧跟出发站名下
PAGE_TRAIN_V_SEAT = "index_seat.json"                   # 座位号大字
PAGE_TRAIN_V_GATE = "index_ticket_gate.json"            # 检票口大字

# 接驳建议 TPK（40503 · AITIPS_Transfer_Ride）的三套页面。
# 真实链路由 TransferRideIntent.resolvePageId() 按「滴滴 / 支付宝装没装」挑：
#   两个都装 → index.json；只装滴滴 → index_taxi_only.json（公交地铁那侧 gone）；
#   只装支付宝 → index_transit_only.json（打车那侧 gone）；
#   都没装 → resolvePageId 返回 null，getCardData 直接不出卡。
# 直投可以指定 pageId，所以想看哪一页不必真去卸 App —— 但点按钮要真能跳，
# 那个 App 必须真的装着（onClickTaxi 显式 componentName，onClickTransit 走 alipays://）。
PAGE_TRANSFER_BOTH = "index.json"                       # 打车 + 公交地铁
PAGE_TRANSFER_TAXI_ONLY = "index_taxi_only.json"        # 只有打车
PAGE_TRANSFER_TRANSIT_ONLY = "index_transit_only.json"  # 只有公交地铁

# 清掉这两个包的数据 = 清掉轮播里所有别的卡和曝光计时。
# 只清 launcher 不够：卡片数据在 atomicbrain / atomiccore 里，
# 而曝光计时存在 launcher 的 sp 里，两个都要清。
CLEAR_PACKAGES = ("com.transsion.launcher3", "com.transsion.atomicbrain")

WIDGET_SETTLE_SEC = 2.5      # 回桌面后等小部件渲染出文字节点
SWIPE_SETTLE_SEC = 1.8       # 每滑一次等它换一屏
MAX_SWIPES = 8

# ── 直投通道（两条，按设备实际注册了哪条自动挑）────────────────────
#
# 老固件的 atomicbrain 带 `.debug.DebugService`，把 MOCK_INTENT 直接喂给
# IntentDispatcher。但 17.00.00.119 起的 release 包把这个 debug 入口裁掉了 ——
# `dumpsys package com.transsion.atomicbrain` 的 Service Resolver Table 里
# 根本没有它，`am start-service -n .../.debug.DebugService` 必然返回
# `Error: Not found; no service started.`。这就是「直投失败」最常见的那条。
#
# 这类机器上唯一还在的 MOCK 入口是测试用的 DemoHost（com.example.tpk.client）
# 里的 `.RuleMockService`，它注册的 action 是 core.intent.action.DISPATCH_EVENT
# （不是 brain 那个）。载荷格式与 brain 那条完全一致 —— 同一套
# MOCK_INTENT → RuleMockProvider.dispatchEvent → BrainEventManager → TACS ——
# 所以只要把「组件 + action」换掉，其余命令一个字都不用改。
CORE_DISPATCH_ACTION = 'core.intent.action.DISPATCH_EVENT'
DEMO_HOST_PKG = 'com.example.tpk.client'
DEMO_HOST_SERVICE = 'com.example.tpk.client/.RuleMockService'
DEMO_HOST_ACTIVITY = 'com.example.tpk.client/.CloudActivity'
# 预热用的界面。实测 :.MainActivity 能起（resolve-activity 也认它），
# 起完 focus 立刻变成它，随后 start-service 就不再被后台限制拦。
DEMO_HOST_MAIN = 'com.example.tpk.client/.MainActivity'

# DemoHost 缺包时的安装源（网络共享盘，项目里其它 APK 也放这里）
SHARE_APK_DIR = '\\\\10.205.4.20\\Odc_Temp_File\\archermind\\zixin.mei\\apk'

# INIT（让规则引擎重新走一遍初始化）在两条通道上**形态不同**，不能混用：
#   · 老固件的 atomicbrain：INIT 是**广播** `brain.intent.action.INIT`，收件人
#     写 .debug.DebugService；改用 start-service 发同一个 action 是 Not found。
#   · DemoHost：INIT 是**服务 action** `core.intent.action.INIT`，RuleMockService
#     收到后经 TAB.RuleMockProvider.call(method=init) 转进 atomicbrain 进程，
#     logcat 能看到 `TAB.EurekaActionHandler: onAction:ACTION_INIT start/end`。
# 发 INIT 一律走 init_rules()，别在场景里写死组件。
BRAIN_INIT_ACTION = 'brain.intent.action.INIT'
CORE_INIT_ACTION = 'core.intent.action.INIT'


# ── 基础工具 ────────────────────────────────────────────────────────

class _TransportError(UiError):
    """adb 传输层失联 —— 设备**没答话**，而不是答了「没有这个东西」。

    两者混为一谈是这套代码早先最贵的一个 bug：``pm path`` 因为 USB 抖了一下
    返回空串，被读成「DemoHost 没装」，于是去共享盘重装一遍 39 MB 的包；
    ``query-services`` 同理，被读成「这台机器没有直投通道」，于是**每一张卡**
    同时报「找不到可用的直投通道」——看上去像卡片/TPK 坏了，其实是线抖了一下。
    """


def _run(dev: Device, cmd: str) -> str:
    """跑一条 shell 命令，输出压成一行（判定用，不抛异常）。

    注意：异常也被翻成了字符串，调用方**无法**分辨「命令答了空」和「命令没跑成」。
    凡是「结果会决定后续动作」的查询（查通道、查包是否安装）必须用
    :func:`_run_checked`，不能用这个。
    """
    try:
        return (dev.shell(cmd) or "").strip()
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


def _run_checked(dev: Device, cmd: str, *, what: str = "", tries: int = 3) -> str:
    """跑一条查询命令；分不清「设备说没有」和「没问着设备」时**抛异常**，不猜。

    ``Device.shell`` 内部已经对传输层错误等设备回来重试过 3 次，这里再兜一层
    是针对「重试完仍失败」的情况：那说明线/端口真断了，此时**绝不能**把结果
    当成「设备上没有这个东西」继续往下走。
    """
    out = ""
    for attempt in range(max(1, int(tries))):
        out = _run(dev, cmd)
        if not is_transport_down(out):
            return out
        if attempt + 1 < tries:
            time.sleep(0.8 + attempt)
    raise _TransportError(
        f"adb 与设备 {dev.serial} 失联，读不到{what or cmd!r}（重试 {tries} 次）："
        f"{out.strip()[:200]}")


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
           or "Error:" in out or "Exception" in out
           or "No service found" in out or "does not exist" in out)
    return not bad


def dispatch_error(out: str, title: str = "") -> str:
    """把一条失败的 am 输出翻成看得懂的中文报错（各 scenario 共用一份文案）。

    直投失败的排查顺序和代码里早先写的那两句「常见原因」**已经不是一回事**了：
    真正常见的是「宿主没有 MOCK 入口」，而不是「装错了包」或「用错了命令」。
    这里先跑一次通道探测，把**实际查到的东西**写进报错，省得下次还得登机 adb 猜。
    """
    head = f"直投{title}失败：" if title else "直投失败："
    return (head + (out or "（无输出）")
            + "。排查顺序：①宿主有没有 MOCK 入口 —— 新固件的 atomicbrain 裁掉了"
              " .debug.DebugService，得靠 DemoHost（com.example.tpk.client）的"
              " .RuleMockService，缺包时本程序会自动从共享盘装；"
              "②确认设备上装了 DemoHost，安装源为共享目录"
              f" {SHARE_APK_DIR} 中最新修改的 DemoHost APK；"
              "③am 的 start-service 输出里若带 'app is in background uid'，"
              "是刚 pm clear 完的瞬时状态，重试即可。")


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
                  page_id: str | None = None,
                  actions: dict | None = None) -> str:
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
    if actions:
        # 真实 brain 链路的 businessData 里带 actions（cardClick 指向实际包的
        # launcher Activity），mock 直投不带时点击会回落到 TPK 里写死的
        # com.afmobi.boomplayer。要保住「点卡跳目标 App」就得显式给。
        payload["businessData"]["actions"] = actions
    if page_id:
        payload["cardData"] = {"pageId": page_id, "updateTime": stamp}
    payload["dataVersion"] = 1
    payload["intentParams"] = {}
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _daily_rejection(dev, intent_id):
    """只匹配目标意图明确的按日限额，忽略过期和配置过滤。"""
    try:
        lines = dev.shell_timeout(
            "logcat -d -v time -s TACS-ServiceDispatchManager:I | grep 'filter by limit' | tail -30",
            timeout=5)
    except Exception:
        return None
    if not isinstance(lines, str):
        return None
    pattern = rf"filter by limit, intentId={re.escape(intent_id)}(?=[, ]).*\bin day\b"
    return next((line for line in reversed(lines.splitlines()) if re.search(pattern, line)), "")


def inject(dev: Device, r: Runner, intent_id: str, data: dict, *,
           tag: str = "card", ts: int | None = None,
           page_id: str | None = None,
           actions: dict | None = None,
           tries: int = 4) -> str:
    """把一张卡直投进 TACS（主路）。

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
    actions   : 点击动作覆盖，如 ``{"cardClick": {"type": "activity",
                "packageName": "com.netease.cloudmusic", "action": "MAIN",
                "category": "LAUNCHER"}}``。不传时点击回落到 TPK 默认。
    tries     : 重试次数（见下面的「刚 pm clear 完的坑」）

    返回 am 的原始输出，调用方用 :func:`dispatch_ok` 判成败。

    **刚 pm clear 完的坑**：``pm clear com.transsion.atomicbrain`` 会杀掉进程
    并把 uid 记录置成 transient（``bg:+453ms``），紧接着 ``am start-service``
    会失败：``Error: app is in background uid UidRecord{... bg:+453ms ...}``
    （早先还见过 ``Error: app is in background uid null``）。实测等 2 秒就恢复，
    但 ``pm clear launcher3`` + ``pm clear atomicbrain`` 连着跑时窗口会飘，
    所以这里做「失败就等一下重试」，并在连续失败时用 monkey 把包唤醒一次。

    **走哪条通道是自动挑的**（见 :func:`resolve_channel`）：新固件的
    atomicbrain 裁掉了 `.debug.DebugService`，这时改用 DemoHost 的
    `.RuleMockService`，两者命令只差组件名与 action，载荷完全一样。
    DemoHost 没装时会先从共享盘装一次，所以这里不再硬编码 BRAIN_COMPONENT。
    """
    if ts is None:
        ts = device_epoch_ms(dev)
    component, action = resolve_channel(dev, r)
    r.quota_baseline = (intent_id, _daily_rejection(dev, intent_id))
    raw = build_payload(intent_id, data, ts, page_id, actions).encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    rid = f"{tag}{int(time.time() * 1000) % 10 ** 7}"
    cmd = (
        f"am start-service --user 0 -n {component} "
        f"-a {action} "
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
            # 两次都失败就把宿主包唤醒一下（monkey 只发一个 LAUNCHER 事件，
            # 不弹界面也能让 uid 记录回到前台状态）。唤醒的是通道所属的包：
            # 走 DemoHost 时唤醒 atomicbrain 没用，得把 DemoHost 拉起来。
            host = component.split("/", 1)[0]
            _run(dev, f"monkey -p {host} "
                      "-c android.intent.category.LAUNCHER 1")
            time.sleep(1.5)
            _run(dev, f"input keyevent {KEY_HOME}")
            time.sleep(1.0)
    if is_transport_down(out):
        # 四次都没问着设备：别把这个问题报成「卡片投不进去」。
        raise _TransportError(
            f"直投 {intent_id} 时 adb 与设备 {dev.serial} 失联（试了 {tries} 次）："
            f"{out.strip()[:200]}")
    return out


# ── 直投通道解析与装包 ──────────────────────────────────────────────

# am 认的 `pkg/.Cls` 形态（DemoHost / launcher 这类都是这种）
_COMPONENT_RE = r'([A-Za-z0-9_.]+/[\w.$]+)'


def _adb(dev: Device, *args: str) -> tuple[int, str]:
    """在**本机**跑 adb（装包要传文件，走不了 deviceside 的 shell）。

    adb 可执行文件优先走 runtime_paths.find_adb()，找不到才退回裸 'adb'；
    不能硬编码，打包后的 exe 里 adb 是跟着程序一起分发的。
    """
    exe = 'adb'
    try:
        import app.infra.runtime_paths as runtime_paths
        found = runtime_paths.find_adb()
        if found:
            exe = found
    except Exception:  # noqa: BLE001
        pass
    try:
        p = subprocess.run(
            [exe, '-s', dev.serial, *args],
            capture_output=True, text=True, encoding='utf-8',
            errors='replace', timeout=900)
        return p.returncode, (p.stdout or '') + (p.stderr or '')
    except Exception as exc:  # noqa: BLE001
        return 1, f'{type(exc).__name__}: {exc}'


def _pkg_installed(dev: Device, package: str) -> bool:
    """这个包装没装。

    ``pm path`` 对「没装」的回应是**空串**，对「命令没跑成」也是空串 ——
    所以这里必须走 :func:`_run_checked`：拿不准就抛，绝不能把一次 adb 抖动
    读成「没装」，否则 :func:`ensure_demo_host` 会去共享盘白装一遍 39 MB 的包。
    """
    out = _run_checked(dev, f'pm path {package}',
                       what=f'{package} 是否已安装')
    return 'package:' in out


def _query_component(dev: Device, action: str) -> str | None:
    """问系统「这个 action 现在由哪个服务接管」，没有就返回 None。

    用 `cmd package query-services` 而不是 dumpsys：dumpsys 的输出格式
    各版本差异大，query-services 只回"有没有 + 组件名"，解析稳定。
    注意 XOS 17 的输出是多行分块的，组件名独占一行::

        1 services found:
          Service #0:
            priority=0 preferredOrder=0 match=0x108000 ...
            com.example.tpk.client/.RuleMockService

    所以不能用「整行就是组件名」的 fullmatch，得在全文里找那个 `pkg/Cls`。
    传输层出错时抛 :class:`_TransportError`，**不返回 None** —— 返回 None 等于
    对外宣称「这台机器没有这条通道」，会把一次 USB 抖动升级成「所有卡片都直投失败」。
    """
    out = _run_checked(dev, f'cmd package query-services --brief -a {action}',
                       what=f'直投通道 {action} 的注册情况')
    if not out or 'No services found' in out:
        return None
    m = re.search(r'^\s*' + _COMPONENT_RE + r'\s*$', out, re.MULTILINE)
    if m:
        return m.group(1)
    m = re.search(_COMPONENT_RE, out)
    return m.group(1) if m else None


def _zip_broken(path: str) -> str | None:
    """装之前先看一眼共享上的包是不是没传完 / 被改名的 XAPK。

    不比对字节数：共享盘上的包会被重新上传，拿固定大小当白名单，
    遇到一次重新上传就永远报「疑似没传完」，反而挡死安装。
    """
    import zipfile
    try:
        size = os.path.getsize(path)
    except OSError as exc:
        return f'读不到共享文件：{exc}'

    def _issue(what: str) -> str:
        return f'{what}（文件大小 {size} 字节）'

    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            if bad:
                return _issue(f'压缩包内部条目 {bad} 已损坏')
            names = set(zf.namelist())
            if 'AndroidManifest.xml' not in names and 'manifest.json' not in names:
                return _issue('压缩包里既没有 AndroidManifest.xml 也没有 manifest.json，'
                              '不像正常的 APK/XAPK')
    except zipfile.BadZipFile:
        return _issue('不是完整的 zip 包（缺少中央目录/EOCD，典型是上传过程中被截断）')
    except Exception as exc:  # noqa: BLE001
        return f'预检失败：{type(exc).__name__}: {exc}'
    return None


def _find_demo_host_apk() -> str:
    """从共享目录按文件名找 DemoHost，优先使用最新修改的 APK。"""
    try:
        with os.scandir(SHARE_APK_DIR) as entries:
            latest = max(
                (entry for entry in entries
                 if 'demohost' in entry.name.casefold()
                 and entry.name.casefold().endswith('.apk') and entry.is_file()),
                key=lambda entry: (entry.stat().st_mtime_ns, entry.name.casefold()),
                default=None,
            )
    except OSError as exc:
        raise UiError(f'无法读取 DemoHost 安装目录 {SHARE_APK_DIR}：{exc}') from exc
    if latest is None:
        raise UiError(f'共享目录 {SHARE_APK_DIR} 中找不到文件名含 DemoHost 的 APK。')
    return latest.path


def ensure_demo_host(dev: Device, r: Runner | None = None) -> None:
    """确保 DemoHost 在位，缺包时从共享盘下载到本机后安装。

    为什么要它：17.00.00.119 之后的 release 包把 atomicbrain 的
    `.debug.DebugService` 裁掉了，直投唯一还能走的入口就是 DemoHost 里的
    `.RuleMockService`。机器上没装 DemoHost 时直投只会报
    "Not found; no service started"，看上去像卡片/TPK 的毛病，其实是缺包。

    已装就直接返回（**不比 versionCode**：历史教训是拿某个 build 号当门槛，
    结果每台机器都判成「需要重装」，白装一遍还慢几十秒）。
    """
    if _pkg_installed(dev, DEMO_HOST_PKG):
        return
    # apk_share 也复用本模块的 SHARE_APK_DIR，安装时再导入。
    from app.devices.apk_share import package_of

    log = (r.log if r is not None else (lambda *_a, **_k: None))
    apk = _find_demo_host_apk()
    log(f'从共享目录下载原子化模拟器：{os.path.basename(apk)}')
    with tempfile.TemporaryDirectory(prefix='phone_remote_demohost_') as folder:
        local = os.path.join(folder, os.path.basename(apk))
        try:
            shutil.copyfile(apk, local)
        except OSError as exc:
            raise UiError(f'无法从共享目录下载原子化模拟器 {apk}：{exc}') from exc
        problem = _zip_broken(local)
        if problem:
            raise UiError(f'下载的原子化模拟器安装包不能用：{problem}。安装源 {apk}。')
        pkg = package_of(local)
        if pkg != DEMO_HOST_PKG:
            raise UiError(f'DemoHost 安装包 {apk} 的包名应为 {DEMO_HOST_PKG}，'
                          f'实际为 {pkg or "无法读取"}。')
        if r is not None:
            r.check()
        log('已下载并校验原子化模拟器，正在安装到手机')
        rc, out = _adb(dev, 'install', '-r', '-t', '-d', local)
    if not _pkg_installed(dev, DEMO_HOST_PKG):
        raise UiError(
            f'从共享盘安装 DemoHost 失败（adb 退出码 {rc}）：{out.strip()[:400]}；'
            f'安装源 {apk}。')
    log(f'DemoHost 已装好（{DEMO_HOST_PKG}）')


# 预热过 DemoHost 的 serial（进程已经在跑，不用每张卡都再拉一次界面）。
_demo_host_warm: set[str] = set()


def _pidof(dev: Device, pkg: str) -> str:
    """进程在用就返回 pid，否则空串。走 _run：查不到等价于「没在跑」。"""
    out = _run(dev, f"pidof {pkg}")
    return out if out.isdigit() else ""


def warm_demo_host(dev: Device, r: Runner | None = None,
                   *, force: bool = False) -> None:
    """把 DemoHost 拉到前台，让后续 am start-service 不被后台限制拦。

    为什么需要：DemoHost 的 targetSdkVersion=35，设备是 Android 14+，
    am start-service 从 shell(uid 2000) 拉起一个**进程已经退到后台**的服务
    会被系统直接拒（logcat 原文）：

        W/ActivityManager: Background start not allowed: service Intent
          { act=core.intent.action.INIT xflg=0x4
            cmp=com.example.tpk.client/.RuleMockService } ... startFg?=false
        am: Error: app is in background uid UidRecord{... procs:0 ...}

    Shell 是 uid 2000 但没有 SYSTEM_UID，deviceidle 白名单 / standby bucket /
    appops 都救不回来；唯一每次稳定有效的是**先让它自己在前台跑起来**：
    am force-stop 清掉残留的 "Application Error" 弹框 → am start 界面 →
    这时进程是 foreground，紧接着的 start-service 就放行。进程已经在跑时
    直接跳过，免得每张卡都闪一次界面。
    """
    log = (r.log if r is not None else (lambda *_a, **_k: None))
    if not force and _pidof(dev, DEMO_HOST_PKG):
        _demo_host_warm.add(dev.serial)
        return
    _demo_host_warm.discard(dev.serial)
    log('DemoHost 进程在后台，先强制重启并拉到前台预热一次（Android 14+ 的后台启动限制）'
        if force else
        'DemoHost 进程没在跑，先拉到前台预热一次（Android 14+ 的后台启动限制）')
    _run(dev, f'am force-stop {DEMO_HOST_PKG}')
    time.sleep(0.8)
    _run(dev, f'am start -n {DEMO_HOST_MAIN}')
    time.sleep(2.2)
    _run(dev, f'input keyevent {KEY_HOME}')
    time.sleep(1.0)
    _demo_host_warm.add(dev.serial)


def resolve_channel(dev: Device, r: Runner | None = None) -> tuple[str, str]:
    """挑一条真的能用的直投通道，返回 ``(组件, action)``。

    顺序与理由：

    1. atomicbrain 的 ``.debug.DebugService`` —— 最正统，载荷直达
       IntentDispatcher，不经过 Provider 层。存在就用它。
    2. DemoHost 的 ``.RuleMockService`` —— release 包的唯一出口。
       缺失时**自动从共享盘装**，装完再查一次。
    3. 都没有才报错，文案里带上「查过的两个 action」，省得下次再猜。

    传输层失联（USB 抖动 / adb server 重启）会抛 :class:`_TransportError`，
    **不会**走上面第 3 步报「找不到通道」—— 那两者对用户是完全不同的两件事。
    """
    log = (r.log if r is not None else (lambda *_a, **_k: None))

    comp = _query_component(dev, DISPATCH_ACTION)
    if comp == BRAIN_COMPONENT or (comp and comp.startswith('com.transsion.atomicbrain/')):
        return comp, DISPATCH_ACTION

    ensure_demo_host(dev, r)
    comp = _query_component(dev, CORE_DISPATCH_ACTION)
    if comp:
        log(f'atomicbrain 没有 .debug.DebugService，直投改走 DemoHost：{comp}')
        # 走 DemoHost 就必须先把它预热到前台，否则 Android 14+ 会拒
        # start-service（见 warm_demo_host 的注释）。放在这里而不是
        # dispatch_command 里，是因为所有场景都从 resolve_channel 拿通道。
        warm_demo_host(dev, r)
        return comp, CORE_DISPATCH_ACTION

    raise UiError(
        '找不到可用的直投通道：'
        f'① {DISPATCH_ACTION} → {comp or "无服务"}；'
        f'② {CORE_DISPATCH_ACTION} → 无服务。'
        f'DemoHost（{DEMO_HOST_PKG}）须提供 .RuleMockService，安装源为 {SHARE_APK_DIR}；'
        '也检查一下 USB 线 / adb 有没有在抖（通道查询本身会抛异常，不会静默返回无服务）。')


def dispatch_command(dev: Device, extras: list[str],
                     r: Runner | None = None) -> tuple[str, str]:
    """拼一条「往当前直投通道发任意 extras」的 am 命令并执行。

    返回 ``(am 输出, 用到的组件)``。组件由 :func:`resolve_channel` 运行时挑，
    所以调用方**不要**再写死 ``.debug.DebugService`` —— 17.00.00.119 起的
    release 包把它裁掉了，写死的命令必然回 `Error: Not found; no service`
    ``started.``（实测，正是「行李转盘直投失败」那条报错的来源）。

    只用 ``am start-service``：宿主没有调 ``startForeground()``，用
    ``start-foreground-service`` 会在 5 秒后抛
    ``ForegroundServiceDidNotStartInTimeException`` 弹框抢焦点。
    """
    if isinstance(extras, str):
        # 兼容旧调用方：单个字符串按整体传，不要被 " ".join 拆成逐字符
        extras = [extras]
    component, action = resolve_channel(dev, r)
    cmd = (f'am start-service --user 0 -n {component} -a {action} '
           + " ".join(extras))
    out = _run(dev, cmd)
    if is_transport_down(out):
        raise _TransportError(
            f"发直投事件时 adb 与设备 {dev.serial} 失联：{out.strip()[:200]}")
    return out, component


def init_rules(dev: Device, r: Runner | None = None) -> str:
    """让 atomicbrain 的规则引擎重新初始化一次（各场景重启 brain 用）。

    两条通道的 INIT **形态不同**，这里按设备实际情况挑：

    1. 老固件 atomicbrain 有 ``.debug.DebugService`` → 发广播
       ``brain.intent.action.INIT``（这条通道从没注册过 INIT 服务，
       用 start-service 会 Not found）。
    2. DemoHost 的 ``.RuleMockService`` → ``am start-service -a
       core.intent.action.INIT``，宿主会转进 atomicbrain 进程。
    3. 两条都没有 → 返回空串，由调用方自己兜底拉起进程（PushActivity 等）。

    返回 am 的原始输出（没通道时是空串），调用方用
    :func:`dispatch_ok` 判成败即可。
    """
    log = (r.log if r is not None else (lambda *_a, **_k: None))

    comp = _query_component(dev, DISPATCH_ACTION)
    if comp == BRAIN_COMPONENT or (comp and comp.startswith('com.transsion.atomicbrain/')):
        return _run(dev, f'am broadcast -a {BRAIN_INIT_ACTION} -n {comp}')

    ensure_demo_host(dev, r)
    comp = _query_component(dev, CORE_INIT_ACTION)
    if comp:
        warm_demo_host(dev, r)
        log(f'INIT 走 DemoHost 的 {comp}（{CORE_INIT_ACTION}）')
        return _run(dev, f'am start-service --user 0 -n {comp} -a {CORE_INIT_ACTION}')

    log('这台机器两条 MOCK 通道都没注册 INIT（atomicbrain 没有 .debug.DebugService，'
        f'也没装 {DEMO_HOST_PKG}），跳过 INIT')
    return ''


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
                # 把「小部件整体框」收成「卡片本体框」再交出去：整体框包含
                # 标题「智慧建议」，直接拿去抠图会把标题和周边一起裁进素材。
                inner = card_box(nodes, want)
                if inner is not None:
                    want = inner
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
    baseline = getattr(r, "quota_baseline", None)
    if baseline and baseline[0] == intent_id and baseline[1] is not None:
        rejection = _daily_rejection(dev, intent_id)
        if rejection and rejection != baseline[1]:
            raise DailyQuotaFull(f"{intent_id} 已达当日上限")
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
