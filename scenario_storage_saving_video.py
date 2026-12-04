"""视频省存储卡片（PhoneMaster 低存储「视频压缩」建议卡）。

触发链路（2026-12-02 在 TECNO LK7k 上实测钉死，全真实路径，无直投）
==============================================================
1. 灭屏任务（ClientTaskService 的 ur.i）里 PhoneMaster 跑低存储扫描；m.u() 先把
   remindSize（/data 可用 MB）与四档垃圾卡阈值比一遍，都不命中时把 "23"（图片压缩）
   与 "24"（视频压缩）插进扫描列表；m.w(idx) 按类型白名单决定扫不扫：
   "23" 要 wo/b.S0()、'24' 要 wo/b.V0()（= getprop ro.tr_video.videocompress.feature.support）。
2. m.g(size, idx) 是扫描结束回调：type=="23" 写 sp image_compress_size，
   "24" 写 video_compress_size，然后按 mid/low 三档阈值决定是否发卡
   （low 档对 "23"/"24" 无条件放行）。此时 logcat 打
   "LowStorageScan: startFinish2  <m.i 下标>"（**这个下标是扫描列表下标，不是类型码**）。
3. 解锁回桌面（USER_PRESENT）后 j.j(Context) → j.l() 读两个 sp 判档位：
   可用/标称总容量 <0.2（C）走 7 天频控 + 10% 总量闸门；>=0.2（A/B）先过 3 天频控，
   再按总容量档位比「可压缩量」阈值（l1.c = 1e9）。档位比的是 n6.g()（标称容量，
   向上取整到 2 的幂 GB，和卡面分母一致）：
       < 64G  -> 1G 档
       < 128G -> 2G 档
       < 256G -> 3G 档（X6766 99.4G / X6895 都报 128G，落这档）
       >= 256G -> 5G 档（LK7k 223G 报 256G，落这档；实测阈值 5.0 GB）
   过线后 type 取 "23"/"24"，调 u.l(type, size, jumpType) 真发 AITIPS_STORAGE 卡。
4. launcher 从 TACS 拉到 transsion.intent.aitips.AITIPS_STORAGE（serviceId 00211，
   卡名 Aitips_Storage），视频卡卡面标题「视频压缩」。

实测证据（LK7k，标称 256G，可用 39% → B 档）
==========================================
    15:14:21.023 V/LowStorageScan: remindSize  94002
    15:14:21.030 V/LowStorageScan: TEN 0 0 / twenty 0 0 / dialog 0 0 / fifty 0 0
    15:14:21.032 V/LowStorageScan: startScanImp    0   23
    15:14:21.043 V/LowStorageScan: scanFinish  0   0
    15:14:21.045 V/LowStorageScan: conformSize   23   0
    15:14:21.045 V/LowStorageScan: startFinish3    0
    15:14:21.045 V/LowStorageScan: startScanImp    1   24
    15:14:21.093 V/LowStorageScan: scanFinish  1   5461373233
    15:14:21.096 V/LowStorageScan: conformSize   24   5461373233
    15:14:21.096 E/phonemaster_log: LowStorageScan: startFinish2    1
    15:15:07.829 I/TAB.IntentDispatcher: dataToBrain:intentId=transsion.intent.aitips.AITIPS_STORAGE
                                  code=0 serviceInstanceId=00211 dataVersion=1 businessDataLen=914
    15:15:09.536 I/SuggestionServiceCard: [...AITIPS_STORAGE...] onShow ...
    截图卡面：视频压缩 / 5.46 GB / 93.99 GB/256 GB

⚠ 早期（2026-12-01）曾把 j.l 尾段的指令表读成「type=24 写死 return null、视频卡不发」，
  这是误读；真机已经出了视频压缩卡。以实测为准，别再引用那条结论。

素材要求（必须真实可解码，否则 VIDEO_COMPRESS 2 毫秒就 FINISHED）
============================================================
- 扩展名 {3gp,mp4,avi,mkv,mov,mts}，MediaStore 里有记录（content://media/external/video/media），
  MediaMetadataRetriever 能取到首帧，分辨率低于 min(1440, 系统能力)。
- PC 端没有系统 ffmpeg，但装了 imageio_ffmpeg（自带 ffmpeg 9.0.2 可执行文件）。
  用 testsrc2 1280x720 @40Mbps CBR 造 210 秒 mp4，单条约 1.05GB，编码约 6 秒/条。
- 实测估算可省 ≈ 0.87 × 原始大小（1280x720 40Mbps → 720p 4.4Mbps）。
- 视频总量必须 < 总容量 10%（j.l 的硬闸门），否则不发卡。

素材与水位
==========
- 视频落到 /sdcard/Movies/StorageSaving（只删自己造的），入库靠
  content call --uri content://media --method scan_volume --arg external_primary。
- 填充仍用 /data/local/tmp 的 1GiB 块（与 /data 同分区，任何扫描器都看不见）。
- A/B 两档走 tier 比较（同一段代码），C 档（可用<20%）走 7 天频控 + 10% 闸门那条支路。
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import time

import card_probe
from phone_ctl import Device, UiError
from scenario_birthday import Runner, _cli_emit, _prepare

from scenario_storage_saving import (
    BANDS,
    GIB,
    PM_PKG,
    _add_fillers,
    _del_fillers,
    _df,
    _dispatched,
    _fill_to,
    _filler_count,
    _image_bytes,
    _launch_pm,
    _logcat,
    _media_scan,
    _nominal_total,
    _remind_detail,
    _scan_detail,
    _scan_finished,
    _screen_off,
    _set_log_tags,
    _wake_unlock_home,
    _wait_card,
    _wait_scan,
)

# 自己造的视频落地目录（只删这里，绝不碰用户相册/录屏）
VIDEO_DIR = "/sdcard/Movies/StorageSaving"
VIDEO_PREFIX = "sv"

# 只认视频卡。图片压缩卡和它同链路、可能同屏，混在一起会把「图片压缩」误判成成功
VIDEO_KEYWORDS = ("视频压缩", "Video Compression", "ضغط الفيديو")
# 同时留着图片关键词，用于出不来视频卡时报告「实际看到的是哪张」
ANY_KEYWORDS = VIDEO_KEYWORDS + ("图片压缩", "Compress Images", "ضغط الصور")

# 实测可省 ≈ 0.87 × 原始大小（testsrc2 1280x720@40M 估成 720p 4.4M）
SAVING_RATIO = 0.87
# 单条素材时长（秒）与目标体积（40Mbps CBR ≈ 5 MB/s，210s ≈ 1.05GB）
CLIP_SEC = 210
CLIP_BYTES = 1050 * 1000 * 1000
# 目标可省量 = 档位阈值 × 该系数（留 60% 余量，估算波动时不至于刚好卡线）
TARGET_MARGIN = 1.6
# 视频总量占标称总容量的上限（硬闸门 10%，留 1% 余量）
VIDEO_SHARE_LIMIT = 0.09


def _ffmpeg():
    """定位 ffmpeg：环境变量 > imageio_ffmpeg 自带 > PATH。"""
    exe = os.environ.get("PHONE_REMOTE_FFMPEG")
    if exe and os.path.isfile(exe):
        return exe
    try:
        import imageio_ffmpeg

        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.isfile(p):
            return p
    except Exception:  # noqa: BLE001 —— 没装就退回 PATH
        pass
    p = shutil.which("ffmpeg")
    if p:
        return p
    raise UiError(
        "找不到 ffmpeg，造不了视频素材。装 imageio-ffmpeg（pip install imageio-ffmpeg）"
        "或把 ffmpeg.exe 放进 PATH，也可以用环境变量 PHONE_REMOTE_FFMPEG 指定。"
    )


def _tier_threshold(nominal_total):
    """复刻 l1.c = 1e9 的档位阈值：<64G→1G，<128G→2G，<256G→3G，else 5G。

    入参是 _nominal_total() 的标称容量（n6.g()，2 的幂 GB），不是 df 的原始字节数 ——
    j.l 里比的就是 n6.g()，卡面分母也用它。
    """
    g = nominal_total / 1e9
    if g < 64:
        return int(1 * 1e9)
    if g < 128:
        return int(2 * 1e9)
    if g < 256:
        return int(3 * 1e9)
    return int(5 * 1e9)


def _video_rows(dev):
    """MediaStore 里的视频行 [(size, path)]。"""
    out = dev.shell_timeout(
        "content query --uri content://media/external/video/media "
        "--projection _size:_data",
        timeout=90,
    ) or ""
    rows = []
    for line in out.splitlines():
        if "_size=" not in line:
            continue
        seg = line.split("_size=", 1)[1]
        num = ""
        for ch in seg:
            if ch.isdigit():
                num += ch
            else:
                break
        path = ""
        if "_data=" in line:
            path = line.split("_data=", 1)[1].strip()
        if num:
            rows.append((int(num), path))
    return rows


def _own_bytes(rows):
    """只统计本场景目录里的视频字节。"""
    return sum(sz for sz, p in rows if VIDEO_DIR in (p or ""))


def _top_up_videos(dev, r, target_bytes, limit_bytes):
    """把 MediaStore 视频总量补到 target_bytes；超过 10% 闸门就清掉自己造的重来。

    设备上已有的视频（比如上一轮留下的、或用户自己录的）**直接复用**：造素材
    + push 3~6GB 要 3~5 分钟，能复用就别重造。只有残留撑破 10% 硬闸门才删。
    """
    r.step("准备素材：堆够可压缩的视频")
    rows = _video_rows(dev)
    total = sum(sz for sz, _ in rows)
    own = _own_bytes(rows)
    r.log("设备现有视频 %.2f GB（其中本场景 %d 条 / %.2f GB）；目标 %.2f GB，闸门 %.2f GB"
          % (total / GIB, len(rows), own / GIB, target_bytes / GIB, limit_bytes / GIB))

    if total > limit_bytes and own:
        r.log("视频总量 %.2f GB 超过 10%% 闸门 %.2f GB，清掉本场景自己的素材后重扫"
              % (total / GIB, limit_bytes / GIB))
        dev.shell("rm -rf " + VIDEO_DIR)
        _media_scan(dev, r)
        rows = _video_rows(dev)
        total = sum(sz for sz, _ in rows)
        own = _own_bytes(rows)
        r.log("清理后设备视频 %.2f GB" % (total / GIB))
    if total > limit_bytes:
        raise UiError(
            "设备上已有视频 %.2f GB，超过总容量 10%% 的硬闸门（上限 %.2f GB），"
            "PhoneMaster 不会发压缩卡；请先清理设备视频或换一台设备"
            % (total / GIB, limit_bytes / GIB)
        )
    if total >= target_bytes:
        r.ok("复用设备上已有视频 %.2f GB（可省约 %.2f GB）"
             % (total / GIB, total * SAVING_RATIO / GIB))
        return total

    need = target_bytes - total
    count = max(1, int(math.ceil(need / CLIP_BYTES)))
    if total + count * CLIP_BYTES > limit_bytes:
        count = max(1, int((limit_bytes - total) // CLIP_BYTES))
        r.log("剩余空间/闸门只够再放 %d 条视频（%.2f GB）" % (count, count * CLIP_BYTES / GIB))

    r.log("本地用 ffmpeg 造 %d 条 %ds 的 1280x720@40M CBR 视频（单条约 %.2f GB）"
          % (count, CLIP_SEC, CLIP_BYTES / GIB))
    exe = _ffmpeg()
    tmpdir = tempfile.mkdtemp(prefix="ss_video_")
    try:
        for i in range(count):
            p = os.path.join(tmpdir, "%s%04d.mp4" % (VIDEO_PREFIX, i))
            cmd = [
                exe, "-y", "-f", "lavfi",
                "-i", "testsrc2=size=1280x720:r=30:d=%d" % CLIP_SEC,
                "-c:v", "libx264", "-preset", "ultrafast",
                "-b:v", "40M", "-minrate", "40M", "-maxrate", "40M", "-bufsize", "40M",
                "-x264-params", "nal-hrd=cbr:force-cfr=1",
                "-pix_fmt", "yuv420p", p,
            ]
            r.check()
            subprocess.run(cmd, capture_output=True, timeout=1800)
            if not os.path.isfile(p) or os.path.getsize(p) < 100 * 1000 * 1000:
                raise UiError("ffmpeg 造视频失败（产物不存在或过小）：" + p)
            r.tick(max(1, count - i - 1))
            r.log("已造 %d/%d 条：%.2f GB" % (i + 1, count, os.path.getsize(p) / GIB))
        dev.shell("mkdir -p " + VIDEO_DIR)
        subprocess.run(
            ["adb", "-s", getattr(dev, "serial", ""), "push", tmpdir + "/.", VIDEO_DIR + "/"],
            capture_output=True, timeout=3600, check=True,
        )
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    _media_scan(dev, r)
    total = sum(sz for sz, _ in _video_rows(dev))
    for _ in range(6):
        if total >= target_bytes * 0.9:
            break
        time.sleep(3.0)
        r.check()
        total = sum(sz for sz, _ in _video_rows(dev))
    if total < target_bytes * 0.8:
        r.log("视频入库偏少（%.2f GB），再扫一遍" % (total / GIB))
        _media_scan(dev, r)
        total = sum(sz for sz, _ in _video_rows(dev))
    r.ok("设备视频总量 %.2f GB（可省约 %.2f GB）"
         % (total / GIB, total * SAVING_RATIO / GIB))
    return total


def _check_image_branch(dev, r, threshold):
    """提醒：图片可压缩量一旦超过档位阈值，PhoneMaster 会先发「图片压缩」卡。"""
    try:
        img = _image_bytes(dev)
    except Exception as exc:  # noqa: BLE001 —— 统计失败不该拖垮场景
        r.log("图片总量统计失败（不影响视频卡判定）：%s" % exc)
        return 0
    if img * 0.33 >= threshold:
        # 实测（LK7k，256G 档阈值 5G）：图片可压缩量也过阈值时 j.l 判 showType release，
        # 两张卡都不发 —— 不是"优先发图片卡"，必须先清掉图片素材才能出视频卡
        r.log("⚠ 设备图片 %.2f GB（可压缩约 %.2f GB）也超过档位阈值 %.1f GB，"
              "PhoneMaster 会判 release、两张卡都不发，需要先清空图片素材"
              % (img / GIB, img * 0.33 / GIB, threshold / 1e9))
    else:
        r.log("设备图片 %.2f GB（可压缩约 %.2f GB，低于阈值 %.1f GB），会把视频卡让出来"
              % (img / GIB, img * 0.33 / GIB, threshold / 1e9))
    return img


def run(dev=None, emit=None, *, band="B", wait_sec=90, scan_sec=300,
        hour=10, minute=0, reset_freq=1, unlock_retries=3,
        control=None, confirm_fn=None, ask_fn=None):
    """跑一次「视频省存储」卡片场景。

    参数
    ----
    band          A / B / C：可用空间 >50% / 20%~50% / <20%
    wait_sec      解锁回桌面后等卡片出现的秒数
    scan_sec      灭屏后等低存储扫描结束的秒数（超时也继续解锁看卡）
    hour/minute   把系统时间调到几点几分（规格要求 10 点之后）
    reset_freq    1=先 pm clear PhoneMaster 复位发卡频控（推荐），0=保留
    """
    dev = dev or Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    key = str(band or "B").strip().upper()[:1]
    if key not in BANDS:
        raise UiError("band 只能是 A / B / C，收到：" + repr(band))
    band = key
    try:
        wait_sec = max(20, min(240, int(wait_sec)))
    except (TypeError, ValueError):
        wait_sec = 90
    try:
        scan_sec = max(30, min(600, int(scan_sec)))
    except (TypeError, ValueError):
        scan_sec = 300
    try:
        hour, minute = int(hour), int(minute)
    except (TypeError, ValueError):
        hour, minute = 10, 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise UiError("时间不合法：%r:%r" % (hour, minute))

    result = {
        "band": band,
        "band_label": BANDS[band]["label"],
        "wait_sec": wait_sec,
        "scan_sec": scan_sec,
        "target_time": "%02d:%02d" % (hour, minute),
        "media": "视频压缩（type=24）",
    }
    card_text = None
    dispatched = None
    scan_line = None

    try:
        _prepare(dev, r)
        total, free = _df(dev)
        nominal = _nominal_total(total)
        threshold = _tier_threshold(nominal)
        r.log("/data 总 %.2f GB，可用 %.2f GB，标称 %.0f GB，档位阈值 %.1f GB"
              % (total / GIB, free / GIB, nominal / 1e9, threshold / 1e9))
        result["nominal_total_bytes"] = nominal
        result["tier_threshold_bytes"] = threshold

        target_saving = int(threshold * TARGET_MARGIN)
        limit = int(nominal * VIDEO_SHARE_LIMIT)
        # 视频原始体积 = 目标可省量 / 0.87
        video_bytes = _top_up_videos(dev, r, int(target_saving / SAVING_RATIO), limit)
        result["video_total_bytes"] = video_bytes
        result["video_compress_bytes"] = int(video_bytes * SAVING_RATIO)
        result["image_total_bytes"] = _check_image_branch(dev, r, threshold)

        r.step("调整剩余空间到 " + BANDS[band]["label"])
        target_free = int(nominal * BANDS[band]["free"])
        free = _fill_to(dev, r, target_free)
        pct = free / nominal if nominal else 0
        r.ok("可用 %.2f GB（%.1f%% of %.0f GB）" % (free / GIB, pct * 100, nominal / 1e9))
        result["free_bytes"] = free
        result["free_pct"] = round(pct * 100, 1)

        r.step("把系统时间调到 %02d:%02d 之后" % (hour, minute))
        from scenario_birthday import device_date, set_system_datetime  # 延迟导入，减少循环依赖风险

        today = device_date(dev)
        now_hm = (dev.shell("date '+%H:%M'") or "").strip()
        try:
            _hh, _mm = [int(x) for x in now_hm.split(":")[:2]]
        except (TypeError, ValueError):
            _hh, _mm = -1, -1
        if _hh >= 0 and (_hh, _mm) >= (hour, minute):
            r.ok("设备时间 %s 已在 %02d:%02d 之后，保持不动" % (now_hm, hour, minute))
            result["time_shifted"] = False
        else:
            set_system_datetime(dev, r, today, hour, minute)
            result["time_shifted"] = True
        result["trigger_date"] = str(today)
        result["device_time_before"] = (dev.shell("date '+%Y-%m-%d %H:%M:%S'") or "").strip()

        _launch_pm(dev, r, bool(reset_freq))
        _set_log_tags(dev, r)

        dev.shell("logcat -c")
        _screen_off(dev, r)
        scan_line = _wait_scan(dev, r, scan_sec)
        result["scan_line"] = scan_line
        result["scan_detail"] = _scan_detail(dev)
        if not scan_line:
            r.log("等扫描超时（%ds），仍继续解锁看卡" % scan_sec)
        else:
            r.log("扫描过程：" + " | ".join(result["scan_detail"][-4:]))

        _wake_unlock_home(dev, r, unlock_retries)
        card_text, dispatched = _wait_card(dev, r, wait_sec,
                                           keywords=VIDEO_KEYWORDS, tag="视频压缩卡")
        result["card_text"] = card_text
        result["dispatched"] = dispatched

        if not card_text:
            # j.l() 的发卡判定（compressTips / startShowCardWith）：type 为空 = 扫出量了
            # 但判 release 不发卡（最常见原因是图片可压缩量也过了阈值，两张互相抵消）
            result["remind_detail"] = _remind_detail(dev)
            if result["remind_detail"]:
                r.log("发卡判定：" + " | ".join(result["remind_detail"][-3:]))
            # 没出视频卡时看一眼同屏是不是图片压缩卡，便于直接判断走错分支
            other = card_probe.find_card_fast(dev, ANY_KEYWORDS, log=r.log, flips=2)
            if other is not None:
                r.log("同屏看到的是「%s」，不是视频卡" % other.text)
                result["other_card"] = other.text

        if card_text:
            if getattr(r, "pre_hit", None) is None:
                r.pre_hit = card_probe.CardHit(
                    where="home", text=card_text, keyword=card_text, texts=[card_text]
                )
            if r.confirm_fn is not None:
                try:
                    if not r.confirm():
                        r.log("卡片已认到，但自动入库没成功（卡片库可能仍是旧图）")
                except UiError:
                    raise
                except Exception as exc:  # noqa: BLE001 —— 入库失败不该判场景失败
                    r.log("卡片已认到，入库流程抛错（不影响触发判定）：%s" % exc)
            ok = True
        elif r.confirm_fn is not None:
            ok = bool(r.confirm())
        else:
            ok = False
        result["confirmed_ok"] = ok
        if not ok:
            raise UiError(
                "没等到视频压缩卡（band=%s，可用 %.1f%%，视频可省约 %.2f GB，阈值 %.1f GB）；"
                "扫描行：%s；过程：%s；派发：%s%s"
                % (band, result.get("free_pct", 0),
                   result.get("video_compress_bytes", 0) / GIB, threshold / 1e9,
                   scan_line, " | ".join(result.get("scan_detail") or [])[-260:], dispatched,
                   "；同屏是「%s」" % result["other_card"] if result.get("other_card") else "")
            )

        result["ok"] = True
        result["triggered"] = True
        result["summary"] = (
            "%s：可用 %.1f%%、视频可省 %.2f GB（阈值 %.1f GB），卡面「%s」"
            % (result["band_label"], result.get("free_pct", 0),
               result.get("video_compress_bytes", 0) / GIB, threshold / 1e9, card_text)
        )
        return result
    finally:
        try:
            result["device_time_after"] = (dev.shell("date '+%Y-%m-%d %H:%M:%S'") or "").strip()
        except Exception:  # noqa: BLE001
            pass
        result["steps"] = r._no
        try:
            dev.stayon(False)
        except Exception:  # noqa: BLE001
            pass


if __name__ == "__main__":
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="视频省存储卡片")
    ap.add_argument("--band", default="B", choices=["A", "B", "C"])
    ap.add_argument("--wait-sec", type=int, default=90)
    ap.add_argument("--scan-sec", type=int, default=300)
    ap.add_argument("--hour", type=int, default=10)
    ap.add_argument("--minute", type=int, default=0)
    ap.add_argument("--no-reset", action="store_true")
    ap.add_argument("--serial", default="")
    ns = ap.parse_args()
    try:
        out = run(
            Device(serial=ns.serial) if ns.serial else None,
            emit=_cli_emit, band=ns.band, wait_sec=ns.wait_sec, scan_sec=ns.scan_sec,
            hour=ns.hour, minute=ns.minute, reset_freq=0 if ns.no_reset else 1,
        )
        print("")
        print("完成：", out)
    except UiError as exc:
        print("")
        print("失败：" + str(exc), file=sys.stderr)
        sys.exit(1)
