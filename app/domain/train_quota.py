"""Read the TACS count shared by the three real train reminder pages."""
from __future__ import annotations

import datetime as dt
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

import app.devices.fast_clock as fast_clock
import app.domain.train_routes as train_routes
from app.devices.phone_ctl import DailyQuotaFull, UiError
from app.infra.runtime_paths import find_adb
from app.scenarios.scenario_birthday import Runner, device_date, set_system_datetime
from app.scenarios.scenario_train_gate_api import (
    CloudTrainUnavailable, GATE_SMS_LEAD_MINUTES, dispatch, pause, post, published_gate,
    select_gate_trip, select_train, trip_delay,
)
from app.scenarios.scenario_train_sms import WRITE_LEAD_MINUTES
from app.domain.trip_environment import uses_test_cloud


SCENARIOS = frozenset({"train_first_show", "train_gate", "train_gate_change"})
DAILY_LIMIT = 2
_INTENT = "transsion.intent.aitips.AITIPS_Train_Reminder_China"
_DB = "/data/user_de/0/com.transsion.atomiccore/databases/service_dispatch_manager_database"


def applies(scenario_id, params):
    default_mode = "real" if scenario_id == "train_first_show" else "mock"
    return (scenario_id in SCENARIOS
            and str(params.get("mode") or default_mode).strip().lower() in ("real", "sms"))


def _read_file(dev, suffix=""):
    result = subprocess.run(
        [find_adb() or "adb", "-s", dev.serial, "exec-out", "cat", _DB + suffix],
        capture_output=True, timeout=5,
    )
    if result.returncode == 0:
        return result.stdout
    if b"No such file" in result.stdout + result.stderr:
        return b""
    raise OSError(f"读取 TACS 数据库{suffix}失败")


def read_counter(dev):
    """Take a read-only snapshot, including commits still in the WAL."""
    try:
        for _ in range(3):
            database, wal = _read_file(dev), _read_file(dev, "-wal")
            if (database, wal) != (_read_file(dev), _read_file(dev, "-wal")):
                continue
            if not database and not wal:
                return None
            if not database.startswith(b"SQLite format 3\0"):
                raise OSError("TACS 数据库格式异常")
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "dispatch.db"
                path.write_bytes(database)
                if wal:
                    path.with_name("dispatch.db-wal").write_bytes(wal)
                with closing(sqlite3.connect(path)) as db:
                    return db.execute(
                        "SELECT firstDispatchTime, dispatchCount FROM intent_limit_info WHERE intentId = ?",
                        (_INTENT,),
                    ).fetchone()
        raise OSError("TACS 正在更新额度记录")
    except (OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        raise UiError(f"无法读取火车提醒的共享额度（{exc}）。请重试额度检测。") from exc


def _next_trip(scenario_id, params, day, r, *, production=False):
    number = str(params.get("train_no") or "").strip().upper()
    station = str(params.get("train_station") or "").strip()
    origin = str(params.get("dep_city") or "").strip()
    destination = str(params.get("arr_city") or "").strip()
    if scenario_id == "train_gate_change":
        trip = select_gate_trip(day, r, number=number, station=station, origin=origin,
                               destination=destination, new_gate="", production=production)
        return trip.query["trainNumber"], trip.query["trainStation"], trip.depart
    if not (origin or destination) and (number or station):
        if not (number and station):
            raise UiError("请同时填写车次和出发站，或留空自动选车。")
        batches = [[{"no": number, "from_station": station}]]
        route = f"{number} {station}"
    else:
        batches = train_routes.candidate_batches(day, r, number=number, origin=origin, destination=destination)
        route = (f"{origin or '任意出发地'} → {destination or '任意目的地'}"
             if origin or destination else "上海及全国其他铁路枢纽")
    needs_gate = scenario_id == "train_gate"
    last_error = ""
    tried = set()
    for rows in batches:
        for row in rows:
            number, station = row["no"], row["from_station"]
            if (number, station) in tried:
                continue
            tried.add((number, station))
            r.check()
            try:
                query = {"trainNumber": number, "trainStation": station, "depdate": day.isoformat(), "status": "dep"}
                result = (post("/api/train/status", query, production=True) if production
                          else post("/api/train/status", query))
                item, depart = select_train(result, number, day.isoformat())
            except CloudTrainUnavailable:
                raise
            except UiError as exc:
                last_error = str(exc)
                continue
            if (depart - dt.timedelta(minutes=WRITE_LEAD_MINUTES)).date() != day:
                continue
            if item.get("trainCancelled") is True or item.get("train_cancelled") is True or trip_delay(item)[0]:
                continue
            if needs_gate and not published_gate(item):
                continue
            return number, station, depart
    condition = "正点、触发窗口在当天且已公布检票口的" if needs_gate else "正点且触发窗口在当天的"
    detail = f"车次接口详情：{last_error}" if last_error else ""
    if not (origin and destination):
        detail += "填写出发地和目的地可查询同一路线的其他班次。"
    raise UiError(f"{day} {route} 暂未找到{condition}班次。{detail}")


def needed_slots(scenario_id):
    """这一次运行要占用几次下发额度。

    检票口变更先下发常态卡、再下发变更卡，两次都走同一个 intentId 的
    TACS 日限（`filter by limit, intentId=... 2 in day` 会直接丢弃第二次），
    所以只有「当天还剩 2 次」时才可能出卡；其余场景一次就够。
    """
    return 2 if scenario_id == "train_gate_change" else 1


def prepare_run(dev, scenario_id, params, log, control):
    """Choose an eligible trip before moving the device clock."""
    r = Runner(dev, control=control)
    today = device_date(dev)
    selected = str(params.get("travel_date") or "").strip()
    if selected and selected != today.isoformat():
        raise UiError("出发日期须与手机当前测试日一致，额度用满时会自动查找下一天。")
    r.check()
    row = read_counter(dev)
    count_day, count = None, 0
    if row:
        when, count = row
        if not isinstance(when, int) or not isinstance(count, int) or when < 0 or count < 0:
            raise UiError("手机上的火车提醒额度记录异常。")
        try:
            count_day = dt.datetime.fromtimestamp(when / 1000, fast_clock.device_timezone(dev)).date()
        except (OSError, OverflowError, ValueError) as exc:
            raise UiError("手机上的火车提醒额度日期异常。") from exc
    used = count if count_day == today else 0
    slots = needed_slots(scenario_id)
    if scenario_id == "train_first_show":
        # 有些 ROM 正常下发多次后仍无计数行，不能把空表解释成已用 0/2。
        if not row:
            log(f"{today} 未查到火车提醒日限记录，按手机实际下发结果判断")
            return {}
        if used >= DAILY_LIMIT:
            raise DailyQuotaFull(f"{today} 火车提醒共享额度已用 {used}/{DAILY_LIMIT}")
    log(f"{today} 火车提醒共享额度已用 {used}/{DAILY_LIMIT}，本次需要 {slots} 次")
    if used + slots <= DAILY_LIMIT:
        return {}
    tomorrow = today + dt.timedelta(days=1)
    log(f"当天额度不够（已用 {used}，需要 {slots}），正在查询 {tomorrow} 的合格班次")
    try:
        production = not uses_test_cloud(dev)
        number, station, depart = _next_trip(scenario_id, params, tomorrow, r, production=production)
    except UiError as exc:
        raise UiError(
            f"当天火车提醒共享额度已用 {used}/{DAILY_LIMIT}，本次运行需要 {slots} 次下发"
            f"，顺延到 {tomorrow} 也没有可用班次：{exc}"
        ) from exc
    lead = GATE_SMS_LEAD_MINUTES if scenario_id == "train_gate_change" else WRITE_LEAD_MINUTES
    start = depart - dt.timedelta(minutes=lead)
    r.check()
    set_system_datetime(dev, r, start.date(), start.hour, start.minute)
    if device_date(dev) != tomorrow:
        raise UiError(f"手机日期未切换到 {tomorrow}，无法运行所选车次。")
    dispatch(dev, r, "TIME_TICK")
    pause(r, 2)
    log(f"已顺延到 {tomorrow}，使用 {number} {station} {depart:%H:%M} 发车")
    return dict(travel_date=tomorrow.isoformat(), train_no=number, train_station=station,
                dep_city="", arr_city="")
