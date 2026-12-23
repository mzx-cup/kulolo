"""Validate an Apifox hourly forecast and render the native unusual-weather card."""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import ssl
import time
import urllib.parse
import urllib.request

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
from app.devices.phone_ctl import Device, UiError
from app.scenarios.scenario_birthday import Runner

WEATHER_TYPES = {
    17: "小雨", 18: "中雨", 19: "大雨", 21: "雷阵雨",
    22: "暴雨", 23: "大暴雨", 24: "特大暴雨", 25: "暴风雨",
    30: "冻雨", 41: "雨夹雪", 33: "小雪", 34: "中雪",
    35: "大雪", 36: "暴雪", 40: "暴风雪", 31: "冰雹",
    43: "沙尘", 126: "龙卷风",
}
APIFOX_HOURS = "https://m1.apifoxmock.com/m1/1637759-1155276-default/weather/hours"
# The patched test build of WeatherPro points its Retrofit baseUrl at this local
# reverse proxy (tools/local_weather_mock.py), which rewrites the hourly and
# realtime wcode/wdesc from tools/_mock_state.json. That makes any of the 18
# unusual-weather codes renderable without editing the Apifox expectation.
# The patched build speaks HTTPS to 127.0.0.1:8899 through `adb reverse`, and the
# proxy uses a self-signed cert, so host-side calls must skip verification.
LOCAL_MOCK = "https://127.0.0.1:8899/m1/1637759-1155276-default/weather/hours"
# The proxy re-reads this file on every request, so writing it is how a run
# tells the patched App which weather code to render.
LOCAL_STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "..", "tools", "_mock_state.json")
_SELF_SIGNED = ssl._create_unverified_context()


def _read_state() -> dict:
    try:
        with open(LOCAL_STATE, "r", encoding="utf8") as fh:
            state = json.load(fh)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(extra: dict) -> None:
    state = _read_state()
    state.update(extra)
    try:
        with open(LOCAL_STATE, "w", encoding="utf8") as fh:
            json.dump(state, fh, ensure_ascii=False)
    except OSError:
        pass


def set_mock_state(code, name: str, **extra) -> None:
    """Point the local proxy at one weather code (no-op when it is not in use).

    Existing keys are preserved: the run also stores the handset's clock skew
    there (see `sync_clock_offset`) and every weather switch must keep it.
    """
    payload = {"code": int(code), "name": name}
    payload.update(extra)
    _write_state(payload)


def sync_clock_offset(dev: Device, log=None) -> float:
    """Write "handset clock minus host clock" into the proxy state file.

    The App decides whether `hours[0]` is *the next hour* by comparing it with
    **its own clock** (`addCurrentInfoToHours`), while the proxy stamps those
    hours with the **host** clock. Whenever the handset clock has been moved
    (that is how the day/night skin is chosen) the two drift apart and the
    forecast silently lands outside the "next 60 minutes" window, so no card is
    rendered. Re-measuring the skew on every run is what makes one-click runs
    reproducible instead of depending on a hand-maintained offset.
    """
    dev_now = 0
    for _ in range(3):
        try:
            dev_now = int(float(dev.shell("date +%s").strip()))
            break
        except (TypeError, ValueError):
            time.sleep(.4)
    if dev_now <= 0:
        if log:
            log("读不到设备时钟，反代继续用上一次的时间偏移")
        return 0.0
    offset = float(dev_now) - time.time()
    _write_state({"offset": round(offset)})
    if log:
        log(f"设备时钟比主机 {offset:+.0f}s，已同步给本机反代（预报时间将按手机时钟生成）")
    return offset


WEATHER_PKG = "com.rlk.weathers"
_PERMISSIONS = ("android.permission.ACCESS_FINE_LOCATION",
                "android.permission.ACCESS_COARSE_LOCATION")


def ensure_location_permission(dev: Device, log=None) -> bool:
    """给天气 App 补定位权限。

    `pm clear` 会把运行时权限一起清掉，之后 App 卡在定位弹窗上、城市是空的，
    卡片文案里的城市名都出不来，更不会触发异常天气。`pm grant` 无需 root
    （shell 就能授），比去点系统弹窗稳得多，一键运行时也不会因为人手没点而失败。
    """
    out = dev.shell("dumpsys package " + WEATHER_PKG) or ""
    if "ACCESS_FINE_LOCATION: granted=true" in out:
        return False
    dev.shell("; ".join("pm grant " + WEATHER_PKG + " " + p for p in _PERMISSIONS))
    time.sleep(.6)
    if log:
        log("已补授予天气 App 定位权限（ACCESS_FINE/COARSE_LOCATION）")
    return True


def _open(url: str, timeout: int = 20):
    return urllib.request.urlopen(url, timeout=timeout, context=_SELF_SIGNED)


def default_hours_url() -> str:
    """Prefer the local proxy when it is up: the patched test build reads from it,
    so it -- not the Apifox web UI -- is what the phone will actually render."""
    probe = f"{LOCAL_MOCK}?longitude=106.673&latitude=29.677"
    try:
        with _open(probe, timeout=3) as response:
            response.read(1)
        return LOCAL_MOCK
    except Exception:  # noqa: BLE001 - proxy not running
        return APIFOX_HOURS


def run(dev: Device | None = None, emit=None, *, weather_code: int = 17,
        longitude: str = "106.673", latitude: str = "29.677", wait_sec: int = 60,
        control=None, confirm_fn=None, ask_fn=None, mock_hours: str | None = None) -> dict:
    dev = dev or Device()
    r = Runner(dev, emit, control, confirm_fn, ask_fn)
    code = int(weather_code)
    if code not in WEATHER_TYPES:
        raise UiError(f"不支持的天气代码：{code}")
    name = WEATHER_TYPES[code]
    mock_hours = mock_hours or default_hours_url()
    source = "本地反代" if mock_hours == LOCAL_MOCK else "Apifox"
    if mock_hours == LOCAL_MOCK:
        # The handset clock is what decides the day/night skin and what the App
        # compares the forecast against, so measure the skew on every run and let
        # the proxy stamp hours on the handset's timeline.
        sync_clock_offset(dev, r.log)
        set_mock_state(code, name)
    r.step(f"核对 {source} 中的 {name}（{code}）预报")
    query = urllib.parse.urlencode({"longitude": str(longitude), "latitude": str(latitude)})
    with _open(f"{mock_hours}?{query}", timeout=20) as response:
        payload = json.load(response)
    hours = payload.get("data", {}).get("hour", [])
    now = int(dev.shell("date +%s").strip())
    valid = []
    for hour in hours[:2]:
        if str(hour.get("wcode")) != str(code) or hour.get("wdesc") != name:
            continue
        try:
            date = dt.datetime.fromisoformat(hour.get("timeZ", ""))
            if date.tzinfo is None:
                date = date.replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))
            if 0 < date.timestamp() - now <= 3600:
                valid.append(hour)
        except ValueError:
            continue
    if not valid:
        raise UiError(f"请先在 {source} 的 72 小时预报中设置 {name}（{code}），"
                      "并按手机时钟将预报时间设在未来 1 小时内。当前响应未满足条件。")
    r.ok(f"已命中 {name}，预报时间 {valid[0]['timeZ']}")

    r.step("刷新测试天气 App")
    ensure_location_permission(dev, r.log)
    dev.stayon(True)
    if not dev.screen_on():
        dev.key(224)
        time.sleep(.6)
    if dev.locked():
        from app.scenarios.scenario_birthday import _unlock_with_retries
        _unlock_with_retries(dev, r, 3)
    dev.shell("am start -n com.rlk.weathers/.ui.main.MainActivity")
    time.sleep(1.2)
    # 首次启动 / 清过数据之后会有 GDPR 协议页和定位权限页，点掉它们再等主页。
    # 复用天气记忆场景里已经调好的 rid + 文案双保险，别在这里重写一遍。
    from app.scenarios.scenario_smart_traffic import _dismiss_weather_blockers, _weather_home_ready
    ready = False
    for _round in range(1, 9):
        nodes = dev.dump()
        if _weather_home_ready(nodes):
            ready = True
            break
        if not _dismiss_weather_blockers(dev, r, nodes):
            time.sleep(2.0)
        else:
            time.sleep(1.0)
    if not ready:
        raise UiError("天气主页未就绪（协议页/定位权限页没点掉，或 App 起不来）。")
    w, h = dev.screen_size()
    dev.swipe(w // 2, int(h * .18), w // 2, int(h * .59), 650)
    time.sleep(2.5)
    r.ok()

    r.step("通知规则引擎检查异常天气")
    data = base64.b64encode(b'{"op":0}').decode("ascii")
    output, _ = card_inject.dispatch_command(dev, [
        "--es", "action_type", "listener", "--es", "data_type", "WeatherTipsEvent",
        "--es", "json_data", data, "--ez", "json_b64", "true"], r)
    if not card_inject.dispatch_ok(output):
        raise UiError(output)
    # This is a weather perception event. Card data still comes from WeatherPro;
    # no MOCK_INTENT or hand-authored rendering payload is sent.
    dev.goto_launcher_home()
    r.ok()
    r.step(f"确认桌面卡片显示{name}预警")
    deadline = time.monotonic() + max(60, int(wait_sec))
    launcher_restarted = False
    empty_rounds = 0
    while time.monotonic() < deadline:
        r.check()
        hit = card_probe.probe_home(dev, (f"预计有 {name}", f"预计有{name}"), swipes=2, log=r.log)
        if hit:
            r.pre_hit = hit
            r.card_hint = hit.text
            r.ok(hit.text)
            r.shot(f"异常天气 · {name}（{code}）")
            confirmed = r.confirm()
            return {"ok": bool(confirmed), "weather_code": code, "weather_name": name,
                    "text": hit.text, "texts": hit.texts, "box": hit.box,
                    "forecast": valid[0], "source": "apifox_weather_listener"}
        # The launcher can retain an empty ViewHub page ahead of the weather
        # widget. A short swipe wholly inside its bounds advances that page.
        nodes = dev.dump()
        widget = card_probe.find_widget(nodes)
        texts = card_probe.card_area_texts(nodes, widget) if widget else []
        if widget and not texts:
            empty_rounds += 1
            x1, y1, x2, y2 = widget
            dev.swipe((x1 + x2) // 2, y1 + (y2-y1)*2//3,
                      (x1 + x2) // 2, y1 + (y2-y1)//4, 400)
        elif texts:
            empty_rounds = 0
        # 小部件长时间空着 = 桌面进程没把新卡片放进来。重启桌面进程（只
        # force-stop，不清数据）再补发一次事件，比干等到超时强。一次运行最多
        # 重启一次，避免把用户桌面反复打断。
        if empty_rounds >= 5 and not launcher_restarted:
            launcher_restarted = True
            empty_rounds = 0
            r.log("小部件连续空着，重启桌面进程后重新通知规则引擎")
            dev.restart_launcher()
            dev.goto_launcher_home()
            output, _ = card_inject.dispatch_command(dev, [
                "--es", "action_type", "listener", "--es", "data_type", "WeatherTipsEvent",
                "--es", "json_data", data, "--ez", "json_b64", "true"], r)
            if not card_inject.dispatch_ok(output):
                r.log(f"补发事件未被接受：{output.strip()[:120]}")
        time.sleep(2)
    raise UiError(f"已刷新并通知规则引擎，但未识别到{name}的异常天气提示。")
