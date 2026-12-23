r"""航空三张附属卡的公共直投骨架（易安检 / 行李转盘 / 接驳建议）。

为什么单独抽一层
----------------
易安检、行李转盘、接驳建议这三张卡跟航班出行卡是同一族：都挂在桌面
「智慧建议」小部件上、都靠 TPK 渲染、尺寸同为 2*2。它们的 ``run()``
除了「intent id / serviceId / 三语文案 / 识别关键词」以外完全一样，
所以把骨架抽到这里，三个 ``scenario_*.py`` 各自只声明自己的那四样东西。

主路：MockIntentEvent 直投
--------------------------
和 ``scenario_courier.py`` / ``scenario_flight.py`` 一样走

    am start-service -n <MOCK 组件> -a <DISPATCH action> \
      --es action_type mock_json --es data_type MOCK_INTENT \
      --es request_id <rid> --es json_data <base64> --ez json_b64 true

绕开短信、规则引擎、云端下发。四个必踩坑见 ``card_inject`` 的模块 docstring。

``<MOCK 组件>`` 是**运行时探测**出来的，不是写死的：老固件是
``com.transsion.atomicbrain/.debug.DebugService``（action 为
``brain.intent.action.DISPATCH_EVENT``），17.00.00.119 起的 release 包把这个
调试入口裁掉了，只剩测试包 DemoHost 的
``com.example.tpk.client/.RuleMockService``（action 为
``core.intent.action.DISPATCH_EVENT``）。``card_inject.resolve_channel`` 会挑
一条真能用的，DemoHost 缺包时还会自动从共享盘装。

| 卡片     | intentId                                     | serviceId |
|----------|----------------------------------------------|-----------|
| 易安检   | transsion.intent.aitips.AITIPS_Airport_Security | 01468   |
| 行李转盘 | transsion.intent.aitips.AITIPS_Baggage_Carousel | 22568   |
| 接驳建议 | transsion.intent.aitips.AITIPS_Transfer_Ride    | 40503   |

**新卡第一次直投报 `filter by service not found` 时，先 `pm clear
com.transsion.atomiccore`。** 实测原因：TACS 宿主的本地 Room 库里只登记了
133 条 TPK，而 APK 的 ``assets/prebuild_tpk`` 有 156 条 —— clear 之后
``AssetsTpkDownloader.prebuildTpkToDownloadInfo`` 会重新遍历 assets 导入，
清单一恢复，上述三张卡立刻可投。``card_inject.clear_atomic`` 只清 launcher
与 atomicbrain，**不清 atomiccore**，所以这一步要单独做（见 ``reset_tpk_registry``）。
"""

from __future__ import annotations

import time

import app.cards.card_inject as card_inject
import app.cards.card_probe as card_probe
from app.devices.phone_ctl import UiError
from app.scenarios.scenario_birthday import Runner, device_date

# 直投后盯多久（轮播要滑几次才露出卡；实测 1~7 屏）
MOCK_WATCH_SEC = 25


def _channel_name(dev) -> str:
    """报日志用：当前这台机器实际走的是哪条直投通道。"""
    try:
        comp, _action = card_inject.resolve_channel(dev)
    except Exception:  # noqa: BLE001 —— 只为好看的日志，查不到就算了
        return "MOCK 通道"
    return ("atomicbrain .debug.DebugService"
            if comp.startswith("com.transsion.atomicbrain/")
            else f"DemoHost {comp}")

# 恢复 TPK 注册表时清的包。只清 atomiccore —— 它才是 TPK 清单的宿主。
TPK_REGISTRY_PKG = "com.transsion.atomiccore"

# 清完要让 atomiccore 把 assets 重新导入，实测 3 秒够了（会打
# `updateIntentDefinitionFromAssets done` + `prebuildTpkToDownloadInfo`）
TPK_REBUILD_SEC = 3.0


def reset_tpk_registry(dev, r: Runner | None = None) -> None:
    """``pm clear com.transsion.atomiccore`` 并等它把 assets 里的 TPK 重新导入。

    什么时候需要它：某张卡直投后 TACS 日志里出现
    ``handleCreateOrUpdateIntent: filter by service not found`` 或
    ``filter by intentDefinition``。这说明 TPK 文件在 APK 里、但运行时
    注册表没登记 —— 清一次 atomiccore 就好。
    """
    if r is not None:
        r.step("重建 TPK 注册表（pm clear com.transsion.atomiccore）")
    try:
        dev.shell(f"pm clear {TPK_REGISTRY_PKG}")
    except Exception as exc:  # noqa: BLE001
        if r is not None:
            r.log(f"pm clear {TPK_REGISTRY_PKG} 失败：{exc}（继续尝试直投）")
        return
    time.sleep(TPK_REBUILD_SEC)
    if r is not None:
        r.ok(f"{TPK_REGISTRY_PKG} 已重置，assets 里的 TPK 会重新登记")


def tpks_ready(dev, service_id: str) -> bool:
    """运行时 TPK 清单里有没有这个 serviceId。

    读的是 ``StaticManager`` 那行
    ``getTpkConfigByIntentId ... tpkConfigInfoList=[...]``，
    但那条日志只在有新 intent 进来时才打，所以这里改用更直接的
    ``dumpsys`` 兜底：查不到就返回 False，让调用方决定要不要重建。
    """
    out = card_inject._run(dev, "logcat -d -t 400 2>/dev/null "
                                "| grep getTpkConfigByIntentId | tail -1")
    if not out:
        return False
    return service_id in out


def run_card(dev, r: Runner, *, intent_id: str, service_id: str,
             texts: dict[str, str], keywords: tuple[str, ...],
             tag: str, title: str, wait_sec: int = MOCK_WATCH_SEC,
             page_id: str | None = None,
             try_reset: bool = True) -> dict:
    """直投一张卡并等它在桌面上露出来。三个 scenario_*.py 共用这一段。

    ``texts`` 是**当前语言**的渲染字段（调用方用 ``CARD_TEXTS[lang]`` 取好）。
    ``tag`` 只用于日志与截图命名（中文，便于读）。
    ``page_id`` 用来切 TPK 页面（同一张卡的另一形态，如「检票口变更」
    「航班延误」）；``None`` = TPK 默认首页。
    """
    r.step(f"清掉原子化缓存（当前语言 {card_inject.device_lang(dev)}）")
    card_inject.clear_atomic(dev, r)

    page_note = f"，页 {page_id}" if page_id else ""
    r.step(f"直投{title}（MockIntentEvent → TACS / TPK {service_id}{page_note}）")
    out = card_inject.inject(dev, r, intent_id, texts, tag=tag, page_id=page_id)
    if not card_inject.dispatch_ok(out):
        raise UiError(card_inject.dispatch_error(out, title))
    r.ok("intent 已被 TACS 接住（走 " + _channel_name(dev) + "）")

    found, kw, box = card_inject.wait_card(
        dev, r, intent_id, keywords, wait_sec=int(wait_sec), shot_tag=title)

    if (found is None or box is None) and try_reset:
        # 第一次没出来，很可能是 TPK 注册表不全（见模块 docstring）。
        # 重建一次再投，成功率高得多。
        r.log("第一次没出卡，怀疑 TPK 注册表不全 —— 重建一次再投")
        reset_tpk_registry(dev, r)
        card_inject.clear_atomic(dev, r)
        out2 = card_inject.inject(dev, r, intent_id, texts, tag=f"{tag}2",
                                  page_id=page_id)
        if card_inject.dispatch_ok(out2):
            out = out2
            found, kw, box = card_inject.wait_card(
                dev, r, intent_id, keywords,
                wait_sec=int(wait_sec), shot_tag=title)

    if found is None or box is None:
        detail = f"（日志旁证：{found}）" if found else ""
        raise UiError(
            f"直投的 intent 被接住了，但桌面上没滑出{title}。{detail}"
            "常见原因：①小部件被别的高优先级卡占满（先 pm clear launcher3 + "
            "atomicbrain 再来）；②当前语言不在中/英/阿三语里，文案对不上；"
            f"③TPK {service_id} 没在运行时注册表里（pm clear "
            f"{TPK_REGISTRY_PKG} 重建一次）。")
    # 把命中的画面交回给 main.py 的确认环节，别再重扫一遍。
    # run_generic 结尾自己写着「不再重扫，重扫会把轮播划走」，但以前没有
    # 给 r.pre_hit，main.py 的 _confirm_impl 见不到这张卡，于是又起一轮
    # find_card_fast / find_card_anywhere —— 恰恰是把已经露出来的卡划走、
    # 最后判成「没出卡」。这里补上 pre_hit（box 已是卡片本体框，可直接给
    # make_card_art.cutout_png 裁素材）。
    if found and box is not None:
        r.pre_hit = card_probe.CardHit(
            where="home", text=found, keyword=kw or "",
            texts=[t for t in (found or "").split(" / ") if t], box=box)
    return {"card_texts": (found,), "card_keyword": kw or "", "card_box": box,
            "lang": card_inject.device_lang(dev), "path": "mock",
            "dispatch": out}


def run_generic(dev=None, emit=None, *, intent_id: str, service_id: str,
                card_texts_map: dict[str, dict[str, str]],
                keywords: tuple[str, ...], tag: str, title: str,
                wait_sec: int = MOCK_WATCH_SEC,
                page_id: str | None = None,
                prepare=None,
                control: dict | None = None,
                confirm_fn=None, ask_fn=None) -> dict:
    """三个附属卡的统一 ``run()`` 实现（由它们各自的 ``run`` 转调）。

    ``prepare`` 是可选的前置钩子：签名 ``prepare(dev, r) -> str | None``，在清缓存
    和直投之前调，返回值若不为空就当作本次要投的 pageId。接驳卡用它先装/卸
    滴滴和支付宝、再按最终装好的情况挑 TPK 页面（见 transfer_apps.py）。
    """
    from app.devices.phone_ctl import Device as _Device

    dev = dev or _Device()
    r = Runner(dev, emit, control=control, confirm_fn=confirm_fn, ask_fn=ask_fn)
    dev.log = r.log

    wait_sec = max(5, min(180, int(wait_sec)))
    lang = card_inject.device_lang(dev)
    texts = card_texts_map.get(lang, card_texts_map["en"])
    target_day = device_date(dev)

    # 前置钩子（装/卸 App、算 pageId）必须在 clear_atomic 和直投之前跑完，
    # 否则 App 状态变了、卡片已经按旧状态画出来了。
    if prepare is not None:
        page_id = prepare(dev, r) or page_id
        lang = card_inject.device_lang(dev)   # 装/卸 App 可能弹窗改语言，重取一次
        texts = card_texts_map.get(lang, card_texts_map["en"])

    result = {"lang": lang, "wait_sec": wait_sec, "intent_id": intent_id,
              "service_id": service_id, "page_id": page_id or "",
              "date": target_day.strftime("%Y-%m-%d")}
    r.log(f"系统语言 {lang}；卡片 {title}（TPK {service_id}）")

    got = run_card(dev, r, intent_id=intent_id, service_id=service_id,
                   texts=texts, keywords=keywords, tag=tag, title=title,
                   wait_sec=wait_sec, page_id=page_id)
    result.update({k: v for k, v in got.items() if k != "card_texts"})

    r.step(f"确认{title}")
    shown = got["card_texts"][0] if got.get("card_texts") else ""
    # 这里才是「入库」那一步：截图、抠图、写卡片库全在 main.py 的
    # _confirm_impl 里，它由 r.confirm() 触发。run_card 已经把命中的画面
    # 塞进 r.pre_hit，_confirm_impl 见到 pre_hit 就直接入库、不再重扫。
    if got.get("card_texts") and not r.confirm():
        raise UiError(f"直投的{title}已出现在桌面上，但入库确认失败")
    r.ok(f"直投已出卡：{shown}（已入库，不再重扫，重扫会把轮播划走）")

    dev.stayon(False)
    result["device_time_after"] = card_inject._run(
        dev, "date \"+%Y-%m-%d %H:%M:%S %Z\"")
    result["card_text"] = shown
    result["steps"] = r._no
    result["ok"] = True
    result["summary"] = (f"完成。桌面智慧建议出现{title}（{shown}），"
                         f"语言 {lang}，走 mock 直投。")
    return result
