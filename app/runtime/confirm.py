"""确认与入库：_confirm_impl 负责截图/裁切/卡片入库，以及 ask 回调与模块参数检查。"""
from __future__ import annotations


import argparse
import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
from collections import Counter
import time
import traceback
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import app.cards.card_art_worker as card_art_worker

import adbutils
import app.infra.app_version as app_version
_START_VERSION = app_version.VERSION
import app.infra.github_update as github_update
import app.infra.updater as updater
import app.infra.app_log as app_log
import app.cards.card_gallery as card_gallery
import app.domain.run_history as run_history
import app.cards.card_probe as card_probe
import app.cards.card_thumbs as card_thumbs
import app.devices.fast_clock as fast_clock
import app.cards.freq_control as freq_control
import app.domain.locale_kit as locale_kit
import app.devices.locale_switch as locale_switch
import app.infra.runtime_paths as runtime_paths
import app.scenarios.scenario_alarm as scenario_alarm
import app.scenarios.scenario_airport_security as scenario_airport_security
import app.scenarios.scenario_alarm_close as scenario_alarm_close
import app.scenarios.scenario_alarm_prompt as scenario_alarm_prompt
import app.scenarios.scenario_app_suggest as scenario_app_suggest
import app.scenarios.scenario_transsion_work as scenario_transsion_work
import app.scenarios.scenario_baggage_carousel as scenario_baggage_carousel
import app.scenarios.scenario_birthday as scenario_birthday
import app.scenarios.scenario_boomplay_music as scenario_boomplay_music
import app.scenarios.scenario_visha_music as scenario_visha_music
import app.scenarios.scenario_courier as scenario_courier
import app.scenarios.scenario_cross_region as scenario_cross_region
import app.scenarios.scenario_festival as scenario_festival
import app.scenarios.scenario_flight as scenario_flight
import app.scenarios.scenario_greeting as scenario_greeting
import app.scenarios.scenario_life_card as scenario_life_card
import app.scenarios.scenario_anti_peek_notice as scenario_anti_peek_notice
import app.scenarios.scenario_app_lock as scenario_app_lock
import app.scenarios.scenario_train_card as scenario_train_card
import app.scenarios.scenario_power_outage as scenario_power_outage
import app.scenarios.scenario_power_outage_171 as scenario_power_outage_171
import app.scenarios.scenario_suggestion_171 as suggestions
import app.scenarios.scenario_power_outage_171_24 as scenario_power_outage_171_24
import app.scenarios.scenario_power_outage_restore_171 as scenario_power_outage_restore_171
import app.scenarios.scenario_traffic_warning_171 as scenario_traffic_warning_171
import app.scenarios.scenario_traffic_restore_171 as scenario_traffic_restore_171
import app.scenarios.scenario_water_outage_warning_171 as scenario_water_outage_warning_171
import app.scenarios.scenario_water_outage_restore_171 as scenario_water_outage_restore_171
import app.scenarios.scenario_power_restore as scenario_power_restore
import app.scenarios.scenario_power_saving as scenario_power_saving
import app.scenarios.scenario_satellite as scenario_satellite
import app.scenarios.scenario_smart_traffic as scenario_smart_traffic
import app.scenarios.scenario_storage_saving as scenario_storage_saving
import app.scenarios.scenario_storage_saving_video as scenario_storage_saving_video
import app.scenarios.scenario_abnormal_weather as scenario_abnormal_weather
import app.scenarios.scenario_summary_report as scenario_summary_report
import app.scenarios.scenario_personal_knowledge as scenario_personal_knowledge
import app.scenarios.scenario_dual_system as scenario_dual_system
import app.scenarios.scenario_worship_mode as scenario_worship_mode
import app.scenarios.scenario_battery as scenario_battery
import app.scenarios.scenario_transfer_ride as scenario_transfer_ride
import app.scenarios.scenario_train_transfer as scenario_train_transfer
import app.scenarios.scenario_train_gate as scenario_train_gate
from app.devices.phone_ctl import DailyQuotaFull
from app.devices.phone_ctl import Device, UiError, ScenarioStopped
from app.runtime.registry import SCENARIOS_BY_ID
from app.runtime.context import _lock, _session, get_device


def _confirm_impl(dev, scenario_id: str, r, emit, ctrl) -> bool:
    import io  # 确保 io 在整个函数作用域可用（下面多个分支都用到）
    """场景线程的确认回调：**自动**识别卡片是否出来了，不再问人。

    以前这里会发一个 confirm 事件、阻塞等前端点「已触发 / 未触发」。
    现在改成：拿当前场景声明的关键词（SCENARIOS[*].card_keywords），
    回桌面首页，在**智慧建议小部件**里一张一张滑轮播去找。
    命中就现场截取小部件里的卡片、存进卡片库并返回 True；翻完一轮没有才
    返回 False。

    重要：锁屏 / 顶部灵动岛的原子卡片（atomic_title）是另一种 UI，
    不能当作智慧建议卡片截图归位。哪怕锁屏文案与目标关键词一致，也必须
    继续回桌面找真正的智慧建议卡片，不能用锁屏图片冒充。

    三个决定行为的细节：

    * **没有声明关键词的场景**（例如弹窗类、锁屏通知类）直接返回 True ——
      和以前「不调用就是通过」的行为一致，不能因为识别不了就判失败。
    * **自动识别失败也不弄死整轮流程**：返回 False 只会让前端显示「未触发」，
      场景本身的步骤都跑完了。真正的报错仍然走异常。
    * **找不到就清桌面状态重来**：每轮识别若上一轮没命中，只 `pm clear
      com.transsion.launcher3`（小部件布局/轮播位置，清了会自己重建）。
      **绝不清 atomicbrain / atomiccore**：实测清一次 atomiccore 会让 TACS 的
      `getImportantCardConfig` 从 cardsCount=5 掉到 0，之后所有卡都发不出来、
      只能重启手机恢复（详见 freq_control 模块注释）。以前这里清三条，
      结果就是「跑失败一次之后连着几轮全失败」。节日卡片（festival_*）因为
      要联网拉节日数据、生成最慢，亮屏后先安静等 7 分钟再决定要不要清；
      其它卡片仍是 90 秒快速失败，不跟着干等。
    * 可被暂停/结束打断：识别期间穿插检查，点了「结束」能立刻停。

    多设备并发下它不再读任何全局：设备句柄、场景 id、事件出口、控制开关
    全部由调用方（Session.run_scenario）按这台设备传进来 —— 两台设备同时
    认卡时，日志、暂停/结束、卡片入库各走各的。
    """
    sid = scenario_id
    sce = SCENARIOS_BY_ID.get(sid) or {}
    # 先保存本次解锁的目标规则结果，翻完轮播后 logcat 可能已被覆盖。
    important_rule = freq_control.IMPORTANT_RULES.get(sid)
    important_blockers = (freq_control._recent_rule_blockers(dev, rule_id=important_rule)
                          if important_rule else None)
    if sid in suggestions.IDS:
        important_blockers = []
    keywords = sce.get("card_keywords") or ()
    # 有的卡片标题里带随机名字，要等场景跑到一半才知道 —— 允许写成回调
    if callable(keywords):
        keywords = keywords(r)
    keywords = tuple(k for k in (keywords or ()) if k)
    if not keywords:
        emit({"t": "log", "no": r._no,
              "msg": "本场景没有登记卡片文案，跳过自动识别（按已触发处理）"})
        return True

    emit({"t": "log", "no": r._no,
          "msg": "自动识别桌面智慧建议卡片（滑动轮播），无需人工确认…"})
    if dev is None:
        try:
            dev = get_device()
        except Exception as exc:  # noqa: BLE001
            emit({"t": "log", "no": r._no, "msg": f"自动识别跳过：取不到设备（{exc}）"})
            return True

    log = lambda m: emit({"t": "log", "no": r._no, "msg": m})

    # 场景自己跑的时候可能**已经认到卡**了（生活服务卡片会边发事件边实时盯
    # 小部件，见 scenario_app_suggest._watch_card）。这种情况下直接把那张
    # 卡拿过来入库，绝不再回头重扫 —— 用户口径是「只要识别到了就报成功，
    # 然后停止任务」。不这么短路的话，已经出卡还要再走一遍这里最长 90 秒
    # 的识别循环，白等还会把卡片轮播划走。
    hit = getattr(r, "pre_hit", None)
    if hit is not None:
        log(f"场景运行中已实时认到卡片「{hit.text}」（关键词 {hit.keyword}），"
            f"直接入库，不再重复扫描")

    # 只接受桌面智慧建议卡片。锁屏快照仅用于诊断日志，绝不能作为归位图片。
    lock_texts = list(getattr(r, "lock_texts", None) or [])
    if lock_texts:
        log(f"锁屏原子卡片文案（不作为智慧建议图片）：{' / '.join(lock_texts)}")

    # ── 识别主循环：找不到就清缓存重来 ──────────────────────────────
    #
    # 卡片没出来不一定是真的出不来，更多时候是：
    #   * 小部件还没渲染完（改完系统时间 / pm clear 之后要几十秒）；
    #   * 智慧建议轮播被旧状态卡住（launcher 的 SharedPreferences 里记着
    #     上一轮被划走的卡）；
    #   * 原子服务的节日/规则数据拉取失败后退避（实测 backoff 最长 1 小时，
    #     但 pm clear 会让它重新初始化）。
    #
    # 按用户定的策略，两条规则分开：
    #   * **三条 pm clear**（launcher3 / atomicbrain / atomiccore，和网页点
    #     「没出卡重试」完全同一套命令）加进**所有**卡片的重试链路；
    #   * **节日卡片（festival_*）亮屏之后先安静等 7 分钟再清缓存** ——
    #     实测节日卡是联网拉节日数据后再渲染的，亮屏那一刻往往还没画出来；
    #     这时候立刻 pm clear 会把正在生成的卡片打断，越清越不出。所以先
    #     只「看一眼」（dump 控件树，不动缓存），7 分钟仍没看到才清数据、
    #     翻下一张（节日卡基本只有一次出卡机会，清早了就白跑一张）。
    #     其它卡片保持 90 秒快速失败，不跟着干等。
    is_festival = sid.startswith("festival_")
    # 总结类卡片（月度 / 年度体验报告）**绝不能** pm clear：它们靠系统定时 +
    # 云端下发渲染，而 `pm clear com.transsion.launcher3` 会把桌面重置成出厂
    # 状态，智慧建议小部件整个消失 —— 之后每一轮都只能读到空小部件，重试必然
    # 失败（实测月度卡：第 1 轮没命中后清了一次缓存，后面 9 轮全是「小部件里
    # 没有卡片文案」，白等 90 秒）。这类场景改成「只轮询、不清缓存」。
    no_cache_clear = bool(sce.get("no_cache_clear")) or bool(getattr(r, "preserve_frequency", False))
    FESTIVAL_QUIET_SEC = 7 * 60        # 亮屏后先安静等这么久，不许清数据
    QUIET_POLL_SEC = 60                # 安静期每隔多久看一眼（只看不清）
    # 节日卡只跑一个安静期：7 分钟没出就判「这张没出」，清完数据交给
    # 采集脚本翻下一张（而不是在同一张卡上继续耗）。
    DEADLINE_SEC = FESTIVAL_QUIET_SEC if is_festival else (
        150 if no_cache_clear else 90)
    ROUND_GAP = 12 if is_festival else 6   # 清数据后给 launcher 重建的时间
    started = time.time()
    round_no = 0
    # 每一轮识别时「看到过、但不是我们要的卡」的最新文案（见下面循环里的
    # last_texts 参数）：失败原因判定优先用它，比失败后补一次 dump 可靠。
    seen_texts: list[str] = []
    # 整轮识别里最多只重启一次桌面进程（见下面循环）：每轮都重启等于把刚
    # 渲染出来的卡反复刷掉，还会让 launcher 长时间停在重建态。
    launcher_restarted = False
    quiet_until = started + FESTIVAL_QUIET_SEC if is_festival else started

    if is_festival:
        log(f"亮屏后先安静等待 {FESTIVAL_QUIET_SEC // 60} 分钟（期间不清任何数据，"
            f"等节日卡片自己渲染出来；{FESTIVAL_QUIET_SEC // 60} 分钟后仍没出就"
            f"清数据、翻下一张）")
    elif no_cache_clear:
        log(f"等待 {DEADLINE_SEC}s 期间只轮询、不清缓存"
            f"（清 launcher 会让智慧建议小部件消失，反而再也认不到卡）")

    while hit is None and time.time() - started < DEADLINE_SEC:
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        if ctrl["paused"]:
            return True      # 暂停中不折腾设备，交给用户继续时再跑
        round_no += 1
        left = int(DEADLINE_SEC - (time.time() - started))
        in_quiet = time.time() < quiet_until
        phase = "，安静期不清数据）" if in_quiet else "）"
        log(f"第 {round_no} 轮识别（剩余约 {left}s{phase}…")
        # 先花 ~2.5s 只看**当前这一屏**的卡片：实测绝大多数情况下卡就在眼前，
        # 而 find_card_anywhere 要从头翻满轮播，单次要 6.7~10.5s。
        # 先快后全，命中就立刻收工（用户要求：识别到了马上报成功）。
        # seen_texts 全程收集「渲染出来了但不是目标卡」的文案：失败之后
        # 那一刻再 dump 经常读到空屏（轮播正在切换），只能靠这里留下的线索
        # 判断是早安卡占位、还是素材根本没就绪。
        if sid == suggestions.THEME_ID and r.theme_full:
            hit = card_probe.find_card_fast(dev, keywords, log=log, flips=card_probe.MAX_SWIPES,
                                            stop_on_repeat=False, require_complete=True)
            if hit:
                break
            raise DailyQuotaFull("主题推荐今日已满，智慧建议轮播中未找到主题卡")
        hit = card_probe.find_card_fast(dev, keywords, log=log,
                                        last_texts=seen_texts)
        if hit is None:
            hit = card_probe.find_card_anywhere(dev, keywords, log=log,
                                                last_texts=seen_texts)
        if hit:
            break
        if important_blockers == ["35"]:
            log("目标重要日规则未匹配，已查完桌面轮播，跳过重启桌面")
            break

        # 没找到，分三种情况：
        #   * **安静期**（只有节日卡有）：只歇一会儿再看，**不清任何数据**；
        #   * **总结类卡片**（no_cache_clear）：同样只轮询，**绝不清缓存** ——
        #     清 launcher 会把智慧建议小部件整个删掉，之后再也认不到卡；
        #   * 其它卡片：沿用老策略 —— 三条 pm clear 后重试，90 秒快速失败。
        if time.time() - started >= DEADLINE_SEC:
            break
        if in_quiet:
            wait = min(QUIET_POLL_SEC, max(1, int(quiet_until - time.time())))
            log(f"安静期：卡片还没出来，{wait}s 后再看一眼（不清数据）")
            for _ in range(wait):
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                time.sleep(1)
            continue
        if no_cache_clear:
            log("保留缓存，8 秒后再检查桌面卡片")
            for _ in range(8):
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                time.sleep(1)
            continue
        # ⚠ 这里原来跑的是 clear_atomic_services()（三条 pm clear，含 atomiccore）。
        # 实测它是有毒的：清一次 atomiccore，TACS 的 getImportantCardConfig 就从
        # cardsCount=5 掉到 0，之后所有卡都发不出来，只有整机重启才恢复。
        # 后来退一步改成只清 launcher3 —— **一样有毒**：清完智慧建议小部件会退化
        # 成 2x2 的 app_icon 图标格，卡片文案全空，还是得重启手机。「一键运行」
        # 失败一次就把设备搞成后续全失败的状态，正是用户反馈的「前端总能报些
        # 奇奇怪怪的错、再也触发不出卡」的主因。
        #
        # 现在改成「重启桌面进程」：保留 SharedPreferences 里的小部件布局与绑定，
        # 只让 launcher 重建视图，实测不会掉进图标格。而且一次识别最多只重启
        # 一次 —— 每轮都重启等于每轮都在把刚渲染出来的卡刷掉。
        if not launcher_restarted:
            launcher_restarted = True
            log("本轮没找到，重启桌面进程刷新小部件（保留布局，不动原子服务）后重试")
            freq_control.apply_clear(dev, "launcher", log=log)
        else:
            log("本轮没找到，桌面已经刷新过，再等一轮（不再反复重启桌面）")
        for _ in range(ROUND_GAP // 3):
            if ctrl["stop"]:
                raise ScenarioStopped("用户结束场景")
            time.sleep(3)

    if not hit:
        # ── 锁屏诊断（只记日志，不入库）────────────────────────────
        # 重要日卡片（生日/纪念日/考试/观演/重要日提醒）在锁屏上确实也有一张
        # 原子卡片，但那是 systemui 的另一套版式，**和桌面智慧建议小部件不是
        # 同一个 UI**。以前这里拿整屏锁屏截图当卡片图入库（顺带 _art 没 import
        # → 圆角/裁切全部抛异常被吞），落进卡片库的是 1208x2644 全屏壁纸原图，
        # 前端「卡片实拍」里就出现几张看不清的锁屏截图（用户实测反馈）。
        # 现在只把锁屏文案记进日志当诊断证据，图片一律只认桌面智慧建议紧框；
        # 桌面确实没出卡就如实报失败，让采集脚本重跑，而不是拿锁屏图凑数。
        lockshot = _last_lockscreen_shot(_session(getattr(dev, "serial", "") or "").events)
        if lockshot:
            _txt = ""
            _sess = _session(getattr(dev, "serial", "") or "")
            for _e in reversed(_sess.events):
                if _e.get("t") == "log" and "锁屏卡片文案" in (_e.get("msg") or ""):
                    _txt = _e["msg"]
                    break
            if any(k in _txt for k in keywords):
                log(f"锁屏上出现了目标卡片（{_txt[:80]}），但锁屏原子卡片与桌面"
                    f"智慧建议不是同一个版式，不作为卡片实拍图入库 —— 本轮按"
                    f"「桌面小部件没出卡」处理，重跑即可")
            else:
                log("锁屏截图未命中关键词（仅诊断，不入库）")
        # ── 锁屏诊断结束 ──────────────────────────────────────────
        log(f"等了 {int(time.time() - started)}s（{round_no} 轮）仍未找到智慧建议卡片"
            f"（关键词 {tuple(keywords)}）")
        # ── 失败原因：先给结论，再决定怎么重试 ──────────────────────
        # 这一层是「自动重试」的前提：光知道「没出卡」选不了动作（是等一会儿、
        # 推时间、还是清缓存？），必须先把频控 / 占位窗口 / 渲染没跟上分开。
        # 判定失败绝不能连累重试流程，整段兜住异常。
        _reason, _reason_text = "", ""
        try:
            # 优先用识别过程中已经看到的文案（失败那一刻 dump 常常是空屏）；
            # 没有才现 dump 一次。两条都拿不到就降级成 not_rendered。
            _widget_texts: list[str] = [t for t in seen_texts if t]
            if not _widget_texts:
                try:
                    _nodes = dev.dump()
                    _wbox = card_probe.find_widget(_nodes)
                    if _wbox:
                        _widget_texts = card_probe.card_area_texts(_nodes, _wbox)
                except Exception as _exc:  # noqa: BLE001 —— 拿不到桌面文案就少一条线索
                    log(f"读桌面小部件文案失败（原因判定会降级）：{_exc}")
            if _widget_texts:
                log(f"识别过程中看到过的小部件文案：{' / '.join(_widget_texts[:4])}")
            _reason, _reason_text = freq_control.classify_failure(
                dev, keywords,
                lock_texts=getattr(r, "lock_texts", None),
                morning_texts=_widget_texts,
                blockers=important_blockers,
                rule_id=important_rule or sce.get("rule_id") or getattr(sce.get("module"), "RULE_ID", None))
            log(f"没出卡的原因：{_reason_text}")
        except Exception as _exc:  # noqa: BLE001 —— 原因判定是锦上添花
            log(f"原因判定失败（不影响重试）：{_exc}")
        if _reason == "daily_quota" and not ctrl["stop"]:
            raise DailyQuotaFull(_reason_text)
        # 节日卡失败后**绝不清 atomicbrain / atomiccore，也不再 pm clear launcher3**：
        #
        # 节日卡的配置和素材是 atomicbrain 联网下载的（logcat 里
        # `TAB.CardDataManager: getHolidayCardConfig ... cardsCount=11` 之后
        # `TAB.CardDownloader` 把每张 HOLIDAY_*_bg.png / _effect.mp4 存到
        # files/cards/）。`pm clear atomicbrain` 会把这份刚下好的素材一起删掉，
        # 下一张卡就得重新联网下载 —— 表现就是「越清越不出」，一张接一张失败。
        #
        # launcher3 以前被认为「只存小部件布局，清它安全」，实测**不安全**：清完
        # 智慧建议小部件会退化成 2x2 的 app_icon 图标格，卡片文案全空，得重启
        # 手机才恢复。节日卡一轮要重试七分钟，清一次就再也认不到卡，反而更差。
        # 所以这里只重启桌面进程（保留布局，让视图重建）。
        if is_festival:
            log("重启桌面进程刷新小部件（保留布局，不去动 atomicbrain 已下载的素材）")
            try:
                dev.restart_launcher()
            except Exception as exc:  # noqa: BLE001
                log(f"重启桌面进程失败（不影响翻下一张）：{exc}")
            for _ in range(max(1, ROUND_GAP // 3)):
                if ctrl["stop"]:
                    raise ScenarioStopped("用户结束场景")
                time.sleep(3)
        emit({"t": "card", "no": r._no, "ok": False, "scenario": sid,
              "reason": _reason, "reason_text": _reason_text})
        # 自动识别失败也要落进 confirm_state：判据是 result.confirmed_ok === false，
        # 后端据此决定要不要自动换时间重跑、前端据此报原因。
        # 以前这里只发 card 事件、不写 confirm_state，导致自动识别路径下
        # confirmed_ok 恒为 None，重试逻辑永远不触发（用户实测反馈）。
        with _lock:
            sess = _session(getattr(dev, "serial", "") or "")
            sess.confirm_state["ok"] = False
            sess.confirm_state["reason"] = _reason
            sess.confirm_state["reason_text"] = _reason_text
        return False
    log(f"第 {round_no} 轮命中，共用时 {int(time.time() - started)}s")

    # 命中即结算：先写 confirm_state / emit card，让前端（主窗 + 悬浮小窗）
    # 立刻看到识别成功；截图/抠图/入库放到守护线程里慢慢做。
    # 2026-12-15 的「停电恢复卡命中后一直运行中」就是命中后卡在截图链的
    # adb 调用上（shell/sync 都没有超时），场景线程十几分钟回不来，
    # 前端只能等 run 结束（result.confirmed_ok）才结算成功。
    with _lock:
        sess = _session(getattr(dev, "serial", "") or "")
        sess.confirm_state["ok"] = True
    emit({"t": "card", "no": r._no, "ok": True, "scenario": sid,
          "text": hit.text, "keyword": hit.keyword, "where": hit.where,
          "has_shot": False})
    log(f"已识别：{hit.where} / 「{hit.text}」")
    # 把异步实拍的句柄交给场景：命中后若还要动系统 UI（如收通知栏），
    # 应先等这次实拍完成，否则 dump/screenshot 会被窗口切换和并发 adb 打断。
    r._hit_art_thread = _spawn_hit_card_art(dev, sid, sce, hit, log)
    return True


def _spawn_hit_card_art(dev, sid: str, sce: dict, hit, log) -> threading.Thread | None:
    """命中结算之后的旁路：起守护线程截图/抠图/入库（不阻塞场景返回）。"""
    def run() -> None:
        try:
            _save_hit_card_art(dev, sid, sce, hit, log)
        except Exception as exc:  # noqa: BLE001
            log(f"卡片截图入库失败（不影响判定）：{type(exc).__name__}: {exc}")
    try:
        worker = threading.Thread(target=run, name="card-art", daemon=True)
        worker.start()
        return worker
    except Exception as exc:  # noqa: BLE001
        log(f"卡片截图线程启动失败（不影响判定）：{type(exc).__name__}: {exc}")
        return None


def _save_hit_card_art(dev, sid: str, sce: dict, hit, log) -> None:
    # 命中：截图 → 抠成透明圆角卡片 → 存进卡片库。
    # 截图失败不影响判定（控件树里的文案已经是足够的证据）。
    #
    # 为什么必须抠：整屏 1208x2644 缩到 36px 什么也看不清，直接裁成方块
    # 又会带着桌面的黑底/壁纸。这里按卡片本体的紧框裁切再画圆角 alpha，
    # 前端拿到的就是可以直接贴的素材（和 public/cards/ 里的设计稿一致）。
    #
    # 图源始终是桌面智慧建议小部件的当前画面。禁止用锁屏截图代替：
    # 锁屏原子卡片与桌面智慧建议卡片不是同一个 UI。
    try:
        png, box = card_art_worker.capture_card(dev, hit)
        png = card_art_worker.crop(png, box, sid)
    except Exception as exc:
        log(f"卡片裁切失败，本轮不入库：{exc}")
        return
    entry = {}
    if png:
        # 记下这张图是在哪种系统语言下拍的：会随语言换文案的卡（火车出发 / 节日）
        # 前端要把它当「真机实拍」区分出来，不能拿去顶掉中/英/阿素材图。
        # 读不到语言就留空，只是少一个标签，不影响入库。
        try:
            _shot_lang = locale_kit.locale_family(locale_switch.read_locale(dev))
        except Exception:  # noqa: BLE001
            _shot_lang = ""
        entry = card_gallery.record(
            sid, title=sce.get("title") or sid, png=png,
            text=hit.text, keyword=hit.keyword, where=hit.where,
            serial=getattr(dev, "serial", "") or None, lang=_shot_lang)
    if entry:
        log(f"卡片截图已存入卡片库（{entry.get('file')}）")
    else:
        log("已识别，但没有卡片图可入库")


def _last_lockscreen_shot(events: list[dict]) -> bytes:
    """取本轮场景已经发过的最后一张「锁屏卡片」截图（base64 → bytes）。

    只接受**这台设备**的事件流（调用方传进来）：以前是筛全局 _events，
    多设备并发时会把别的设备的锁屏截图误当成自己的。

    为什么需要它：重要日卡片（生日策划案 / 纪念日 / 追星 / 重要日提醒）
    是**锁屏卡片**，场景在 `r.shot("锁屏卡片")` 拍完就立刻上滑解锁、
    回桌面，然后才调 `r.confirm()`。等我们自动识别时屏幕早就不在锁屏了，
    现截一张只会得到桌面。

    好在 `Runner.shot()` 把当时的 PNG 以 base64 发进了事件流，从事件流里
    取回来就是「卡片确实出现那一刻」的锁屏画面，比事后补截准得多。
    """
    import base64

    shots = [e for e in events
             if e.get("t") == "shot" and "锁屏" in (e.get("tag") or "")]
    if not shots:
        return b""
    try:
        return base64.b64decode(shots[-1].get("png_b64") or "")
    except Exception:  # noqa: BLE001
        return b""


def _current_scenario_id(serial: str) -> str:
    """某台设备当前正在跑（或刚跑完）的场景 id。"""
    with _lock:
        return str(_session(serial).run.get("scenario") or "")



def _ask_impl(serial: str, r, prompt: str, emit, ctrl) -> bool:
    """场景线程的前置询问回调：发 ask 事件给前端，阻塞等用户回答。

    用于触发前询问 OOBE 国家是否为中国等前置条件；选「否」时调用方据此中止。
    可被暂停/结束打断；120 秒无回应默认按「是」继续（兜底不卡死流程）。

    多设备并发下等待状态挂在**这台设备自己的 Session** 上：A 设备在等回答时
    点 B 设备的「是/否」不会串到 A 上。
    """
    sess = _session(serial)
    with _lock:
        sess.ask_state.update(pending=True, ok=None, prompt=prompt)
    sess.ask_evt.clear()
    emit({"t": "ask", "no": r._no, "prompt": prompt})
    deadline = time.time() + 120
    while time.time() < deadline:
        if ctrl["stop"]:
            raise ScenarioStopped("用户结束场景")
        if sess.ask_evt.wait(0.3):
            with _lock:
                ok = sess.ask_state["ok"]
                sess.ask_state["pending"] = False
            return bool(ok)
    with _lock:
        sess.ask_state["pending"] = False
    return True


def _module_takes(module, name: str) -> bool:
    """场景的 run() 是否自己认这个参数。

    main._run_scenario 会在把参数交给场景之前，先消费掉几个「框架级」参数
    （retry / locale / trigger_no / auto_retry …）。但有的场景自己就实现了
    同名参数，且语义更强（worship_mode 的 trigger_no 直接对应它自己的三条
    频控 ability，1/2/3 分别是 +0/+8/+38 天）。那种参数必须原样下传，否则
    框架一 pop，场景就退回默认值，用户在表单里选的东西静默失效。

    用 inspect 看签名而不是维护一个硬编码名单：新增场景时不需要同步改这里。
    """
    try:
        import inspect
        return name in inspect.signature(module.run).parameters
    except (AttributeError, TypeError, ValueError):
        return False

