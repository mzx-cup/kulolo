"""视频省存储卡片（占位 · 未完成）。

为什么这里只有一段抛错的占位
============================
视频压缩卡和图片压缩卡走的是**同一条** PhoneMaster 低存储链路，只差最后发卡时
`type` 取 "23"（图片）还是 "24"（视频）：

    lowstorage/m;->g(J I)V       扫描结束回调：type=="23" 写 image_compress_size，
                                 "24" 写 video_compress_size
    lowstorage/j;->l(j$a)        读两个 sp，按可用空间分档，选 type 后调 u;->l()

但 `j;->l()` 的 compress 分支尾段（_tmp_j_all.txt L1578-1585）在比较 type 时是这样写的：

    invoke-static p;->b(Object,Object)Z     // type.equals("23") ?
    ...
    if-eqz -> 跳过 move-wide v9, v13        // "23" 保留 image_compress_size
    move-wide v9, v13                       // 否则改用 video_compress_size
    ...
    invoke-static p;->b(Object,Object)Z     // 再与 "24" 比?
    if-eqz -> return-object v17             // "24" 直接 return null

也就是说 **type="24" 在这一层被写死成 return null**，视频卡永远进不到
`u;->l(...)` 那个真正的发卡函数。这不是配置或频控问题，改机上的任何开关都绕不过去。

另一半约束在扫描侧：`ns/b0`（VideoCompressScanStrategy）要求扩展名
{3gp,mp4,avi,mkv,mov,mts} 且能被 `MediaMetadataRetriever` 取到首帧、分辨率低于
min(1440, 系统能力) 才算候选。fallocate 造的 1G 空 mp4、screenrecord 出来的
20 秒 0.85MB 小视频都过不了，实测 `VIDEO_COMPRESS` 扫描 2 毫秒就 FINISHED。

所以这条场景先只占位：前端打「未完成」小标并禁用运行，等产品侧放开发卡
（或拿到真实可解码、码率足够高的视频素材）再补实现。真跑起来时应当复用
`scenario_storage_saving` 的素材/水位/灭屏/找卡那套骨架，只把 type 换成 "24"。
"""
from __future__ import annotations

from phone_ctl import UiError


def run(dev=None, emit=None, **kwargs):
    """占位场景：直接把「为什么跑不了」原样抛给调用方。

    签名和别的场景保持一致（`dev`/`emit` + 框架透传的 kwargs），这样
    `main._run_scenario` 那句 `sce["module"].run(dev, emit=emit, **kwargs)`
    在这里不会因为参数不匹配而报 TypeError —— 报出来的是能读懂的 UiError。
    """
    raise UiError(
        "视频省存储卡片还没做出来：PhoneMaster 在 lowstorage/j;->l() 里把 "
        "type=\"24\" 写死成 return null，视频压缩卡永远发不出来；"
        "VIDEO_COMPRESS 还要求真实可解码的视频容器，本机造不出可用素材。"
        "详见 scenario_storage_saving_video.py 的模块注释。"
    )
