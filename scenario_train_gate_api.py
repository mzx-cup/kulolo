"""检票口变更：真实短信感知 + 测试服务端更新（不直投卡片）。"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.request

import card_inject
import card_probe
from phone_ctl import Device, KEY_HOME, UiError
from scenario_birthday import Runner, _prepare, set_system_datetime, device_date
from scenario_courier import ensure_write_sms
from sms_mock import insert_sms
import scenario_train_card as train
from trip_environment import ensure_fans_pipeline, ensure_test_environment, require_device_network

BASE_URL = "https://test-os-atomic.transsion-os.com"


def post(path: str, body: dict) -> dict:
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("TRAIN_TEST_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = token if token.startswith("Bearer ") else "Bearer " + token
    req = urllib.request.Request(BASE_URL + path,
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            result = json.loads(response.read())
    except (OSError, ValueError) as exc:
        raise UiError(f"火车测试接口 {path} 请求失败：{exc}") from exc
    if not isinstance(result, dict) or result.get("code") != 0:
        raise UiError(f"火车测试接口 {path} 返回失败：{str(result)[:400]}")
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


def is_changed_card(candidate, number, gate):
    texts = " ".join(candidate.texts or [candidate.text])
    return (number in texts and gate.removeprefix("检票口") in texts
            and any(word in texts for word in ("变更", "Change", "تغيير")))


def run(dev=None, emit=None, *, train_no="G796", train_station="上海虹桥",
        travel_date="", new_gate="", wait_sec=60, control=None,
        confirm_fn=None, ask_fn=None):
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log
    r.preserve_frequency = True
    number, station = train_no.strip().upper(), train_station.strip()
    date = travel_date.strip() or device_date(dev).isoformat()
    try:
        dt.date.fromisoformat(date)
    except ValueError as exc:
        raise UiError("出发日期应为 YYYY-MM-DD，留空使用实际当天") from exc
    if date != device_date(dev).isoformat():
        raise UiError("短信频控验证不自动换日，请使用手机当前测试日期")
    if not number or not station:
        raise UiError("车次和出发站不能为空")
    ensure_fans_pipeline(dev, r)
    require_device_network(dev, r)

    r.step(f"查询真实车次：{date} {number} {station}")
    query = {"trainStation": station, "depdate": date, "trainNumber": number, "status": "dep"}
    response = post("/api/train/status", query)
    item, depart = select_train(response, number, date)
    old_gate = str(item.get("ticketChecker") or "").strip()
    if not old_gate:
        raise UiError("接口尚未返回原检票口，无法验证检票口发生变更。请换一个已有检票口的日期/车次")
    gate = new_gate.strip() or ("检票口13A13B" if "13A13B" not in old_gate else "检票口14A14B")
    if gate.removeprefix("检票口") == old_gate.removeprefix("检票口"):
        raise UiError("新检票口与原检票口相同，请填写不同号码")
    r.ok(f"发车 {depart:%Y-%m-%d %H:%M}，原检票口 {old_gate}，目标 {gate}")
    ensure_test_environment(dev, r)
    ensure_write_sms(dev, r)
    _prepare(dev, r)
    card_inject.resolve_channel(dev, r)
    r.log("保留火车行程及频控，不清理测试缓存")
    write_at = depart - dt.timedelta(minutes=181)
    if write_at.date() != device_date(dev):
        raise UiError("当前车次触发窗口跨日，已停止，不自动换日")
    r.step(f"手机时间设为 {write_at:%Y-%m-%d %H:%M}，写入真实行程短信")
    set_system_datetime(dev, r, write_at.date(), write_at.hour, write_at.minute)
    dev.shell("logcat -c")
    body = (f"【12306】莓兔冻购票成功，{depart.month}月{depart.day}日{number}次06车11C二等座，"
            f"{station}站{depart:%H:%M}开。详情点击】s.12306.cn/s/y/CFshrT")
    insert_sms(dev, r, sender="12306", body=body, when=write_at, restricted=True)
    r.step("等待短信解析并获取原检票口")
    dispatch(dev, r, "TIME_TICK")
    # 必须确认手机拉到了原检票口，不能只凭短信/车次日志认定基线完成。
    baseline_logs = ""
    baseline_deadline = time.monotonic() + 45
    while time.monotonic() < baseline_deadline:
        r.check()
        baseline_logs = dev.shell("logcat -d | grep 'TAB.TrainChinaUtils' | grep -v adbd | tail -160")
        if any('parseTrainStatus: data=' in line and f'\"train_no\":\"{number}\"' in line
               and f'\"gate\":\"{old_gate.removeprefix('检票口')}\"' in line
               for line in baseline_logs.splitlines()):
            break
        if f"saveTrainData:has cache trainNo={number}" in baseline_logs:
            # 旧短信行程不会再次发起网络请求；首次请求可能恰好断网。
            # 不删缓存，正常进入 -180 分钟节点，由 checkTrain 自己刷新基线。
            r.log("检测到已有行程；进入3小时业务节点等待原生刷新，不清行程或频控")
            break
        pause(r, 2)
    else:
        if "fetchTrainStatus:onError" in baseline_logs:
            require_device_network(dev, r)
            raise UiError("手机已保存短信行程，但请求火车状态接口失败（fetchTrainStatus:onError），"
                          "不是填写的新检票口有误。请检查手机到测试服务的网络、TLS和接口响应；"
                          "尚未修改服务端，保留行程及频控。\n" + baseline_logs[-1500:])
        raise UiError("手机未确认本车次的原检票口，停止修改服务端。" + baseline_logs[-1500:])
    # 等到 -180 分钟主卡先记录 shown_gate，否则在 -90 分钟异步拉取先返回
    # 新值时，它会被当成首次检票口，导致只出现普通卡，无法判成“变更”。
    normal_at = depart - dt.timedelta(minutes=180)
    r.step("进入发车前3小时节点，确认原检票口卡已建立")
    set_system_datetime(dev, r, normal_at.date(), normal_at.hour, normal_at.minute)
    dispatch(dev, r, "TIME_TICK")
    normal_deadline = time.monotonic() + 40
    while time.monotonic() < normal_deadline:
        r.check()
        logs = dev.shell("logcat -d | grep 'TAB.TrainChinaUtils' | grep -v adbd | tail -160")
        if any('parseTrainStatus: data=' in line and f'\"train_no\":\"{number}\"' in line
               and f'\"shown_gate\":\"{old_gate.removeprefix('检票口')}\"' in line
               for line in logs.splitlines()):
            break
        pause(r, 2)
    else:
        raise UiError("原检票口已拉取，但常态卡尚未建立，停止修改服务端。" + logs[-1500:])
    changed = copy.deepcopy(response)
    changed.update(trainNumber=number, status="dep")
    changed["data"]["cacheHit"] = False
    for row in changed["data"]["trains"]:
        if row.get("train", "").upper() == number:
            row["ticketChecker"] = gate
    r.step(f"调用测试接口修改检票口：{old_gate} → {gate}（有效期 300 秒）")
    post("/internal/test-data/train", changed)
    updated_at = time.monotonic()
    # 再查询，确认覆盖实际生效，不能仅凭 HTTP 200 就认定改成功。
    verified, _ = select_train(post("/api/train/status", query), number, date)
    if verified.get("ticketChecker") != gate:
        raise UiError("测试接口已返回，但查询没有读到新检票口，停止触发")
    trigger = depart - dt.timedelta(minutes=91)
    r.step(f"手机时间设为 {trigger:%H:%M}（发车前91分钟），等待一分钟")
    set_system_datetime(dev, r, trigger.date(), trigger.hour, trigger.minute)
    dev.key(KEY_HOME)
    pause(r, 61)
    if time.monotonic() - updated_at >= 295:
        raise UiError("手机操作超过服务端修改有效期，请重新运行")
    dispatch(dev, r, "TIME_TICK")
    r.step("检查智慧建议中的检票口变更卡")
    deadline = min(updated_at + 290, time.monotonic() + max(60, int(wait_sec)))
    hit = None
    while time.monotonic() < deadline:
        r.check()
        candidate = card_probe.find_card_fast(dev, (gate.removeprefix("检票口"),), log=r.log)
        if candidate and is_changed_card(candidate, number, gate):
            hit = candidate
            break
        time.sleep(1)
    if hit is None:
        logs = dev.shell("logcat -d | grep -E 'TrainChina|train/status|filter by|sendGateTrainIntent' | tail -50")
        raise UiError("未识别到本车次的新检票口及变更标记；接口修改已确认成功。设备日志：\n" + logs[-3500:])
    r.pre_hit = hit
    r.shot("火车检票口变更")
    if not r.confirm():
        raise UiError("检票口变更卡截图入库确认失败")
    return {"ok": True, "mode": "real", "train_no": number, "depart": str(depart),
            "old_gate": old_gate, "new_gate": gate, "card_text": " / ".join(hit.texts),
            "steps": r._no, "summary": f"已通过真实短信和服务端更新触发 {number} 检票口变更：{old_gate} → {gate}"}
