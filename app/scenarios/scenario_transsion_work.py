"""传神工作卡，正式环境规则 10013。"""
import datetime as dt
import re
import time
from pathlib import Path

import app.cards.card_probe as card_probe
import app.devices.fast_clock as fast_clock
import app.scenarios.scenario_life_card as life
from app.devices.phone_ctl import Device, KEY_HOME, UiError
from app.scenarios.scenario_cross_region import _tacs_definition_present
from app.scenarios.scenario_birthday import Runner, _prepare, set_system_datetime

PACKAGE = "com.ss.android.lark.transsion"
APK = Path(r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\apk\Transsioner.apk")
INTENT = "transsion.intent.aitips.AITIPS_TRANSSION"
KEYWORDS = ("Transsioner日历", "传神", "Transsioner")
SLOTS = ((9, 50), (13, 30))
REQUIRED_MS = 5 * 60 * 1000


def usage_ms(dev):
    """取 Android 用户 0 的前台毫秒数。统计周期相互重叠，不能累加。"""
    stats = dev.shell(
        "date +%s; dumpsys usagestats -c | grep -E "
        f"'^user=|In-memory .* stats|^  beginTime=|package={re.escape(PACKAGE)} totalTimeUsed='")
    stamp, _, body = stats.partition("\n")
    if not stamp.strip().isdigit():
        raise UiError("未读到设备时间，无法核对传神使用时长")
    now = int(stamp) * 1000
    values = []
    active = eligible = False
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("user="):
            active = line == "user=0"
            eligible = False
        elif active and line.startswith("In-memory "):
            eligible = False
        elif active and (start := re.match(r"beginTime=(\d+)", line)):
            eligible = now - 7 * 86400000 <= int(start[1]) <= now + 1000
            if eligible:
                values.append(0)
        elif active and eligible and line.startswith(f"package={PACKAGE} "):
            duration = re.search(r"\btotalTimeUsed=(\d+)\b", line)
            if not duration:
                raise UiError("无法解析传神前台时长，已停止自动挂机")
            values.append(int(duration[1]))
    if not values:
        raise UiError("未读到有效的 Android 使用统计，已停止自动挂机")
    return max(values)


def next_slot(now, hour, minute):
    if (hour, minute) not in SLOTS:
        raise UiError("请选择 09:50 或 13:30")
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now + dt.timedelta(seconds=15):
        target += dt.timedelta(days=1)
    while target.weekday() >= 5:
        target += dt.timedelta(days=1)
    return target


def foreground(dev, r):
    r.step("检查传神前台累计使用时长")
    if dev.focus().startswith(PACKAGE + "/"):
        dev.key(KEY_HOME)
        time.sleep(1)
    used = usage_ms(dev)
    r.log(f"传神已使用 {used // 60000} 分 {used // 1000 % 60} 秒")
    if used >= REQUIRED_MS:
        r.ok("前台使用已满 5 分钟，跳过挂机")
        return
    seconds = (REQUIRED_MS - used + 999) // 1000
    r.step(f"打开传神，仅补足剩余 {seconds} 秒")
    dev.shell(f"monkey -p {PACKAGE} -c android.intent.category.LAUNCHER 1")
    dev.wait_focus(PACKAGE)
    deadline = time.monotonic() + seconds
    while True:
        r.check()
        # 登录页切换到主界面时焦点可能短暂为空。
        dev.wait_focus(PACKAGE + "/", timeout=3)
        if not dev.screen_on():
            raise UiError("传神已离开前台或屏幕已关闭，请保持前台后重新运行")
        left = deadline - time.monotonic()
        if left <= 0:
            break
        r.tick(int(left) + 1)
        time.sleep(min(1, left))
    dev.key(KEY_HOME)
    time.sleep(1)


def run(dev=None, emit=None, *, slot="09:50", control=None,
        confirm_fn=None, ask_fn=None, reset_watchdog=None):
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    if slot not in ("09:50", "13:30"):
        raise UiError("请选择 09:50 或 13:30")
    hour, minute = map(int, slot.split(":"))
    if not dev.shell("getprop persist.sys.locale").strip().startswith("zh"):
        raise UiError("请先将手机切换为简体中文")
    rotation = dev.shell("settings get system accelerometer_rotation").strip()
    orientation = dev.shell("settings get system user_rotation").strip()
    try:
        _prepare(dev, r)
        if not life._pkg_installed(dev, PACKAGE):
            life._install_from_share(dev, r, PACKAGE, APK)
        life.prepare_prod_cloud(dev, r)
        if not life.ensure_mock_country(dev, r, "CN"):
            raise UiError("工作卡需要中国地区，请检查模拟器国家码")
        # 展示服务也会缓存国家码，仅重启规则引擎时仍沿用旧地区。
        if dev.shell("getprop persist.tr_oobe.country").strip() != "CN":
            dev.shell("am force-stop com.transsion.atomiccore")
        if _tacs_definition_present(dev, INTENT) is False:
            life.prepare_prod_cloud(dev, r, refresh=True)
            if _tacs_definition_present(dev, INTENT) is False:
                raise UiError("正式环境缺少传神工作卡定义，请核对中国地区配置")
        foreground(dev, r)
        return trigger(dev, r, hour, minute, reset_watchdog=reset_watchdog)
    finally:
        dev.stayon(False)
        if orientation in ("0", "1", "2", "3"):
            dev.shell(f"settings put system user_rotation {orientation}")
        if rotation in ("0", "1"):
            dev.shell(f"settings put system accelerometer_rotation {rotation}")


def trigger(dev, r, hour, minute, *, reset_watchdog=None):
    now = dt.datetime.strptime(dev.shell("date '+%F %T'").strip(), "%Y-%m-%d %H:%M:%S")
    target = next_slot(now, hour, minute)
    while True:
        r.check()
        reason = _try_slot(dev, r, target)
        if reason is None:
            return {"ok": True, "steps": r._no, "summary": f"{target:%Y-%m-%d %H:%M} 已识别传神工作卡"}
        r.check()
        # 从上一次目标日推进，避免手机校时后反复尝试同一日期。
        following = next_slot(target, hour, minute)
        r.log(f"{target:%Y-%m-%d} {reason}，顺延到 {following:%Y-%m-%d %H:%M}，不重复挂机")
        target = following
        if reset_watchdog:
            reset_watchdog()


def _rescan_work_card(dev, r):
    """重新绑定当前时段的卡，不重发事件、不清桌面数据。"""
    r.check()
    r.step("首次未找到传神日历，刷新桌面后复查当前时段")
    dev.restart_launcher()
    for _ in range(4):
        r.check()
        time.sleep(1)
    r.check()
    # “探索更多”和空屏可能交替出现，重复出现同一文案不能判定已翻完。
    return card_probe.find_card_fast(dev, KEYWORDS, log=r.log, flips=8,
                                     stop_on_repeat=False)


def _try_slot(dev, r, target):
    """成功返回 None，需要换工作日时返回原因，其他错误直接报告。"""
    r.step(f"调整到工作日 {target:%Y-%m-%d %H:%M} 并发送 AppSuggestEvent")
    # 避免默认跨天脉冲改变同一天的频控记录。
    # 10013 订阅 TimeSlotEvent，直接设到整分可能错过系统闹钟。
    before = target - dt.timedelta(seconds=15)
    if not fast_clock.set_datetime(dev, before.date(), before.hour, before.minute,
                                   second=before.second, pulse=False):
        set_system_datetime(dev, r, before.date(), before.hour, before.minute, before.second)
    # 跨时段后让桌面释放过期的小部件，避免沿用上一张的过期时间。中途不清数据。
    dev.restart_launcher()
    for _ in range(65):
        r.check()
        if dev.shell("date '+%F %H:%M'").strip() == target.strftime("%Y-%m-%d %H:%M"):
            break
        time.sleep(1)
    else:
        raise UiError("手机未进入工作卡时段，请检查系统时间")
    # 10013 由系统定时触发。推荐事件投递失败也要检查已经显示的卡片。
    try:
        reply = life._dispatch(dev, "AppSuggestEvent", {"app_list": [PACKAGE]},
                               foreground_demo_host=True)
    except UiError as exc:
        r.check()
        reply = f"Error: {exc}"
    if not life._dispatch_ok(reply):
        r.log(f"推荐事件未送达，继续检查定时工作卡：{reply[:180]}")
    r.step("检查桌面智慧建议工作卡")
    hit = card_probe.find_card_fast(dev, KEYWORDS, log=r.log, flips=8)
    if not hit:
        # 调整时间和重启桌面会冲掉调时前的 logcat 标记。只看目标分钟的最后一次判定。
        logs = dev.shell("logcat -d -v threadtime -s TAB.RuleManager:I | grep 'ruleId=10013' | tail -30")
        verdict = next((line for line in reversed(logs.splitlines())
                        if line.startswith(target.strftime("%m-%d %H:%M:"))
                        and ("not match:sb=" in line or "sendIntent ruleId=" in line)), "")
        blocked = re.search(r"not match:sb=([0-9,]+)", verdict)
        if blocked:
            last = blocked[1].rstrip(",").split(",")[-1]
            if last == "22":
                return "工作卡额度已满"
            if last in ("14", "16"):
                return "不符合工作日或节假日条件"
        sent = "sendIntent ruleId=10013" in verdict
        if sent or not verdict:
            hit = _rescan_work_card(dev, r)
        if not hit:
            if sent:
                r.check()
                if not card_probe.find_widget(dev.dump()):
                    raise UiError("桌面首页未找到智慧建议小部件，请检查桌面布局")
                if _tacs_definition_present(dev, INTENT) is False:
                    raise UiError("展示服务缺少传神工作卡定义，请检查正式环境和地区配置")
                return "工作卡已下发，刷新桌面后仍未显示传神日历"
            if not life._dispatch_ok(reply):
                raise UiError(f"桌面未发现工作卡，推荐事件投递失败：{reply[:180]}")
            raise UiError("桌面未发现工作卡，请检查节假日、当日次数和传神使用时长")
    r.pre_hit = hit
    if not r.confirm():
        raise UiError("工作卡未确认")
    return None

