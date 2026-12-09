"""通过短信感知与测试云的临时检票口覆盖触发变更卡。"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from typing import NamedTuple

import card_inject
import card_probe
from phone_ctl import Device, KEY_HOME, UiError
from scenario_birthday import Runner, _prepare, set_system_datetime, device_date, restart_brain
from scenario_courier import ensure_write_sms
from sms_mock import insert_sms
import scenario_train_card as train
import train_routes
from trip_environment import PRODUCTION_URL, TEST_URL, cloud_environment_type, ensure_fans_pipeline, require_device_network

# 常态卡（主卡）从下发到把展示过的检票口回写进行程，正常车次约 1~2 分钟；
# 之前这里只等 40 秒，稍慢一点就报「常态卡尚未建立」，把本来能跑的趟次判死。
MAIN_CARD_WAIT_SEC = 180
MAIN_CARD_PROBE_SEC = 15
MAIN_CARD_LEAD_MINUTES = 180
GATE_SMS_LEAD_MINUTES = 183
INITIAL_GATE_WAIT_SEC = 90


def post(path: str, body: dict, *, production=False) -> dict:
    if production and path != "/api/train/status":
        raise UiError("正式环境的火车客户端只允许查询业务数据")
    base_url = PRODUCTION_URL if production else TEST_URL
    headers = {"Content-Type": "application/json"}
    token = "" if production else os.environ.get("TRAIN_TEST_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = token if token.startswith("Bearer ") else "Bearer " + token
    req = urllib.request.Request(base_url + path,
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            result = json.loads(response.read())
    except (OSError, ValueError) as exc:
        raise UiError(f"火车接口 {path} 请求失败：{exc}") from exc
    if not isinstance(result, dict) or result.get("code") != 0:
        raise UiError(f"火车接口 {path} 返回失败：{str(result)[:400]}")
    return result


def select_train(response: dict, number: str, date: str) -> tuple[dict, dt.datetime]:
    data = response.get("data") or {}
    if data.get("status") != "SUCCESS":
        raise UiError(f"车次查询未成功：{data.get('message') or data.get('status')}")
    for item in data.get("trains") or []:
        if str(item.get("train", "")).upper() == number.upper():
            try:
                depart = dt.datetime.strptime(item["schDeptime"], "%Y-%m-%d %H:%M")
            except (KeyError, ValueError) as exc:
                raise UiError("接口缺少有效的计划发车时间 schDeptime") from exc
            if depart.date().isoformat() != date:
                raise UiError("接口返回的发车日期与查询日期不一致")
            return item, depart
    raise UiError(f"接口没有返回 {date} {number} 的有效车次，请更换车次或日期")


def trip_delay(item: dict) -> tuple[str, str]:
    """这趟车在测试接口里的晚点情况：("", "")=正点，("delayed", 说明)=晚点。

    接口没有 delayMinutes 字段（实测全是 null），只能比 estDeptime 与 schDeptime：
    estDeptime 非空且不等于计划时间就是晚点。晚点车次原生会走
    maybeWithdrawMainCardForDelay → checkTrain:replayDelay，把主卡撤掉，
    没有常态卡就没有「原检票口 → 新检票口」的对比基线，验证不了检票口变更。
    """
    sch = str(item.get("schDeptime") or "").strip()
    est = str(item.get("estDeptime") or "").strip()
    if sch and est and est != sch:
        when = f"计划 {sch[11:16]} 发车、预计 {est[11:16]}"
        return "delayed", when
    return "", ""


def published_gate(item: dict) -> str:
    gate = str(item.get("ticketChecker") or "").strip()
    value = gate.removeprefix("检票口").strip(" :：")
    if value.lower() in ("", "-", "--", "—", "null", "none", "待定", "未公布", "暂未公布"):
        return ""
    return gate


class GateTrip(NamedTuple):
    query: dict
    response: dict
    depart: dt.datetime
    gate: str


def _gate_trip(number, station, day, new_gate):
    query = {"trainStation": station, "depdate": day.isoformat(), "trainNumber": number, "status": "dep"}
    response = post("/api/train/status", query)
    item, depart = select_train(response, number, day.isoformat())
    delayed, when = trip_delay(item)
    if delayed:
        raise UiError(f"{number} 当前晚点（{when}），无法建立原检票口卡")
    if item.get("trainCancelled") is True or item.get("train_cancelled") is True:
        raise UiError(f"{number} 已取消")
    if (depart - dt.timedelta(minutes=GATE_SMS_LEAD_MINUTES)).date() != day:
        raise UiError(f"{number} 发车 {depart:%H:%M}，写短信窗口跨日")
    gate = published_gate(item)
    if not gate:
        raise UiError(f"{number} 的原检票口尚未公布")
    if new_gate and new_gate.removeprefix("检票口").strip() == gate.removeprefix("检票口").strip():
        raise UiError(f"{number} 的新检票口与原检票口相同")
    return GateTrip(query, response, depart, gate)


def _pick_gate_trip(rows, day, r, new_gate="", tried=None):
    tried = tried if tried is not None else set()
    for row in rows:
        r.check()
        pair = row["no"].upper(), row["from_station"].strip()
        if pair in tried:
            continue
        tried.add(pair)
        try:
            return _gate_trip(*pair, day, new_gate)
        except UiError as exc:
            r.log(f"跳过 {pair[0]} {pair[1]}，{exc}")
    return None


def select_gate_trip(day, r, *, number="", station="", origin="", destination="", new_gate=""):
    """Resolve the trip before writing SMS or changing the test service."""
    if not (origin or destination) and (number or station):
        if not (number and station):
            raise UiError("请同时填写车次和出发站，或留空自动选车。")
        r.step(f"查询 {day} {number} {station} 的检票口")
        return _gate_trip(number, station, day, new_gate)
    tried = set()
    for rows in train_routes.candidate_batches(day, r, number=number, origin=origin, destination=destination):
        trip = _pick_gate_trip(rows, day, r, new_gate, tried)
        if trip:
            return trip
    scope = (f"{origin or '任意出发地'} → {destination or '任意目的地'}"
             if origin or destination else "上海及全国其他铁路枢纽")
    raise UiError(f"{day} {scope} 暂未找到正点、已公布原检票口且写短信窗口在当天的合格车次。")


def dispatch(dev, r, kind):
    out = train._dispatch(dev, kind)
    if not card_inject.dispatch_ok(out):
        card_inject.warm_demo_host(dev, r, force=True)
        out = train._dispatch(dev, kind)
    if not card_inject.dispatch_ok(out):
        raise UiError(f"{kind} 事件投递失败：{out[:300]}")


def pause(r, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        r.check()
        r.tick(max(1, int(deadline - time.monotonic())))
        time.sleep(min(1, max(0, deadline - time.monotonic())))


def gate_read(logs: str, number: str, *, scheduled_depart: str = "") -> tuple[str, str]:
    """从 logcat 里取手机最近一次解析到的 gate / shown_gate（空串=没解析过）。"""
    gate = shown = ""
    for line in (logs or "").splitlines():
        if "parseTrainStatus: data=" not in line or f'"train_no":"{number}"' not in line:
            continue
        try:
            data = json.loads(line.split("parseTrainStatus: data=", 1)[1].strip())
        except ValueError:
            continue
        if scheduled_depart and data.get("sch_dep") != scheduled_depart:
            continue
        gate = str(data.get("gate") or "").strip()
        shown = str(data.get("shown_gate") or "").strip()
    return gate, shown


def _gate_value(gate):
    return gate.removeprefix("检票口").strip(" :：")


def _wait_for_initial_gate(dev, r, number, depart, old_gate, prior_gate):
    """Keep the clock outside the main-card window until the phone has the old gate."""
    deadline = time.monotonic() + INITIAL_GATE_WAIT_SEC
    old_gate = _gate_value(old_gate)
    cached_trip = f"saveTrainData:has cache trainNo={number} "
    logs = ""
    gate = ""
    while time.monotonic() < deadline:
        r.check()
        logs = dev.shell("logcat -d | grep 'TAB.TrainChinaUtils' | grep -v adbd | tail -160")
        gate, _ = gate_read(logs, number)
        if _gate_value(gate) == old_gate:
            r.ok(f"手机已拉取 {number} 的原检票口 {old_gate}")
            return
        if not gate and cached_trip in logs and _gate_value(prior_gate) == old_gate:
            r.ok(f"手机复用了 {number} {depart:%H:%M} 的行程，最近一次记录的检票口为 {old_gate}")
            return
        pause(r, min(2, max(0, deadline - time.monotonic())))
    raise UiError(f"{number} 在主卡触发前未确认原检票口 {old_gate}（手机拉取={gate or '无'}）。"
                  "本次已停止推进主卡时间窗口。\n" + logs[-1500:])


def main_card_read(logs: str, number: str) -> tuple[str, str]:
    """这趟车的常态卡（主卡）建立了没有。

    返回 (状态, 细节)，状态取值：
      ready  已回写 shown_gate，卡确实发出并被行程记住；
      sent   原生已下发主卡意图（checkTrain:replayMain sent），但还没回写 shown_gate；
      delay  晚点分支（checkTrain:replayDelay / maybeWithdrawMainCardForDelay），
             这条路上原生会把主卡撤回，永远不会建常态卡；
      none   日志里没有任何主卡迹象。

    shown_gate 依赖发布链路的回写，偶尔比发卡晚。replayMain sent 仅表示发出了意图。
    """
    state, detail = "none", ""
    trip = re.compile(rf"\btrainNo={re.escape(number)}\b")
    for line in (logs or "").splitlines():
        if not trip.search(line) and f'"train_no":"{number}"' not in line:
            continue
        # replayDelay 只在晚点分支打；maybeWithdraw 只有在真的有卡被撤回时才说明问题，
        # hadActiveMainCard=false 是「本来就没卡」，不能当成晚点证据。
        if "checkTrain:replayDelay" in line:
            state, detail = "delay", "晚点分支（replayDelay）"
        if ("maybeWithdrawMainCardForDelay" in line
                and re.search(r"\bhadActiveMain(?:Card)?=true\b", line)):
            state, detail = "delay", "晚点逻辑撤回了主卡"
        if "parseTrainStatus: data=" in line:
            try:
                data = json.loads(line.split("parseTrainStatus: data=", 1)[1].strip())
            except ValueError:
                continue
            shown = str(data.get("shown_gate") or "").strip()
            if shown and state != "delay":
                state, detail = "ready", shown
        if "checkTrain:replayMain sent" in line:
            if state != "ready":
                state, detail = "sent", ""
    return state, detail


def trip_dropped(logs: str, number: str) -> bool:
    """行程被原生窗口判定清掉：这时手机不会为这趟车发请求，覆盖再多也读不到。"""
    return any(("outside window" in line or "removeTripByKey" in line
                or "checkTrain:invalid" in line) and number in line
               for line in (logs or "").splitlines())


def is_changed_card(candidate, number, gate):
    texts = " ".join(candidate.texts or [candidate.text])
    return (number in texts and gate.removeprefix("检票口") in texts
            and any(word in texts for word in ("变更", "Change", "تغيير")))


def _change_logcat(dev):
    # 保留每条日志写入时的原始时间戳；回拨墙钟后，同一条旧日志仍能准确匹配。
    return dev.shell("logcat -d -v epoch -v usec -s TAB.TrainChinaUtils:V | tail -200")


def _new_change_logs(dev, baseline):
    return "\n".join(line for line in _change_logcat(dev).splitlines() if line not in baseline)


def _has_trip_event(logs, number, event):
    trip = re.compile(rf"\btrainNo={re.escape(number)}\b")
    return any(event in line and trip.search(line) for line in logs.splitlines())


def _cross_refresh_window(dev, r, number, depart, baseline, deadline):
    logs = ""
    # G796 在 90 分钟节点可以只发接驳卡，实机在 75 分钟节点仍会刷新车次。
    for minutes, lead in ((90, 60), (90, 25), (75, 10)):
        if deadline - time.monotonic() < lead + 7:
            break
        refresh_at = depart - dt.timedelta(minutes=minutes)
        before = refresh_at - dt.timedelta(seconds=lead)
        set_system_datetime(dev, r, before.date(), before.hour, before.minute, before.second)
        dev.key(KEY_HOME)
        r.step(f"等待发车前 {minutes} 分钟的系统广播刷新本车次检票口")
        try:
            current = dt.datetime.fromisoformat(dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip())
        except (TypeError, ValueError):
            current = before
        # 滚轮回退只能设到整分钟，按实读的手机时间等待自然跨分。
        remaining = min(60, max(0, (refresh_at - current).total_seconds()))
        pause(r, min(remaining + 7, max(0, deadline - time.monotonic())))
        logs = _new_change_logs(dev, baseline)
        if (_has_trip_event(logs, number, "refreshTrainStatus:")
                or gate_read(logs, number)[0]
                or _has_trip_event(logs, number, "gateChangeCard=true")):
            r.ok(f"已观察到 {number} 的检票口刷新")
            return logs
        if minutes == 90 and lead == 60:
            r.log(f"{number} 首次跨过节点未发起查询，再等一次系统分钟广播")
        elif minutes == 90:
            r.log(f"{number} 在 90 分钟节点没有查询，继续等 75 分钟节点")
    return logs


_RE_TRIP_NO = re.compile(r"(?:checkTrain:replayMain(?: sent)? trainNo=|saveTrainData:trainNo=)([A-Z]\d{1,4})\b")


def _stale_trip_numbers(logs: str, number: str) -> list[str]:
    """从 checkTrain 日志里收集 TRAIN_SET 中「不是本次车次」的残留车次。"""
    found: list[str] = []
    for match in _RE_TRIP_NO.finditer(logs or ""):
        no = match.group(1)
        if no != number and no not in found:
            found.append(no)
    return found


def _clear_stale_trip(dev, r, number, gate, depart):
    """TRAIN_SET 里的残留行程会挡住新的常态卡，写短信前先清干净。

    两种已实测的残留：

    1) 同一趟车、展示检票口已经是本次目标值。原生 republishIfChanged 只在
       「拉取值 != 展示值」时下发变更卡，这种情况下它直接判 skip，常态卡基线
       也永远对不上原检票口。
    2) 另一趟更早发车的车还留在 TRAIN_SET。原生 checkTrain 优先更早发车的行程，
       新行程每分钟都被 `skip later fans trip trainNo=<本次车次>` 挡掉，
       republishIfChanged 也只会打 `no active main card`（前端自动选车随机换车次
       时最容易撞上，且车次选了哪趟完全不可控）。

    两种都必须先删掉收件箱里对应车次的旧短信，再清 TRAIN_SET —— 否则短信感知器
    按 date 增量扫，会把刚清掉的行程重新解析写回。
    """
    if train._train_set_size(dev) == 0:
        return
    logs = dev.shell("logcat -d -s TAB.TrainChinaUtils:V | tail -400")
    _, shown = gate_read(logs, number)
    same_gate = bool(shown) and shown.removeprefix("检票口") == gate.removeprefix("检票口")
    others = _stale_trip_numbers(logs, number)
    if not same_gate and not others:
        return
    reasons = []
    if same_gate:
        reasons.append(f"{number} 的展示检票口已经是 {shown}")
    if others:
        reasons.append(f"TRAIN_SET 里还留着更早发车的 {'、'.join(others)}")
    r.log(f"发现上一轮残留：{'；'.join(reasons)}，先清掉残留行程与对应短信再重新写行程")
    for no in [number, *[x for x in others if x != number]]:
        train._wipe_train_sms(dev, r, train_no=no)
    if not train._purge_train_set(dev, r, depart):
        raise UiError(
            f"清理残留行程失败（{'；'.join(reasons)}）。"
            "残留行程要么会挡住新行程的常态卡，要么让原生认为检票口没变化。"
            "请手动重启手机后重跑。")


def wait_for_main_card(dev, r, number, old_gate, wait_sec):
    old_gate = _gate_value(old_gate)
    started = time.monotonic()
    deadline = started + max(MAIN_CARD_WAIT_SEC, int(wait_sec))
    next_probe = started + MAIN_CARD_PROBE_SEC
    logs = ""
    while time.monotonic() < deadline:
        r.check()
        logs = dev.shell("logcat -d | grep 'TAB.TrainChinaUtils' | grep -v adbd | tail -160")
        state, detail = main_card_read(logs, number)
        if state == "delay":
            raise UiError(f"{number} 已进入晚点分支（{detail}）。请选一趟正点车验证检票口变更。\n"
                          + logs[-1500:])
        if state == "ready" and _gate_value(detail) == old_gate:
            r.ok(f"已确认原检票口 {old_gate}（行程展示记录）")
            return
        if time.monotonic() >= next_probe:
            candidate = card_probe.find_card_fast(dev, (number,), log=r.log)
            if candidate:
                texts = " ".join(candidate.texts or [candidate.text])
                if (re.search(rf"\b{re.escape(number)}\b", texts)
                        and re.search(rf"(?<![A-Za-z0-9]){re.escape(old_gate)}(?![A-Za-z0-9])", texts)
                        and not any(word in texts for word in
                                    ("变更", "晚点", "延误", "Change", "Delay", "تغيير", "تأخير"))):
                    r.ok(f"已在智慧建议中确认 {number} 的原检票口 {old_gate}")
                    return
            next_probe = time.monotonic() + MAIN_CARD_PROBE_SEC
        r.tick(max(1, int(deadline - time.monotonic())))
        time.sleep(2)
    gate, shown = gate_read(logs, number)
    overlap = re.search(rf"checkTrain:skip later fans trip trainNo={re.escape(number)}\b", logs)
    hint = " 手机仍优先显示更早发车的行程，请选一个展示窗口不重叠的车次。" if overlap else ""
    if shown and _gate_value(shown) != old_gate:
        hint += (f" 行程里记着的展示检票口是 {shown}，与这趟车的原检票口不同，"
                 "多半是上一轮残留；重跑会先清掉残留行程与同车次短信。")
    raise UiError(f"{number} 等待 {max(MAIN_CARD_WAIT_SEC, int(wait_sec))} 秒后仍未确认常态卡"
                  f"显示原检票口 {old_gate}（手机拉取={gate or '无'}，展示记录={shown or '无'}）。"
                  f"{hint}\n" + logs[-1500:])


def _open_cloud_options(dev):
    out = dev.shell(f"am start -W -n {card_inject.DEMO_HOST_ACTIVITY}")
    if re.search(r"(?m)^\s*(?:Error\b|Exception\b|SecurityException\b)", out or ""):
        raise UiError(f"原子化模拟器的调试功能打不开：{out.strip()[-400:]}")
    return dev.wait_nodes(rid="rb_test", timeout=12, settle=0.5)


def _select_cloud(dev, nodes, environment):
    rid = ("rb_prod", "rb_test")[environment]
    node = dev.find(nodes=nodes, rid=rid)
    if node.attrs.get("checked") != "true":
        dev.tap_node(node)
        nodes = dev.wait_nodes(rid=rid, timeout=8, settle=0.5)
        if dev.find(nodes=nodes, rid=rid).attrs.get("checked") != "true":
            raise UiError("原子化模拟器未选中目标云环境")
    for _ in range(4):
        if cloud_environment_type(dev) in (environment, None):
            return
        time.sleep(0.5)
    raise UiError("云环境接口仍未返回目标环境")


@contextmanager
def _gate_test_cloud(dev, r):
    r.step("准备原子化模拟器（缺少时自动下载安装）")
    card_inject.ensure_demo_host(dev, r)
    r.ok("原子化模拟器已就绪")
    r.step("切换到测试环境")
    original = cloud_environment_type(dev)
    nodes = _open_cloud_options(dev)
    if original is None:
        for environment, rid in enumerate(("rb_prod", "rb_test")):
            node = dev.find_opt(nodes=nodes, rid=rid)
            if node and node.attrs.get("checked") == "true":
                original = environment
                break
    if original not in (0, 1):
        raise UiError("无法确认设备原云环境，无法在检票口变更完成后恢复")
    try:
        _select_cloud(dev, nodes, 1)
        dev.key(KEY_HOME)
        r.ok("调试功能已确认测试环境")
        # 云设置已切换时，运行中的火车客户端仍可能复用原环境的网络连接。
        restart_brain(dev, r, step_title="重启原子感知进程以加载测试云连接")
        if not dev.shell("pidof com.transsion.atomicbrain").strip():
            raise UiError("原子感知进程未能启动，停止检票口变更")
        dev.key(KEY_HOME)
        yield
    finally:
        if original == 0:
            control = dev.control
            dev.control = None  # 停止场景后仍需通过模拟器恢复云环境。
            try:
                _select_cloud(dev, _open_cloud_options(dev), original)
                restart_brain(dev)
                if not dev.shell("pidof com.transsion.atomicbrain").strip():
                    raise UiError("正式云环境已选中，但原子感知进程未能重新启动")
                dev.key(KEY_HOME)
                r.log("已恢复设备原来的正式云环境")
            except Exception as exc:
                raise UiError(f"检票口变更流程结束后恢复正式云环境失败：{exc}") from exc
            finally:
                dev.control = control


def run(dev=None, emit=None, *, train_no="", train_station="",
        travel_date="", new_gate="", wait_sec=60,
        dep_city="", arr_city="",
        control=None, confirm_fn=None, ask_fn=None):
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    r.preserve_frequency = True
    date = travel_date.strip() or device_date(dev).isoformat()
    try:
        day = dt.date.fromisoformat(date)
    except ValueError as exc:
        raise UiError("出发日期应为 YYYY-MM-DD，留空使用实际当天") from exc
    if date != device_date(dev).isoformat():
        raise UiError("短信频控验证不自动换日，请使用手机当前测试日期")
    _prepare(dev, r)
    with _gate_test_cloud(dev, r):
        ensure_fans_pipeline(dev, r)
        require_device_network(dev, r, test_cloud=True)
        # 额度顺延也会查车、调时并触发 TIME_TICK，必须在确认测试环境后执行。
        from train_quota import prepare_run

        quota_params = prepare_run(
            dev, "train_gate_change",
            dict(train_no=train_no, train_station=train_station, travel_date=travel_date,
                 new_gate=new_gate, dep_city=dep_city, arr_city=arr_city),
            r.log, r.control,
        )
        if quota_params:
            day = dt.date.fromisoformat(quota_params["travel_date"])
            r.emit({"t": "log", "no": r._no, "msg": f"手机已切换到 {day}",
                    "train_rollover_date": day.isoformat(), "requested_travel_date": travel_date})
            train_no, train_station = quota_params["train_no"], quota_params["train_station"]
            dep_city, arr_city = quota_params["dep_city"], quota_params["arr_city"]
        trip = select_gate_trip(
            day, r, number=(train_no or "").strip().upper(), station=(train_station or "").strip(),
            origin=(dep_city or "").strip(), destination=(arr_city or "").strip(),
            new_gate=(new_gate or "").strip())
        gate = (new_gate or "").strip() or ("检票口13A13B" if "13A13B" not in trip.gate else "检票口14A14B")
        return _run_gate_change(dev, r, trip, gate, wait_sec)


def _run_gate_change(dev, r, trip, gate, wait_sec):
    query, response, depart, old_gate = trip
    date = depart.date().isoformat()
    number, station = query["trainNumber"], query["trainStation"]
    r.ok(f"选中 {number} {station} {depart:%Y-%m-%d %H:%M} 发车，原检票口 {old_gate}，目标 {gate}")
    ensure_write_sms(dev, r)
    card_inject.resolve_channel(dev, r)
    r.log("保留火车行程及频控，不清理测试缓存")
    write_at = depart - dt.timedelta(minutes=GATE_SMS_LEAD_MINUTES)
    if write_at.date() != device_date(dev):
        raise UiError("当前车次触发窗口跨日，已停止，不自动换日")
    _clear_stale_trip(dev, r, number, gate, depart)
    r.step(f"手机时间设为 {write_at:%Y-%m-%d %H:%M}，写入真实行程短信")
    set_system_datetime(dev, r, write_at.date(), write_at.hour, write_at.minute)
    prior_gate, _ = gate_read(_change_logcat(dev), number, scheduled_depart=depart.strftime("%Y-%m-%d %H:%M"))
    dev.shell("logcat -c")
    body = (f"【12306】莓兔冻购票成功，{depart.month}月{depart.day}日{number}次06车11C二等座，"
            f"{station}站{depart:%H:%M}开。详情点击】s.12306.cn/s/y/CFshrT")
    insert_sms(dev, r, sender="12306", body=body, when=write_at, restricted=True)
    r.step("等待短信解析并获取原检票口")
    dispatch(dev, r, "TIME_TICK")
    _wait_for_initial_gate(dev, r, number, depart, old_gate, prior_gate)
    # 原生主卡只在首次发布时记录检票口，先等手机取得原检票口再进入窗口。
    normal_at = depart - dt.timedelta(minutes=MAIN_CARD_LEAD_MINUTES)
    set_system_datetime(dev, r, normal_at.date(), normal_at.hour, normal_at.minute)
    dev.key(KEY_HOME)
    dispatch(dev, r, "TIME_TICK")
    r.step(f"等待原检票口卡（最多 {max(MAIN_CARD_WAIT_SEC, int(wait_sec))} 秒）")
    wait_for_main_card(dev, r, number, old_gate, wait_sec)
    changed = copy.deepcopy(response)
    changed.update(trainNumber=number, status="dep")
    changed["data"]["cacheHit"] = False
    for row in changed["data"]["trains"]:
        if row.get("train", "").upper() == number:
            row["ticketChecker"] = gate
    r.step(f"调用测试接口修改检票口：{old_gate} → {gate}（有效期 300 秒）")
    # 覆盖是按查询缓存键落盘的：带 status=dep 是 ...:dep 键，不带 status 是 ...:ALL 键。
    # 手机端用哪个键不确定（原生 fetchTrainStatus 的入参不固定），只写一个可能完全看不到，
    # 所以两个键都写；实测写 99Z99Z 后 150 秒内两键都稳定返回覆盖值。
    all_query = {k: v for k, v in query.items() if k != "status"}
    changed_all = copy.deepcopy(changed)
    changed_all.pop("status", None)
    updated_at = time.monotonic()
    post("/internal/test-data/train", changed)
    post("/internal/test-data/train", changed_all)
    # 再查询，确认覆盖实际生效，不能仅凭 HTTP 200 就认定改成功。
    for label, q in (("dep", query), ("ALL", all_query)):
        verified, _ = select_train(post("/api/train/status", q), number, date)
        if verified.get("ticketChecker") != gate:
            raise UiError(f"测试接口已返回，但按 {label} 键查询没有读到新检票口，停止触发")
    baseline = set(_change_logcat(dev).splitlines())
    logs = _cross_refresh_window(dev, r, number, depart, baseline, updated_at + 290)
    r.step("检查智慧建议中的检票口变更卡")
    new_gate_short = gate.removeprefix("检票口")
    deadline = min(updated_at + 290, time.monotonic() + max(60, int(wait_sec)))
    hit = None
    seen_new = sent = False
    while time.monotonic() < deadline:
        r.check()
        candidate = card_probe.find_card_fast(dev, (new_gate_short,), log=r.log)
        if candidate and is_changed_card(candidate, number, gate):
            hit = candidate
            break
        # 卡片轮播和日志是两条独立证据：日志能证明手机到底拉没拉到新口、
        # 原生有没有真的下发变更卡，避免把「手机还在用旧口」报成「卡没识别到」。
        logs = _new_change_logs(dev, baseline)
        read_gate, _ = gate_read(logs, number)
        if read_gate and read_gate == new_gate_short:
            seen_new = True
        # republishIfChanged 的日志带 trainNo，可以确认是这趟车的变更卡；
        # sendGateTrainIntent 里的车次是打码的（G***），只能当旁证。
        if _has_trip_event(logs, number, "gateChangeCard=true"):
            seen_new = sent = True
        time.sleep(1)
    if hit is None:
        if sent:
            raise UiError("手机已确认新检票口并下发检票口变更卡（日志见 gateChangeCard=true / "
                          "sendGateTrainIntent），但首页「智慧建议」轮播里没识别到这张卡。"
                          "多半被其它行程卡占用槽位或被频控挡住，不是接口问题。设备日志：\n" + logs[-3000:])
        if seen_new:
            raise UiError(f"手机已读到 {number} 的新检票口 {new_gate_short}，"
                          "在等待窗口内未观察到变更卡下发。设备日志：\n" + logs[-3000:])
        last_gate, last_shown = gate_read(logs, number)
        if last_gate or last_shown:
            raise UiError(f"覆盖生效后手机重新查询了 {number}，返回检票口 {last_gate or '无'}"
                          f"（已展示 {last_shown or '无'}），测试接口回读为 {new_gate_short}。设备日志：\n"
                          + logs[-3000:])
        if trip_dropped(logs, number):
            raise UiError(f"手机侧这趟 {number} 的行程已被原生窗口清理（outside window / removeTripByKey），"
                          "它不会再请求车次接口，检票口覆盖自然读不到。请重跑一次让短信重新写入行程，"
                          "或换一趟在当前测试日内的车次。设备日志：\n" + logs[-3000:])
        if _has_trip_event(logs, number, "refreshTrainStatus:"):
            message = f"手机已请求刷新 {number} 的检票口，等待期间未收到该车次的新查询结果。"
        else:
            message = f"测试覆盖已生效，但没有观察到手机重新查询 {number} 的检票口。"
        raise UiError(message + "设备日志：\n" + logs[-3000:])
    r.pre_hit = hit
    r.shot("火车检票口变更")
    if not r.confirm():
        raise UiError("检票口变更卡截图入库确认失败")
    return {"ok": True, "mode": "real", "train_no": number, "depart": str(depart),
            "old_gate": old_gate, "new_gate": gate, "card_text": " / ".join(hit.texts),
            "steps": r._no, "summary": f"已识别 {number} 检票口变更：{old_gate} → {gate}"}
