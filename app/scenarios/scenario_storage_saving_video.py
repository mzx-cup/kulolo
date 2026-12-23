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
3. 解锁回桌面（USER_PRESENT）后 j.j(Context) → j.l() 读两个 sp 判档位
   （按 j.l 指令逐条核对，之前文档写反过）：
   - 可用/标称 <0.2（C）：7 天内发过卡不再发；否则比「可压缩量」阈值，
     标称 <=64G / <=128G / <=256G / >256G → 1G / 2G / 3G / 5G。
   - 0.2 <= 可用/标称 <0.5（B）：7 天频控；同表阈值 2G / 3G / 5G / 8G。
   - 可用/标称 >=0.5（A）：7 天频控；**不比压缩量阈值**，而是要求
     「图片总量 / 标称容量 >= 10%」或「视频总量 / 标称容量 >= 10%」。
   判定顺序固定：先图片（type="23"）后视频（type="24"）——同一台设备上图片素材
   过线时会先出「图片压缩」卡，视频场景必须先清掉图片场景自造的素材。
   过线后调 u.l(type, size, jumpType) 真发 AITIPS_STORAGE 卡。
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
- PC 端不一定有 ffmpeg：安装包不再自带（省 ~105 MB），第一次用到时由
  ffmpeg_tool.ensure() 下载到 %APPDATA%/phone-remote/bin/ffmpeg.exe（校验 sha256）。
  用 testsrc2 1280x720 @40Mbps CBR 造 210 秒 mp4，单条约 1.05GB，编码约 6 秒/条。
- 实测估算可省 ≈ 0.87 × 原始大小（1280x720 40Mbps → 720p 4.4Mbps）。
- 视频总量没有「<10% 才发卡」的限制；相反 B/C 档看的是可压缩量阈值，A 档要求
  视频总量 >= 标称容量 10%。之前视频 A「成功」没有本轮 PhoneMaster 派发日志，是
  轮播里残留的旧视频卡。_wait_card 现在要求 logcat 里有本轮的 sendAtomicCoreData。

素材与水位
==========
- 视频落到 /sdcard/Movies/StorageSaving（只删自己造的），入库靠
  content call --uri content://media --method scan_volume --arg external_primary。
- 填充仍用 /data/local/tmp 的 1GiB 块（与 /data 同分区，任何扫描器都看不见）。
- 三档规则见上；填水逻辑见 scenario_storage_saving.py 的 _scan_free_for（20~50GB）。
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import time

import app.cards.card_probe as card_probe
import app.infra.ffmpeg_tool as ffmpeg_tool
from app.devices.phone_ctl import Device, UiError
from app.scenarios.scenario_birthday import Runner, _cli_emit, _prepare

from app.scenarios.scenario_storage_saving import (
    A_MEDIA_SHARE,
    BANDS,
    GIB,
    MEDIA_DIR,
    PM_PKG,
    TEMPLATE_DIR,
    _add_fillers,
    _branch_threshold,
    _del_fillers,
    _df,
    _dir_image_stats,
    _dispatched,
    _drop_templates,
    _fill_to,
    _scan_free_for,
    _filler_count,
    _image_bytes,
    _launch_pm,
    _logcat,
    _media_scan,
    _nominal_total,
    _remind_detail,
    _scan_detail,
    _scan_finished,
    _wait_lowcfg,
    _screen_off,
    _set_log_tags,
    _wake_unlock_home,
    _wait_card,
    _wait_scan,
)
from app.scenarios.scenario_storage_saving import StorageFreqLimited, _freq_block_detail

# 自己造的视频落地目录（只删这里，绝不碰用户相册/录屏）
VIDEO_DIR = "/sdcard/Movies/StorageSaving"
VIDEO_PREFIX = "sv"

# 只认视频卡。图片压缩卡和它同链路、可能同屏，混在一起会把「图片压缩」误判成成功
VIDEO_KEYWORDS = ("视频压缩", "Video Compression", "ضغط الفيديو")
# 图片关键词只在没等到视频卡时报告「实际看到的是哪张」，绝不参与视频成功匹配
IMAGE_KEYWORDS = ("图片压缩", "Compress Images", "ضغط الصور")

# 实测可省 ≈ 0.87 × 原始大小（testsrc2 1280x720@40M 估成 720p 4.4M）
SAVING_RATIO = 0.87
# 单条素材时长（秒）与目标体积（40Mbps CBR ≈ 5 MB/s，210s ≈ 1.05GB）
CLIP_SEC = 210
CLIP_BYTES = 1050 * 1000 * 1000
# 目标可省量 = 档位阈值 × 该系数（留 60% 余量，估算波动时不至于刚好卡线）
TARGET_MARGIN = 1.6
# 本场景视频残留清理上限（不是发卡闸门，仅防止堆素材失控；A 档目标 0.11 在其内）
VIDEO_SHARE_LIMIT = 0.12


def _ffmpeg(report=None):
    """定位 ffmpeg：环境变量 > 状态目录里已下载的那份 > PATH > 现场下载。

    安装包不再带 ffmpeg（省 ~105 MB），第一次跑这个场景时由 ffmpeg_tool 下载并
    校验 sha256，之后一直复用。report 用来把下载进度写进运行日志。
    """
    try:
        return ffmpeg_tool.ensure(report)
    except ffmpeg_tool.FfmpegUnavailable as exc:
        raise UiError(str(exc)) from exc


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
    """只统计本场景目录里的视频字节。

    MediaStore 的 _data 给的是 /storage/emulated/0/Movies/StorageSaving/xxx.mp4，
    不是 /sdcard 前缀（VIDEO_DIR 是 /sdcard/...），直接拿 VIDEO_DIR 比永远 0，
    超过 10% 闸门时清理分支就永远不触发。按「Movies/StorageSaving/」尾段认。
    """
    tail = "Movies/StorageSaving/"
    return sum(sz for sz, p in rows if tail in (p or ""))


def _top_up_videos(dev, r, target_bytes, limit_bytes):
    """把 MediaStore 视频总量补到 target_bytes；残留超过 limit_bytes 才清掉重来。

    设备上已有的视频（比如上一轮留下的、或用户自己录的）**直接复用**；不够的部分
    本机并行 ffmpeg 造齐再一次性 push。target 已按档位算好：A 档 = 标称容量 11%，
    B/C 档 = 阈值 × TARGET_MARGIN / SAVING_RATIO。
    """
    r.step("准备素材：堆够可压缩的视频")
    rows = _video_rows(dev)
    total = sum(sz for sz, _ in rows)
    own = _own_bytes(rows)
    r.log("设备现有视频 %.2f GB（其中本场景 %d 条 / %.2f GB）；目标 %.2f GB，闸门 %.2f GB"
          % (total / GIB, len(rows), own / GIB, target_bytes / GIB, limit_bytes / GIB))

    if total > limit_bytes and own:
        r.log("视频总量 %.2f GB 超过本场景残留上限 %.2f GB，清掉本场景自己的素材后重扫"
              % (total / GIB, limit_bytes / GIB))
        dev.shell("rm -rf " + VIDEO_DIR)
        _media_scan(dev, r)
        rows = _video_rows(dev)
        total = sum(sz for sz, _ in rows)
        own = _own_bytes(rows)
        r.log("清理后设备视频 %.2f GB" % (total / GIB))
    if total > limit_bytes:
        raise UiError(
            "设备上已有视频 %.2f GB，超过本场景残留上限 %.2f GB（%.0f%% 标称容量），"
            "且不是本场景素材，无法自动清理；请先清理设备视频"
            % (total / GIB, limit_bytes / GIB, VIDEO_SHARE_LIMIT * 100)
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

    workers = max(1, min(6, (os.cpu_count() or 4) // 2, count))
    r.log("本地用 ffmpeg 并行 %d 路造 %d 条 %ds 的 1280x720@40M CBR 视频（单条约 %.2f GB）"
          % (workers, count, CLIP_SEC, CLIP_BYTES / GIB))
    exe = _ffmpeg(r.log)
    tmpdir = tempfile.mkdtemp(prefix="ss_video_")
    try:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        def _encode(i):
            p = os.path.join(tmpdir, "%s%04d.mp4" % (VIDEO_PREFIX, i))
            cmd = [
                exe, "-y", "-f", "lavfi",
                "-i", "testsrc2=size=1280x720:r=30:d=%d" % CLIP_SEC,
                "-c:v", "libx264", "-preset", "ultrafast",
                "-b:v", "40M", "-minrate", "40M", "-maxrate", "40M", "-bufsize", "40M",
                "-x264-params", "nal-hrd=cbr:force-cfr=1",
                "-pix_fmt", "yuv420p",
                "-vf", "hue=h=%d" % ((i * 37) % 360),
                "-metadata", "comment=ss-clip-%d-%d" % (int(time.time()), i),
                p,
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=1800)
            if (res.returncode != 0 or not os.path.isfile(p)
                    or os.path.getsize(p) < 100 * 1000 * 1000):
                tail = (res.stderr or b"").decode("utf-8", "replace")[-300:]
                raise UiError("ffmpeg 造视频失败（rc=%s）：%s %s"
                              % (res.returncode, p, tail))
            return i, os.path.getsize(p)

        pool = ThreadPoolExecutor(max_workers=workers)
        try:
            futs = [pool.submit(_encode, i) for i in range(count)]
            done = 0
            try:
                for fut in as_completed(futs):
                    _i, sz = fut.result()
                    done += 1
                    r.tick(max(1, count - done))
                    r.log("已造 %d/%d 条：%.2f GB（窗口内已完成编码）" % (done, count, sz / GIB))
                    r.check()
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
            pool.shutdown(wait=True)
        finally:
            try:
                pool.shutdown(wait=False, cancel_futures=True)
            except Exception:  # noqa: BLE001
                pass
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


def _clear_image_competition(dev, r, band, nominal):
    """先处理图片分支：j.l 先判 type=23（图片），图片过线就先发图片压缩卡，视频轮不到。

    - A 档：图片总量 >= 标称容量 10% 就先发图片卡；
    - B/C 档：图片可压缩量（约 0.33×总量）>= 本档阈值就先发图片卡。
    图片场景在 MEDIA_DIR 留下自造素材时清掉它并重扫 MediaStore；若有非本场景图片
    导致无法清理，直接报错说明。
    """
    img = _image_bytes(dev)
    threshold = _branch_threshold(nominal, band)
    if band == "A":
        risky = img >= nominal * 0.10
        cond = "图片总量 %.2f GB >= 10%% 标称容量 %.2f GB" % (img / GIB, nominal * 0.10 / GIB)
    else:
        risky = img * 0.33 >= threshold
        cond = ("图片可压缩量约 %.2f GB >= %s 档阈值 %.2f GB"
                % (img * 0.33 / GIB, band, threshold / 1e9))
    n, sz, _nxt = _dir_image_stats(dev)
    if risky:
        if n <= 0:
            raise UiError(
                "设备上已有图片 %.2f GB（%s），会先发图片压缩卡、视频卡出不来；"
                "且不是本场景 %s 的素材，无法自动清理，请先清掉图片素材"
                % (img / GIB, cond, MEDIA_DIR)
            )
        r.log("%s → 会先发图片压缩卡；清掉本场景自造图片 %d 张 / %.2f GB 后重扫"
              % (cond, n, img / GIB))
        dev.shell("rm -rf " + MEDIA_DIR)
        _media_scan(dev, r)
        img = _image_bytes(dev)
        r.log("清理后设备图片 %.2f GB（可压缩约 %.2f GB）" % (img / GIB, img * 0.33 / GIB))
    else:
        r.log("设备图片 %.2f GB（可压缩约 %.2f GB），不会抢在视频卡前面" % (img / GIB, img * 0.33 / GIB))
    if band == "A" and img >= nominal * 0.10:
        raise UiError("清理后图片仍 %.2f GB（>=10%% 标称容量），视频卡会被图片卡占位" % (img / GIB))
    if band != "A" and img * 0.33 >= threshold:
        raise UiError("清理后图片可压缩量仍 %.2f GB（>=阈值 %.2f GB），视频卡会被图片卡占位"
                      % (img * 0.33 / GIB, threshold / 1e9))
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
        threshold = _branch_threshold(nominal, band)
        if band == "A":
            r.log("/data 总 %.2f GB，可用 %.2f GB，标称 %.0f GB；A 档不比压缩量阈值，"
                  "要求视频总量 >= 10%% 标称容量（%.2f GB）"
                  % (total / GIB, free / GIB, nominal / 1e9, nominal * 0.10 / GIB))
        else:
            r.log("/data 总 %.2f GB，可用 %.2f GB，标称 %.0f GB；%s 档阈值 "
                  "视频可压缩量 >= %.1f GB（%d 天频控）"
                  % (total / GIB, free / GIB, nominal / 1e9, band,
                     threshold / 1e9, 3 if band == "C" else 7))
        result["nominal_total_bytes"] = nominal
        result["tier_threshold_bytes"] = threshold
        result["branch_threshold_bytes"] = threshold

        # j.l 先判图片（type=23）再判视频：先把图片素材竞争对手处理掉
        _drop_templates(dev, r)
        result["image_total_bytes"] = _clear_image_competition(dev, r, band, nominal)

        if band == "A":
            # A 档看视频总量 / 标称容量 >= 10%，目标 11% 留余量
            target_saving = int(nominal * A_MEDIA_SHARE)
            target_video_total = target_saving
            r.log("A 档视频总量目标 %.2f GB（10%% 闸门 = %.2f GB）"
                  % (target_video_total / GIB, nominal * 0.10 / GIB))
        else:
            target_saving = int(threshold * TARGET_MARGIN)
            target_video_total = int(target_saving / SAVING_RATIO)
        result["target_video_bytes"] = target_video_total
        limit = int(nominal * VIDEO_SHARE_LIMIT)
        # 视频原始体积 = 目标可省量 / 0.87（A 档就是目标总量）
        video_bytes = _top_up_videos(dev, r, target_video_total, limit)
        result["video_total_bytes"] = video_bytes
        result["video_compress_bytes"] = int(video_bytes * SAVING_RATIO)
        result["video_all_share_pct"] = round(video_bytes / nominal * 100, 2) if nominal else 0

        r.step("调整剩余空间到 " + BANDS[band]["label"])
        target_free = int(nominal * BANDS[band]["free"])
        scan_free = _scan_free_for(target_free)
        free = _fill_to(dev, r, scan_free)
        pct = free / nominal if nominal else 0
        r.ok("扫描水位：可用 %.2f GB（%.1f%% of %.0f GB）"
             % (free / GIB, pct * 100, nominal / 1e9))
        result["scan_free_bytes"] = free
        result["free_bytes"] = free
        result["free_pct"] = round(pct * 100, 1)

        r.step("把系统时间调到 %02d:%02d 之后" % (hour, minute))
        from app.scenarios.scenario_birthday import device_date, set_system_datetime  # 延迟导入，减少循环依赖风险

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

        _set_log_tags(dev, r)
        dev.shell("logcat -c")
        _launch_pm(dev, r, bool(reset_freq))
        _wait_lowcfg(dev, r, 45.0)

        _screen_off(dev, r)
        scan_line = _wait_scan(dev, r, scan_sec)
        result["scan_line"] = scan_line
        result["scan_detail"] = _scan_detail(dev)
        if not scan_line:
            r.log("等扫描超时（%ds），仍继续解锁看卡" % scan_sec)
        else:
            r.log("扫描过程：" + " | ".join(result["scan_detail"][-4:]))

        if abs(_df(dev)[1] - target_free) > GIB:
            r.step("把剩余空间调回 " + BANDS[band]["label"])
            free = _fill_to(dev, r, target_free)
            pct = free / nominal if nominal else 0
            r.ok("解锁水位：可用 %.2f GB（%.1f%% of %.0f GB）"
                 % (free / GIB, pct * 100, nominal / 1e9))
            result["free_bytes"] = free
            result["free_pct"] = round(pct * 100, 1)

        _wake_unlock_home(dev, r, unlock_retries)
        card_text, dispatched = _wait_card(dev, r, wait_sec,
                                           keywords=VIDEO_KEYWORDS, tag="视频压缩卡")
        result["card_text"] = card_text
        result["dispatched"] = dispatched
        if getattr(r, "stale_card_text", None):
            result["stale_card_text"] = r.stale_card_text

        if not card_text:
            # j.l() 的发卡判定（compressTips / startShowCardWith）：type 为空 = 扫出量了
            # 但判 release 不发卡（最常见原因是图片可压缩量也过了阈值，两张互相抵消）
            result["remind_detail"] = _remind_detail(dev)
            if result["remind_detail"]:
                r.log("发卡判定：" + " | ".join(result["remind_detail"][-3:]))
            freq_block = _freq_block_detail(dev)
            if freq_block:
                result["freq_blocked"] = freq_block
                r.log("频控拦截：" + freq_block)
                raise StorageFreqLimited(freq_block)
            # 没出视频卡时看一眼同屏是不是图片压缩卡，便于直接判断走错分支
            other = card_probe.find_card_fast(dev, IMAGE_KEYWORDS, log=r.log, flips=2)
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
            if band == "A":
                cond = ("视频总量 %.2f GB，需 >= %.2f GB（10%% 标称容量）"
                        % (result.get("video_total_bytes", 0) / GIB,
                           result.get("nominal_total_bytes", 0) * 0.10 / GIB))
            else:
                cond = ("视频可省约 %.2f GB，阈值 %.2f GB"
                        % (result.get("video_compress_bytes", 0) / GIB, threshold / 1e9))
            raise UiError(
                "没等到视频压缩卡（band=%s，可用 %.1f%%，%s）；扫描行：%s；过程：%s；"
                "派发：%s%s%s"
                % (band, result.get("free_pct", 0), cond,
                   scan_line, " | ".join(result.get("scan_detail") or [])[-260:], dispatched,
                   "；同屏是「%s」" % result["other_card"] if result.get("other_card") else "",
                   "；只看到疑似旧卡「%s」" % result["stale_card_text"]
                   if result.get("stale_card_text") else "")
            )

        result["ok"] = True
        result["triggered"] = True
        if band == "A":
            cond_sum = "视频总量 %.2f GB（%.1f%% 标称容量）" % (
                video_bytes / GIB, result.get("video_all_share_pct", 0))
        else:
            cond_sum = "视频可省约 %.2f GB（阈值 %.1f GB）" % (
                result.get("video_compress_bytes", 0) / GIB, threshold / 1e9)
        result["summary"] = (
            "%s：可用 %.1f%%、%s，卡面「%s」"
            % (result["band_label"], result.get("free_pct", 0), cond_sum, card_text)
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
