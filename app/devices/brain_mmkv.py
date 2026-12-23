r"""直接读写 atomicbrain 的 MMKV 缓存 brain_SP（KPLC 停电数据）。

## 为什么需要它

64380（停电省电建议）与 64381（停电恢复）在 rule/engine/business/k;->h() 里
**只读本地缓存**，不查网络：

    h.d(date)  → kplc_outages_fetch_time 在 7 天内 且 kplc_outages_cache_date == date
    h.e()      → kplc_outages_json（List<KplcOutageItem>）
    h.f()      → kplc_resident_area 或 kplc_location_semantic_json 里的县代码

blackout/d;->a(item, keywords) 只有两种命中：keyword 形如 KE-\d+ 时比
county/region（STRONG），否则比 area/region（WEAK）。而 64380 的
d.c()、64381 的 d.f() 都要求 **STRONG**；上游真实 KPLC 公告的 county 永远
是空或 "PARTS OF XXX COUNTY"，noticeId 是纯数字 —— 结构上不可能 STRONG。

所以真实链路要出这两张卡，只能由我们把「本地缓存」写成含 county="KE-30"
的公告（县代码来自 TCE 的 kplc_location_semantic_json，与设备真实常住区一致）。
之后规则引擎照常真实评估、TPK 照常真实渲染，没有走 DebugService 直投。

## MMKV 文件格式（与 tce_county.py 实测同构）

    [u32 size][u32 seed]
    (varint keyLen)(key)(varint recordLen)(payload)*    # 同一 key 可重复，读最后一条
    余下补 \x00 到 4096 的整数倍

- size = body 长度 + 4。
- 字符串值：payload = varint(len) + utf8 bytes（等价于 tce_county.build_string_entry）。
- 长整型：payload = varint(value) 本身，recordLen 就是它的字节数（没有内层长度）。
- .crc 前 4 字节 = crc32(data[4:4+size]) 小端。
- seed 是 MMKV 的随机数，不是校验值；沿用原文件的即可。

## 写入顺序

pm clear com.transsion.atomicbrain 会删掉 brain_SP，所以**必须先 clear 再写**。
写完再走 dispatch 通道注入电池（会重新拉起进程，MMKV 追加写、不丢我们的键）。
"""
from __future__ import annotations

import json
import os
import struct
import tempfile
import time

from app.devices.phone_ctl import Device, UiError
from app.domain.tce_county import (_adb, _push, _shell_chain, _varint_read, _varint_write,
                        crc_file)

BRAIN_PKG = "com.transsion.atomicbrain"
MMKV_DIR = f"/data/user_de/0/{BRAIN_PKG}/files/mmkv"
BRAIN_FILE = f"{MMKV_DIR}/brain_SP"
STAGE_DIR = "/data/local/tmp"

KEY_OUTAGES_JSON = "kplc_outages_json"
KEY_FETCH_TIME = "kplc_outages_fetch_time"
KEY_CACHE_DATE = "kplc_outages_cache_date"
KEY_RESIDENT_AREA = "kplc_resident_area"
KEY_SEMANTIC_JSON = "kplc_location_semantic_json"


def build_string_entry(key: str, text: str) -> bytes:
    kb = key.encode("utf-8")
    vb = text.encode("utf-8")
    payload = _varint_write(len(vb)) + vb
    return _varint_write(len(kb)) + kb + _varint_write(len(payload)) + payload


def build_long_entry(key: str, value: int) -> bytes:
    kb = key.encode("utf-8")
    payload = _varint_write(int(value))
    return _varint_write(len(kb)) + kb + _varint_write(len(payload)) + payload


def parse_records(data: bytes) -> list[tuple[str, bytes]]:
    """把 brain_SP 拆成 (key, payload) 列表，payload 原样保留以便无损重写。"""
    if len(data) < 8:
        return []
    size = struct.unpack("<I", data[:4])[0]
    end = min(4 + size, len(data))
    out: list[tuple[str, bytes]] = []
    i = 8
    while i < end:
        try:
            klen, i = _varint_read(data, i)
            key = data[i:i + klen].decode("utf-8", "replace")
            i += klen
            rlen, i = _varint_read(data, i)
            payload = data[i:i + rlen]
            i += rlen
        except (IndexError, UnicodeDecodeError):
            break
        out.append((key, payload))
    return out


def _pull(dev: Device, remote: str, local: str) -> bool:
    proc = _adb(dev, "pull", remote, local)
    return proc.returncode == 0 and os.path.exists(local) and os.path.getsize(local) > 8


def _app_uid(dev: Device) -> str:
    out = dev.shell(f"dumpsys package {BRAIN_PKG} | grep -m1 'userId='") or ""
    for token in out.replace("=", " ").split():
        if token.isdigit() and len(token) >= 4:
            return token
    out = (dev.shell(f"stat -c %u /data/user_de/0/{BRAIN_PKG}") or "").strip()
    if out.isdigit():
        return out
    raise UiError("拿不到 com.transsion.atomicbrain 的 uid")


def read_records(dev: Device) -> tuple[int, list[tuple[str, bytes]]]:
    """拉回当前 brain_SP，返回 (seed, records)。文件不存在时返回 (0, [])。"""
    tmpdir = tempfile.mkdtemp(prefix="brain_mmkv_")
    local = os.path.join(tmpdir, "brain_SP")
    try:
        if not _pull(dev, BRAIN_FILE, local):
            return 0, []
        with open(local, "rb") as fh:
            data = fh.read()
        seed = struct.unpack("<I", data[4:8])[0] if len(data) >= 8 else 0
        return seed, parse_records(data)
    finally:
        try:
            os.unlink(local)
        except OSError:
            pass
        try:
            os.rmdir(tmpdir)
        except OSError:
            pass


def build_brain_bytes(records: list[tuple[str, bytes]], seed: int) -> tuple[bytes, int]:
    entries = []
    for key, payload in records:
        kb = key.encode("utf-8")
        entries.append(_varint_write(len(kb)) + kb + _varint_write(len(payload)) + payload)
    body = b"".join(entries)
    size = len(body) + 4
    raw = struct.pack("<I", size) + struct.pack("<I", seed or 0x2198B5ED) + body
    pages = max(4096, (len(raw) + 4095) // 4096 * 4096)
    return raw.ljust(pages, b"\x00"), size


def write_entries(dev: Device, r, entries: list[bytes], *, replace: tuple[str, ...] = (),
                  keep_existing: bool = True) -> None:
    """把 entries 写进 brain_SP（先按 replace 去掉同名旧记录），并让进程重载。

    keep_existing=True 时保留当前文件里的其它键（电池、时间片等状态）。
    """
    seed, records = read_records(dev) if keep_existing else (0, [])
    replaced = set(replace)
    kept = [(k, p) for k, p in records if k not in replaced]
    new_records: list[tuple[str, bytes]] = []
    for entry in entries:
        klen, pos = _varint_read(entry, 0)
        key = entry[pos:pos + klen].decode("utf-8", "replace")
        pos += klen
        _, pos = _varint_read(entry, pos)  # 跳过 recordLen，payload 原样保留
        new_records.append((key, entry[pos:]))
    data, size = build_brain_bytes(kept + new_records, seed)
    crc = crc_file(data, size)

    tmpdir = tempfile.mkdtemp(prefix="brain_mmkv_")
    local_bin = os.path.join(tmpdir, "brain_SP")
    local_crc = os.path.join(tmpdir, "brain_SP.crc")
    try:
        with open(local_bin, "wb") as fh:
            fh.write(data)
        with open(local_crc, "wb") as fh:
            fh.write(crc)
        remote_bin = f"{STAGE_DIR}/_brain_SP.bin"
        remote_crc = f"{STAGE_DIR}/_brain_SP.bin.crc"
        _push(dev, local_bin, remote_bin)
        _push(dev, local_crc, remote_crc)

        uid = _app_uid(dev)
        chain = (
            f"mkdir -p {MMKV_DIR}; "
            f"am force-stop {BRAIN_PKG} >/dev/null 2>&1; "
            "sleep 0.8; "
            f"kill -9 $(pidof {BRAIN_PKG}) 2>/dev/null; "
            "sleep 0.4; "
            f"cp {remote_bin} {BRAIN_FILE}; "
            f"cp {remote_crc} {BRAIN_FILE}.crc; "
            f"chown {uid}:{uid} {MMKV_DIR} {BRAIN_FILE} {BRAIN_FILE}.crc; "
            f"chmod 700 {MMKV_DIR} {BRAIN_FILE} {BRAIN_FILE}.crc; "
            "sync; "
            "echo BRAIN_MMKV_OK"
        )
        out = _shell_chain(dev, chain)
        if "BRAIN_MMKV_OK" not in out:
            raise UiError(f"写入 atomicbrain MMKV 失败：{out[:400]!r}")
        time.sleep(1.0)
        head = dev.shell(f"dd if={BRAIN_FILE} bs=1 count=8 2>/dev/null | od -An -tx1").strip()
        if r is not None:
            r.log(f"brain_SP 头 8 字节：{head}（{len(data)} 字节，{len(kept) + len(new_records)} 条记录）")
    finally:
        for path in (local_bin, local_crc):
            try:
                os.unlink(path)
            except OSError:
                pass
        try:
            os.rmdir(tmpdir)
        except OSError:
            pass
        _adb(dev, "shell", "rm", "-f", f"{STAGE_DIR}/_brain_SP.bin",
             f"{STAGE_DIR}/_brain_SP.bin.crc", timeout=30)


def _day_str(day) -> str:
    """接受 datetime.date 或 'yyyy-MM-dd' 字符串，统一成字符串。"""
    return day.isoformat() if hasattr(day, "isoformat") else str(day)


def outage_item(*, notice_id: int, county: str, region: str, area: str, day,
                start: str, end: str, title: str = "Power Maintenance Notice") -> dict:
    """按 blackout.c 的字段造一条公告。

    时间用带 +00:00 的 ISO 串：d;->D 走 Instant.parse().atZone(deviceZone).toLocalTime()，
    会按设备时区（Africa/Nairobi=EAT）换算成本地时间。
    """
    day = _day_str(day)
    return {
        "id": int(notice_id),
        "noticeId": int(notice_id),
        "region": region,
        "county": county,
        "area": area,
        "outageDate": f"{day}T00:00:00.000+00:00",
        "startTime": start,
        "endTime": end,
        "noticeTitle": title,
        "noticePublishedAt": f"{day}T00:00:00.000+00:00",
        "affectedCustomers": 0,
        "pdfUrl": "",
    }


def write_kplc_cache(dev: Device, r, *, day, items: list[dict],
                     county_code: str = "KE-30", county_name: str = "Nairobi",
                     clear_sent_marks: bool = True) -> None:
    """写入 KPLC 缓存四件套 + 常住区（县代码），供 64380/64381 真实评估。"""
    day = _day_str(day)
    now_ms = int(dev.shell("date +%s").strip()) * 1000
    semantic = {
        "countryCode": "KE",
        "recommendCountyCode": county_code,
        "recommendCountyName": county_name,
        "recommendType": "RESIDENT",
        "status": "OK",
        "timestamp": now_ms,
    }
    entries = [
        build_string_entry(KEY_OUTAGES_JSON, json.dumps(items, separators=(",", ":"))),
        build_long_entry(KEY_FETCH_TIME, now_ms),
        build_string_entry(KEY_CACHE_DATE, day),
        build_string_entry(KEY_RESIDENT_AREA, f"{county_code},{county_name}"),
        build_string_entry(KEY_SEMANTIC_JSON, json.dumps(semantic, separators=(",", ":"))),
    ]
    if clear_sent_marks:
        # 同一天重复跑要能再出卡：清掉「今天已发过」的标记
        entries.append(build_string_entry("kplc_warn_sent_date", ""))
    write_entries(dev, r, entries,
                  replace=(KEY_OUTAGES_JSON, KEY_FETCH_TIME, KEY_CACHE_DATE,
                           KEY_RESIDENT_AREA, KEY_SEMANTIC_JSON) +
                          (("kplc_warn_sent_date",) if clear_sent_marks else ()))
    if r is not None:
        r.ok(f"KPLC 缓存已写入：{len(items)} 条公告，目标日 {day}，县 {county_code}/{county_name}")
