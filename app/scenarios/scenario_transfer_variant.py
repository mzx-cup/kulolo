r"""接驳建议卡的三套页面（同一张卡 · 三个 TPK page）。

为什么「只有打车 / 只有公交地铁」不是另一张卡
----------------------------------------
`com.transsion.atomicbrain.aitips.flightshuttle.tpk`（serviceId **40503**，
intent `transsion.intent.aitips.AITIPS_Transfer_Ride`）里打包了三套 page，
宿主按载荷顶层 `cardData.pageId` 去取 `pages/<pageId>`：

    index.json                 底部两个方块按钮：打车 + 公交地铁
    index_taxi_only.json       公交地铁那侧 `transitVisibility: "gone"`，只剩「打车」
    index_transit_only.json    打车那侧 `taxiVisibility: "gone"`，只剩「公交地铁」

这三个 page **不是三张卡**：`tvTitle` / `tvSubtitle` / 图标 / 背景完全相同，
差别只有那一个 `*Visibility` 字段和对应的 label。所以素材长得几乎一样是正常的。

真实链路怎么选页
----------------
`TransferRideIntent.resolvePageId()`（classes4.dex）只做一件事 —— 用
`PMUtils.isAppInstalled` 查两个包名：

    com.sdu.didi.psnger         滴滴
    com.eg.android.AlipayGphone 支付宝

    两个都装  → index.json
    只装滴滴  → index_taxi_only.json
    只装支付宝 → index_transit_only.json
    都没装    → 返回 null，getCardData 直接不出卡
               （日志串 "getCardData: no didi/alipay, pageId null"）

**这一步只查本机包管理，没有任何下载/安装调用**（反汇编里 PMUtils.isAppInstalled
只有 getPackageInfo + catch，全类没有 install/Download 字样）。所以「装了哪个
App 才出哪个按钮」是设计如此，不是漏了自动下载。

本模块做什么
------------
只切渲染页 —— **不动设备上的 App**。想连装/卸一起做，用主场景
`transfer_ride` 的「用哪个 App 承接」参数（走 :func:`transfer_apps.resolve`）。
两者的区别是：

    transfer_ride           装/卸 App + 按 App 现状选页，复刻真实链路
    transfer_ride_taxi_only 只投 index_taxi_only.json，不管设备装了什么

后者是用来「看一眼这一页长什么样」的，好处是不会因为设备上没滴滴就报错
（它压根不碰 App 状态；主场景会真的去装/卸）。

点了跳不跳得过去，取决于那个 App 到底装没装：

    onClickTaxi    {type: activity, packageName: com.sdu.didi.psnger,
                    componentName: com.didi.sdk.app.launch.splash.SplashActivity}
    onClickTransit {type: activity, action: VIEW,
                    uri: "alipays://platformapi/startapp?appId=200011235"}

一个显式 componentName、一个 alipays:// deeplink，没装时点击毫无反应 ——
和易安检卡「立即预约」同机制（普通 alipays:// deeplink）。

卡片本体（1208x2644 真机 dump）落在 `(546,459)-(1032,987)`，486x486。
"""
from __future__ import annotations

import app.cards.card_inject as card_inject
import app.scenarios.scenario_aviation_common as common
import app.scenarios.scenario_transfer_ride as ride
from app.scenarios.scenario_birthday import _cli_emit

INTENT_ID = ride.INTENT_ID          # transsion.intent.aitips.AITIPS_Transfer_Ride
SERVICE_ID = ride.SERVICE_ID        # "40503"

# 三个变体：id 后缀（进 hidden.variant）→ 页面名 / 场景标题 / 识别关键词
VARIANTS: dict[str, dict] = {
    "index": {
        "page_id": card_inject.PAGE_TRANSFER_BOTH,
        "title": "接驳建议卡片（两个按钮都显示）",
        "keywords": ("接驳建议", "打车", "公交地铁",
                     "Shuttle", "Taxi", "Transit",
                     "توصية النقل", "سيارة أجرة", "النقل العام"),
    },
    "taxi_only": {
        "page_id": card_inject.PAGE_TRANSFER_TAXI_ONLY,
        "title": "接驳建议卡片（只有打车）",
        # 这一页「公交地铁」那侧是 gone，别把它的词收进来 —— 万一命中了
        # 说明投的其实不是这一页。
        "keywords": ("接驳建议", "打车",
                     "Shuttle", "Taxi",
                     "توصية النقل", "سيارة أجرة"),
    },
    "transit_only": {
        "page_id": card_inject.PAGE_TRANSFER_TRANSIT_ONLY,
        "title": "接驳建议卡片（只有公交地铁）",
        "keywords": ("接驳建议", "公交地铁",
                     "Shuttle", "Transit",
                     "توصية النقل", "النقل العام"),
    },
}


def card_texts(lang: str, variant: str = "index") -> dict[str, str]:
    """三个 page 的渲染字段完全一致，只接 ride.CARD_TEXTS。

    `variant` 只为签名对齐 :mod:`scenario_train_variant`，不影响文案 ——
    差别全在 page 自己的 `*Visibility` 上。
    """
    return ride.card_texts(lang)


def variant_keywords(variant: str = "index") -> tuple[str, ...]:
    key = variant if variant in VARIANTS else "index"
    return tuple(VARIANTS[key]["keywords"])


def run(dev=None, emit=None, *, wait_sec: int = common.MOCK_WATCH_SEC,
        variant: str = "index",
        control: dict | None = None,
        confirm_fn=None, ask_fn=None) -> dict:
    """直投接驳建议卡的指定页面，**不动设备上的滴滴/支付宝**。

    `variant` 取 :data:`VARIANTS` 的键。要看「装/卸 App 之后真实链路会怎样」,
    用 :mod:`scenario_transfer_ride` 的 `trigger_app` 参数。
    """
    key = variant if variant in VARIANTS else "index"
    spec = VARIANTS[key]
    table = {lang: card_texts(lang, key) for lang in ("zh", "en", "ar")}
    out = common.run_generic(
        dev, emit,
        intent_id=INTENT_ID, service_id=SERVICE_ID,
        card_texts_map=table,
        keywords=tuple(spec["keywords"]),
        tag=f"transfer_var_{key}",
        title=spec["title"],
        wait_sec=wait_sec,
        page_id=spec["page_id"],
        control=control, confirm_fn=confirm_fn, ask_fn=ask_fn,
    )
    out["variant"] = key
    out["page_id"] = spec["page_id"]
    return out


if __name__ == "__main__":
    import argparse
    import sys

    from app.devices.phone_ctl import UiError

    ap = argparse.ArgumentParser(
        description="接驳建议卡的三套页面（TPK 40503 切页）")
    ap.add_argument("--variant", default="index",
                    choices=sorted(VARIANTS), help="要出哪一页")
    ap.add_argument("--wait-sec", type=int, default=common.MOCK_WATCH_SEC)
    ap.add_argument("--serial", default="",
                    help="设备序列号。接了两台机器时必填")
    ns = ap.parse_args()

    dev = None
    if ns.serial:
        from app.devices.phone_ctl import Device as _Device
        dev = _Device(serial=ns.serial)
    try:
        out = run(dev=dev, emit=_cli_emit, wait_sec=ns.wait_sec,
                  variant=ns.variant)
        print("\n完成：", out)
    except UiError as exc:
        print(f"\n失败：{exc}", file=sys.stderr)
        sys.exit(1)
