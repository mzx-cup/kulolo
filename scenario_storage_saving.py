"""图片省存储卡片（PhoneMaster 低存储「图片压缩」建议卡）。

视频那条已单独拆成 scenario_storage_saving_video.py（2026-12-02 在 LK7k 上实测能出
「视频压缩」卡）。本模块只负责图片分支，两个模块共用这里的素材 / 填水 / 灭屏 / 找卡骨架。

触发链路（已实测钉死）
======================
1. PhoneMaster 在灭屏任务（ur.i / ClientTaskService）里跑 GlobalScanManager，低存储分支先跑
   IMAGE_COMPRESS / VIDEO_COMPRESS 扫描，把「能省出多少」写进 sp（image_compress_size /
   video_compress_size）。
2. 扫描结束打 "LowStorageScan: startFinish2"，随后 j.l() 判定是否够格发卡。档位按
   「可用 / 标称总容量」算（n6.b() / n6.g()，分母是把 /data 总量向上取整到 2 的幂 GB，
   本机 99.4G -> 128G）：可用 <20% 走 C 档、20%~50% 走 B 档、>50% 走 A 档。
   A/C 档只卡「3 天 / 7 天」频控 + 「图片总量 < 总容量 10%」两道闸门；
   B 档额外要过容量档位（128G 档 = 图片可压缩量 >= 3G）。
3. 解锁回桌面后 launcher 从 TACS 拉到 transsion.intent.aitips.AITIPS_STORAGE
   （serviceId=00211，卡名 Aitips_Storage），卡面标题即「图片压缩」。

实测结论（X6766，/data 99.4G，标称 128G）
=========================================
- 图片可压缩量约为图片总量的 33%（策略压缩比 0.67），只统计 >=500KB、<50MP、未压缩 /
  非 MotionPhoto 的 jpg / png / bmp。
- 图片总量必须小于总容量的 10%（以 128G 为分母约 12.8G），因此本机可压缩量上限约 4.2G；
  B 档规格里写的「视频 / 图片 >5GB」在 128G 机型上物理不可达（10% 闸门先拦）。
- 目标可压缩量按容量档位算（TARGET_MARGIN × 档位阈值）：128G 机 3G 档 -> 目标 3.6G，
  256G 机 5G 档 -> 目标 6G（实测 LK7k 只堆 3.15G 时 j.l 打 showType release 不发卡，
  因为 5G 档要求 >=5G；按阈值自适应后才够）。
- 本场景只做「图片压缩」（type=23）这一条。视频卡是同一段代码的 "24" 分支，见
  scenario_storage_saving_video.py（需要真实可解码的视频容器，fallocate / screenrecord
  造的假素材过不了 VIDEO_COMPRESS 的 MediaMetadataRetriever 校验）。
- 素材必须**每张都不一样**（各推一张随机噪声 JPEG）。若只推一张母本再 cp 出 N 份，
  字节全一致，重复文件扫描器会抢先命中，卡面变成「重复文件清理 9.50 GB」。
- 频控 sp（last_card_show_time / card_show_type / card_no_click_count）会拦住重复发卡，
  pm clear com.transsion.phonemaster 是最可靠的复位手段（reset_freq=1 时执行）。
- 上一轮留在 MEDIA_DIR 里的成品图就是素材，第二次跑**直接复用**（2 秒），不要再删了重推
  （造母本 + push + cp + 全卷 scan_volume 要 8~10 分钟）。只有残留撑破「图片 < 总容量 10%」
  闸门才清空；清完必须补一次 scan_volume，MediaStore 里已删条目的 _size 不会自己消失。

场景做三件事：堆够图片可压缩量、把 /data 剩余空间调到目标档位、跑一遍
「改时间 -> 进 Phone Master -> 回桌面 -> 灭屏等扫描 -> 解锁看卡」。
"""
from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
import time

import card_probe
from phone_ctl import KEY_HOME, KEY_WAKEUP, Device, UiError
from scenario_birthday import (
    Runner,
    _cli_emit,
    _prepare,
    _unlock_with_retries,
    _wait_screen_on,
    device_date,
    ensure_home_before_confirm,
    set_system_datetime,
)

PM_PKG = "com.transsion.phonemaster"
PM_SPLASH = PM_PKG + "/com.cyin.himgr.ads.SplashActivity"

# 场景自造素材的落地目录（只删自己造的，绝不碰用户相册）
MEDIA_DIR = "/sdcard/DCIM/Camera/StorageSaving"
# 填充空间用的大文件：/data/local/tmp 与 /data 同分区，且不在任何扫描器视野里
FILLER_DIR = "/data/local/tmp"
FILLER_PREFIX = "ss_f"
# 素材母本目录：每张都必须不一样，用同一张 cp 出 N 份会被重复文件扫描器聚成
# 「重复文件清理」卡，抢在图片压缩分支之前命中（实测卡面 9.50 GB）
TEMPLATE_DIR = FILLER_DIR + "/ss_src"
GEN_SCRIPT = FILLER_DIR + "/ss_gen.sh"

# 只认图片卡。视频压缩卡和它走同一条链路（type=`24`），上一轮视频场景留下的卡
# 会一直挂在「智慧建议」轮播里；两套关键词混在一起时，图片场景会把那张旧视频卡
# 认成自己成功（实测踩过：card_text 报「视频压缩」，入库截图也是视频卡）。
CARD_KEYWORDS = ("图片压缩", "Compress Images", "ضغط الصور")
# 同时留着视频关键词，只用于「出不来图片卡时报告实际看到的是哪张」
ANY_KEYWORDS = CARD_KEYWORDS + ("视频压缩", "Video Compression", "ضغط الفيديو")

# 三档目标：目标可用空间占比（可用 / 标称总容量）
BANDS = {
    "A": {"free": 0.56, "label": "A · 剩余>50%"},
    "B": {"free": 0.35, "label": "B · 剩余 20%~50%"},
    "C": {"free": 0.15, "label": "C · 剩余<20%"},
}

# 图片「可压缩量」与图片总量的比值（compressSize = size * 0.67）
COMPRESS_RATIO = 0.33
# 目标可压缩量 = 容量档位阈值 × 该系数（留 30% 余量，估算波动时不至于刚好卡线）。
# 阈值必须按机型算：128G 档要 3G，256G 档要 5G，写死 3.15G 在 256G 机上永远不够。
TARGET_MARGIN = 1.2
# 图片总量占标称总容量的上限（闸门 10%，留 0.5% 余量）
IMAGE_SHARE_LIMIT = 0.095

GIB = 1024 ** 3


def _df(dev):
    """返回 /data 的 (总字节, 可用字节)。"""
    out = dev.shell("df -k /data") or ""
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0].startswith("/dev/"):
            try:
                return int(parts[1]) * 1024, int(parts[3]) * 1024
            except ValueError:
                break
    return 0, 0


def _nominal_total(total_bytes):
    """复刻 n6.g()：把 /data 总量向上取整到 2 的幂 GB（本机 99.4G -> 128G）。"""
    if total_bytes <= 0:
        return 128 * 10 ** 9
    gb = total_bytes / 1e9
    return int(2 ** math.ceil(math.log(gb, 2))) * 10 ** 9


def _tier_threshold(nominal_total):
    """复刻 l1.c = 1e9 的档位阈值：<64G→1G，<128G→2G，<256G→3G，else 5G。

    入参是 _nominal_total() 的标称容量（n6.g()，2 的幂 GB），不是 df 的原始字节数 ——
    j.l 里比的就是 n6.g()，卡面分母也用它。实测：X6766 99.4G 报 128G 走 3G 档，
    LK7k 223G 报 256G 走 5G 档（compressTips 反推 n6.g() 精确等于 256e9）。
    """
    g = nominal_total / 1e9
    if g < 64:
        return int(1 * 1e9)
    if g < 128:
        return int(2 * 1e9)
    if g < 256:
        return int(3 * 1e9)
    return int(5 * 1e9)


def _size_tokens(text):
    """从 content query 输出里抠出所有 _size=NNN 的数值。"""
    vals = []
    for chunk in (text or "").split("_size=")[1:]:
        num = ""
        for ch in chunk:
            if ch.isdigit():
                num += ch
            else:
                break
        if num:
            vals.append(int(num))
    return vals


def _image_bytes(dev):
    """MediaStore 中 >=500KB 的图片总字节（近似 IMAGE_COMPRESS 的统计口径）。"""
    out = dev.shell_timeout(
        "content query --uri content://media/external/images/media --projection _size",
        timeout=60,
    ) or ""
    return sum(v for v in _size_tokens(out) if v >= 500000)


def _media_scan(dev, r):
    """触发 MediaProvider 全卷扫描，让新文件真正入库（is_pending=0、_size 可见）。"""
    for _ in range(3):
        dev.shell_timeout(
            "content call --uri content://media --method scan_volume --arg external_primary",
            timeout=150,
        )
        time.sleep(3.0)
        r.check()


def _clean_media_dir(dev, r):
    """清掉本场景上一轮造出来的图片（只动 MEDIA_DIR）。"""
    dev.shell("rm -rf " + MEDIA_DIR)
    r.log("已清理素材目录 " + MEDIA_DIR)


def _push_templates(dev, r, want, start=0):
    """PC 端用 PIL 现造一批**互不相同**的随机噪声 JPEG，推到 /data/local/tmp。

    start>0 时按 imgNNNN 续编号（补差额时接着已有母本往后编，别覆盖前面的）。

    必须每一张都不一样！用同一张母本 cp 出 N 份，字节完全一致，PhoneMaster 的
    重复文件扫描器会把它们聚成 N GB 的「重复文件清理」卡，抢在图片压缩分支之前
    命中（实测 businessDataLen 739 / 卡面「重复文件清理 9.50 GB」）。
    随机噪声 JPEG 本身不可再压缩，正好喂给 IMAGE_COMPRESS 算可压缩量。
    """
    from PIL import Image  # 延迟导入：只在需要补素材时才用

    want = max(1, int(want))
    r.log("本地生成 %d 张互不相同的 2000x3000 随机噪声 JPEG 当素材" % want)
    tmpdir = tempfile.mkdtemp(prefix="storage_saving_")
    local_dir = os.path.join(tmpdir, "imgs")
    os.makedirs(local_dir, exist_ok=True)
    for i in range(want):
        local = os.path.join(local_dir, "img%04d.jpg" % (start + i))
        Image.frombytes("RGB", (2000, 3000), os.urandom(2000 * 3000 * 3)).save(
            local, "JPEG", quality=98, subsampling=0
        )
        if i % 10 == 0:
            r.tick(max(1, want - i))
            r.check()
    dev.shell("mkdir -p " + TEMPLATE_DIR)
    subprocess.run(
        ["adb", "-s", getattr(dev, "serial", ""), "push", local_dir + "/.", TEMPLATE_DIR + "/"],
        capture_output=True, timeout=1800, check=True,
    )
    shutil.rmtree(tmpdir, ignore_errors=True)
    return TEMPLATE_DIR


def _push_copy_script(dev, r):
    """把「母本 img[tpl0+i] → 成品 img[out0+i]」的脚本推到设备。

    PowerShell / adb shell 的双层引号里算不了下标，落成 sh 脚本最稳。
    母本、成品各用一个起点，是因为**续捡上一轮残留的成品图**时：成品编号要从
    已有张数接着往后排，母本却必须从 0 开始取本轮新造的（用旧母本会拷出与残留图
    字节完全相同的文件，被「重复文件清理」卡抢位）。
    """
    body = (
        "#!/system/bin/sh\n"
        "# 用法: sh ss_gen.sh <n> <out0> <tpl0>\n"
        "n=$1; out0=$2; tpl0=$3\n"
        "i=0\n"
        "while [ $i -lt $n ]; do\n"
        "  cp \"" + TEMPLATE_DIR + "/img$(printf %04d $((tpl0 + i))).jpg\" "
        "\"" + MEDIA_DIR + "/img$(printf %04d $((out0 + i))).jpg\"\n"
        "  i=$((i+1))\n"
        "done\n"
    )
    local = os.path.join(tempfile.mkdtemp(prefix="ss_gen_"), "ss_gen.sh")
    with open(local, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    subprocess.run(
        ["adb", "-s", getattr(dev, "serial", ""), "push", local, GEN_SCRIPT],
        capture_output=True, timeout=120, check=True,
    )
    dev.shell("chmod 755 " + GEN_SCRIPT)


def _template_count(dev):
    """设备上已经有多少张不重复的素材母本。"""
    out = dev.shell("ls " + TEMPLATE_DIR + "/img*.jpg 2>/dev/null | wc -l") or "0"
    try:
        return int(out.strip() or 0)
    except ValueError:
        return 0


def _template_size(dev):
    out = dev.shell("stat -c %s " + TEMPLATE_DIR + "/img0000.jpg 2>/dev/null") or ""
    try:
        return int(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return 0


def _ensure_templates(dev, r, want):
    """保证设备上有 want 张互不相同的素材母本，不够就补推。"""
    have = _template_count(dev)
    size = _template_size(dev)
    if have >= want and size > 5000000:
        r.log("复用已推过的 %d 张素材（每张 %.1f MB）" % (have, size / 1024 / 1024))
        return
    _push_templates(dev, r, want)


def _dir_image_stats(dev):
    """本场景 MEDIA_DIR 里成品图的 (张数, 字节数, 最大编号+1) —— 即上一轮跑剩下的素材。

    最大编号单独取：上一轮若中途失败，编号可能不连续（img0000、img0003），
    续捡时从 count 接着排会覆盖掉已有的 img0003，所以新图一律从 max+1 开始编。
    """
    out = dev.shell(
        "cd " + MEDIA_DIR + " 2>/dev/null || exit 0; "
        "ls img*.jpg 2>/dev/null | wc -l; "
        "du -sk . 2>/dev/null | cut -f1; "
        "ls img*.jpg 2>/dev/null | sed 's/^img//; s/[.]jpg$//' | sort -n | tail -1"
    ) or ""
    lines = [x.strip() for x in out.splitlines() if x.strip()]
    def _at(i, default=0):
        try:
            return int(lines[i])
        except (ValueError, IndexError):
            return default
    n = _at(0)
    size = _at(1) * 1024
    maxidx = _at(2)
    return n, size, (maxidx + 1 if n else 0)


def _top_up_images(dev, r, target_bytes, limit_bytes):
    """把 MediaStore 图片总量补到 target_bytes；已有量超闸门则直接报错。

    上一轮留在相册里的成品图（MEDIA_DIR 下的 imgNNNN.jpg）**默认直接复用**：
    实测 500 张噪声 JPEG 约 9GB，重新生成母本 + push + cp + 全卷扫描要 8~10 分钟；
    复用后绝大多数情况下直接跳过整个补素材流程，只在不够时补差额（几十张）。
    只有残留图自己撑破了 10% 硬闸门才清掉重来。
    """
    r.step("准备素材：堆够可压缩的图片")
    have = _image_bytes(dev)
    reuse_n, reuse_b, reuse_next = _dir_image_stats(dev)
    r.log("设备现有图片 %.2f GB（目标 %.2f GB，闸门 %.2f GB）；上一轮残留 %d 张 / %.2f GB"
          % (have / GIB, target_bytes / GIB, limit_bytes / GIB, reuse_n, reuse_b / GIB))

    # 图在盘上但 MediaStore 没收录（换机 / 清过媒体库 / 上次扫描被打断）→ 先补扫一次，
    # 否则会误判「不够」而重复拷一遍
    if reuse_n and have < reuse_b * 0.8:
        r.log("上一轮残留的素材还没进 MediaStore，先补扫一遍再统计")
        _media_scan(dev, r)
        have = _image_bytes(dev)
        r.log("补扫后设备图片 %.2f GB" % (have / GIB))

    if have > limit_bytes and reuse_n:
        _clean_media_dir(dev, r)
        # rm 之后 MediaStore 里还留着已删条目的 _size，必须重新扫描才会掉下去
        _media_scan(dev, r)
        have = _image_bytes(dev)
        reuse_n, reuse_b, reuse_next = 0, 0, 0
        r.log("清理本场景素材后，设备图片 %.2f GB（闸门 %.2f GB）"
              % (have / GIB, limit_bytes / GIB))
    if have > limit_bytes:
        raise UiError(
            "设备已有图片 %.2f GB，超过总容量 10%% 的硬闸门（上限 %.2f GB），"
            "PhoneMaster 不会发压缩卡" % (have / GIB, limit_bytes / GIB)
        )
    if have >= target_bytes:
        if reuse_n:
            r.ok("直接复用上一轮留下的 %d 张素材（图片合计 %.2f GB，可压缩约 %.2f GB）"
                 % (reuse_n, have / GIB, have * COMPRESS_RATIO / GIB))
        else:
            r.ok("已有图片 %.2f GB（可压缩约 %.2f GB），无需补"
                 % (have / GIB, have * COMPRESS_RATIO / GIB))
        return have

    need = target_bytes - have
    # 先估张数：母本约 18MB，用设备上现有母本的大小（没有就按 18MB 估）
    est = _template_size(dev) or 18 * 1024 * 1024
    want = max(1, int(math.ceil(need / est)))
    if reuse_n:
        # 续捡：成品图编号从 reuse_n 往后排（绝不覆盖残留图）；母本必须**本轮重造**，
        # 拿上一轮的母本会拷出与残留图字节完全相同的文件 → 被「重复文件清理」卡抢位
        dev.shell("rm -rf " + TEMPLATE_DIR)
        _push_templates(dev, r, want, start=0)
    else:
        _ensure_templates(dev, r, want)

    size = _template_size(dev)
    if size <= 0:
        raise UiError("拿不到素材母本大小：" + TEMPLATE_DIR)
    count = max(1, int(math.ceil(need / size)))
    have_tpl = _template_count(dev)
    if have_tpl < count:
        # 估的张数不准（噪声 JPEG 单张大小有浮动）就按实际大小补够
        _push_templates(dev, r, count - have_tpl, start=have_tpl)

    r.log("每张 %.1f MB，需要新拷 %d 张互不相同的素材%s"
          % (size / 1024 / 1024, count,
             "（沿用上一轮 %d 张）" % reuse_n if reuse_n else ""))
    dev.shell("mkdir -p " + MEDIA_DIR)
    _push_copy_script(dev, r)
    out0 = reuse_next or reuse_n
    batch = 100
    done = 0
    while done < count:
        n = min(batch, count - done)
        dev.shell("sh %s %d %d %d" % (GEN_SCRIPT, n, out0 + done, done))
        done += n
        r.tick(max(1, count - done))
        r.check()
    r.log("已生成 %d 张新素材副本（编号排到 img%04d），开始入库扫描" % (count, out0 + count - 1))
    _media_scan(dev, r)

    got = _image_bytes(dev)
    for _ in range(8):
        if got >= target_bytes * 0.95:
            break
        time.sleep(3.0)
        r.check()
        got = _image_bytes(dev)
    if got < target_bytes * 0.9:
        r.log("图片入库偏少（%.2f GB），再扫一遍" % (got / GIB))
        _media_scan(dev, r)
        got = _image_bytes(dev)
    r.ok("图片总量 %.2f GB（可压缩约 %.2f GB）"
         % (got / GIB, got * COMPRESS_RATIO / GIB))
    return got


def _filler_count(dev):
    out = dev.shell("ls " + FILLER_DIR + " 2>/dev/null | grep -c '^" + FILLER_PREFIX + "'") or "0"
    try:
        return int(out.strip() or 0)
    except ValueError:
        return 0


def _add_fillers(dev, r, n):
    have = _filler_count(dev)
    idx = 0
    while n > 0:
        k = min(20, n)
        dev.shell(
            "i=0; while [ $i -lt %d ]; do i=$((i+1)); fallocate -l 1G %s/%s$(printf %%03d $((%d + %d + i))).bin; done"
            % (k, FILLER_DIR, FILLER_PREFIX, have, idx)
        )
        idx += k
        n -= k
        r.check()


def _del_fillers(dev, r, n):
    if n <= 0:
        return
    dev.shell(
        "ls " + FILLER_DIR + "/" + FILLER_PREFIX + "*.bin 2>/dev/null | tail -n %d | xargs -r rm -f" % n
    )
    r.check()


def _fill_to(dev, r, target_free):
    """增删 1G 填充块，把 /data 可用空间调到 target_free 附近（±1G）。"""
    free = _df(dev)[1]
    for _ in range(12):
        diff = target_free - free
        if abs(diff) <= GIB:
            break
        if diff > 0:
            _del_fillers(dev, r, min(_filler_count(dev), int(math.ceil(diff / GIB))))
        else:
            _add_fillers(dev, r, int(math.ceil(-diff / GIB)))
        time.sleep(1.2)
        r.check()
        free = _df(dev)[1]
    return free


def _card_texts(nodes):
    out = []
    for n in nodes:
        for s in (getattr(n, "text", "") or "", getattr(n, "desc", "") or ""):
            s = " ".join(s.split())
            if s:
                out.append(s)
    return out


def _match_card(nodes):
    for t in _card_texts(nodes):
        low = t.lower()
        for hint in CARD_KEYWORDS:
            if hint.lower() in low:
                return t
    return None


def _set_log_tags(dev, r):
    """打开 PhoneMaster 低存储链路的 verbose 日志。

    为什么要设：`i2.k()` 的输出 tag 不是 pm.debug，而是**各模块自己的 tag**
    （实测 `V/LowStorageScan` / `V/LowRemindManager`）。不设这几个属性时 logcat 里只有
    `E/phonemaster_log: LowStorageScan: startFinish2` 这一行结果，
    看不到 startScanImp / scanFinish / conformSize 这些过程量，
    出不来卡时根本判不出是「没扫」还是「扫了不算量」。

    `LowRemindManager` 是 `lowstorage/j;->l()` 自己传的 tag（_tmp_j_all.txt:6），
    compressTips / startShowCardWith 这些**发卡判定**的细节全挂在它下面 ——
    少了它就只能看到「扫出多少 G」，看不到「为什么没发」。
    """
    for tag in ("LowStorageScan", "LowRemindManager", "ClientTaskService",
                "AbstractTask", "phonemaster_log"):
        dev.shell("setprop log.tag.%s VERBOSE" % tag)
    r.log("已打开低存储链路的 verbose 日志（LowStorageScan / LowRemindManager / ClientTaskService）")


def _scan_detail(dev, args="-s LowStorageScan:*"):
    """抓 LowStorageScan 的过程行（startScanImp / scanFinish / conformSize）。"""
    out = []
    for line in _logcat(dev, args).splitlines():
        if "adbd" in line:
            continue
        if any(k in line for k in ("remindSize", "startScanImp", "scanFinish",
                                   "conformSize", "showType")):
            out.append(line.strip()[:160])
    return out[-8:]


def _remind_detail(dev):
    """抓 j.l() 的发卡判定过程（tag=LowRemindManager）。

    判定链都在这里：`compressTips storagePercent=… imgCompressSize=…` 说明够不够格，
    `startShowCardWith …` 说明最终选中的 type / size（type 为空 = 不发卡）。
    实测：不设 `log.tag.LowRemindManager VERBOSE` 时这里一行都没有。
    """
    out = []
    for line in _logcat(dev, "-s LowRemindManager:*").splitlines():
        if "adbd" in line:
            continue
        if any(k in line for k in ("compressTips", "startShowCardWith", "startLowAndRisk",
                                   "scanType", "result=")):
            out.append(line.strip()[:220])
    return out[-10:]


def _logcat(dev, args):
    return dev.shell_timeout("logcat -d " + args, timeout=30) or ""


def _dispatched(dev):
    """卡片是否已由 PhoneMaster 派发到 TACS（比等 UI 更早的判据）。

    只看 TAB.IntentDispatcher / TpkServiceCard 会漏：卡片被更高优先级的卡
    （比如早上的天气卡 mPriority:690000）挤出卡位时，只有 SuggestionServiceCard
    那行 onHide / SuggestionWidgetHostViewV2 的堆叠列表能证明「卡已经建出来了」。
    """
    args = ("-s TAB.IntentDispatcher:* TpkServiceCard:* "
            "SuggestionServiceCard:* SuggestionWidgetHostViewV2:*")
    for line in _logcat(dev, args).splitlines():
        if "AITIPS_STORAGE" in line or "Aitips_Storage" in line:
            return line.strip()[:200]
    return None


def _scan_finished(dev):
    """找低存储扫描结束行（startFinish / startFinish2 / startFinish3）。"""
    for line in _logcat(dev, "-s phonemaster_log:*").splitlines():
        if "startFinish" in line:
            return line.strip()[:160]
    return None


def _screen_off(dev, r):
    r.step("灭屏，等 PhoneMaster 的低存储扫描跑完")
    dev.shell("input keyevent 111")  # 收键盘，免得挡住 HOME
    time.sleep(0.4)
    dev.key(KEY_HOME)
    time.sleep(0.8)
    dev.stayon(False)
    dev.key(223)  # KEYCODE_SLEEP
    if not _wait_screen_on(dev, False, timeout=6.0):
        raise UiError("没能让屏幕熄灭（可能已被别的窗口点亮）")
    r.ok("屏幕已熄灭")


def _wait_scan(dev, r, timeout):
    t0 = time.time()
    nxt = 15
    while time.time() - t0 < timeout:
        r.check()
        line = _scan_finished(dev)
        if line:
            r.ok("扫描完成：" + line)
            return line
        el = time.time() - t0
        if el >= nxt:
            nxt = el + 20
            r.log("还在等低存储扫描（%ds / %ds）" % (int(el), int(timeout)))
        time.sleep(3.0)
    return None


def _wake_unlock_home(dev, r, unlock_retries=3):
    r.step("解锁回桌面")
    dev.key(KEY_WAKEUP)
    _wait_screen_on(dev, True, timeout=6.0)
    dev.stayon(True)
    time.sleep(1.2)
    _unlock_with_retries(dev, r, unlock_retries)
    ensure_home_before_confirm(dev, r)
    r.ok("已回到桌面")


def _wait_card(dev, r, timeout, keywords=CARD_KEYWORDS, tag="图片压缩卡"):
    """轮询桌面卡面；命中返回 (卡面文本, None)，只派发未上屏返回 (None, 派发行)。

    「智慧建议」是一个**竖向轮播**：同一个 2x2 卡位里可能堆着天气卡（优先级
    690000）、存储卡（180000）、语录卡等多张，默认只显示优先级最高的那张。
    所以不能只 dump 当前屏 —— 每轮先看当前屏，没命中就在小部件区域里竖滑翻
    下一张（card_probe.find_card_fast 的翻页逻辑），翻完再看一眼。
    """
    r.step("等「智慧建议」轮播出" + (tag[:-1] if tag.endswith("卡") else tag))
    t0 = time.time()
    dispatched = None
    nxt = 15
    while time.time() - t0 < timeout:
        r.check()
        hit = card_probe.find_card_fast(dev, keywords, log=r.log, flips=3)
        if hit is not None:
            r.shot(tag)
            r.ok("卡面：" + hit.text)
            r.pre_hit = hit
            return hit.text, None
        if dispatched is None:
            dispatched = _dispatched(dev)
        el = time.time() - t0
        if el >= nxt:
            nxt = el + 20
            r.log("等待中 %ds / %ds%s"
                  % (int(el), int(timeout), "（已派发到 TACS）" if dispatched else ""))
        time.sleep(2.0)
    if dispatched:
        r.log("卡片已派发但没翻到：" + dispatched)
    return None, dispatched


def _launch_pm(dev, r, reset_freq, settle_sec=14.0):
    r.step("进 Phone Master 让扫描引擎起来")
    dev.shell("am force-stop " + PM_PKG)
    time.sleep(1.0)
    if reset_freq:
        out = dev.shell("pm clear " + PM_PKG) or ""
        r.log("pm clear " + PM_PKG + " -> " + out.strip()[:60])
        time.sleep(1.0)
    dev.shell("am start -n " + PM_SPLASH)
    time.sleep(settle_sec)
    r.log("当前焦点：" + (dev.focus() or ""))
    r.check()
    dev.key(KEY_HOME)
    time.sleep(1.2)
    r.ok("已回到桌面")


def run(dev=None, emit=None, *, band="C", wait_sec=90, scan_sec=300,
        hour=10, minute=0, reset_freq=1, unlock_retries=3,
        control=None, confirm_fn=None, ask_fn=None):
    """跑一次「视频/图片省存储」卡片场景。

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

    key = str(band or "C").strip().upper()[:1]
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
        "media": "图片压缩（type=23）",
    }
    card_text = None
    dispatched = None
    scan_line = None

    try:
        _prepare(dev, r)
        total, free = _df(dev)
        nominal = _nominal_total(total)
        threshold = _tier_threshold(nominal)
        r.log("/data 总 %.2f GB，可用 %.2f GB，卡片分母按 %.0f GB 算，档位阈值 %.1f GB"
              % (total / GIB, free / GIB, nominal / 1e9, threshold / 1e9))
        result["nominal_total_bytes"] = nominal
        result["tier_threshold_bytes"] = threshold

        # 卡发不发的硬条件是 image_compress_size >= 档位阈值；阈值随标称容量变
        # （128G 机 3G、256G 机 5G），所以目标量必须按机型算，不能写死 3.15G。
        target_compress = int(threshold * TARGET_MARGIN)
        result["target_compress_bytes"] = target_compress
        img_bytes = _top_up_images(
            dev, r, int(target_compress / COMPRESS_RATIO),
            int(nominal * IMAGE_SHARE_LIMIT),
        )
        result["image_total_bytes"] = img_bytes
        result["image_compress_bytes"] = int(img_bytes * COMPRESS_RATIO)

        r.step("调整剩余空间到 " + BANDS[band]["label"])
        target_free = int(nominal * BANDS[band]["free"])
        free = _fill_to(dev, r, target_free)
        pct = free / nominal if nominal else 0
        r.ok("可用 %.2f GB（%.1f%% of %.0f GB）" % (free / GIB, pct * 100, nominal / 1e9))
        result["free_bytes"] = free
        result["free_pct"] = round(pct * 100, 1)

        r.step("把系统时间调到 %02d:%02d 之后" % (hour, minute))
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
        card_text, dispatched = _wait_card(dev, r, wait_sec)
        result["card_text"] = card_text
        result["dispatched"] = dispatched

        if not card_text:
            # j.l() 的发卡判定过程（compressTips / startShowCardWith）：type 为空就是
            # 「扫出量了但不该发这张卡」，和「压根没扫」是两回事，必须记进 result
            result["remind_detail"] = _remind_detail(dev)
            if result["remind_detail"]:
                r.log("发卡判定：" + " | ".join(result["remind_detail"][-3:]))
            # 没出图片卡时看一眼同屏是不是视频压缩卡：两者同链路，认错了会误报成功
            other = card_probe.find_card_fast(dev, ANY_KEYWORDS, log=r.log, flips=2)
            if other is not None:
                r.log("同屏看到的是「%s」，不是图片卡" % other.text)
                result["other_card"] = other.text

        if card_text:
            if getattr(r, "pre_hit", None) is None:
                # _wait_card 已经带上了轮播里那一屏的完整文案与卡框，别覆盖成裸文本
                r.pre_hit = card_probe.CardHit(
                    where="home", text=card_text, keyword=card_text, texts=[card_text]
                )
            # 认到卡之后必须走一次 r.confirm()：main.py 的 _confirm_impl 看到
            # pre_hit 会直接短路，用这张卡截图 → 抠成透明圆角 → 存进卡片库。
            # 少了这一步，卡是「成功触发」了，但卡片库里永远没有实拍图
            # （前端只能退回设计稿）。对照 scenario_life_card.py:1186-1195。
            # 入不成功不回退判定：卡已经在桌面上认到了，这一步只影响素材入库。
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
                "没等到图片压缩卡（band=%s，可用 %.1f%%，图片可压缩 %.2f GB）；扫描行：%s；派发：%s"
                % (band, result.get("free_pct", 0),
                   result.get("image_compress_bytes", 0) / GIB, scan_line, dispatched)
            )

        result["ok"] = True
        result["triggered"] = True
        result["summary"] = (
            "%s：可用 %.1f%%、图片可压缩 %.2f GB，卡面「%s」"
            % (result["band_label"], result.get("free_pct", 0),
               result.get("image_compress_bytes", 0) / GIB, card_text)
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

    ap = argparse.ArgumentParser(description="视频/图片省存储卡片")
    ap.add_argument("--band", default="C", choices=["A", "B", "C"])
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
