"""接驳建议卡（TPK 40503）的「用哪个 App 承接」开关：装/卸滴滴与支付宝，并给出该走哪一页。

为什么需要这个模块
------------------
用户反馈：真实链路上「没装支付宝/滴滴，接驳卡就不出现；只装了一个，底部就只剩一个按钮；
就算出来了，点按钮也没反应」。反编译 classes4.dex 的 TransferRideIntent.resolvePageId()
证实了这一点，TPK 里那三个 page 就是这么选的：

    PMUtils.isAppInstalled("com.sdu.didi.psnger")          # 滴滴
    PMUtils.isAppInstalled("com.eg.android.AlipayGphone")  # 支付宝
      两个都装 → index.json                 打车 + 公交地铁
      只装滴滴 → index_taxi_only.json       公交地铁那一侧 visibility=gone
      只装支付宝 → index_transit_only.json  打车那一侧 visibility=gone
      都没装   → resolvePageId 返回 null，getCardData 直接不出卡
                 （日志串 "getCardData: no didi/alipay, pageId null"）

PMUtils.isAppInstalled 的实现只有 ApplicationHolder.getContext().getPackageManager()
.getPackageInfo(...)，**没有任何下载或安装调用** —— 所以「不自动装 App 就不出卡」是设计
如此，不是漏了安装逻辑，也不可能靠「点一下卡」触发下载。

点击同样依赖这两个 App：pages/index.json 里 onClickTaxi 是显式 componentName
（com.sdu.didi.psnger / com.didi.sdk.app.launch.splash.SplashActivity），
onClickTransit 是 alipays://platformapi/startapp?appId=200011235 的 deeplink。
没装 = 点击什么都不会发生。

本项目走的是直投（MockIntentEvent → TACS），可以强行指定 pageId，所以「只想看某一页」
在渲染层面并不需要真的卸掉另一个 App；但要让「点按钮真能跳过去」，那个 App 必须真的装着。
本模块就干这两件事：按选择装/卸 App，再按最终装好的情况返回该用的 pageId。
"""

from __future__ import annotations

import os

import app.cards.card_inject as card_inject
import app.scenarios.scenario_app_suggest as app_suggest
from app.devices.phone_ctl import Device, UiError

DIDI_PACKAGE = "com.sdu.didi.psnger"
DIDI_LABEL = "滴滴"
# 共享盘上滴滴只有一个 arm64-v8a 的单 APK（应用宝 8.0.20 那个包只有
# armeabi-v7a，X6765 的 abilist 只有 arm64-v8a，装必报 NO_MATCHING_ABIS，
# 所以留的是同一版本号下 arm64 的那份 76449476 字节）。
DIDI_APK = os.path.join(card_inject.SHARE_APK_DIR, "Didi_8.0.20_arm64.apk")
DIDI_REF_SIZE = 76449476   # 只用于装失败时组织提示，不当安装门槛

ALIPAY_PACKAGE = "com.eg.android.AlipayGphone"
ALIPAY_LABEL = "支付宝"
# 共享盘上支付宝是 XAPK（388 MB，两个分包），必须 install-multiple 拆装。
ALIPAY_XAPK = os.path.join(card_inject.SHARE_APK_DIR, "Alipay_12.12.36.7600_APKPure.xapk")
ALIPAY_REF_SIZE = 388873897   # 只用于装失败时组织提示，不当安装门槛

# 「用哪个 App 承接」的取值。空串 = 按设备现状自动选页（等于复现真实链路）。
TRIGGER_APPS = ("", "both", "didi", "alipay", "none")

# 易安检卡（TPK 01468）只跟支付宝有关：规则 10099 的 ability 13 只列了
# com.eg.android.AlipayGphone，卡片上 onClickCard / onClickReserve 也都是
# alipays:// deeplink。所以它的选项只有「装 / 卸 / 不管」。
ALIPAY_TRIGGERS = ("", "alipay", "none")

# 每个选择该走哪一页。"" 由 _page_for_installed 现算。
_PAGE_BY_TRIGGER = {
    "both": card_inject.PAGE_TRANSFER_BOTH,
    "didi": card_inject.PAGE_TRANSFER_TAXI_ONLY,
    "alipay": card_inject.PAGE_TRANSFER_TRANSIT_ONLY,
    "none": card_inject.PAGE_TRANSFER_BOTH,
}

_LABELS = {
    "": "自动",
    "both": "两个都装",
    "didi": "只要滴滴",
    "alipay": "只要支付宝",
    "none": "都不装",
}


def label(trigger_app: str) -> str:
    """把参数值翻成人话，写进日志和结果摘要。"""
    return _LABELS.get(trigger_app, trigger_app)


def installed(dev: Device, package: str) -> bool:
    """本机装了没有。走 pm path，等同于反编译里那句 isAppInstalled。"""
    out = dev.shell(f"pm path {package}")
    return "package:" in out


def _page_for_installed(didi: bool, alipay: bool) -> str:
    """复刻 TransferRideIntent.resolvePageId() 的分支。"""
    if didi and alipay:
        return card_inject.PAGE_TRANSFER_BOTH
    if didi:
        return card_inject.PAGE_TRANSFER_TAXI_ONLY
    if alipay:
        return card_inject.PAGE_TRANSFER_TRANSIT_ONLY
    return card_inject.PAGE_TRANSFER_BOTH


def _install_apk(dev: Device, r, path: str, package: str, lab: str) -> bool:
    """按 XAPK / 单 APK 自适应安装，装完用 pm path 复查。"""
    if not os.path.exists(path):
        r.log(f"共享盘上找不到 {lab} 的安装包：{path}")
        return False
    problem = app_suggest._zip_broken(path, None)
    if problem:
        # 只记日志不拦：共享盘重传时大小会变，报错原样回传更有用。
        r.log(f"{lab} 安装包预检有问题（先按原命令试装一次）：{problem}")
    if app_suggest._xapk_modules(path):
        if app_suggest._install_xapk(dev, r, path, package, lab):
            return True
        r.log("XAPK 拆包安装失败，退回单文件 adb install 再试一次")
    rc, out = app_suggest._adb(dev, "install", "-r", "-t", "-d", path)
    if rc != 0:
        r.log(f"安装 {lab} 失败：{out.strip()[:400]}")
        return False
    if not installed(dev, package):
        r.log("adb install 返回成功但 pm path 仍找不到包")
        return False
    r.ok(f"{lab} 安装成功（{package}）")
    return True


def ensure_alipay(dev: Device, r) -> None:
    """确保支付宝装着。共享盘上有 XAPK，能自动装。"""
    if installed(dev, ALIPAY_PACKAGE):
        r.ok(f"{ALIPAY_LABEL}已安装（{ALIPAY_PACKAGE}）")
        return
    r.step(f"安装{ALIPAY_LABEL}（共享盘 XAPK，{ALIPAY_XAPK}）")
    if _install_apk(dev, r, ALIPAY_XAPK, ALIPAY_PACKAGE, ALIPAY_LABEL):
        r.ok(f"{ALIPAY_LABEL}已就位（点卡片上的按钮才会真的跳过去）")
        return
    problem = app_suggest._zip_broken(ALIPAY_XAPK, None)
    hint = f"根因：{problem}" if problem else "共享路径可能不可访问"
    raise UiError(
        f"安装{ALIPAY_LABEL}失败（{hint}）。"
        f"共享路径：{ALIPAY_XAPK}（参考大小 {ALIPAY_REF_SIZE} 字节）。"
        f"也可以先手动 adb install 后再跑，或把 trigger_app 改成「都不装」。")


def ensure_didi(dev: Device, r) -> None:
    """确保滴滴装着。共享盘上有 arm64 的单 APK，能自动装。"""
    if installed(dev, DIDI_PACKAGE):
        r.ok(f"{DIDI_LABEL}已安装（{DIDI_PACKAGE}）")
        return
    r.step(f"安装{DIDI_LABEL}（共享盘 APK，{DIDI_APK}）")
    if _install_apk(dev, r, DIDI_APK, DIDI_PACKAGE, DIDI_LABEL):
        r.ok(f"{DIDI_LABEL}已就位（点卡片上的「打车」才会真的跳过去）")
        return
    problem = app_suggest._zip_broken(DIDI_APK, None)
    hint = f"根因：{problem}" if problem else "共享路径可能不可访问"
    raise UiError(
        f"安装{DIDI_LABEL}失败（{hint}）。"
        f"共享路径：{DIDI_APK}（参考大小 {DIDI_REF_SIZE} 字节）。"
        f"也可以先手动 adb install 后再跑，或把 trigger_app 改成"
        f"「只要支付宝」或「都不装」。")


def _uninstall(dev: Device, r, package: str, lab: str) -> None:
    """卸掉一个 App。只在用户明确要求「只留一个」时才调。"""
    if not installed(dev, package):
        return
    r.step(f"卸载{lab}（{package}）—— 真实链路按装没装选页，留着它这一页就不是你要的")
    rc, out = card_inject._adb(dev, "uninstall", package)
    if rc != 0 or installed(dev, package):
        raise UiError(
            f"卸载{lab}失败：{out.strip()[:300]}。"
            f"可以手动 adb uninstall {package} 再重跑，或把 drop_other 改成「留着」。")
    r.ok(f"{lab}已卸载")


def resolve(dev: Device, r, trigger_app: str, drop_other: str = "1") -> str:
    """按用户选择装/卸 App，返回这次该投的 TPK 页面（pageId）。

    trigger_app: ""（自动）/ "both" / "didi" / "alipay" / "none"
    drop_other:  "1" = 只为某一个 App 时，把另一个卸掉（这样真实链路也会切成这一页）
    """
    key = trigger_app if trigger_app in TRIGGER_APPS else ""
    drop = str(drop_other) not in ("0", "false", "False", "")

    r.step(f"准备接驳 App：{label(key)}（当前滴滴 {'有' if installed(dev, DIDI_PACKAGE) else '无'}"
           f"，支付宝 {'有' if installed(dev, ALIPAY_PACKAGE) else '无'}）")

    if key == "":
        didi = installed(dev, DIDI_PACKAGE)
        alipay = installed(dev, ALIPAY_PACKAGE)
        page = _page_for_installed(didi, alipay)
        if not didi and not alipay:
            r.ok("两个都没装：直投照样能把卡画出来（两个按钮都在），"
                 "但真实链路这一步就返回 null、根本不出卡；而点这两个按钮也不会有反应")
        else:
            r.ok(f"按设备现状选页：{page}")
        return page

    if key == "both":
        ensure_didi(dev, r)
        ensure_alipay(dev, r)
        r.ok(f"两个 App 都在，投 {card_inject.PAGE_TRANSFER_BOTH}（两个按钮都显示）")
        return card_inject.PAGE_TRANSFER_BOTH

    if key == "didi":
        ensure_didi(dev, r)
        if drop:
            _uninstall(dev, r, ALIPAY_PACKAGE, ALIPAY_LABEL)
        r.ok(f"投 {card_inject.PAGE_TRANSFER_TAXI_ONLY}（底部只剩「打车」）")
        return card_inject.PAGE_TRANSFER_TAXI_ONLY

    if key == "alipay":
        ensure_alipay(dev, r)
        if drop:
            _uninstall(dev, r, DIDI_PACKAGE, DIDI_LABEL)
        r.ok(f"投 {card_inject.PAGE_TRANSFER_TRANSIT_ONLY}（底部只剩「公交地铁」）")
        return card_inject.PAGE_TRANSFER_TRANSIT_ONLY

    # key == "none"
    if drop:
        _uninstall(dev, r, ALIPAY_PACKAGE, ALIPAY_LABEL)
        _uninstall(dev, r, DIDI_PACKAGE, DIDI_LABEL)
    r.ok("两个 App 都没有：卡面照旧两个按钮，但点下去不会有任何反应 —— 这就是用户看到的现场")
    return card_inject.PAGE_TRANSFER_BOTH


def ensure_real(dev: Device, r, trigger_app: str = "", drop_other: str = "1") -> str:
    """真实链路（短信/感知管线）出卡前的接驳 App 前置。

    和 resolve() 只差在 key="" 这一档：
      * 直投模式下「照设备现状」是忠实复现（两个都没装也能把卡画出来）；
      * 真实链路不行 —— TrainChinaUtils.maybeSendTransferRide 一进来就查
        ``PMUtils.isAppInstalled``，两个都没装直接打
        ``transferRide:skip no didi/alipay`` 然后 return，卡**永远不会**出现。
        用户看到的现象就是「接驳卡怎么都不出」，跟 fans 一点关系都没有。

    所以真实链路的自动档改成「两个都没有就装滴滴」：滴滴是 76MB 单 APK，
    支付宝是 388MB 的 XAPK 要拆包 install-multiple，慢一个量级。
    """
    key = trigger_app if trigger_app in TRIGGER_APPS else ""
    if key == "":
        didi = installed(dev, DIDI_PACKAGE)
        alipay = installed(dev, ALIPAY_PACKAGE)
        if didi or alipay:
            page = _page_for_installed(didi, alipay)
            r.ok(f"真实链路按设备现状选页：{page}（滴滴 {'有' if didi else '无'}、"
                 f"支付宝 {'有' if alipay else '无'}）")
            return page
        r.step("真实链路要求至少装一个接驳 App（两个都没装时 TransferRideIntent "
               "resolvePageId() 返回 null、根本不出卡），先自动装滴滴")
        ensure_didi(dev, r)
        r.ok(f"滴滴已就位，本次真实链路走 {card_inject.PAGE_TRANSFER_TAXI_ONLY}")
        return card_inject.PAGE_TRANSFER_TAXI_ONLY

    if key == "none":
        resolve(dev, r, key, drop_other)
        raise UiError(
            "真实链路选了「都不装」：TransferRideIntent.resolvePageId() 会返回 null，"
            "卡片本来就不会出现（日志串 transferRide:skip no didi/alipay）。"
            "想验证这张卡请选「自动」或「只要滴滴 / 只要支付宝」。")

    return resolve(dev, r, key, drop_other)


def resolve_alipay(dev: Device, r, trigger_app: str, drop_other: str = "1") -> None:
    """易安检卡（TPK 01468）的同类开关：只装/卸支付宝。

    和接驳卡不同，这张卡没有「按装没装选页」的分支 —— 它只有一个 page，
    支付宝只影响两件事：

      1. 真实链路出不出卡：规则 10099 的 constraint 里有 ability 13
         （app installed check ability，values=[com.eg.android.AlipayGphone]），
         没装支付宝 → isAbilityMatch 打 "not match" → 规则不成立 → 卡不出现。
         反编译 AppInstallCheckAbility 只有 PMUtils.isAppInstalled，没有任何下载动作。
      2. 点了跳不跳得过去：pages/index.json 里 onClickCard 与 onClickReserve
         都是 alipays://platformapi/startapp?appId=2021001175631285&page=... 的
         deeplink，没装支付宝点了毫无反应。

    直投不经过规则引擎，所以本机装不装支付宝都能把卡画出来（本项目的素材就是
    在没装的机器上采的）；这个函数只负责把「要不要装」这件事做成可点的按钮。

    trigger_app: ""（不动设备）/ "alipay"（确保装着）/ "none"（没有支付宝的现场）
    """
    key = trigger_app if trigger_app in ALIPAY_TRIGGERS else ""
    drop = str(drop_other) not in ("0", "false", "False", "")

    has = installed(dev, ALIPAY_PACKAGE)
    r.step(f"准备易安检用的 App：{label(key) if key else '不动设备'}"
           f"（当前支付宝 {'有' if has else '无'}）")

    if key == "":
        r.ok("不动设备上的 App：直投不经过规则引擎，没装支付宝也能把这张卡画出来；"
             "但真实链路会因 ability 13 不成立而根本不出卡，点「立即预约」也不会跳")
        return

    if key == "alipay":
        ensure_alipay(dev, r)
        r.ok("支付宝已就位：点「立即预约」会走 alipays:// 打开易安检预约页")
        return

    # key == "none"
    if drop:
        _uninstall(dev, r, ALIPAY_PACKAGE, ALIPAY_LABEL)
    r.ok("没有支付宝：真实链路这条规则（10099）不成立、卡不出现；"
         "直投虽然能画出来，但点整张卡和「立即预约」都不会有任何反应")
