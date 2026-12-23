"""跨国 / 跨城智能建议卡片触发场景。

两种触发方式，前端下拉框自选（method 参数）：

A. 定位切换法  method=location
   定位到上海 → 亮屏停 20 分钟 → 定位切到新德里 → 亮屏再停 20 分钟
   → 上滑回桌面，跨国 / 跨城卡片出现。
   定位走 mock provider（不用 root、不用装模拟位置 App）：
       appops set 2000 android:mock_location allow
       cmd location providers add-test-provider gps ...
       cmd location providers set-test-provider-location gps --location LAT,LON
   provider 名必须写 gps：自造名字（如 test_gps）不会被 fused 采纳，
   而卡片引擎 com.transsion.atomicbrain 正是从 fused 取位置。

B. Mock 事件法  method=mock_country / mock_city_1148 / mock_city_1057
   直接发系统广播服务事件：
       am start-foreground-service --user 0 \\
         -a "core.intent.action.DISPATCH_EVENT" \\
         --es "data_type" "LocationEvent" \\
         --es "action_type" "listener" \\
         --es "json_data" '{"country_code":"IN","city_code":""}'
   城市码：留空 = 跨国卡片；1148 = 德里跨城卡片；1057 = 新德里跨城卡片。
"""
from __future__ import annotations

import json
import re
import time

from app.devices.phone_ctl import KEY_HOME, Device, UiError

from app.scenarios.scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    _unlock_with_retries,
    ensure_home_before_confirm,
)
import app.cards.card_inject as card_inject

DISPATCH_ACTION = card_inject.CORE_DISPATCH_ACTION
DATA_TYPE = "LocationEvent"

# TACS 的意图定义表（只读查询）：content://com.transsion.tcs.channel.provider/
# atomicCheckIntentId/<intentId> 返回 Row: 0 result=1（有行）/ result=0（缺行）。
# 缺行时 TACS 日志 handleCreateOrUpdateIntent: filter by intentDefinition 直接丢弃，
# 卡片永远不会出现（X6765 4426913000852154 实测：云端清单 20261202001100 整表替换后
# CROSS_BORDER_DATA_TRAFFIC / _V2 两行都没了，atomiccore 预置清单也没有，pm clear 自愈无效）。
TACS_DEF_CHECK_URI = "content://com.transsion.tcs.channel.provider/atomicCheckIntentId/"
INTENT_CANDIDATES = {
    # country 路径：brain 内置规则 10020 发 V1，云端规则 10114 发 V2 —— 任一在表里就算通过。
    "mock_country": ("transsion.intent.aitips.CROSS_BORDER_DATA_TRAFFIC",
                     "transsion.intent.aitips.CROSS_BORDER_DATA_TRAFFIC_V2"),
    # 城市路径：国家前缀 / 纯城市名两条都可能被用到，任一在表里就算通过。
    "mock_city_1148": ("transsion.intent.aitips.AITIPS_CITY_INTRO",
                       "transsion.intent.aitips.AITIPS_COUNTRY_CITY_INTRO"),
    "mock_city_1057": ("transsion.intent.aitips.AITIPS_CITY_INTRO",
                       "transsion.intent.aitips.AITIPS_COUNTRY_CITY_INTRO"),
}

# DISPATCH_EVENT 的通道：老固件是 TransAtomicBrain 的 .debug.DebugService
# （brain.intent.action），17.00.00.119 起 release 包裁掉了它，实际走
# DemoHost 的 .RuleMockService。二者由 card_inject.resolve_channel 运行时挑。

# 上海人民广场 / 新德里市区
SHANGHAI = (31.230416, 121.473701)
NEW_DELHI = (28.613900, 77.209000)

CITY_CARDS = {
    "mock_country": ("跨国卡片（IN · 城市留空）", ""),
    "mock_city_1148": ("跨城卡片 · 德里（1148）", "1148"),
    "mock_city_1057": ("跨城卡片 · 新德里（1057）", "1057"),
}
METHODS = {
    "location": "定位切换法（上海 20 分钟 → 新德里 20 分钟）",
    "mock_country": CITY_CARDS["mock_country"][0],
    "mock_city_1148": CITY_CARDS["mock_city_1148"][0],
    "mock_city_1057": CITY_CARDS["mock_city_1057"][0],
}

_RE_LOC = re.compile(r"last location=Location\[([\w.-]+) ([-\d.]+),([-\d.]+)")


# ---------------------------------------------------------------- 定位 mock
def _location_enabled(dev: Device) -> bool:
    return "true" in dev.shell("cmd location is-location-enabled").strip().lower()


def _ensure_location_enabled(dev: Device, r: Runner) -> None:
    if _location_enabled(dev):
        return
    r.log("定位服务是关闭的，先打开")
    mode = _location_mode(dev) or "3"
    dev.shell(f"settings put secure location_mode {mode}")
    time.sleep(1.0)
    if not _location_enabled(dev):
        raise UiError(f"无法打开定位服务（settings put secure location_mode {mode} 无效）")


def _last_locations(dev: Device) -> dict[str, tuple[float, float]]:
    out = dev.shell('dumpsys location | grep "last location="')
    return {m.group(1): (float(m.group(2)), float(m.group(3)))
            for m in _RE_LOC.finditer(out)}


def set_mock_location(dev: Device, r: Runner, loc: tuple[float, float],
                      label: str) -> bool:
    """把 gps / fused 位置改到 loc。返回 fused 是否已跟着变（只是提示，不阻断）。"""
    lat, lon = loc
    r.step(f"把手机定位改到{label} {lat},{lon}")
    dev.shell("appops set 2000 android:mock_location allow")
    dev.shell("cmd location providers add-test-provider gps "
              "--supportsAltitude --supportsSpeed --supportsBearing")
    dev.shell(f"cmd location providers set-test-provider-location gps "
              f"--location {lat},{lon} --accuracy 5")
    out = dev.shell("cmd location providers set-test-provider-enabled gps true")
    if "Error" in out or "Exception" in out:
        raise UiError(f"启用 gps 测试 provider 失败：{out.strip()[:300]}")

    seen: dict[str, tuple[float, float]] = {}
    for _ in range(10):
        time.sleep(1.0)
        seen = _last_locations(dev)
        if "gps" in seen:
            break
    gps = seen.get("gps")
    if gps is None:
        raise UiError("定位没有生效：dumpsys location 里没有 gps 的 last location")
    if abs(gps[0] - lat) > 0.001 or abs(gps[1] - lon) > 0.001:
        raise UiError(f"定位没有生效：期望 {lat},{lon}，实际 {gps[0]},{gps[1]}")
    fused = seen.get("fused")
    follow = fused is not None and abs(fused[0] - lat) < 0.05 and abs(fused[1] - lon) < 0.05
    r.ok(f"gps={gps[0]:.6f},{gps[1]:.6f}"
         + (f"｜fused={fused[0]:.6f},{fused[1]:.6f}" if fused else "｜fused 未读到")
         + ("" if follow else "（fused 还没跟上，继续观察）"))
    return follow


def _location_mode(dev: Device) -> str:
    return (dev.shell("settings get secure location_mode") or "").strip()


def clear_mock_location(dev: Device) -> None:
    """收尾：删掉测试 provider，并重开一次定位开关清掉缓存的 mock 坐标。

    本机（X6765 / XOS 17）实测：
      · `cmd location providers set-location-enabled` 这个子命令根本不存在
        （报 Unknown command），之前用它做 toggle 等于什么都没做；
      · 正确的是改 secure setting location_mode（0=全关，3=高精度）；
      · 顺序必须是先 remove-test-provider、再关再开。反过来（先 toggle）
        会让 gps provider 进入「不是 test provider」状态，之后 add 返回
        False、remove 返回 False，最后一条 mock 坐标就永久留在
        dumpsys location 里（last location 一直挂着 28.6139,77.209）。
    """
    dev.shell("cmd location providers remove-test-provider gps")
    dev.shell("cmd location providers set-test-provider-enabled gps false")
    mode = _location_mode(dev)
    if mode:
        dev.shell("settings put secure location_mode 0")
        time.sleep(0.8)
        dev.shell(f"settings put secure location_mode {mode}")
        time.sleep(1.5)


# ---------------------------------------------------------------- 桌面 / 等待
def _sit_on_desktop(dev: Device, r: Runner, seconds: int, label: str) -> None:
    """回桌面、保持亮屏停 seconds 秒。"""
    r.step(f"在桌面亮屏停留 {seconds // 60} 分 {seconds % 60} 秒：{label}")
    dev.stayon(True)
    _unlock_with_retries(dev, r, unlock_retries=2, wake=True)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    deadline = time.time() + seconds
    last_tick = -1
    while True:
        r.check()
        remain = int(deadline - time.time())
        if remain <= 0:
            break
        if remain != last_tick and (remain % 5 == 0 or remain <= 5):
            r.tick(remain)
            last_tick = remain
        time.sleep(1)
    r.ok(label)


def _swipe_up_to_home(dev: Device, r: Runner) -> None:
    """上滑进桌面：回桌面 → 底部上滑 → 再回桌面。"""
    r.step("上滑进入桌面")
    w, h = dev.screen_size()
    dev.key(KEY_HOME)
    time.sleep(0.8)
    dev.swipe(w // 2, int(h * 0.88), w // 2, int(h * 0.42), 260)
    time.sleep(1.2)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    r.ok(f"{w}x{h}")


# ---------------------------------------------------------------- 事件下发
def location_event_json(city_code: str) -> str:
    return json.dumps({"country_code": "IN", "city_code": city_code},
                      separators=(",", ":"))


def dispatch_location_event(dev: Device, data: str) -> str:
    """发 LocationEvent。

    组件和 action 由 ``card_inject.resolve_channel`` 挑（老固件是
    brain.intent.action.DISPATCH_EVENT + atomicbrain 的 .debug.DebugService，
    17.00.00.119 起换成 DemoHost 的 .RuleMockService），**只用 am start-service**：
    DebugService 不调 Service.startForeground()，用 am start-foreground-service
    会在 5 秒后抛 ForegroundServiceDidNotStartInTimeException 并弹「Application
    Error」对话框抢走桌面焦点（实测已复现）。
    """
    tail = (
        f'--es "data_type" "{DATA_TYPE}" '
        '--es "action_type" "listener" '
        f"--es \"json_data\" '{data}'"
    )
    component, action = card_inject.resolve_channel(dev)
    out = dev.shell(f'am start-service --user 0 -n {component} -a "{action}" {tail}')
    dev.log(f"LocationEvent 投递（{component} / {action}）："
            f"{out.strip()[:120]}")
    return out


def _dispatch_ok(out: str) -> bool:
    """这条 mock 投递有没有真的送达。

    判定统一交给 ``card_inject.dispatch_ok``，别让两个模块对「失败」的定义
    各有各的说法。
    """
    return card_inject.dispatch_ok(out)


def _dispatch_with_warm_retry(dev: Device, r: Runner, data: str) -> str:
    """投递 LocationEvent；失败时强制预热 DemoHost 再重发一次。

    先例是 scenario_app_suggest._fire_and_watch：DemoHost 进程还在、但被系统
    冻结在后台时，am start-service 会回
    "Error: app is in background uid UidRecord{... caps=---------}"，
    仅靠 resolve_channel 里非 force 的 warm（pidof 非空就跳过）救不回来，
    必须 am force-stop + am start 把进程拉回前台后重发（card_inject.warm_demo_host
    force=True）。重发后仍失败由调用方按原口径处理。
    """
    out = dispatch_location_event(dev, data)
    if _dispatch_ok(out):
        return out
    r.log("LocationEvent 首次投递失败，先强制重启 DemoHost 拉回前台再重发一次…")
    try:
        card_inject.warm_demo_host(dev, r, force=True)
    except Exception as exc:          # 预热失败也不要吞掉原始投递输出
        r.log(f"重发前预热 DemoHost 失败：{type(exc).__name__}: {exc}")
    out2 = dispatch_location_event(dev, data)
    if _dispatch_ok(out2):
        return out2
    return out2 or out


def _tacs_definition_present(dev: Device, intent_id: str) -> bool | None:
    """TACS 意图定义表里有没有这一行；查询本身失败或无输出时返回 None（未知）。"""
    try:
        out = dev.shell(f'content query --uri "{TACS_DEF_CHECK_URI}{intent_id}"')
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(out, str) or not out:
        return None
    if "result=1" in out:
        return True
    if "result=0" in out:
        return False
    return None


def _ensure_intent_defined(dev: Device, r: Runner, method: str) -> None:
    """确认 TACS 意图定义表里有这张卡要用到的意图，整组缺行时给出明确失败原因。

    以前只会等到超时后报「桌面没有看到卡片」，看不出是被 TACS 的
    filter by intentDefinition 丢弃。这里按 method 查候选意图：
    - 任一存在 → 通过（country 路径两台机器分别走 V1 / V2，未知具体走哪条）；
    - 全部为 result=0 → 明确 UiError（云端清单整表替换删行，pm clear atomiccore
      对预置清单里也没有的意图无效）；
    - 查询无结果/异常（None）→ 记日志跳过，不阻塞。
    """
    ids = INTENT_CANDIDATES.get(method, ())
    if not ids:
        return
    states = {i: _tacs_definition_present(dev, i) for i in ids}
    if any(v is True for v in states.values()):
        return
    if all(v is False for v in states.values()):
        rows = " / ".join(ids)
        r.log(f"TACS 意图定义表缺行：{rows}")
        raise UiError(
            f"TACS 意图定义表里查不到 {rows}（atomicCheckIntentId 全是 result=0）："
            "LocationEvent 已经发出，但 TACS 会按 filter by intentDefinition 直接丢弃该意图，"
            "卡片不会出现。通常是云端意图清单整表替换时删掉了这行"
            "（X6765 实测清单 listVersion=20261202001100 里没有 CROSS_BORDER_DATA_TRAFFIC / _V2），"
            "而本机 atomiccore 的预置清单里也没有它，pm clear com.transsion.atomiccore 重建也补不回来；"
            "需要在云端 intent_definition 里补回该意图，或升级带该定义的系统版本。")
    r.log("TACS 意图定义查询无结果（设备未响应 content query），跳过缺行判断")


# ---------------------------------------------------------------- 主流程
def _run_location(dev: Device, r: Runner, wait_min: int, settle_sec: int) -> bool:
    minutes = max(1, int(wait_min))
    _ensure_location_enabled(dev, r)
    try:
        set_mock_location(dev, r, SHANGHAI, "上海")
        _sit_on_desktop(dev, r, minutes * 60, "上海")
        set_mock_location(dev, r, NEW_DELHI, "新德里")
        _sit_on_desktop(dev, r, minutes * 60, "新德里")
        _swipe_up_to_home(dev, r)
        # 先拍照确认桌面卡片，再还原定位：清缓存会让 provider 重新注册，
        # 卡片还没来得及刷新就没了，所以确认界面必须在 finally 之前。
        r.step(f"等待 {settle_sec} 秒检查跨国 / 跨城卡片")
        for remain in range(settle_sec, 0, -1):
            r.check()
            r.tick(remain)
            time.sleep(1)
        r.shot("桌面 跨国跨城卡片")
        r.step("确认跨国 / 跨城卡片是否出现")
        ensure_home_before_confirm(dev, r)
        ok = bool(r.confirm())
        if not ok:
            r.shot("桌面 未出现跨国跨城卡片")
            r.log("桌面没有看到跨国 / 跨城卡片，本次结束（可点重试重新触发）")
        return ok
    finally:
        clear_mock_location(dev)
        r.log("已还原定位（删除 gps 测试 provider，重开一次定位开关）")


def _run_mock(dev: Device, r: Runner, method: str, wait_sec: int) -> bool:
    label, city_code = CITY_CARDS[method]
    data = location_event_json(city_code)

    _prepare(dev, r)
    dev.key(KEY_HOME)
    time.sleep(0.6)
    dev.stayon(True)

    r.step(f"发送 LocationEvent：{label}")
    out = _dispatch_with_warm_retry(dev, r, data)
    if "Not found; no service started" in out:
        # 两条通道都没人接收：这台机器没装任何 mock service。卡片仍可能由
        # 系统定位变化真实触发，所以降级成提示继续等，不要直接判失败。
        r.log("提示：两条 DISPATCH_EVENT 通道都没有服务接收，"
              "这台机器没装 mock service；改为依赖真实定位变化等待出卡")
    elif "Error" in out or "Exception" in out:
        raise UiError(f"LocationEvent 发送失败：{out.strip()[:400]}")
    _ensure_intent_defined(dev, r, method)
    r.ok(out.strip()[:200] or "已下发")

    r.step(f"等待 {wait_sec} 秒检查卡片")
    for remain in range(wait_sec, 0, -1):
        r.check()
        r.tick(remain)
        time.sleep(1)
    ensure_home_before_confirm(dev, r)
    r.shot(label)

    r.step(f"确认{label}是否出现")
    if not r.confirm():
        r.shot("桌面 未出现卡片")
        r.log("桌面没有看到卡片，本次结束（可点重试重新触发）")
        return False
    r.ok(f"已确认{label}")
    return True


def run(dev: Device | None = None, emit=None, *, method: str = "mock_country",
        wait_min: int = 20, wait_sec: int = 10, settle_sec: int = 15,
        control: dict | None = None, confirm_fn=None, ask_fn=None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    method = (method or "").strip() or "mock_country"
    if method not in METHODS:
        raise UiError(f"未知触发方式 {method!r}，可选：{', '.join(METHODS)}")
    if not (1 <= int(wait_min) <= 60):
        raise UiError("wait_min 必须在 1~60 分钟之间")
    if not (5 <= int(wait_sec) <= 120):
        raise UiError("wait_sec 必须在 5~120 秒之间")
    if not (5 <= int(settle_sec) <= 60):
        raise UiError("settle_sec（回桌面后等待）必须在 5~60 秒之间")

    label = METHODS[method]
    result = {"method": method, "label": label, "wait_min": int(wait_min),
              "wait_sec": int(wait_sec), "settle_sec": int(settle_sec)}

    if method == "location":
        # 这里原来传的是 wait_sec —— 参数名对不上，settle_sec 这个前端旋钮
        # （「回桌面后等待」5~60 秒）从来没生效过，实际固定等 10 秒。
        ok = _run_location(dev, r, wait_min, settle_sec)
        result["summary_ok"] = (
            f"完成。定位先到上海亮屏 {wait_min} 分钟，再切到新德里亮屏 "
            f"{wait_min} 分钟，上滑回桌面等 {settle_sec} 秒，应出现跨国 / 跨城卡片。")
    else:
        ok = _run_mock(dev, r, method, wait_sec)
        result["city_code"] = CITY_CARDS[method][1]
        result["json_data"] = location_event_json(CITY_CARDS[method][1])
        result["summary_ok"] = (
            f"完成。已下发 LocationEvent"
            f"（country_code=IN，city_code={CITY_CARDS[method][1] or '留空'}），"
            f"桌面应出现{label}。")

    dev.stayon(False)
    result["device_time_after"] = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    result["steps"] = r._no
    result["ok"] = ok
    result["triggered"] = ok
    result["summary"] = result.pop("summary_ok") if ok else (
        f"未触发。{label} 流程已跑完，桌面没有看到卡片。")
    return result


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="跨国 / 跨城卡片")
    ap.add_argument("--method", default="mock_country", choices=list(METHODS))
    ap.add_argument("--wait-min", type=int, default=20)
    ap.add_argument("--wait-sec", type=int, default=10)
    args = ap.parse_args()
    try:
        out = run(emit=_cli_emit, method=args.method,
                  wait_min=args.wait_min, wait_sec=args.wait_sec)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
