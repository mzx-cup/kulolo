# 图片/视频省存储卡片

## 图片/视频省存储卡片（PhoneMaster 低存储）

拆成两条场景，同在分组 `存储清理` 下：

| 场景 | id | 状态 |
|---|---|---|
| 图片省存储卡片 | `storage_saving_img` | 真实可跑，三档实测都出卡 |
| 视频省存储卡片 | `storage_saving_video` | 真实可跑，LK7k 实测出「视频压缩」卡 |

两条走的是同一条 PhoneMaster 低存储链路，只差最后发卡时的 `type`（«23» 图片 / «24» 视频），
以及喂给扫描器的素材类型。下面先讲图片这条，视频那条在「视频卡」一节。

图片卡的 id 是 `storage_saving_img`，模块仍是 `scenario_storage_saving.py`。卡不是 TACS 规则评出来的，而是 **PhoneMaster 自己发**的：
`serviceId=00211`、`intentId=transsion.intent.aitips.AITIPS_STORAGE`、卡名 `Aitips_Storage`
（TPK `com.transsion.phonemaster.tpk`，2*2，entry `suggestions_launcher`）。
PhoneMaster 侧的入口是 `u;->l(String jumpType, long size, String type)` → `q6;->i(Lyn/a;)V` →
`AtomicCoreUtils.sendAtomicCoreData`；**外部 provider（`Network/suggest_clean`）和 FileManagerX
banner 都只是另一条岔路，实测不需要它们**。

### 三条链路事实

1. **扫描只在灭屏任务里跑**。`ClientTaskService` 收到 `run task=ur.i`（SCREEN_OFF）后，
   六个 worker 各自 `work.`，其中低存储那条会先跑 `IMAGE_COMPRESS` / `VIDEO_COMPRESS`
   （`GlobalScanManager`），把结果写 sp：`image_compress_size` / `video_compress_size`
   （`lowstorage/m;->g(J I)V`，日志 `LowStorageScan: startFinish2 <idx>`）。
2. **发卡在解锁那一刻**，不在扫描结束那一刻：扫描结果先落 sp，解锁回桌面后 launcher 从 TACS
   拉到卡片。实测解锁后 9 秒 ~ 2 分钟上屏，和「锁屏 2 分钟」没有必然关系。
3. **频控 sp 会挡住重复发卡**（`last_card_show_time` / `card_show_type` /
   `card_no_click_count`，同档 3 天、换档 7 天）。`pm clear com.transsion.phonemaster`
   是最可靠的复位手段，场景 `reset_freq=1` 时默认执行。

### 三档闸门（`lowstorage/j;->l()`）

分母是 `n6.g()`：`/data` 总量向上取整到 2 的幂 GB —— 本机 99.4G 报成 **128G**；
分子是 `n6.b()`（可用字节），也就是判据用**可用占比**，不是已用占比。

| 档 | 可用/总 | 额外闸门 | X6766 实测 |
|---|---|---|---|
| A | >50% | 7 天 + 图片总量<总量 10% | 图片压缩 3.15 GB※ |
| B | 20%~50% | 7 天 + 容量档位（128G 档要可压缩 ≥3G）+ 10% | 图片压缩 3.15 GB※ |
| C | <20% | 7 天 + 10% | 图片压缩 3.15 GB※ |

※ 这三行是 2026-12-01 写死 `TARGET_COMPRESS_BYTES=3.15G` 时代的实测值；改成按档位自适应后，
128G 机的目标量是 `3G × 1.2 = 3.6G`（尚未在 128G 机上重跑，LK7k 256G 机已按 6G 复测通过）。

- **容量档位的阈值是发不发卡的另一半**（2026-12-02 用 `LowRemindManager` 日志实测确认）：
  设 T = 档位阈值（`<64G→1G / <128G→2G / <256G→3G / ≥256G→5G`，入参是 `n6.g()` 标称容量），
  则 `图片可压缩量 ≥ T 且 视频可压缩量 < T` → 发图片卡；反过来 → 发视频卡；
  **两张都 ≥ T 或都 < T → `showType release`，两张都不发**。所以「扫出 3.15G 却没卡」
  在 256G 机上不是没扫到，是没过 5G 档。
- 场景因此按机型算目标量：`target = _tier_threshold(nominal) × TARGET_MARGIN(1.2)`，
  128G 机约 3.6G、256G 机 6G（LK7k 实测 6.00G 一次过）。
- **10% 闸门是硬上限**：`image_all_size/total >= 0.1` 直接不发卡。以 128G 为分母约 12.8G，
  按策略压缩比 0.67 算，图片可压缩量上限约 4.2G —— 规格里 B 档「视频/图片 >5GB」
  在这台 128G 机器上物理不可达，先被 10% 闸门拦掉（256G 机上限约 8.4G，5G 档够得着）。
- 视频卡走的是同一段代码，只差 `type` 和素材类型，见下一节。

### 视频卡：type=«24» 是能发出来的（早期"写死不发"是误读）

2026-12-01 一度把 `lowstorage/j;->l()` 尾段的指令表读成「`type="24"` 命中就
`return-object v17`（null），视频卡永远发不出」。**这条结论是错的**，2026-12-02 在 LK7k 上
真实触发成功（卡面「视频压缩 / 5.46 GB / 93.99 GB/256 GB」）。BB86–BB90 的实际语义是：

```
type == ""   -> return null
type == "23" -> size = image_compress_size
否则("24")   -> size = video_compress_size   -> new Bundle -> u;->l(type,size,jumpType) 发卡
```

`scenario_storage_saving_video.py` 复用图片场景的素材 / 水位 / 灭屏 / 找卡骨架，差别有三处：

1. **素材是真实视频**：`ns/b0`（VideoCompressScanStrategy）要求扩展名
   {3gp,mp4,avi,mkv,mov,mts}，且能被 `MediaMetadataRetriever` 取到首帧、分辨率低于
   `min(1440, 系统能力)`。fallocate 造的 1G 空 mp4（`VIDEO_COMPRESS` 2 毫秒 FINISHED）和
   screenrecord 的 20 秒 0.85MB 小视频都过不了。场景用 `imageio_ffmpeg` 自带的 ffmpeg
   现造 `testsrc2 1280x720@40M CBR`、210 秒的 mp4（单条约 1.05GB，编码约 6 秒），
   推到 `/sdcard/Movies/StorageSaving/` 再 `scan_volume` 入库。
2. **闸门是"视频总量 < 总容量 10%"**（`video_all_size`），和图片那条互不影响；
   实测可省 ≈ 0.87 × 原始大小（1280x720 40Mbps → 720p 4.4Mbps）。
3. **档位阈值比的是 `n6.g()`（标称容量，2 的幂 GB，和卡面分母一致）**：LK7k 223G 报 256G
   → ≥256G 档（5G），X6766 99.4G / X6895 报 128G → <256G 档（3G）。
   `_tier_threshold()` 复刻的就是这段，入参是 `_nominal_total()`。

关键日志（LK7k，B 档，可用 39%）：

```
V/LowStorageScan: remindSize  94002
V/LowStorageScan: TEN 0 0 / twenty 0 0 / dialog 0 0 / fifty 0 0   # 四档垃圾卡都不命中
V/LowStorageScan: startScanImp    0   23     # m.i[0] = 图片压缩
V/LowStorageScan: conformSize   23   0      # 图片可压缩量 0
V/LowStorageScan: startFinish3    0
V/LowStorageScan: startScanImp    1   24     # m.i[1] = 视频压缩
V/LowStorageScan: scanFinish  1   5461373233
V/LowStorageScan: conformSize   24   5461373233
E/phonemaster_log: LowStorageScan: startFinish2    1   # ← 下标是 m.i 下标，不是类型码
I/TAB.IntentDispatcher: dataToBrain:intentId=...AITIPS_STORAGE ... businessDataLen=914
I/SuggestionServiceCard: [...AITIPS_STORAGE...] onShow ... index:0
```

**`startFinish2` 后面的数字是 `m.i` 列表下标，不是 type**：图片卡实测出现过 0 / 4 / 23，
视频卡是 1 —— 别拿这个数字判类型，只认卡面文字 / `businessDataLen`。

排查时先 `setprop log.tag.LowStorageScan VERBOSE`（场景的 `_set_log_tags()` 会自动设）。
`i2.k()` 的输出 tag 是**各模块自己的 tag**，不是 `pm.debug`——这也是之前一直"看不到 conformSize"的原因。

### 素材与水位怎么造（`scenario_storage_saving.py`）

- **图片**：PC 端 PIL 现造 **N 张互不相同**的 2000x3000 随机噪声 JPEG（各 19MB，
  `quality=98, subsampling=0`），推到 `/data/local/tmp/ss_src/imgNNNN.jpg`，再在设备上
  逐张 `cp` 到 `/sdcard/DCIM/Camera/StorageSaving/`（只动这个自建目录），
  `content call --uri content://media --method scan_volume --arg external_primary` 入库。
  **每张必须不一样**：拿同一张母本 `cp` 出 N 份，字节完全一致，会被重复文件扫描器聚成
  「重复文件清理 9.50 GB」卡，抢在图片压缩分支之前命中（实测 `businessDataLen=739`、
  卡面「重复文件清理 9.50 GB」）。随机噪声本身就不可再压缩，正好喂给 IMAGE_COMPRESS。
  **push 后一定要走 `scan_volume`**：只发 `MEDIA_SCANNER_SCAN_FILE` 广播会留下
  `is_pending=1` + `_size=NULL` 的行，扫描器读不到；`content update ... is_pending` 会被
  MediaProvider 以 "not part of well-defined collection" 拒绝。
- **上一轮留下的素材直接复用（别再删了重推）**：`/sdcard/DCIM/Camera/StorageSaving/` 里的
  成品图就是上一轮造的素材（约 500 张 / 9GB）。`_top_up_images()` 现在**先量再决定**：
  残留已够目标就直接用（补素材这一步从 8~10 分钟降到 2 秒；历史记录里 617s → 128s
  就是这个差别），不够才按**差额**补（成品编号从已有张数往后排、母本重造成另一套，
  避免新旧图字节相同被重复文件扫描器抢位）；只有残留自己撑破「图片总量 < 总容量 10%」
  这道闸门才 `rm -rf` 重来，且删完必须补一次 `scan_volume`——否则 MediaStore 里已删
  条目的 `_size` 还在，`_image_bytes()` 会虚高（实测删完仍报 0.09GB，补扫后才是 0.01GB）。
- **认到卡不等于入库**：`_wait_card()` 命中后必须再调一次 `r.confirm()`。`app/runtime/confirm.py` 的
  `_confirm_impl` 才是「截图 → `make_card_art.cutout_png` → `card_gallery.record`」的执行者，
  它靠场景塞的 `r.pre_hit` 短路入库、不再重扫；只设 `pre_hit` 不调 `confirm()`，卡片库里
  永远没有实拍图（`/api/cards` 查不到这条），前端只能退回 `cardArt.ts` 的设计稿。
- **水位**：填充块用 `fallocate -l 1G /data/local/tmp/ss_fNNN.bin`。**必须放
  `/data/local/tmp`**——同分区、但不在任何扫描器视野里；放 `/sdcard` 会被 LARGE_FILE /
  重复文件扫描器抓成「大文件清理」「重复文件清理」卡，抢在压缩分支之前命中。
- 单张图片要 **<50MB**：`ns/c;->H()J` 的大文件阈值在 64~128G 档是 50,000,000 字节，
  超过就会被 LARGE_FILE 抢先。19MB 正好安全。

### 实测（X6766，Android 17）

| 档 | 可用 | 图片总量 | 可压缩量 | 扫描行 | 卡面 |
|---|---|---|---|---|---|
| A | 55.5%（71.0G） | 9.56G | 2.94G | `startFinish2  0` | 图片压缩 3.15 GB / 18.59 GB/128 GB |
| B | 34.2% | 9.51G | 3.14G | `startFinish2  4` | 图片压缩 3.15 GB |
| C | 14.5%（18.6G） | 9.59G | 3.16G | `startFinish2  23` | 图片压缩 3.15 GB / 18.59 GB/128 GB |

### 实测（TECNO LK7k，标称 256G → 5G 档）

同一份代码在 256G 机上跑，`TARGET_MARGIN` 自适应把图片堆到 18.19G（可压缩 6.00G）：

| 档 | 可用 | 图片总量 | 可压缩量 | 扫描行 | 卡面 |
|---|---|---|---|---|---|
| A | 56.2% | 18.19G | 6.00G | `startFinish2  0` | 图片压缩 6.00 GB / 90.27 GB/256 GB |
| B | 35.3% | 18.19G | 6.00G | `startFinish2  0` | 图片压缩 6.00 GB / 90.27 GB/256 GB |
| C | 14.7% | 18.19G | 6.00G | `startFinish2  0` | 图片压缩 6.00 GB |

对照：同一台机只堆到 3.15G（旧版写死 3.15G 的行为）时，`LowRemindManager` 打
`compressTips ... imgCompressSize=3151501770 videoCompressSize=0` 紧跟 `showType  release`，
一张卡都不发。

`startFinish2` 后面的数字是 `m.i` 列表里命中的下标，**不同档位完全不同，不能拿来推 type**；
判「到底出了哪张卡」只看 launcher 侧 `TpkServiceCard onCardExposed call Aitips_Storage` +
`Aitips_widget_exposure`，以及截图。
`i2.k` 那套日志（`conformSize` / `compressTips` / `startScanImp`）一开始在 X6766 上怎么都看不到，
2026-12-02 才定位到原因：**它的 tag 是各模块自己的 tag（`V/LowStorageScan`），不是 `pm.debug`**，
所以 `setprop log.tag.pm.debug VERBOSE` 无效。改成
`setprop log.tag.LowStorageScan VERBOSE`（场景的 `_set_log_tags()` 会自动设）之后，
LK7k 上这批行全部可见，也因此直接读出了发卡判定规则。

### 找卡：智慧建议是竖向轮播

卡位里可能堆着天气卡（`mPriority:690000`）、课程表卡、存储卡（`180000`）等多张，默认只显示
优先级最高的那张 —— 只 dump 当前屏会一直判「没出卡」。场景用
`card_probe.find_card_fast(..., flips=3)`，在卡位里竖滑（`input swipe 789 900 789 620 300`）
翻 2~3 张，实测第 3 屏才翻到「图片压缩」。
