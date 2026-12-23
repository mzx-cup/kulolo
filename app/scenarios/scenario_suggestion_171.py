"""17.1 智慧建议，按真实短信失败事件和主题服务下发触发。"""
from pathlib import Path
import re
import shlex
import shutil
import tempfile
import time

import app.devices.apk_share as apk_share
import app.devices.brain_packages as brain_packages
from app.scenarios.scenario_app_suggest import _adb

from app.devices.phone_ctl import Device, UiError, KEY_HOME, KEY_WAKEUP
from app.scenarios.scenario_birthday import (Runner, _prepare, _fast_unlock, _wait_screen_on,
                               device_date, set_system_datetime, ensure_home_before_confirm)
from app.scenarios.scenario_life_card import prepare_test_cloud

SMS_ID = "unsent_sms_171"
THEME_ID = "theme_recommend_171"
IDS = (SMS_ID, THEME_ID)
NUMBER = "00000000000"  # 11 位无效测试号码，仅在确认蜂窝无线电关闭后使用
THEME = "com.transsion.theme"
THEME_APK = Path(r"\\10.207.190.10\sw_log\系统测试Log\hao.chen14\原子化资源\TranssionTheme.apk")
DEBUG_HELP = "主题 Debug 打开失败，请联系吕晓燕添加本机 IMEI，开通调试权限。"


def has_sim(states):
    return any(s.strip().upper() in {"READY", "LOADED", "IMSI", "PIN_REQUIRED",
                                    "PUK_REQUIRED", "NETWORK_LOCKED"}
               for s in states.split(","))


def check_device(dev):
    if not re.search(r"(?:^|[^0-9])17\.1(?:\.|$)", dev.shell("getprop ro.tranos.version").strip()):
        raise UiError("此卡仅支持 17.1 系统")
    if not has_sim(dev.shell("getprop gsm.sim.state")):
        raise UiError("未检测到 SIM 卡，请插卡后重试")


def _radio_off(dev):
    if dev.shell("cmd connectivity airplane-mode").strip() != "enabled":
        return False
    states = re.findall(r"mVoiceRegState=(\d+)", dev.shell(
        "dumpsys telephony.registry | grep mServiceState"))
    return bool(states) and all(s == "3" for s in states)


def _sms_values(phone, body):
    number = re.sub(r"[ ()-]", "", phone.strip()) if phone.strip() else NUMBER
    if not re.fullmatch(r"\+?[0-9]{5,15}", number):
        raise UiError("手机号请填写 5 至 15 位数字，可带国家区号 +，或留空使用默认号码")
    if any(c in body for c in "\0\r\n"):
        raise UiError("发送内容请使用单行文本")
    return number, body if body.strip() else f"Test171{time.time_ns() % 1000000}"


def _sms(dev, r, phone="", body=""):
    number, token = _sms_values(phone, body)
    def correct_number(nodes):
        title = dev.find(nodes=nodes, rid="conversation_title").text
        return re.sub(r"[ ()-]", "", title) == number

    def failures(nodes):
        return sum(1 for n in nodes if n.short_id == "message_content" and token in n.desc
                   and re.search("发送失败|failed|not sent|فشل|تعذر", n.desc, re.I))

    r.step("开启飞行模式，验证测试短信发送失败")
    mode = dev.shell("cmd connectivity airplane-mode").strip()
    if mode not in ("enabled", "disabled"):
        raise UiError("无法核对飞行模式，已停止短信测试")
    try:
        if mode == "disabled":
            dev.shell("cmd connectivity airplane-mode enable")
        launch = (f"am start -W -a android.intent.action.SENDTO -d smsto:{number} "
                  "-p com.transsion.smartmessage")
        dev.shell(launch)
        nodes = dev.wait_nodes(rid="compose_message_text", settle=0.6)
        if not correct_number(nodes):
            raise UiError("无法核对收件号码，请使用未保存为联系人的测试号码")
        field = dev.find(nodes=nodes, rid="compose_message_text")
        if field.text != token:
            if field.text and field.text != field.attrs.get("hint"):
                raise UiError("该号码已有其他短信草稿，已保留草稿并停止，请更换测试号码或处理草稿")
            dev.key(KEY_HOME)
            dev.shell(f"{launch} --es sms_body {shlex.quote(token)}")
        nodes = dev.wait_nodes(rid="send_message_ibtn", timeout=8, settle=0.6)
        if (not correct_number(nodes)
                or dev.find(nodes=nodes, rid="compose_message_text").text != token):
            raise UiError("测试号码或测试正文不匹配，已取消发送")
        r.check()
        if not _radio_off(dev) or "com.transsion.smartmessage/" not in dev.focus():
            raise UiError("未确认蜂窝无线电关闭或短信页已切换，已取消发送")
        before = failures(nodes)
        dev.tap_node(dev.find(nodes=nodes, rid="send_message_ibtn"))
        for _ in range(5):
            r.check()
            if failures(dev.dump()) > before:
                dev.key(KEY_HOME)
                r.ok("本次短信发送失败已确认，返回桌面")
                return
        raise UiError("未检测到本次短信的发送失败标记")
    finally:
        if mode == "disabled":
            # 即使用户中途停止，也要能恢复原网络状态。
            dev.shell_timeout("cmd connectivity airplane-mode disable")
            if (dev.shell_timeout("cmd connectivity airplane-mode") or "").strip() != "disabled":
                raise UiError("飞行模式未能自动关闭，请检查手机网络")


def _mine(dev, w, h):
    dev.shell(f"am force-stop {THEME}")
    dev.shell(f"monkey -p {THEME} -c android.intent.category.LAUNCHER 1")
    dev.tap_node(dev.wait_node(rid="mine_entry", timeout=10))
    dev.wait_node(rid="mine_download_label", timeout=8)
    dev.swipe(w // 2, h * 4 // 5, w // 2, h // 6)
    time.sleep(0.6)
    return dev.dump()


def _open_panel(dev, r, w, h):
    nodes = _mine(dev, w, h)
    panel = dev.find_opt(nodes=nodes, text="Debug Panel")
    if not panel:
        settings = next((n for n in nodes if n.desc in ("设置", "Settings", "الإعدادات")), None)
        if not settings:
            raise UiError(DEBUG_HELP)
        dev.tap_node(settings)
        version = next((n for n in dev.wait_nodes(rid="lil_subtitle", settle=0.6)
                        if n.short_id == "lil_subtitle" and re.match(r"\d+\.\d+", n.text)), None)
        if not version:
            raise UiError(DEBUG_HELP)
        for _ in range(7):
            r.check()
            dev.tap(*version.center)
        field = dev.wait_node(cls="EditText", timeout=5)
        if THEME not in dev.focus():
            raise UiError(DEBUG_HELP)
        dev.tap_node(field)
        dev.shell("input text xtheme_debug")
        dev.tap_node(dev.wait_node(rid="btn_positive"))
        time.sleep(1)
        panel = dev.find(nodes=_mine(dev, w, h), text="Debug Panel")
    dev.tap_node(panel)
    return dev.wait_nodes(rid="rv_debug_panel", settle=0.6)


def _ensure_theme_provider(dev, r):
    def available():
        return "com.transsion.theme.smartsuggestion" in dev.shell(
            f"dumpsys package {THEME} | grep -F com.transsion.theme.smartsuggestion")

    if available():
        return
    r.step("安装带智慧建议推荐接口的主题测试包")
    with tempfile.TemporaryDirectory(prefix="theme-") as tmp:
        local = Path(tmp) / "TranssionTheme.apk"
        try:
            shutil.copyfile(THEME_APK, local)
        except OSError as exc:
            raise UiError(f"主题缺少推荐接口，请检查共享安装包 {THEME_APK}：{exc}") from exc
        if apk_share.package_of(local) != THEME:
            raise UiError("共享目录中的主题 APK 包名不匹配")
        r.check()
        rc, out = _adb(dev, "install", "-r", str(local))
        if rc or not available():
            raise UiError(f"安装后未检测到主题推荐接口：{out[:300]}")
    r.ok("主题推荐接口已就绪")


def _test_theme(dev, r):
    w, h = _prepare(dev, r)
    if not dev.shell(f"pm path {THEME}").startswith("package:"):
        raise UiError("请先安装文档中的 TranssionTheme.apk")
    r.step("核对主题 Debug Panel 的服务端环境")
    try:
        nodes = _open_panel(dev, r, w, h)
    except UiError as exc:
        raise UiError(DEBUG_HELP) from exc
    for _ in range(3):
        row = dev.find(nodes=nodes, rid="os_switch_item")
        switch = next((n for n in nodes if n.attrs.get("checkable") == "true"
                       and row.bounds[1] <= n.center[1] < row.bounds[3]), None)
        if switch is None:
            raise UiError("无法定位主题环境切换开关")
        if switch.attrs.get("checked") != "true":
            dev.tap_node(switch)
        elif dev.find(nodes=nodes, rid="text1").text.lower() in ("测试", "test"):
            r.ok("已确认主题测试环境")
            return
        else:
            dev.tap_node(dev.find(nodes=nodes, rid="spinner_env"))
            option = next((n for n in dev.dump() if n.text.lower() in ("测试", "test")), None)
            if not option:
                raise UiError("主题服务端未提供测试选项")
            dev.tap_node(option)
        time.sleep(1)
        nodes = dev.dump()
        if not dev.find_opt(nodes=nodes, rid="rv_debug_panel"):
            nodes = _open_panel(dev, r, w, h)
    raise UiError("主题测试环境未生效")


def _theme(dev, r):
    day = device_date(dev)
    r.theme_full = False
    set_system_datetime(dev, r, day, 10, 33)
    r.step("息屏后解锁，检查 ThemeIntent 下发")
    # 拨回相同日期重跑时，按时间筛选可能读到上一轮的结果。
    command = "logcat -d -s TAB.ThemeIntent ThemeIntent TAB.RuleManager | grep -E 'ThemeIntent|ruleId=10115'"
    previous = set(dev.shell(command).splitlines())
    dev.key(223)
    if not _wait_screen_on(dev, False):
        raise UiError("手机未息屏")
    time.sleep(2)
    dev.key(KEY_WAKEUP)
    if not _wait_screen_on(dev, True):
        raise UiError("手机未亮屏")
    _fast_unlock(dev, r)
    for _ in range(15):
        r.check()
        logs = "\n".join(line for line in dev.shell(command).splitlines() if line not in previous)
        if re.search(r"not match:sb=(?:\d+,)*22,?\s+ruleId=10115\b", logs):
            r.theme_full = True
            r.log("主题推荐今日已满，先查找智慧建议里已有的主题卡")
            break
        if "sendIntent: theme provider status=" in logs:
            r.log("ThemeIntent 已请求主题数据")
            break
        time.sleep(1)
    else:
        r.log("未读到 ThemeIntent，请核对文档中的 AtomicBrain 测试包，继续检查桌面实卡")
    r.ok("已亮屏解锁")


class Suggestion:
    def __init__(self, sid):
        self.sid = sid

    def run(self, dev=None, emit=None, *, control=None, confirm_fn=None, ask_fn=None,
            sms_phone="", sms_body=""):
        dev = dev or Device()
        check_device(dev)
        r = Runner(dev, emit, control, confirm_fn, ask_fn)
        if self.sid == THEME_ID:
            _ensure_theme_provider(dev, r)
            brain_packages.ensure_installed(dev, r, "theme")
            _test_theme(dev, r)
        prepare_test_cloud(dev, r, refresh=True)
        if self.sid == THEME_ID:
            _theme(dev, r)
        else:
            _sms(dev, r, sms_phone, sms_body)
        ensure_home_before_confirm(dev, r)
        return {"ok": r.confirm()}
