"""只读当前 MMKV 有效区；不修改行程、点击或频控。"""
import datetime as dt
import json
import struct
import subprocess

from app.infra.runtime_paths import find_adb
from app.devices.phone_ctl import UiError


def decode_trips(blob):
    if len(blob) < 8:
        raise ValueError("MMKV 文件不完整")
    size = struct.unpack_from("<I", blob)[0]
    end = size + 4
    if size == 0:
        return []
    if end > len(blob):
        raise ValueError("MMKV 有效区超出文件长度")
    def varint(pos):
        value = shift = 0
        while pos < end and shift < 64:
            byte = blob[pos]; pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                return value, pos
            shift += 7
        raise ValueError("MMKV 长度字段无效")
    _, pos = varint(4)  # MMKV 容器占位长度；后续为顺序 key/value，末次写入有效。
    latest = None
    while pos < end:
        length, pos = varint(pos)
        key = blob[pos:pos+length]; pos += length
        length, pos = varint(pos)
        value = blob[pos:pos+length]; pos += length
        if pos > end:
            raise ValueError("MMKV 条目不完整")
        if key == b"flight_trips":
            latest = value
    if not latest:
        return []
    # MMKV 的 string 值还带一个 protobuf 长度前缀。
    start = latest.find(b"[")
    rows = json.loads(latest[start:])
    if not isinstance(rows, list):
        raise ValueError("flight_trips 不是列表")
    return rows


def read_trips(dev):
    try:
        result = subprocess.run([find_adb() or "adb", "-s", dev.serial, "exec-out", "cat",
            "/data/user_de/0/com.transsion.atomicbrain/files/mmkv/brain_SP"],
            capture_output=True, timeout=10, check=True)
        return decode_trips(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise UiError(f"无法只读确认航班原有状态，停止触发以保留频控：{exc}") from exc


def checkin_blocker(record, depart, lead_hours):
    if not record:
        return ""
    if record.get("closed"):
        return "该行程已关闭；保留原状态，不自动重建行程"
    if record.get("infoT6Clicked" if lead_hours == 6 else "infoT24Clicked"):
        return "该提醒已点击，保留点击与频控状态"
    created = int(record.get("createdAt") or 0)
    # 固件 17.00.00.122 的六小时前提醒抑制条件。
    point = depart - dt.timedelta(hours=6)
    point_ms = int(point.replace(tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp() * 1000)
    if lead_hours == 6 and created > point_ms:
        first = dt.datetime.fromtimestamp(created/1000, tz=dt.timezone(dt.timedelta(hours=8)))
        return (f"该行程首次入库 {first:%Y-%m-%d %H:%M:%S}，晚于提醒节点 {point:%Y-%m-%d %H:%M}；"
                "重复短信不会重建首入库时间，请选择符合窗口的航班或手填合适的计划时间")
    return ""
