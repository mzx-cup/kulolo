"""直接向 TceCountyResidentMgr 的 MMKV 注入常住区证据（绕开 Google 地理编码）。

## 为什么要这么干

停电卡要求 `TceService.queryLocationSemantic("power_outage_alert")` 返回
`KE-30/Nairobi`。正规调试入口 `INJECT_COUNTY_LOC` 只灌坐标，国家与县仍要
`resolveCounty` 用 `android.location.Geocoder` 反查。X6765 上 GMS 没有登录账号，
Geocoder 每次都抛：

    java.io.IOException: kndy: UNAUTHENTICATED: Could not retrieve spatula header
    → TceCountyResidentMgr: resolveCounty: Geocoder task failed
    → skip location: county resolve failed

于是证据一条都落不下、QUERY 永远 `UNKNOWN/NO_RECENT_LOCATION`。反编译确认
TceService 只有 7 个 debug action，没有任何「直接指定县」的入口，唯一能绕开
Geocoder 的地方是 `resolveCounty` 的**第一步**：MMKV 里的正缓存
`county_geo_<round(lat*100)>_<round(lng*100)>`，命中且 code 非空就直接返回
RegionHit，根本不调 Geocoder。

所以我们自己写这个键，再让管理器用正常流程（INJECT_COUNTY_LOC）把夜间证据和
当前点位落盘 —— 后面全是它自己的代码在跑，仍然是真实链路。

## MMKV 文件格式（实测反推，tce_county_resident_KE）

    [u32 size][u32 seed=0x07ffffff]
    (varint keyLen)(key)(varint recordLen)(varint valLen)(val)*
    余下补 \x00 到 4096 的整数倍

- `size` = body 长度 + 4（不是文件长度）。
- `recordLen` = valLen + varint(valLen) 的字节数。
- 字符串值本身还有一层 varint 长度前缀；整数直接 varint。
- 文件**必须按 4096 对齐**：进程 mmap 后按页追加，尾部不足一页会被截断，
  之前就踩过「header 说 1399 字节、文件只有 918 字节」导致 evidence 只读到一部分。
- `.crc` 是 4 字节小端 `crc32(data[4:4+size])`，同样补到 4096。

## 为什么要 pm disable + kill -9

TceService 是常驻系统应用，`am force-stop` 杀不掉；进程一直持有该 MMKV 的
mmap，直接 cp 会在几秒内被它内存里的旧数据回写覆盖。必须先
`pm disable --user 0` + `kill -9` 让进程死透，再 cp，最后 `pm enable` 拉起。
"""
from __future__ import annotations

import json
import os
import struct
import subprocess
import tempfile
import time
import zlib

from app.devices.phone_ctl import Device, UiError

TCE_PKG = "com.transsion.tranradionet"
MMKV_DIR = f"/data/user_de/0/{TCE_PKG}/files/mmkv"
COUNTY_FILE = f"{MMKV_DIR}/tce_county_resident_KE"
STAGE_DIR = "/data/local/tmp"


def _varint_read(buf: bytes, i: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, i
        shift += 7


def _varint_write(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def build_string_entry(key: str, text: str) -> bytes:
    kb = key.encode("utf-8")
    vb = text.encode("utf-8")
    payload = _varint_write(len(vb)) + vb
    return _varint_write(len(kb)) + kb + _varint_write(len(payload)) + payload


def build_file(entries: list[bytes], cap: int = 4096) -> tuple[bytes, int]:
    body = b"".join(entries)
    size = len(body) + 4
    raw = struct.pack("<I", size) + b"\xff\xff\xff\x07" + body
    pages = max(cap, (len(raw) + 4095) // 4096 * 4096)
    return raw.ljust(pages, b"\x00"), size


def crc_file(data: bytes, size: int) -> bytes:
    crc = zlib.crc32(data[4:4 + size]) & 0xFFFFFFFF
    return struct.pack("<I", crc).ljust(4096, b"\x00")


def _adb(dev: Device, *args: str, timeout: float = 120.0) -> subprocess.CompletedProcess:
    serial = getattr(dev, "serial", "")
    cmd = ["adb"] + (["-s", serial] if serial else []) + list(args)
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


def _push(dev: Device, local: str, remote: str) -> None:
    proc = _adb(dev, "push", local, remote)
    if proc.returncode != 0:
        raise UiError(f"adb push {local} 失败：{(proc.stderr or b'')[:300]!r}")


def _shell_chain(dev: Device, cmd: str, timeout: float = 90.0) -> str:
    if hasattr(dev, "shell_timeout"):
        return dev.shell_timeout(cmd, timeout=timeout)
    return dev.shell(cmd)


def device_ms(dev: Device) -> int:
    """设备自己的毫秒时间戳（场景会把设备时间拨到目标日，不能用 PC 的钟）。"""
    out = dev.shell("date +%s").strip()
    try:
        return int(out) * 1000
    except ValueError as exc:
        raise UiError(f"读不到设备时间：{out!r}") from exc


def geo_key(lat: float, lng: float) -> str:
    # Java 的 Math.round 与 Python round 对 .5 的处理不同，但本场景坐标不是 .5，
    # 这里按 Java 语义（四舍五入远离零）显式算，避免 -1.5 之类的边界翻车。
    def jround(v: float) -> int:
        return int(v + 0.5) if v >= 0 else -int(-v + 0.5)
    return f"county_geo_{jround(lat * 100)}_{jround(lng * 100)}"


def write_geo_cache(dev: Device, r, *, lat: float, lng: float,
                    code: str, name: str) -> None:
    """把 `code/name` 写成该坐标的 MMKV 正缓存，并让 TceService 重载。"""
    payload = json.dumps({"code": code, "name": name, "ts": device_ms(dev)},
                         separators=(",", ":"))
    data, size = build_file([build_string_entry(geo_key(lat, lng), payload)])
    crc = crc_file(data, size)

    tmpdir = tempfile.mkdtemp(prefix="tce_mmkv_")
    local_bin = os.path.join(tmpdir, "tce_ke.bin")
    local_crc = os.path.join(tmpdir, "tce_ke.bin.crc")
    try:
        with open(local_bin, "wb") as fh:
            fh.write(data)
        with open(local_crc, "wb") as fh:
            fh.write(crc)
        remote_bin = f"{STAGE_DIR}/_tce_geo.bin"
        remote_crc = f"{STAGE_DIR}/_tce_geo.bin.crc"
        # 先把两个文件推到 /data/local/tmp：push 本身要走一次 adb 往返（接近 1 秒），
        # 不能夹在「杀掉进程」和「cp 就位」之间。
        _push(dev, local_bin, remote_bin)
        _push(dev, local_crc, remote_crc)
        r.log(f"已把常住区正缓存推到 {remote_bin}（{os.path.getsize(local_bin)} 字节）")

        # 一条命令做完：禁包 → 杀进程 → cp → 修属主 → 重新启包。
        # 中间任何一步分开调用，都会给常驻进程留出回写 mmap 的机会。
        chain = (
            f"pm disable --user 0 {TCE_PKG} >/dev/null 2>&1; "
            "sleep 0.6; "
            f"kill -9 $(pidof {TCE_PKG}) 2>/dev/null; "
            "sleep 0.6; "
            f"cp {remote_bin} {COUNTY_FILE}; "
            f"cp {remote_crc} {COUNTY_FILE}.crc; "
            f"chown system:system {COUNTY_FILE} {COUNTY_FILE}.crc; "
            f"chmod 700 {COUNTY_FILE} {COUNTY_FILE}.crc; "
            "sync; "
            f"pm enable --user 0 {TCE_PKG} >/dev/null 2>&1; "
            "echo TCE_MMKV_OK"
        )
        out = _shell_chain(dev, chain)
        if "TCE_MMKV_OK" not in out:
            raise UiError(f"写入 TceService MMKV 失败：{out[:400]!r}")
        time.sleep(2.0)

        head = dev.shell(f"dd if={COUNTY_FILE} bs=1 count=8 2>/dev/null | od -An -tx1").strip()
        if not head:
            raise UiError("写入后读不到 tce_county_resident_KE，检查 adb root 与文件权限")
        r.log(f"MMKV 头 8 字节：{head}")
        r.ok(f"常住区正缓存已写入：{geo_key(lat, lng)} → {code}/{name}")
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
        _adb(dev, "shell", "rm", "-f",
             f"{STAGE_DIR}/_tce_geo.bin", f"{STAGE_DIR}/_tce_geo.bin.crc", timeout=30)
