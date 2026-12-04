"""火车、航班测试统一使用测试环境及感知服务。"""
import time
import re

import card_inject
from phone_ctl import KEY_HOME, UiError


def requires_test_environment(scenario_id):
    return (scenario_id.startswith(("train_", "flight_"))
            or scenario_id in ("airport_security", "baggage_carousel", "transfer_ride"))


def preserves_sms_frequency(scenario_id, params):
    # transfer_ride 也接了短信+测试 PUSH：一旦据此重试，会重复写短信、重复消耗
    # 行程频控，所以同样按「保留频控、不自动重试」处理。
    return ((scenario_id.startswith("train_")
             or scenario_id in ("flight_reminder", "flight_delay", "baggage_carousel", "transfer_ride"))
            and params.get("mode", "sms" if scenario_id == "flight_reminder" else "real") != "mock")


def require_device_network(dev, r):
    """电脑能访问测试接口不等于手机感知服务能访问，写短信前先检查。"""
    r.step("检查手机联网与测试域名解析")
    connectivity = dev.shell("dumpsys connectivity | grep 'Active default network:'") or ""
    if not re.search(r"Active default network:\s*\d+", connectivity):
        raise UiError("手机没有可用默认网络，原子感知无法查询测试服务。"
                      "Wi-Fi 开关打开不代表已联网；请连接可上网的 Wi-Fi/移动网络后重试。"
                      "已停止后续步骤，不清缓存或重置频控。")
    dns = dev.shell("ping -c 1 -W 2 test-os-atomic.transsion-os.com") or ""
    # ICMP 可能被屏蔽，只判断是否已解析出域名对应地址。
    if not re.search(r"PING\s+\S+\s+\(", dns):
        raise UiError("手机无法解析测试服务域名 test-os-atomic.transsion-os.com；"
                      "请检查手机 Wi-Fi、热点或 DNS。电脑接口查询成功不能代替手机联网。")
    r.ok("手机已有默认网络，测试域名可解析（未清缓存或重启服务）")


# 国内出行管线（TrainChinaUtils / TrainChinaCardPublisher / FlightService 国内分支）
# 的总开关。原以为只有出厂 FANS 版 ROM 才会置 1，实测 X6765（root）上
# `setprop persist.sys.fans.support 1` 能直接写进 /data/property/persistent_properties，
# 且 atomicbrain 的 IS_FANS_ROM 是运行时读属性、不重启进程也立刻生效。
FANS_PROP = "persist.sys.fans.support"


def _get_prop(dev, name):
    try:
        return (dev.shell(f"getprop {name}") or "").strip()
    except Exception:  # noqa: BLE001 —— 读不到就当空，交给调用方决定
        return ""


def fans_prop(dev):
    """读国内出行管线总开关（读不到返回空串）。"""
    return _get_prop(dev, FANS_PROP)


def is_fans_rom(dev):
    return fans_prop(dev) == "1"


def _is_root(dev):
    try:
        return (dev.shell("id") or "").strip().startswith("uid=0(")
    except Exception:  # noqa: BLE001
        return False


def ensure_fans_pipeline(dev, r=None):
    """确保国内出行管线已开；root 机自动补写属性，非 root 机给可解释的报错。

    为什么要自动补：火车接驳卡、检票口变更、航班短信、行李转盘这四条真实链路
    全部挂在 `persist.sys.fans.support == "1"` 上，以前一进来就探测、不为 1
    直接抛 UiError，等于把「非 FANS 出厂机」整类设备判死刑。但 root 机其实
    一个 setprop 就能打开（属性是持久的，写一次之后开机也在），所以这里改成
    「先自动补齐，补不上再报错」，报错也不再提 FANS ROM 这种用户改不了的事。

    不重启 atomicbrain：IS_FANS_ROM 是每次判定时现读属性，不是构造期缓存。
    """
    if fans_prop(dev) == "1":
        return True
    if not _is_root(dev):
        raise UiError(
            f"这台设备打不开国内出行管线：{FANS_PROP} 为空，且 adb shell 不是 root，"
            "改不了系统属性。请用 root 版固件/开启 adb root 后重试，"
            "或换一台出厂即带国内管线的 FANS 版测试机。")
    try:
        dev.shell(f"setprop {FANS_PROP} 1")
    except Exception:  # noqa: BLE001 —— 写失败由下面的读回兜底
        pass
    if fans_prop(dev) != "1":
        raise UiError(
            f"写入 {FANS_PROP}=1 失败（setprop 没有生效），国内出行管线仍然是关的，"
            "接驳卡/检票口/航班/行李转盘都不会出卡。请确认设备已 adb root。")
    if r is not None:
        try:
            r.log(f"{FANS_PROP} 原为空（非 FANS 出厂机），已用 root 写入 1，"
                  "国内出行管线当场生效（无需重启原子服务）")
        except Exception:  # noqa: BLE001
            pass
    return True


def ensure_test_environment(dev, r):
    from sms_mock import require_root
    require_root(dev)
    from scenario_birthday import _prepare
    _prepare(dev, r)
    r.step("检查出行卡测试环境与感知服务开关")
    card_inject.ensure_demo_host(dev, r)
    dev.key(224)
    dev.shell("cmd statusbar collapse")
    dev.shell(f"am start -n {card_inject.DEMO_HOST_ACTIVITY}")
    nodes = dev.wait_nodes(rid="rb_test", timeout=12)
    for rid in ("rb_test", "switch_percept_service_flag"):
        r.check()
        node = dev.find(nodes=nodes, rid=rid)
        if node is None:
            raise UiError(f"原子化模拟器缺少 {rid}，请更新测试工具")
        if node.attrs.get("checked") != "true":
            dev.tap_node(node)
            time.sleep(1)
            nodes = dev.dump()
    for rid in ("rb_test", "switch_percept_service_flag"):
        node = dev.find(nodes=nodes, rid=rid)
        if node is None or node.attrs.get("checked") != "true":
            raise UiError("无法开启出行卡测试环境及感知服务，已停止触发")
    # 不重启/初始化原子服务，避免改变内存中的频控与已展示状态。
    dev.key(KEY_HOME)
    for _ in range(3):
        r.check()
        time.sleep(1)
    r.ok("测试环境、感知服务 Flag 已开启；保留服务进程和频控状态")
