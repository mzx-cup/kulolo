"""场景注册表门面：汇总分组数据，统一排序/补丁，并提供查询常量。

SCENARIOS 的唯一事实源在 app.runtime.catalog 的各分组模块；本模块不定义场景条目。
共享参数声明和字典工厂在 app.runtime.catalog.factories。
本模块只做汇总与运行前补丁，不依赖其他运行时模块，避免循环导入。"""
from __future__ import annotations

import app.cards.freq_control as freq_control
import app.scenarios.scenario_life_card as scenario_life_card
from app.runtime.catalog import (
    daily_services,
    festivals,
    important_days,
    lifestyle_cards,
    outages,
    privacy_and_device,
    reports_and_location,
    train_travel,
    travel,
    weather_traffic,
)
from app.runtime.catalog.factories import AUTO_RETRY_PARAM, LOCALE_PARAM, TRIGGER_NO_PARAM  # noqa: F401

SCENARIO_MAX_SEC = 40 * 60  # 看门狗：场景最长跑 40 分钟（闹钟卡需等 20 分钟出卡）

# 场景注册表：前端左侧列表按此渲染，POST /api/scenario/<id> 按此分发。
# params 用声明式描述，前端据此动态生成参数行（time 类型会拆出 hour/minute 两个输入）。
# 新增场景时还可以按需加几个可选字段（都不写也能正常工作）：
#   group      左侧目录分组名；不写则按 id 前缀推断（festival_* → 节日祝福卡片，其余 → 重要日卡片）
#   retryable  卡片未触发时是否提供「下月同日重跑」；不写则节日场景 False、其余 True
#   icon       卡片图标键：cake / heart / exam / ticket / pin / lantern / spark / calendar / gift / star / clock ...
#   accent     保留字段，前端目前按 group 自动配色
#   card_keywords  卡片认领文案（见下）
#
# card_keywords 怎么用
# --------------------
# 场景跑完不再弹「卡片出来了吗」让人点，而是拿这串关键词去设备上自动认卡
# （card_probe：先看锁屏原子卡片，再回桌面翻智慧建议轮播）。命中就截图存进
# 卡片库、算这一轮成功。
#
# 写法约定：
#   * **具体的放前面**：先写卡片标题里的固定片段（如 "幸运四叶草"），
#     再退到更泛的词；顺序就是匹配优先级。
#   * 能跨语言就都写上：卡片文案跟着系统语言走，只写中文在英语/阿拉伯语
#     环境下必然认不出。
#   * 也可以写成 `lambda r: (...)`：卡片标题里带随机名字时（如 Bday110792）
#     要等场景跑到一半才知道，交给回调按 `r.card_hint` 现算。
#   * 不写这个字段 = 这个场景不做自动识别（回调直接放行，行为同以前）。

SCENARIOS = [
    *important_days.SCENARIOS,
    *festivals.SCENARIOS,
    *daily_services.SCENARIOS,
    *travel.SCENARIOS,
    *train_travel.SCENARIOS,
    *lifestyle_cards.SCENARIOS,
    *reports_and_location.SCENARIOS,
    *outages.SCENARIOS,
    *weather_traffic.SCENARIOS,
    *privacy_and_device.SCENARIOS,
]


def _wire_freq_params() -> None:
    """给带频控的卡片补上「第几次触发」「没出卡时」两个参数。

    为什么不在每张卡的注册表里手写：带频控的卡有二十多张（重要日 8 张 +
    生活卡 + 闹钟/火车/路况/快递/航班/礼拜……），手写一份就有一份漏的风险，
    而「哪些卡有频控」这件事 freq_control.SCENARIO_FREQ 已经是唯一事实源。
    这里按它统一注入：登记过的场景一定有这两个参数，没登记的不注入（避免
    给「每次都派发」的卡加一个没意义的次数选择）。

    参数顺序也统一：插在 params 最前面 —— 用户最先要回答的就是「测第几次」，
    排在「找卡超时」这类细项前面更符合点开的顺序。

    例外：有的卡「测第几次」没有意义（频控在 App 自己的 sp 里、场景每次都会清掉），
    它们会在注入之后把 trigger_no 从参数表里摘掉，改由卡面上的 inline 参数顶上来，
    见下面 storage_saving_img 那一段。摘掉的只是展示，_allowed_params 仍放行这两个键。
    """
    for sce in SCENARIOS:
        sid = str(sce.get("id") or "")
        if sid == "smart_traffic" or freq_control.freq_of(sid) is None:
            continue
        params = list(sce.get("params") or [])
        keys = {str(p.get("key") or "") for p in params}
        extra: list[dict] = []
        if TRIGGER_NO_PARAM["key"] not in keys:
            extra.append(dict(TRIGGER_NO_PARAM))
        if AUTO_RETRY_PARAM["key"] not in keys:
            extra.append(dict(AUTO_RETRY_PARAM))
        if extra:
            sce["params"] = extra + params


# 出行&快递服务按用户实际使用顺序排列：航班主卡 → 航班附属卡 → 火车主卡 →
# 火车附属卡 → 快递/其它服务。其余分组保持原注册顺序。
_TRAVEL_ORDER = {
    "flight_reminder": 10,
    "airport_security": 30,
    "baggage_carousel": 40,
    "transfer_ride": 50,
    "train_first_show": 60,
    "train_change": 70,
    "train_transfer_ride": 80,
    "train_gate_change": 90,
    "train_gate": 100,
    "courier_parcel": 110,
}
_scenario_order = {id(s): i for i, s in enumerate(SCENARIOS)}
_group_order = {}
for _s in SCENARIOS:
    _group_order.setdefault(_s.get("group") or "", _scenario_order[id(_s)])
SCENARIOS.sort(key=lambda s: (
    _group_order.get(s.get("group") or "", _scenario_order[id(s)]),
    (_TRAVEL_ORDER.get(s.get("id"), 999999)
     if s.get("group") == "出行&快递服务"
     else _group_order.get(s.get("group") or "", _scenario_order[id(s)])),
    _scenario_order[id(s)],
))

_wire_freq_params()
# Visha 固定自动检测频控，不向前端展示日期或重试选项。
_visha_params = next((s.get("params") for s in SCENARIOS
                      if s.get("id") == "visha_music_suggest"), None)
if _visha_params is not None:
    _visha_params[:] = [p for p in _visha_params
                        if p.get("key") not in ("trigger_no", "auto_retry")]
_audiobook_sce = next(s for s in SCENARIOS if s["id"] == "ximalaya_audiobook_widget")
_audiobook_sce["no_cache_clear"] = True
_audiobook_sce["params"] = [p for p in _audiobook_sce["params"]
                          if p.get("key") not in ("trigger_no", "auto_retry")]
_audiobook_sce["desc"] = "优先保留已显示的听书卡；自动补足使用时长，仅频控拦截时顺延时间。"
_audiobook_sce["specs"] = [
    {"k": "门槛", "v": "近 7 天前台累计超过 30 分钟"},
    {"k": "频控", "v": "当前固件每天 2 次，间隔至少 2 小时"},
    {"k": "卡面", "v": "未登录显示发现专辑；登录订阅后显示听书封面"},
]
_COMMUTE_SCENARIOS = frozenset(("navi_amap_widget", "navi_tencent_widget", "navi_baidu_widget"))
_MEDIA_SCENARIOS = frozenset(("qqmusic_played_widget", "music_recent_widget", "video_recent_widget"))
_RULE_CONTROLLED_SCENARIOS = _COMMUTE_SCENARIOS | _MEDIA_SCENARIOS | {"ximalaya_audiobook_widget"}
for _life_sce in SCENARIOS:
    if (_life_sce.get("module") is scenario_life_card
            and _life_sce.get("hidden", {}).get("card") in scenario_life_card.PROD_CLOUD_CARDS):
        _life_sce["specs"].append({"k": "云环境", "v": "一键运行自动切换并检查正式环境"})
for _commute_sce in SCENARIOS:
    if _commute_sce["id"] not in _COMMUTE_SCENARIOS:
        continue
    _commute_sce["no_cache_clear"] = True
    _commute_sce["params"] = [p for p in _commute_sce["params"]
                              if p.get("key") not in ("trigger_no", "auto_retry")]
    _commute_sce["specs"].append({"k": "频控", "v": "当前固件每天 2 次，间隔 2 小时；满额跳下个工作日"})
for _media_sce in SCENARIOS:
    if _media_sce["id"] not in _MEDIA_SCENARIOS:
        continue
    _media_sce["no_cache_clear"] = True
    _media_sce["params"] = [p for p in _media_sce["params"]
                            if p.get("key") not in ("trigger_no", "auto_retry")]
    _media_sce["specs"].append({"k": "自动频控", "v":
        "每天 2 次；复查确认无卡且当天满额后才顺延到次日" if _media_sce["id"] == "qqmusic_played_widget"
        else "每天 2 次、间隔 2 小时；仅 10:00–22:00，满额切下一天 10:00"})
# 火车短信入口统一使用 SmsMock 的 UTF-8 脚本写入方式。
for _train_sce in SCENARIOS:
    if not _train_sce["id"].startswith("train_"):
        continue
    _train_params = _train_sce["params"]
    _train_keys = {p["key"] for p in _train_params}
    for _train_param in (
        {"key": "train_no", "type": "text", "label": "原车次" if _train_sce["id"] == "train_change" else "车次", "value": ""},
        {"key": "train_station", "type": "text", "label": "出发站", "value": ""},
        {"key": "dep_city", "type": "text", "label": "出发地", "value": ""},
        {"key": "arr_city", "type": "text", "label": "目的地", "value": ""},
        {"key": "travel_date", "type": "text", "label": "出发日期（留空当天）", "value": ""},
    ):
        if _train_param["key"] not in _train_keys:
            _train_params.append(_train_param)
    for _train_param in _train_params:
        if _train_param["key"] == "mode":
            for _option in _train_param["options"]:
                if _option["v"] == "real" and _train_sce["id"] != "train_gate_change":
                    _option["t"] = "短信模拟写入（推荐）"
        if _train_param["key"] == "wait_sec":
            _train_param.update(value=120, min=60)
    if _train_sce["id"] == "train_change":
        _train_params.append({"key": "changed_train_no", "type": "text", "label": "改签车次", "value": ""})
        _train_sce["desc"] = "自动查询同站的两趟车次。先写入原车次购票短信并确认出卡，再写入另一车次的改签短信；保留两趟行程，在原车次发车后一分钟检查改签卡。"
        _train_sce["specs"] = [{"k": "短信", "v": "SmsMock UTF-8 写入"}, {"k": "改签", "v": "新增第二趟行程"}, {"k": "设备", "v": "root"}]
    elif _train_sce["id"] == "train_first_show":
        _train_sce["desc"] = "每台手机每天最多下发 2 次。写入 12306 购票短信，调到发车前 3 小时触发。满额后自动顺延到次日重试。"
        _train_sce["specs"] = [{"k": "频控", "v": "每天最多 2 次"}, {"k": "触发", "v": "发车前 3 小时"}, {"k": "设备", "v": "root"}]
    elif _train_sce["id"] == "train_transfer_ride":
        _train_sce["desc"] = ("按 SmsMock 方法写入购票短信并确认出行卡，再调到发车前90分钟触发接驳卡。"
                              "接驳卡还要过一道 App 门：滴滴/支付宝都没装时 "
                              "TrainChinaUtils 打 transferRide:skip no didi/alipay 直接返回，"
                              "所以真实链路会在两个都没装时自动装滴滴（76MB 单 APK）。")
        _train_sce["specs"] = [{"k": "短信", "v": "SmsMock UTF-8 写入"}, {"k": "触发", "v": "发车前90分钟"},
                               {"k": "App", "v": "没装滴滴就自动装（支付宝 388MB 不做默认）"},
                               {"k": "设备", "v": "root"}]
for _sms_sce in SCENARIOS:
    if _sms_sce["id"].startswith("train_") or _sms_sce["id"] in ("flight_reminder", "baggage_carousel"):
        _sms_sce["params"] = [p for p in _sms_sce["params"]
                              if p["key"] not in ("trigger_no", "auto_retry", "day_offset")]
# 图片省存储卡的频控在 PhoneMaster 自己的 sp 里（同档 3 天 / 换档 7 天 /
# noClickCount>=3 时 2 天），和「第几次触发」的那套设备日期顺延完全无关 ——
# 场景默认 pm clear PhoneMaster 已经把频控整体复位了。所以「第几次触发」从参数里
# 摘掉，让「存储档位」（inline=True）成为卡片上方那一行、也是唯一要先选的一项。
# 「没出卡时」（auto_retry）留着：这张卡本来就慢且偶尔被同屏的天气卡挤掉，
# 要不要自动重试值得让人自己决定。只摘前端展示：_allowed_params 照样放行
# trigger_no，老前端/脚本显式传它也不会报错。
for _ss_sce in SCENARIOS:
    if _ss_sce["id"] in ("storage_saving_img", "storage_saving_video"):
        _ss_sce["params"] = [p for p in _ss_sce["params"] if p["key"] != "trigger_no"]
SCENARIOS_BY_ID = {s["id"]: s for s in SCENARIOS}

# 卡片运行在哪个「云环境」——目录卡片上的小字标注用（正式环境 / 测试环境 / 跟随设备）：
#   test  = 场景自己会切到测试云 / 勾选 rb_test 再跑（公告 17.1、防偷窥等）
#   follow= 按设备当前云环境（getCloudEnv）决定出真数据还是模拟（出行类）
#   prod  = 不碰云环境、默认正式（其余全部）
# 事实来源见各场景模块里的 prepare_test_cloud / uses_test_cloud / rb_prod。
_ENV_TEST_IDS = frozenset({
    # 17.1 公告 7 张（scenario_notice_171 / scenario_power_outage_171 校验 rb_test）
    "power_outage_warning_171", "power_outage_warning_171_24",
    "power_outage_restore_171", "traffic_warning_171", "traffic_restore_171",
    "water_outage_warning_171", "water_outage_restore_171",
    # 其余自动切测试云的场景
    "anti_peek_notice", "personal_knowledge",
})
# 出行场景已统一改为自动切到正式云环境运行，不再跟随设备当前环境。


def _scenario_env(s: dict) -> str:
    """场景卡片的云环境标注值：prod / test / follow。"""
    if s.get("env"):
        return s["env"]
    sid = s["id"]
    if sid in _ENV_TEST_IDS:
        return "test"
    return "prod"


# 已确认存在的常见位置；找不到就在 SEARCH_ROOTS 下按 scrcpy*/scrcpy.exe 扫一层。
SCRPCY_CANDIDATES = [
    r"D:\APPS\scrcpy-win64-v3.3.3\scrcpy.exe",
    r"D:\tools\scrcpy\scrcpy.exe",
    r"C:\tools\scrcpy\scrcpy.exe",
    r"D:\scrcpy\scrcpy.exe",
    r"C:\scrcpy\scrcpy.exe",
]
SCRPCY_SEARCH_ROOTS = ["D:\\APPS", "D:\\tools", "C:\\tools", "D:\\", "C:\\Program Files"]
