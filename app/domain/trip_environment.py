"""出行卡固定使用正式云环境。"""
import re

from app.devices.phone_ctl import UiError


PRODUCTION_URL = "https://os-atomic.transsion-os.com"
TEST_URL = "https://test-os-atomic.transsion-os.com"


def cloud_environment_type(dev):
    env = dev.shell("content call --uri content://com.transsion.atomic.client.channel.provider --method getCloudEnv")
    match = re.search(r"\bcloud_environment_type\s*=\s*(\d+)\b", env if isinstance(env, str) else "")
    return int(match[1]) if match else None


def uses_test_cloud(dev):
    return cloud_environment_type(dev) == 1


def is_trip_scenario(scenario_id):
    return (scenario_id.startswith(("train_", "flight_"))
            or scenario_id in ("airport_security", "baggage_carousel", "transfer_ride"))


def preserves_sms_frequency(scenario_id, params):
    # transfer_ride 也接了短信+测试 PUSH：一旦据此重试，会重复写短信、重复消耗
    # 行程频控，所以同样按「保留频控、不自动重试」处理。
    return ((scenario_id.startswith("train_")
             or scenario_id in ("flight_reminder", "airport_security", "baggage_carousel", "transfer_ride"))
            and params.get("mode", "sms" if scenario_id == "flight_reminder" else "real") != "mock")


def ensure_prod_cloud(dev, r):
    """切换并确认手机处于正式云环境（出行场景统一要求正式环境）。

    复用生活卡那套 CloudActivity 切换 + getCloudEnv 校验流程；运行时导入
    避免 scenario_life_card -> trip_environment -> scenario_life_card 的循环。
    """
    from app.scenarios.scenario_life_card import prepare_prod_cloud
    prepare_prod_cloud(dev, r, refresh_on_switch=False)


def require_device_network(dev, r, *, test_cloud=False):
    """检查手机网络及目标云域名解析，默认按正式环境校验。"""
    r.step("检查手机联网与当前云服务域名解析")
    connectivity = dev.shell("dumpsys connectivity | grep 'Active default network:'") or ""
    if not re.search(r"Active default network:\s*\d+", connectivity):
        raise UiError("手机没有可用默认网络，原子感知无法查询出行业务。请连接可上网的 Wi-Fi 或移动网络。")
    test_cloud = False if test_cloud is None else test_cloud
    host = (TEST_URL if test_cloud else PRODUCTION_URL).split("://", 1)[1]
    dns = dev.shell(f"ping -c 1 -W 2 {host}") or ""
    if not re.search(r"PING\s+\S+\s+\(", dns):
        raise UiError(f"手机无法解析云服务域名 {host}，请检查手机网络或 DNS。")
    r.ok("手机已有默认网络，当前云服务域名可解析")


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
