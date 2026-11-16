r"""快递服务卡片：插一条取件码短信，唤起桌面智慧建议的「快递提醒」卡片。

先说结论：**这条路在当前固件上不稳定，多数时候出不了卡，不是参数问题**
------------------------------------------------------------------------
真机（Infinix X6765 / Android 17 / SDK 37 / X6765-17.0.0.04 系）反复实测，
短信侧链路完全正常、卡片却几乎不出。逐层抓 logcat 定位到两条断点：

1. ``SmsExtractEvent`` 发出来了，但**没有 handler 消费它**。

   插库后 ``taps_p_SmsDataPercept`` → ``PerceptManager.dispatchData`` →
   ``SmsRegexExtractManager`` 一路正常，能打出::

       SMS percept extract complete id=N scene=express ruleId=remote_pickup_code_en_1
       SmsExtractEvent sent id=N eventType=pickup_code ...

   到 ``BrainEventManager: onBusEvent:{"eventName":"SmsExtractEvent"...}``
   就结束了。全缓冲统计 ``TAB.*Intent`` 类名，只有
   ``IntentClickTimeByIntent`` / ``TodayTodoScheduleIntent`` / ``SportsIntent``
   / ``AIFunctionIntent`` / ``KnowledgeAuthorizationIntent`` /
   ``HolidayWishIntent`` / ``ClockControlIntent`` /
   ``BuddyFestivalCelebrationIntent``，**没有处理 SmsExtract 的 handler**。
   规则 ``ruleId=10041``（``atomic_switch_item_aitips_express_pickup``）在
   18:00 tick 时确实 ``isRuleMatch AND match``，但匹配完就断了。

2. 云端下发的 widget 服务表里**根本没有快递卡的渲染服务**（最硬的证据）。

   ``TACS-DownloadManager: updateWidgetServiceFromCloud ... newList.size=53``
   下发 53 条，但 ``loadWidgetServiceInfo: widgetServiceInfoMapDb=`` 里只有
   8 个 intentId，全是天气/应用类，**没有
   ``transsion.intent.aitips.AITIPS_Express_Pickup``**：

       AITIPS_TODAY_WEATHER / AITIPS_UNUSUAL_WEATHER / AITIPS_TOMORROW_WEATHER
       AITIPS_COUNTRY_APPS / AITIPS_TRANSSION / AITIPS_DIANPING
       com.transsion.atomic.demo.news.SUGGESTION / com.transsion.atomic.demo.test.INTENT

   没有 TPK 服务来渲染这张卡，``TACS-DynamicManager available BuddyInfo``
   里就永远不会有它，桌面小部件也就只剩「智慧建议」空壳。

对照组说明链路本身没问题：``transsion.intent.buddy.COLLECT_02`` 能完整走
``sendAtomicCard`` → ``IntentDispatcher.dataToBrain`` →
``TACS-ExternalProvider.receiveIntentList`` → ``handleCreateOrUpdateIntent``
→ ``dispatchServices`` → ``TACS-DynamicManager available BuddyInfo``。
所以**只要云端给快递卡配了 TPK 服务，这套代码立刻就能用**；现在缺的是那一环。

历史上有 4 次（11-14 / 11-15×2 / 11-18）真的出过卡，当时的截图与抠图都存在
（见 ``web-src/public/cards/courier_parcel_zh.png``）。那几次的日志没留到
``sendAtomicCard`` 那一层，无法判断是走了别的通道、还是那版云端配置里还带着
Express 服务（当前 ``newVersion=20261112174451``）。**所以这个模块按「尽力
尝试 + 如实报告」设计：流程照跑，出不出卡以桌面实测为准，不假装成功。**

另一条容易踩的坑：感知器有 **600 秒新鲜度窗口**
--------------------------------------------------
设备时间是 T，插的短信 ``date`` 距 T 超过 10 分钟就会被判 stale::

    syncNewSms: freshness filter skipped=1 windowMs=600000 candidates=1
    syncNewSms: done ... dispatched=0 staleSkipped=1

而且它仍会更新 ``lastSmsId`` / ``lastSmsDate``，把后续同日期短信一起堵死。
本模块的流程是「先把时间调到 17:16，再在当时插短信」，``date`` 与设备时间
一致，不触发这个窗口；但**手动复现时别在 18:00 才去补一条 17:16 的短信**。

不用 root，也不用装任何 App：用 `content insert` 往短信 provider 的收件箱写
一行即可让 ``com.transsion.atomicbrain`` 看到它。

完整流程（用户口径，m00524 / m00781）::

    改时间到 17:16 → 发短信 → 改时间到 17:58 → 息屏两分钟 → 上滑解锁 → 出卡

四个必要条件，缺一个都不出卡（全部是实测踩出来的坑）
----------------------------------------------------
1. ``appops set com.android.shell WRITE_SMS allow``

   权限表里 `WRITE_SMS: granted=true` **不代表**能用。appops 默认是
   reject，此时 insert 返回 0、没有任何输出，但**一行都不落库**（静默失败）。
   这个 allow 是持久化的，但机器被重刷/换机就回到默认，所以每轮都设一遍。

2. ``--bind 'restricted:i:0'``

   provider 会把 shell 插入的行强制标成 ``restricted=1``（只有默认短信 App
   能读）。atomicbrain 的感知器读不到 restricted 行，日志里就是
   ``hits=0 ... no row matched``，卡片永远不出。显式绑 0 才能让它变成
   ``restricted=0``。``creator`` 列绑了没用 —— provider 一律改写成
   ``com.android.shell``。

3. 正文里不能出现**未转义**的半角冒号

   ``--bind`` 是 ``列名:类型:值`` 三段式，值里一个裸冒号就会让整条解析失败
   （``[ERROR] Binding not well formed``，后面还跟着打印 usage）。这里统一
   交给 ``_shq()`` 转义成 ``\:``，全角标点（，。：【】）不受影响，不用管。

4. 重复触发要换到**下一天**

   感知器按 ``date`` 增量扫（``query=date>lastSmsDate``）。同一天再插一条
   同样时刻的短信，它的 date 不比上次新，直接 ``hits=0`` 跳过。
   用户反馈（m00716）也是这个结论。所以这天已经插过就自动顺延一天。

5. 短信新鲜度（600 秒）

   见上文「感知器有 600 秒新鲜度窗口」。流程里刻意保持「先把设备时间调到
   ``hour:minute``，紧接着就插」这个顺序，就是为了让 ``date`` 落在窗口内。

卡片文案（真机 uiautomator dump 实测，1080x2364）
------------------------------------------------
``快递提醒`` / ``3375`` / ``取件码`` / ``查看详情``，卡片本体约 486x486，
落在 (613,259)-(964,608)，即屏宽 57%~89%、屏高 11%~23% 那块。

正文用英文验证码文案是**故意**的：OEM 那张卡的抽取逻辑认的是
``code is <数字>`` / ``pickup code`` 这类模式，把验证码渲染成了「取件码」。
换成中文正文（「取件码 8842」）反而不出卡 —— 实测 11-16 / 11-17 两天都没出。
"""
from __future__ import annotations

import datetime as dt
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

# 发短信的时刻 / 息屏时刻（用户口径：17:16 写短信，17:58 息屏两分钟）
TRIGGER_HOUR, TRIGGER_MINUTE = 17, 16
OFF_HOUR, OFF_MINUTE = 17, 58
# 两者相差 42 分钟；息屏等待 120 秒 = 两分钟
DEFAULT_GAP_MIN = 42
DEFAULT_OFF_SEC = 120

# 实测能稳定出卡的短信正文。OEM 从里面抽出 3375 渲染成「取件码」。
DEFAULT_BODY = ("(Kilimall) Your verification code is 3375 "
                "(valid for 15 minutes). Do not share this code.")
DEFAULT_SENDER = "+8619923975071"

# 桌面「智慧建议」里认这张卡用的文案。main.py 的场景注册表直接引用这里，
# 保证「场景引擎的自动识别」和「本模块重试前先看一眼」认的是同一批关键词。
#
#   中文：快递提醒 / 取件码 / 查看详情   （1080x2364 真机 dump 实测）
#   英文：Parcel / Pickup code          （切到 en-US 后实测）
#   阿语：待补 —— 还没在 ar-SA 下跑过这张卡，先放几个高置信度的词，
#         跑出来之后再按实测文案校准（见 README「快递服务」一节）。
CARD_KEYWORDS = (
    "快递提醒", "取件码", "快递",
    "Parcel", "Pickup code", "Pickup", "Delivery",
    "الطرود", "رمز الاستلام", "تسليم",
)

# 出卡后实时盯多久（秒）：窗口内一出现就收工
CHECK_WINDOW_SEC = 25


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


# ── 前置条件 ─────────────────────────────────────────────────────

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
    的机型（如 TECNO CM5）日志里只有 ``BillDataPercept``，完全没有短信这条链路，
    插进去的短信不会被感知，卡片一定不出。判据：logcat 里能看到 SmsDataPercept
    这个 tag 就认为有（哪怕当前没有新短信，它也会周期性地打 caught-up 行）。
    """
    out = _run(dev, "logcat -d -t 4000 | grep SmsDataPercept | grep -v adbd | wc -l")
    try:
        return int(out.strip().splitlines()[-1].strip()) > 0
    except (ValueError, IndexError):
        return False


# ── 短信库读写 ───────────────────────────────────────────────────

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

    这是「卡片为什么不出」最直接的证据：``hits=1 dispatched`` = 认到了；
    ``hits=0 ... no row matched`` = 库里这行对它不可见（多半是 restricted）。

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
        r.ok("短信感知器已认领这条短信")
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
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    hour = TRIGGER_HOUR if hour is None else int(hour)
    minute = TRIGGER_MINUTE if minute is None else int(minute)
    gap_min = max(1, int(gap_min))
    off_sec = max(10, int(off_sec))
    wait_sec = max(5, int(wait_sec))

    result = {"sender": sender, "hour": hour, "minute": minute,
              "gap_min": gap_min, "off_sec": off_sec}

    # ① 权限：appops 才是真正生效的那道闸，必须在插之前设好
    ensure_write_sms(dev, r)

    # ② 能力探测：老平台上没有 restricted 列，写了会直接抛 NPE
    restricted = _restricted_ok(dev)
    if restricted:
        r.log("provider 支持 restricted 列：插入时会绑 restricted=0"
              "（不绑的话这行会被标成 restricted=1，atomicbrain 读不到，卡片不出）")
    else:
        r.log("警告：这台机器的短信 provider 没有 restricted 列，"
              "插进去的行可能不被 atomicbrain 感知，出卡概率很低")

    # ②b 感知器探测：Android 16 的机型根本没有 SmsDataPercept 这条链路，
    # 短信插得进去、日志也正常，但卡片一定不出 —— 提前说清楚，别让人干等两分钟。
    if not _percept_alive(dev):
        sdk = _run(dev, "getprop ro.build.version.sdk").strip()
        r.log(f"警告：没在 logcat 里看到 SmsDataPercept（当前 SDK {sdk or '?'}）。"
              "这张卡靠 atomicbrain 的短信感知器派发，Android 17（SDK 37）上实测有，"
              "Android 16（SDK 36）的机型完全没有这条链路，插短信不会出卡。")

    if body.strip() != DEFAULT_BODY:
        r.log("提示：正文与实测稳定的模板不同。OEM 那张卡是按 "
              "「code is <数字>」这类模式抽号码的，换文案可能抽不出取件码")

    # ③ 选日期：同一天已经写过了就顺延，否则感知器不会再派发（m00716）
    target = _pick_target_day(dev, r, day_offset, sender)
    result["date"] = str(target)

    # ④ 改时间到 17:16
    set_system_datetime(dev, r, target, hour, minute)
    when = dt.datetime(target.year, target.month, target.day, hour, minute)
    result["sms_at"] = when.strftime("%Y-%m-%d %H:%M")

    # ⑤ 发短信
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

    # ⑥ 改时间到 17:58（= 发短信后 +42 分钟）
    off_at = when + dt.timedelta(minutes=gap_min)
    if off_at.hour != OFF_HOUR or off_at.minute != OFF_MINUTE:
        r.log(f"（本轮息屏时刻是 {off_at:%H:%M}，标准口径是 "
              f"{OFF_HOUR:02d}:{OFF_MINUTE:02d}）")
    set_system_datetime(dev, r, off_at.date(), off_at.hour, off_at.minute)
    result["off_at"] = off_at.strftime("%Y-%m-%d %H:%M")

    # ⑦ 回桌面 → 息屏 off_sec 秒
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

    # ⑧ 亮屏 → 上滑解锁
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

    # ⑨ 实时盯卡：盯到了就把 hit 交给 main.py，_confirm_fn 直接收工
    r.step(f"在桌面智慧建议里实时找卡（{wait_sec} 秒）")
    hit = _watch_card(dev, r, wait_sec)
    if hit:
        r.pre_hit = hit
        r.ok(f"命中「{hit.text}」")
        r.shot("快递服务卡片")
    else:
        r.log(f"{wait_sec} 秒内没在智慧建议里看到卡片。按 logcat 追踪的结论，"
              "当前固件最常见的原因是**云端没给快递卡配 TPK 渲染服务**"
              "（见模块开头的说明），不是流程或参数问题。")
        r.log("其它已排除的可能：①短信正文换成了模板外的文案；"
              "②这条短信的 date 距设备时间超过 10 分钟被新鲜度窗口跳过；"
              "③这台机器没有 SmsDataPercept（Android 16 的部分机型）。")
        r.ok("窗口结束，转由统一确认流程再看一次")

    r.step("确认快递服务卡片是否出现")
    r.confirm()

    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (
        f"完成。已把时间调到 {hour:02d}:{minute:02d} 并写入取件短信（{sender}），"
        f"再调到 {off_at:%H:%M} 息屏 {off_sec} 秒后上滑解锁；"
        + ("桌面已出现「快递提醒」卡片。"
           if hit else "窗口内没认出卡片，详见上方日志。"))
    return result


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="快递服务卡片（插短信触发）")
    ap.add_argument("--hour", type=int, default=TRIGGER_HOUR)
    ap.add_argument("--minute", type=int, default=TRIGGER_MINUTE)
    ap.add_argument("--gap-min", type=int, default=DEFAULT_GAP_MIN)
    ap.add_argument("--off-sec", type=int, default=DEFAULT_OFF_SEC)
    ap.add_argument("--day-offset", type=int, default=0)
    ap.add_argument("--sender", default=DEFAULT_SENDER)
    ap.add_argument("--body", default=DEFAULT_BODY)
    ap.add_argument("--wait-sec", type=int, default=CHECK_WINDOW_SEC)
    ns = ap.parse_args()
    try:
        out = run(emit=_cli_emit, hour=ns.hour, minute=ns.minute,
                  gap_min=ns.gap_min, off_sec=ns.off_sec,
                  day_offset=ns.day_offset, sender=ns.sender,
                  body=ns.body, wait_sec=ns.wait_sec)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=__import__("sys").stderr)
