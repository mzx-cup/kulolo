"""火车主卡/附属卡、接驳、车站变更与检票注册数据。"""
from __future__ import annotations

from app.runtime.catalog.factories import (
    DROP_OTHER_PARAM,
    TRIGGER_APP_PARAM,
    _train_card,
)
import app.scenarios.scenario_train_gate as scenario_train_gate
import app.scenarios.scenario_train_transfer as scenario_train_transfer


SCENARIOS = [
    _train_card(
        cid="train_first_show",
        title="火车出发提醒",
        tag="train · 12306 · sms",
        desc="写一条 12306 购票短信（G12 上海虹桥→北京南 10:00），"
             "把系统时间挪到发车前 6 小时内让感知器解析入库，"
             "再跳到发车前 3 小时那一分钟派发 TimeTickEvent，"
             "桌面智慧建议出现「G12 / 上海虹桥 → 北京南 / 10:00」。"
             "云端车次接口不可用时默认改用离线兜底车次（只凭短信出卡，卡片不含检票口/晚点信息）。",
        kind="first",
        supported=True,
        params=[
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "实时检查",
             "value": 25, "min": 5, "max": 120, "unit": "秒"},
            {"key": "offline_fallback", "type": "select", "label": "云端不可用时",
             "value": "1",
             "options": [{"v": "1", "t": "离线兜底继续出卡（推荐）"},
                         {"v": "0", "t": "严格：直接报错"}]},
            {"key": "day_offset", "type": "number", "label": "目标日期往后挪",
             "value": 0, "min": 0, "max": 30, "unit": "天"},
        ],
        specs=[
            {"k": "车次", "v": "G12 上海虹桥→北京南"},
            {"k": "发车", "v": "每天 10:00"},
            {"k": "出卡时机", "v": "发车前 3 小时"},
            {"k": "发件人", "v": "12306（已自动开 fans）"},
        ],
    ),
    _train_card(
        cid="train_change",
        title="火车改签提醒",
        tag="train · 12306 · change",
        desc="改签短信模板，姓名用「莓兔冻」。同样在发车前 6 小时内写短信入库，"
             "再跳到发车前 3 小时派发 TimeTickEvent 出卡。"
             "注意：TrainUtils 判重只看车次号、不看日期，"
             "上一趟 G12 还留在 TRAIN_SET 里会直接 has cache 丢弃，"
             "模块会先把时间推过旧行程 1 小时触发过期清理再重试。",
        kind="change",
        supported=True,
        params=[
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "实时检查",
             "value": 25, "min": 5, "max": 120, "unit": "秒"},
            {"key": "day_offset", "type": "number", "label": "目标日期往后挪",
             "value": 0, "min": 0, "max": 30, "unit": "天"},
        ],
        specs=[
            {"k": "车次", "v": "G12 上海虹桥→北京南"},
            {"k": "短信", "v": "改签成功模板"},
            {"k": "出卡时机", "v": "发车前 3 小时"},
            {"k": "判重", "v": "只看车次号"},
        ],
    ),
    {
        "id": "train_transfer_ride",
        "title": "火车出发接驳",
        "tag": "train · transfer · ride · shuttle",
        "desc": "火车待出行接驳卡：桌面智慧建议出现「火车将发车 / 可选择适合你的抵达方式 / "
                "打车 · 公交地铁」。它跟航班抵达后的接驳建议卡是**同一个 TPK 40503**，"
                "「火车将发车」这句文案本来就写在 TPK 的 i18n 里（train_arrived），"
                "只是把 tvTitle 换成它。走 mock 直投：TACS 按 serviceId=40503 加载 TPK "
                "渲染成卡，渲染字段是 tvTitle / tvSubtitle / tvTaxiLabel / tvTransitLabel。"
                "火车真实链路依赖国内管线（persist.sys.fans.support=1），"
                "root 机上由本程序自动 setprop 打开，不需要出厂 FANS 版。"
                "直投不受设备规则门槛影响 —— "
                "TransferRideIntent 里没有 IS_FANS_ROM 引用。"
                "真机实测第 0 屏就露出，卡片本体 (611,213)-(1153,801)。"
                "选页规则跟航班版完全一样：反编译里 TransferRideIntent.resolvePageId() "
                "按滴滴 / 支付宝装没装挑 index / index_taxi_only / index_transit_only，"
                "都不装就返回 null 不出卡；两个按钮也分别靠这两个 App 的包名跳转。"
                "所以这里同样有「用哪个 App 承接」可以手动装/卸。",
        "module": scenario_train_transfer,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        "card_keywords": scenario_train_transfer.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 25, "min": 5, "max": 180, "unit": "秒"},
            {"key": "offline_fallback", "type": "select", "label": "云端不可用时",
             "value": "1",
             "options": [{"v": "1", "t": "离线兜底继续出卡（推荐）"},
                         {"v": "0", "t": "严格：直接报错"}]},
            TRIGGER_APP_PARAM,
            DROP_OTHER_PARAM,
        ],
        "specs": [
            {"k": "主路", "v": "MockIntentEvent 直投 40503"},
            {"k": "文案", "v": "TPK train_arrived"},
            {"k": "选页", "v": "按滴滴 / 支付宝装没装自动挑"},
            {"k": "App", "from": "trigger_app"},
            {"k": "限制", "v": "真实链路需 root（自动开国内管线）"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "train_gate_change",
        "title": "火车检票口变更",
        "tag": "train · ticket gate · change · 变更",
        "desc": "一键运行会自动切换并确认正式云环境，写入 12306 短信建立常态卡，然后等待正式环境公布新检票口并识别变更卡。不做测试接口覆盖，也不使用 mock 直投。",
        "module": scenario_train_gate,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        "card_keywords": scenario_train_gate.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "正式环境真实短信 + 等待新检票口（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "train_no", "type": "text", "label": "车次", "value": "", "placeholder": "留空自动选车"},
            {"key": "train_station", "type": "text", "label": "出发站", "value": "", "placeholder": "随车次自动选择"},
            {"key": "travel_date", "type": "text", "label": "出发日期（留空当天）", "value": ""},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 60, "min": 60, "max": 180, "unit": "秒"},
        ],
        "specs": [
            {"k": "主路", "v": "短信 + 检票口更新"},
            {"k": "页", "v": "index_ticket_gate_change.json"},
            {"k": "黄标", "v": "tvGateChangeChip（#33FF5F0F）"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
    {
        "id": "train_gate",
        "title": "火车检票口提醒",
        "tag": "train · ticket gate · normal",
        "desc": "火车卡的另一种 UI：同样「D7923 / 09:30 重庆西」，底部那块半透明"
                "面板里只有「B15 / 检票口」，**没有橙黄色的「变更」小方块**。"
                "它是 TPK 49171 的常态页 index_ticket_gate.json —— 和「检票口变更」"
                "那张是同一张卡的两种形态，差别只有 data 块里四个 delay_* 字段"
                "（visible+橙底 vs gone+透明）。真实链路里，"
                "TrainChinaCardPublisher.sendGateTrainIntent(Z) 的 Z=false 就走这一页："
                "12306 短信解析出车次/检票口之后第一次出卡是常态，"
                "只有检票口真的变了才会补一张「变更」。国内管线由本程序在 root 机上"
                "自动打开（persist.sys.fans.support=1），不要求出厂 FANS 版。",
        "module": scenario_train_gate,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        # 与 scenario_train_gate.CARD_KEYWORDS_NORMAL 保持一致：阿语卡面上
        # 写的是「بوابة التذكرة（检票口）/ تشونغتشينغ الغربية（重庆西）」，
        # 只靠车次 D7923 一个字串兜不住（识别是纯子串匹配）。
        "card_keywords": scenario_train_gate.CARD_KEYWORDS_NORMAL,
        "hidden": {"change": False},
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实短信链路（推荐）"},
                         {"v": "mock", "t": "直投卡片（调试用）"}]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 25, "min": 5, "max": 180, "unit": "秒"},
        ],
        "specs": [
            {"k": "主路", "v": "直投 49171 + pageId 切页"},
            {"k": "页", "v": "index_ticket_gate.json"},
            {"k": "黄标", "v": "无（delayVisibility=gone）"},
            {"k": "语言", "v": "中 / 英 / 阿"},
        ],
    },
]
