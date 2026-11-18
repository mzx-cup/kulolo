r"""快递服务卡片：在桌面智慧建议里唤起「快递提醒 / 取件码」卡片。

两条路，一主一备
----------------
**主路（mock 直投，成功率接近 100%）**：把一条 ``MockIntentEvent`` 直接投给
``com.transsion.atomicbrain/.debug.DebugService``，它转手把 JSON 交给
``TACS-ServiceDispatchManager``，TACS 按 ``serviceId=03074`` 找到 APK 里预置的
TPK ``com.transsion.atomicbrain.aitips.pickup``（``loadTPK: dir=.../files/tpk/03074``）
并渲染成卡。这条路**不碰短信、不碰 SmsDataPercept、不碰规则引擎**，
卡片上的文案由我们自己填。

**备路（插短信，成功率很低，保留只为还原用户口径的操作流程）**：往短信库插一条
Kilimall 验证码正文，让 atomicbrain 的感知器抽出 pickup_code。实测这条链路在
当前固件上几乎不出卡（见下文「为什么插短信这条路不通」），所以只做「尽力尝试」，
不做成败保证。

为什么插短信这条路不通（逐层抓 logcat 的结论，别再重复踩）
--------------------------------------------------------
短信侧一切正常::

    taps_p_SmsDataPercept: syncNewSms: done ... dispatched=1 staleSkipped=0
    TAB.SmsRegexExtractManager: SMS percept extract complete id=N scene=express
                                 ruleId=remote_pickup_code_en_1 ... pickupCode=****
    TAB.BrainEventManager: onBusEvent:{"eventName":"SmsExtractEvent",...}

但卡在最后一步：

1. ``EventManager.onBusEvent(SmsExtractEvent)`` 的 ``pickup_code`` 分支前面有一条
   守卫（``if-3d``），运行时状态不满足就直接 goto 跳过整个 switch 主体，
   ``SmsExtractUtils.savePickupCodeData`` 不会被调用 → MMKV 里没有
   ``pickup_code_data`` → ``PickupCodeIntent`` 拿不到数据。
   用 ``data_type=SMS_REGULAR`` 的 mock 注入同样被这条守卫挡掉（实测日志只有
   ``onBusEvent`` 一行，之后再无 ``savePickupCodeData`` / ``sendAtomicCard``）。
2. 云端下发的 widget 服务表（``newList.size=53`` 只落 8 条）里也没有
   ``transsion.intent.aitips.AITIPS_Express_Pickup``，所以即使规则
   ``ruleId=10041`` 匹配成功也不会走 ``sendAtomicCard``。

两个断点都在系统侧，不是参数问题。**主路完全绕开了这两处。**

主路的调用方式（真机 2027-03-22 中/英/阿三种语言各出卡一次）
-----------------------------------------------------------
::

    am start-service --user 0 -n com.transsion.atomicbrain/.debug.DebugService \
      -a brain.intent.action.DISPATCH_EVENT \
      --es action_type mock_json --es data_type MOCK_INTENT \
      --es request_id <任意> --es json_data <BASE64> --ez json_b64 true

四个必踩的坑：

1. **必须 ``am start-service``**，不能 ``start-foreground-service``。DebugService
   不调 ``startForeground()``，用 foreground 会在 5 秒后抛
   ``ForegroundServiceDidNotStartInTimeException`` 并弹「Application Error」抢焦点。
2. **JSON 必须 base64**。``--es json_data '{"k":"v"}'`` 经过 PowerShell → adb →
   设备 sh 三层解析，双引号会被吃掉，报 ``org.json.JSONException: Unterminated
   object``。而 ``json_b64`` 是**布尔**开关（``Bundle.getBoolean("json_b64")``），
   所以要 ``--ez json_b64 true``，写成 ``--es`` 会被当成字符串、base64 不解码，
   日志报 ``handleListenerData: failed to create event``。
3. **渲染字段必须放在 ``businessData.data`` 里**。放到顶层 ``cardData`` 无效 ——
   它只会被原样透传到 ``availableIntentInfo``，卡片渲染的是 TPK 的默认占位
   ``A1-2345 / Delivery Notice / Pickup code / View Details``。
4. ``suggestion_title`` 是**大字**（取件码本身），``suggestion_subTitle`` 是上面
   那行标题，``suggestion_secondary_subTitle`` 是小字说明，
   ``image_suggestion_icon`` 是按钮文案。

用户口径的操作流程（m00524 / m00781）仍然照跑，只是「发短信」这一步出不了卡时
由 mock 直投兜底::

    改时间到 17:16 → 发短信 → 改时间到 17:58 → 息屏两分钟 → 上滑解锁 → 出卡

插库相关的四个硬条件（备路才需要，缺一个都插不进去/不落库）
----------------------------------------------------------
1. ``appops set com.android.shell WRITE_SMS allow``

   权限表里 ``WRITE_SMS: granted=true`` **不代表**能用。appops 默认是 reject，
   此时 insert 返回 0、没有任何输出，但**一行都不落库**（静默失败）。

2. ``--bind 'restricted:i:0'``

   provider 会把 shell 插入的行强制标成 ``restricted=1``（只有默认短信 App 能读），
   atomicbrain 的感知器读不到。``creator`` 列绑了没用 —— provider 一律改写成
   ``com.android.shell``。

3. 正文里不能出现**未转义**的半角冒号

   ``--bind`` 是 ``列名:类型:值`` 三段式，值里一个裸冒号就让整条解析失败
   （``[ERROR] Binding not well formed``）。交给 ``_shq()`` 转义成 ``\:``，
   全角标点（，。：【】）不受影响。

4. 感知器有 600 秒新鲜度窗口

   ``date`` 距设备时间超过 10 分钟就判 stale 不派发，且仍会更新
   ``lastSmsId``/``lastSmsDate`` 把后续同日期短信一起堵死。所以要「先改时间、
   紧接着插」。另外它按 ``date`` 增量扫，同一天重插同样的时刻不会再派发，
   因此这天插过就自动顺延一天（m00716）。

卡片文案（真机 uiautomator dump 实测，1080x2364）
-----------------------------------------------
明卡本体落在 (571,215)-(1005,649)，486x486 那块，即屏宽 53%~93%、屏高 9%~27%。

``uiautomator`` 给的 bounds（``(613,259)-(964,608)``）**只框住文字**，裁图时
不能用 —— 会切掉左上角的方包图标和右边距。
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import re
import time

import card_probe
from phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError

from scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    _unlock_with_retries,
    _wait_screen_on,
    device_date,
    ensure_home_before_confirm,
    set_system_datetime,
)

SMS_INBOX = "content://sms/inbox"
SMS_PROVIDER = "content://sms"
SHELL_PKG = "com.android.shell"

# ── mock 直投（主路）──
BRAIN_COMPONENT = "com.transsion.atomicbrain/.debug.DebugService"
DISPATCH_ACTION = "brain.intent.action.DISPATCH_EVENT"
PICKUP_INTENT_ID = "transsion.intent.aitips.AITIPS_Express_Pickup"

# 卡片四段文案，按系统语言给。顺序：大字 / 标题 / 小字 / 按钮。
# 中文里「快递提醒」是 OEM 真实卡片的上标题（历史截图 x1.png 实测），
# 英文 TPK 默认占位是 "Delivery Notice"，这里用更贴近真实业务的 "Express Delivery"。
CARD_TEXTS: dict[str, tuple[str, str, str, str]] = {
    "zh": ("3375", "快递提醒", "取件码", "查看详情"),
    "en": ("3375", "Express Delivery", "Pickup code", "View Details"),
    "ar": ("3375", "إشعار التسليم", "رمز الاستلام", "عرض التفاصيل"),
}

# 发短信的时刻 / 息屏时刻（用户口径：17:16 写短信，17:58 息屏两分钟）
TRIGGER_HOUR, TRIGGER_MINUTE = 17, 16
OFF_HOUR, OFF_MINUTE = 17, 58
# 两者相差 42 分钟；息屏等待 120 秒 = 两分钟
DEFAULT_GAP_MIN = 42
DEFAULT_OFF_SEC = 120

# 实测能出卡的短信正文。OEM 从里面抽出 3375 渲染成「取件码」。
DEFAULT_BODY = ("(Kilimall) Your verification code is 3375 "
                "(valid for 15 minutes). Do not share this code.")
DEFAULT_SENDER = "+8619923975071"

# 桌面「智慧建议」里认这张卡用的文案。main.py 的场景注册表直接引用这里，
# 保证「场景引擎的自动识别」和「本模块重试前先看一眼」认的是同一批关键词。
#
#   中文：快递提醒 / 快递到站 / 取件码   （1080x2364 真机 dump 实测）
#   英文：Express Delivery / Delivery Notice / Pickup code / View Details
#   阿语：إشعار التسليم / رمز الاستلام / عرض التفاصيل（ar-EG 真机实测）
CARD_KEYWORDS = (
    "快递提醒", "快递到站", "取件码", "快递",
    "Express Delivery", "Delivery Notice", "Parcel", "Pickup code",
    "View Details",
    "إشعار التسليم", "رمز الاستلام", "عرض التفاصيل",
    "الطرود", "تسليم",
)

# 出卡后实时盯多久（秒）：窗口内一出现就收工
CHECK_WINDOW_SEC = 25
# 解锁后先盯多久再看要不要走主路兜底
SMS_WATCH_SEC = 10
# mock 直投后盯多久（实测 2~4 秒就出）
MOCK_WATCH_SEC = 12


# ── shell 命令拼装 ───────────────────────────────────────────────

def _shq(value: str) -> str:
    """把值安全地塞进设备 shell 的单引号里，并转义半角冒号。

    ``content --bind`` 的值是 ``列名:类型:值`` 的第三段，值里一个裸冒号就会
    把整条命令解析坏（实测 `17:05` 直接让 insert 变成打印 usage）。设备端
    shell 会先吃掉一层引号，``content`` 再把 ``\\:`` 还原成 ``:``，所以这里
    只需要「单引号包裹 + 冒号前加反斜杠」。

    值里如果本身带单引号，用 POSIX 惯用法 ``'\\''`` 断开再续上，不然会把
    后面整段命令都变成字符串。
    """
    v = (value or "").replace("'", "'\"'\"'")
    v = v.replace(":", "\\:")
    return f"'{v}'"


def _run(dev: Device, cmd: str) -> str:
    """跑一条 shell 命令，把输出统一成一行（错误判定用）。"""
    try:
        return (dev.shell(cmd) or "").strip()
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


# ── 语言 ─────────────────────────────────────────────────────────

def device_lang(dev: Device) -> str:
    """当前系统语言归成 zh / en / ar 三档（认不出来按 en 处理）。

    读 ``persist.sys.locale``（``cmd locale set-device-locale`` 改的就是它），
    取不到再退 ``ro.product.locale``。
    """
    tag = (_run(dev, "getprop persist.sys.locale")
           or _run(dev, "getprop ro.product.locale")).strip().lower()
    if tag.startswith("zh"):
        return "zh"
    if tag.startswith("ar"):
        return "ar"
    return "en"


def card_texts(lang: str) -> tuple[str, str, str, str]:
    """取该语言的四段卡片文案（大字 / 标题 / 小字 / 按钮）。"""
    return CARD_TEXTS.get(lang, CARD_TEXTS["en"])


# ── 主路：mock 直投 ──────────────────────────────────────────────

def _pickup_json(code: str, sub: str, secondary: str, button: str,
                 ts: int | None = None) -> str:
    """拼一条 TACS 认的 intent JSON。

    ``businessData.data`` 里除了 ``intentID`` 必须**同时**放渲染字段：
    放顶层 ``cardData`` 无效，卡片会退回 TPK 默认占位（A1-2345 / Delivery Notice）。
    """
    stamp = int(ts if ts is not None else time.time() * 1000)
    payload = {
        "intentId": PICKUP_INTENT_ID,
        "intentTimestamp": stamp,
        "code": 0,
        "serviceInstanceId": PICKUP_INTENT_ID,
        "businessData": {
            "data": {
                "intentID": PICKUP_INTENT_ID,
                "suggestion_title": code,
                "suggestion_subTitle": sub,
                "suggestion_secondary_subTitle": secondary,
                "image_suggestion_icon": button,
            }
        },
        "dataVersion": 1,
        "intentParams": {},
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def inject_card(dev: Device, r: Runner, *, code: str, sub: str,
                secondary: str, button: str) -> str:
    """把快递卡直投给 atomicbrain 的 DebugService（主路）。

    返回 am 的原始输出，调用方自己判 ``Error`` 关键字。命令里所有值都走了
    base64，所以正文里的引号 / 中文 / 阿语都不会被三层 shell 解析吃掉。
    """
    raw = _pickup_json(code, sub, secondary, button).encode("utf-8")
    b64 = base64.b64encode(raw).decode("ascii")
    rid = f"courier{int(time.time())}"
    cmd = (
        f"am start-service --user 0 -n {BRAIN_COMPONENT} "
        f'-a {DISPATCH_ACTION} '
        "--es action_type mock_json --es data_type MOCK_INTENT "
        f"--es request_id {rid} "
        f"--es json_data {b64} --ez json_b64 true"
    )
    return _run(dev, cmd)


def _dispatch_ok(out: str) -> bool:
    """这条 start-service 有没有真的被接收。

    正常输出是 ``Starting service: Intent {...}``；没有该组件时报
    ``Error: Not found; no service started.``，权限问题报 ``SecurityException``。
    """
    bad = ("Not found" in out or "no service started" in out
           or "Error:" in out or "Exception" in out)
    return not bad


def _tacs_seen(dev: Device, since_clear: bool = True) -> str:
    """读一眼 TACS 侧最近的派发日志，作为「卡真的下发了」的旁证。"""
    out = _run(dev, "logcat -d 2>/dev/null | grep -E "
                    "'handleTpkIntent|loadTPK|withoutBuddy' "
                    "| grep -iE 'express|03074' | tail -3")
    return out


# ── 备路：插短信 ─────────────────────────────────────────────────

def _wrte_sms_state(dev: Device) -> str:
    """读 shell 的 WRITE_SMS appops 状态（allow / reject / default / 空）。"""
    out = _run(dev, f"appops get {SHELL_PKG} WRITE_SMS")
    if not out:
        return ""
    if re.search(r"WRITE_SMS:\s*allow", out):
        return "allow"
    if "rejectTime" in out or re.search(r"WRITE_SMS:\s*reject", out):
        return "reject"
    return "default"


def ensure_write_sms(dev: Device, r: Runner) -> None:
    """确保 shell 对 WRITE_SMS 是 allow —— 这是插库能不能落库的总开关。

    权限表里 granted=true 也会静默失败：appops 才是真正生效的那道闸。
    设置本身幂等且持久化，但换机/重刷就回到默认，所以每轮都设一遍。
    """
    r.step("检查短信写入权限（appops WRITE_SMS）")
    before = _wrte_sms_state(dev)
    _run(dev, f"appops set {SHELL_PKG} WRITE_SMS allow")
    after = _wrte_sms_state(dev)
    if after == "allow":
        if before == "allow":
            r.ok("已是 allow")
        else:
            r.ok(f"已设为 allow（原状态 {before or '未知'}）")
            r.log("说明：shell 的 WRITE_SMS 默认被 appops 拒掉，"
                  "此时 content insert 会返回 0 但一行都不落库")
        return
    # 设不上就直接失败：继续插只会得到「成功但没短信」的假象，比报错更难查
    raise UiError(
        f"无法把 {SHELL_PKG} 的 WRITE_SMS 设为 allow（当前 {after or '读不到'}）。"
        "没有这个权限，content insert 会静默失败，短信不会落库。")


def _restricted_ok(dev: Device) -> bool:
    """探一下 provider 支不支持写 `restricted` 列。

    Android 17 上这列存在且可写；Android 16 的某些机型上写它会直接抛
    ``NullPointerException: ... Uri.getAuthority() on a null object``。
    探法：查一次带 restricted 的 projection，报错就当不支持。
    """
    out = _run(dev, f"content query --uri {SMS_PROVIDER} "
                    "--projection _id:restricted")
    low = out.lower()
    if "no such column" in low or "nullpointerexception" in low:
        return False
    if "could not find provider" in low:
        return False
    return True


def _percept_alive(dev: Device) -> bool:
    """探这台机器上有没有 atomicbrain 的短信感知器。

    Android 17 的 atomicbrain 会常驻打印 ``taps_p_SmsDataPercept``；Android 16
    的机型（如 TECNO CM5）日志里只有 ``BillDataPercept``，完全没有短信这条链路。
    判据：logcat 里能看到 SmsDataPercept 这个 tag 就认为有。
    """
    out = _run(dev, "logcat -d -t 4000 | grep SmsDataPercept | grep -v adbd | wc -l")
    try:
        return int(out.strip().splitlines()[-1].strip()) > 0
    except (ValueError, IndexError):
        return False


def _newest_sms(dev: Device) -> tuple[int, str] | None:
    """短信库里最新一条的 (date 毫秒, address)。空库返回 None。"""
    out = _run(dev, f"content query --uri {SMS_PROVIDER} "
                    "--projection _id:date:address --sort 'date DESC'")
    m = re.search(r"date=(\d+)", out)
    if not m:
        return None
    addr = ""
    a = re.search(r"address=(\S+)", out)
    if a:
        addr = a.group(1)
    return int(m.group(1)), addr


def _same_day_exists(dev: Device, target: dt.date, sender: str) -> bool:
    """target 那天是不是已经插过同一个号码的短信了（用来判断要不要顺延一天）。"""
    out = _run(dev, f"content query --uri {SMS_PROVIDER} "
                    "--projection _id:date:address")
    tz = dt.timezone(dt.timedelta(hours=8))   # 判定只看日期，时区取设备本地即可
    for line in out.splitlines():
        if sender and sender not in line:
            continue
        m = re.search(r"date=(\d+)", line)
        if not m:
            continue
        day = dt.datetime.fromtimestamp(int(m.group(1)) / 1000, tz).date()
        if day == target:
            return True
    return False


def _pick_target_day(dev: Device, r: Runner, day_offset: int,
                     sender: str) -> dt.date:
    """选出这次要用的日期：默认今天，同一天已经插过就自动顺延。

    感知器按 ``date`` 增量扫（``query=date>lastSmsDate``），同一天重插不会
    再派发，所以「重复触发要换到下一天」不是可选项而是必需的（m00716）。
    """
    base = device_date(dev)
    day = base + dt.timedelta(days=int(day_offset or 0))
    if _same_day_exists(dev, day, sender):
        bumped = day + dt.timedelta(days=1)
        r.log(f"{day} 那天已经写过来自 {sender} 的短信 —— 感知器按 date 增量扫，"
              f"同一天重复写不会再次派发，自动顺延到 {bumped}")
        day = bumped
    return day


def insert_sms(dev: Device, r: Runner, *, sender: str, body: str,
               when: dt.datetime, restricted: bool) -> str:
    """往收件箱插一条短信，返回插入后回查到的行（用于校验）。

    ``read:i:0`` 让它保持未读 —— 短信 App 里会显示未读红点，跟真收到一样。
    """
    epoch = int(when.timestamp() * 1000)
    binds = [
        f"--bind address:s:{_shq(sender)}",
        f"--bind body:s:{_shq(body)}",
        f"--bind date:l:{epoch}",
        "--bind read:i:0",
    ]
    if restricted:
        binds.append("--bind restricted:i:0")
    cmd = (f"content insert --uri {SMS_INBOX} " + " ".join(binds))
    out = _run(dev, cmd)
    low = out.lower()
    if "binding not well formed" in low:
        raise UiError(
            "短信正文里有未转义的半角冒号，content 把整条命令当成 usage 打印了。"
            f"原始报错：{out[:200]}")
    if "permission" in low or "securityexception" in low:
        raise UiError(f"没有写短信库的权限：{out[:300]}")
    if "exception" in low or "error" in low:
        raise UiError(f"插入短信失败：{out[:300]}")

    # 回查：insert 的返回值不可信（appops 拒掉时同样是 0、同样没输出）
    got = _run(dev, f"content query --uri {SMS_PROVIDER} "
                    "--projection _id:address:date:read "
                    f"--where \"date={epoch}\"")
    if "Row:" not in got:
        raise UiError(
            "插入短信后回查不到这一行 —— 大概率是 appops 又把 WRITE_SMS 拒了，"
            "或者这条短信的 date 与库里已有的完全重复被 provider 忽略。"
            f"回查结果：{got[:200]}")
    free = "restricted=0" if restricted else "未绑 restricted"
    r.log(f"短信已落库（{free}）：{got.splitlines()[0].strip()}")
    return got


def _percept_tail(dev: Device) -> str:
    """读 atomicbrain 短信感知器最近的日志，判断它有没有看到这条新短信。

    两个坑：
    - 要过滤掉 ``adbd`` 那行。执行这条命令时设备上的 adbd 会把
      ``shell:logcat -d ... | grep SmsDataPercept`` 这整条命令行**自己**打进
      日志缓冲，而它含 ``SmsDataPercept`` 字样，不过滤就会把「命令回显」当成
      「感知器日志」，进而误判成 hits=0。
    - 不要用 ``-t N`` 限行数。这台机器的 main 缓冲只有 256 KiB，而
      ``TACS-*`` / ``ACSDK-*`` 每条都是几 KB，800 行有时只覆盖一两秒，
      感知器那几行会被挤出去，看起来就像「没认领」。直接 grep 整个缓冲区。
    """
    try:
        out = dev.shell(
            "logcat -d 2>/dev/null | grep SmsDataPercept "
            "| grep -v adbd | tail -3")
        return (out or "").strip()
    except Exception:  # noqa: BLE001 —— 日志读不到不影响主流程
        return ""


def _report_percept(dev: Device, r: Runner, tries: int = 6) -> None:
    """插完短信后盯一会儿感知器日志，确认它认领了这条短信。

    感知器是 observer 触发的，实测延迟几百毫秒到两三秒不等；只读一次容易
    恰好卡在它还没打印的时刻，所以这里轮询 ``tries`` 次（每次 1 秒）。
    """
    tail = ""
    for _ in range(max(1, tries)):
        tail = _percept_tail(dev)
        if "dispatched" in tail or "hits=" in tail:
            break
        time.sleep(1.0)
    if not tail:
        r.log("没读到 SmsDataPercept 日志（有的机型没有这个感知器，"
              "比如 Android 16 的 X6878 —— 那种机器上这条路走不通）")
        return
    for line in tail.splitlines():
        r.log("感知器：" + line.split("SmsDataPercept:")[-1].strip()[:160])
    if "dispatched=1" in tail or "hits=1" in tail:
        r.ok("短信感知器已认领这条短信（但下游仍可能被 onBusEvent 的守卫挡住）")
    elif "staleSkipped=1" in tail or "freshness filter" in tail:
        r.log("警告：感知器把这条短信当成过期短信跳过了（600 秒新鲜度窗口）。"
              "短信的 date 距设备时间超过 10 分钟就会这样，且它仍会更新 "
              "lastSmsId/lastSmsDate —— 所以顺序必须是「先改时间、紧接着插」")
    else:
        r.log("警告：感知器没有认领这条短信（hits=0）。"
              "常见原因是 restricted 没绑成 0，或这条短信的 date 不比上次新")


# ── 卡片识别 ─────────────────────────────────────────────────────

def _card_visible(dev: Device, r: Runner):
    """看一眼当前屏的智慧建议小部件里有没有那张卡（只读，约 2.5s）。"""
    hit = card_probe.find_card_fast(dev, CARD_KEYWORDS, log=r.log)
    if hit:
        r.log(f"桌面已出现卡片：「{hit.text}」（关键词 {hit.keyword}）")
    return hit


def _watch_card(dev: Device, r: Runner, window_sec: int = CHECK_WINDOW_SEC):
    """解锁到桌面后实时盯卡，window_sec 秒内出卡就立刻返回 hit。

    为什么不直接把确认交给 main.py 的 `_confirm_fn`：那个循环在失败时会
    每轮 ``pm clear`` launcher3 —— 而快递卡就挂在 launcher 的智慧建议小部件
    上，清完小部件没了，后面等再久也读不到。所以这里自己先盯，
    盯到了就把 hit 塞进 ``r.pre_hit``，`_confirm_fn` 看到它会直接收工。
    """
    deadline = time.monotonic() + window_sec
    while True:
        r.check()
        hit = _card_visible(dev, r)
        if hit:
            return hit
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        r.tick(max(1, int(round(left))))
        if left > 1.2:
            time.sleep(min(0.4, left - 1.0))


# ── 主流程 ───────────────────────────────────────────────────────

def run(dev: Device | None = None, emit=None, *,
        hour: int | None = TRIGGER_HOUR, minute: int | None = TRIGGER_MINUTE,
        gap_min: int = DEFAULT_GAP_MIN, off_sec: int = DEFAULT_OFF_SEC,
        day_offset: int = 0, sender: str = DEFAULT_SENDER,
        body: str = DEFAULT_BODY, wait_sec: int = CHECK_WINDOW_SEC,
        mode: str = "auto", code: str = "3375",
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    """跑完整场景。

    ``mode``：
      - ``auto``（默认）：照用户口径跑「改时间 → 发短信 → 改时间 → 息屏 →
        解锁」，解锁后先盯 10 秒；没出卡就立刻走 mock 直投兜底，再盯 12 秒。
      - ``mock``：跳过发短信与息屏，改完时间后直接投卡（调试用，几秒出卡）。
      - ``sms``：只走插短信这条路（还原历史行为，多数时候不出卡）。
    """
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    hour = TRIGGER_HOUR if hour is None else int(hour)
    minute = TRIGGER_MINUTE if minute is None else int(minute)
    gap_min = max(1, int(gap_min))
    off_sec = max(10, int(off_sec))
    wait_sec = max(5, int(wait_sec))
    mode = (mode or "auto").strip().lower()
    if mode not in ("auto", "mock", "sms"):
        mode = "auto"

    lang = device_lang(dev)
    title, head, secondary, button = card_texts(lang)
    title = (code or title or "3375").strip() or "3375"

    result = {"sender": sender, "hour": hour, "minute": minute,
              "gap_min": gap_min, "off_sec": off_sec,
              "lang": lang, "mode": mode, "code": title}

    r.log(f"系统语言 {lang}，卡片文案：{head} / {title} / {secondary} / {button}")

    target = _pick_target_day(dev, r, day_offset, sender)
    result["date"] = str(target)

    # ① 改时间到 17:16（mock 模式也改，保持画面时间一致）
    set_system_datetime(dev, r, target, hour, minute)
    when = dt.datetime(target.year, target.month, target.day, hour, minute)
    result["sms_at"] = when.strftime("%Y-%m-%d %H:%M")

    hit = None
    sms_ok = False

    # ② 发短信（mock 模式跳过）
    if mode != "mock":
        ensure_write_sms(dev, r)
        restricted = _restricted_ok(dev)
        if restricted:
            r.log("provider 支持 restricted 列：插入时会绑 restricted=0"
                  "（不绑的话这行会被标成 restricted=1，atomicbrain 读不到）")
        else:
            r.log("警告：这台机器的短信 provider 没有 restricted 列，"
                  "插进去的行可能不被 atomicbrain 感知")
        if not _percept_alive(dev):
            sdk = _run(dev, "getprop ro.build.version.sdk").strip()
            r.log(f"警告：没在 logcat 里看到 SmsDataPercept（当前 SDK {sdk or '?'}）。"
                  "Android 16 的机型完全没有这条链路，插短信不会出卡 —— "
                  "本轮会靠 mock 直投兜底。")
        if body.strip() != DEFAULT_BODY:
            r.log("提示：正文与实测模板不同。OEM 按「code is <数字>」这类模式"
                  "抽号码，换文案可能抽不出取件码")

        r.step(f"写入取件短信（{sender}）")
        try:
            dev.shell("logcat -c")
        except Exception:  # noqa: BLE001 —— 清不掉日志只影响证据，不影响流程
            pass
        insert_sms(dev, r, sender=sender, body=body, when=when,
                   restricted=restricted)
        r.ok(body[:40] + ("…" if len(body) > 40 else ""))
        time.sleep(1.2)                 # 给感知器一个观察窗口再读日志
        _report_percept(dev, r)
        sms_ok = True
    result["sms_ok"] = sms_ok

    # ③ 改时间到 17:58（= 发短信后 +42 分钟）；mock 模式直接跳到这一格
    off_at = when + dt.timedelta(minutes=(0 if mode == "mock" else gap_min))
    if off_at.hour != OFF_HOUR or off_at.minute != OFF_MINUTE:
        r.log(f"（本轮息屏时刻是 {off_at:%H:%M}，标准口径是 "
              f"{OFF_HOUR:02d}:{OFF_MINUTE:02d}）")
    set_system_datetime(dev, r, off_at.date(), off_at.hour, off_at.minute)
    result["off_at"] = off_at.strftime("%Y-%m-%d %H:%M")

    if mode == "mock":
        # 调试档：跳过息屏，直接回桌面投卡
        r.step("回桌面并投递快递卡（mock 直投）")
        dev.key(KEY_HOME)
        time.sleep(0.6)
        dev.stayon(True)
        _prepare(dev, r)
        dev.key(KEY_HOME)
        time.sleep(0.6)
        out = inject_card(dev, r, code=title, sub=head,
                          secondary=secondary, button=button)
        result["dispatch"] = out[:200]
        if not _dispatch_ok(out):
            raise UiError(f"mock 直投没被接收：{out[:300]}")
        r.ok("intent 已投给 atomicbrain DebugService")
        hit = _watch_card(dev, r, max(wait_sec, MOCK_WATCH_SEC))
        if hit:
            r.pre_hit = hit
            r.shot("快递服务卡片")
        r.step("确认快递服务卡片是否出现")
        r.confirm()
        result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
        result["steps"] = r._no
        result["ok"] = True
        result["path"] = "mock" if hit else "none"
        result["summary"] = ("完成。已把快递卡直投给 atomicbrain，桌面"
                             + ("已出现卡片。" if hit else "没认出卡片。"))
        return result

    # ④ 回桌面 → 息屏 off_sec 秒
    r.step(f"回桌面后息屏 {off_sec} 秒")
    dev.key(KEY_HOME)
    time.sleep(0.5)
    dev.stayon(False)
    time.sleep(0.3)
    dev.key(223)                    # KEYCODE_SLEEP，比 POWER 更确定
    if not _wait_screen_on(dev, False, timeout=1.5):
        r.log("警告：息屏后屏幕仍是亮的")
    for remain in range(off_sec, 0, -1):
        r.check()
        if remain % 5 == 0 or remain == 1:
            r.tick(remain)
        time.sleep(1)
    now_hms = dev.shell("date '+%H:%M:%S'").strip()
    r.ok(f"设备时间 {now_hms}")

    # ⑤ 亮屏 → 上滑解锁
    r.step("亮屏并上滑解锁")
    dev.key(KEY_WAKEUP)
    if not _wait_screen_on(dev, True, timeout=3.0):
        r.log("警告：亮屏超时")
    dev.stayon(True)
    time.sleep(2.5)                 # AOD → 锁屏动画，早滑会被吞掉
    _unlock_with_retries(dev, r, unlock_retries=3)
    dev.stayon(True)
    time.sleep(0.8)
    ensure_home_before_confirm(dev, r)
    r.ok("已解锁到桌面")
    result["path"] = "none"

    # ⑥ 先盯插短信这条路出没出卡
    r.step(f"等插短信这条路出卡（{SMS_WATCH_SEC} 秒）")
    hit = None
    if mode == "auto":
        hit = _watch_card(dev, r, SMS_WATCH_SEC)
        if hit:
            result["path"] = "sms"

    # ⑦ 没出卡就 mock 直投兜底（主路）
    if not hit and mode in ("auto", "sms"):
        r.step("插短信没出卡，改走 mock 直投（直投给 atomicbrain DebugService）")
        out = inject_card(dev, r, code=title, sub=head,
                          secondary=secondary, button=button)
        result["dispatch"] = out[:200]
        if not _dispatch_ok(out):
            r.log(f"mock 直投也没被接收：{out[:200]}")
        else:
            r.ok("intent 已投给 atomicbrain DebugService")
            time.sleep(1.0)
            tail = _tacs_seen(dev)
            if tail:
                for line in tail.splitlines()[-2:]:
                    r.log("TACS：" + line.split(": ", 1)[-1][:150])
        hit = _watch_card(dev, r, max(wait_sec, MOCK_WATCH_SEC))
        if hit:
            result["path"] = "mock"

    if hit:
        r.pre_hit = hit
        r.ok(f"命中「{hit.text}」")
        r.shot("快递服务卡片")
    else:
        r.log("两条路都没在窗口内认出卡片。可点重试再跑一次；"
              "若这台机器连 DebugService 都没有（非 Transsion 固件），"
              "这张卡在本机无法触发。")
        r.ok("窗口结束，转由统一确认流程再看一次")

    r.step("确认快递服务卡片是否出现")
    r.confirm()

    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    result["ok"] = True
    how = {"sms": "插短信触发", "mock": "mock 直投触发",
           "none": "两条路都没认出"}[result["path"]]
    result["summary"] = (
        f"完成。已把时间调到 {hour:02d}:{minute:02d}"
        + (f"并写入取件短信（{sender}）" if sms_ok else "")
        + f"，再调到 {off_at:%H:%M} 息屏 {off_sec} 秒后上滑解锁；"
        + f"出卡方式：{how}。")
    return result


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="快递服务卡片（mock 直投 / 插短信）")
    ap.add_argument("--hour", type=int, default=TRIGGER_HOUR)
    ap.add_argument("--minute", type=int, default=TRIGGER_MINUTE)
    ap.add_argument("--gap-min", type=int, default=DEFAULT_GAP_MIN)
    ap.add_argument("--off-sec", type=int, default=DEFAULT_OFF_SEC)
    ap.add_argument("--day-offset", type=int, default=0)
    ap.add_argument("--sender", default=DEFAULT_SENDER)
    ap.add_argument("--body", default=DEFAULT_BODY)
    ap.add_argument("--wait-sec", type=int, default=CHECK_WINDOW_SEC)
    ap.add_argument("--mode", default="auto", choices=("auto", "mock", "sms"))
    ap.add_argument("--code", default="3375")
    ns = ap.parse_args()
    try:
        out = run(emit=_cli_emit, hour=ns.hour, minute=ns.minute,
                  gap_min=ns.gap_min, off_sec=ns.off_sec,
                  day_offset=ns.day_offset, sender=ns.sender,
                  body=ns.body, wait_sec=ns.wait_sec,
                  mode=ns.mode, code=ns.code)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=__import__("sys").stderr)
