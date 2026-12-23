"""生活卡片工厂调用、Visha、Boomplay 与卫星通话注册数据。"""
from __future__ import annotations

from app.runtime.catalog.factories import (
    _ACCUM_PARAM,
    _MUSIC_HEADSET_PARAM,
    _MUSIC_PKG_PARAM,
    _VIDEO_PKG_PARAM,
    _VIDEO_STOP_PARAM,
    _WAIT_PARAM,
    _life_card,
)
import app.scenarios.scenario_boomplay_music as scenario_boomplay_music
import app.scenarios.scenario_life_card as scenario_life_card
import app.scenarios.scenario_satellite as scenario_satellite
import app.scenarios.scenario_visha_music as scenario_visha_music


SCENARIOS = [
    _life_card(
        cid="navi_amap_widget",
        title="导航卡片（高德通勤）",
        tag="life · navigation · amap",
        desc="桌面智慧建议里的高德通勤卡：查路线 / 回家 / 去公司。"
                "触发条件是四条同时满足 —— 高德已装、工作日、07:00~10:00 或 "
                "17:00~19:00、高德前台累计满 30 分钟（最近 7 天）。"
                "自动把系统时间调到时间窗内，再发 AppSuggestEvent"
                "（app_list=com.autonavi.minimap）；前台时长不够时会保持高德"
                "前台把时长攒够（这一步只能真等，跳系统时间刷不出来）。"
                "另外规则要求 country=CN，不是 CN 时自动用厂商调试页设 mock 国家码。",
        icon="navigation",
        card="navi",
        keywords=scenario_life_card.NAVI_KEYWORDS,
        params=[
            {"key": "hour", "type": "time", "label": "系统时间", "h": 7, "m": 30},
            _WAIT_PARAM,
            _ACCUM_PARAM,
        ],
        specs=[
            {"k": "应用", "v": "高德地图"},
            {"k": "时机", "v": "工作日 07-10 或 17-19"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10057 / map_widget"},
        ],
    ),
    _life_card(
        cid="navi_tencent_widget",
        title="导航卡片（腾讯通勤）",
        tag="life · navigation · tencent",
        desc="桌面智慧建议里的腾讯地图通勤卡：回家 / 设置家 / 去公司 / 设置公司。\n"
                "触发条件与高德通勤卡一致 —— 腾讯地图已装、工作日、\n"
                "07:00~10:00 或 17:00~19:00、腾讯地图前台累计满 30 分钟（最近 7 天）。\n"
                "自动把系统时间调到时间窗内，再发 AppSuggestEvent\n"
                "（app_list=com.tencent.map）；前台时长不够时保持腾讯地图前台攒够。",
        icon="navigation",
        card="tencent_navi",
        keywords=scenario_life_card.TENCENT_KEYWORDS,
        params=[
            {"key": "hour", "type": "time", "label": "系统时间", "h": 7, "m": 30},
            _WAIT_PARAM,
            _ACCUM_PARAM,
        ],
        specs=[
            {"k": "应用", "v": "腾讯地图"},
            {"k": "时机", "v": "工作日 07-10 或 17-19"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10062 / map_widget"},
        ],
    ),
    _life_card(
        cid="navi_baidu_widget",
        title="导航卡片（百度通勤）",
        tag="life · navigation · baidu",
        desc="桌面智慧建议里的百度地图通勤卡：现在打车（预计 N 分钟接驾）/ 回家 / 去公司。\n"
                "触发条件与高德/腾讯通勤卡一致 —— 百度地图已装、工作日、\n"
                "07:00~10:00 或 17:00~19:00、百度地图前台累计满 30 分钟（最近 7 天）。\n"
                "自动把系统时间调到时间窗内，再发 AppSuggestEvent\n"
                "（app_list=com.baidu.BaiduMap）；前台时长不够时保持百度地图前台攒够。",
        icon="navigation",
        card="baidu_navi",
        keywords=scenario_life_card.BAIDU_KEYWORDS,
        params=[
            {"key": "hour", "type": "time", "label": "系统时间", "h": 7, "m": 30},
            _WAIT_PARAM,
            _ACCUM_PARAM,
        ],
        specs=[
            {"k": "应用", "v": "百度地图"},
            {"k": "时机", "v": "工作日 07-10 或 17-19"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10059 / map_widget"},
        ],
    ),
    _life_card(
        cid="qqmusic_played_widget",
        title="听歌卡片（QQ 音乐）",
        tag="life · music · qqmusic",
        desc="通过 QQ 音乐使用习惯触发桌面智慧建议。带耳机时先连接蓝牙或有线耳机，"
             "再由系统检查当前时段的常用记录和前台时长。",
        icon="music",
        card="qqmusic",
        keywords=scenario_life_card.QQMUSIC_KEYWORDS,
        params=[_MUSIC_HEADSET_PARAM, _WAIT_PARAM, _ACCUM_PARAM],
        specs=[
            {"k": "应用", "v": "QQ 音乐"},
            {"k": "时机", "v": "音乐未在播放；带耳机时需符合常用时段"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "不带耳机 10044 / 带耳机 10023"},
        ],
    ),
    _life_card(
        cid="video_recent_widget",
        title="通用视频卡片",
        tag="life · video",
        desc="桌面智慧建议里的通用视频卡（「为你推荐 / 精彩视频」）：基于用户"
                "使用视频 App 的习惯推荐，当前没在播放视频时出卡。发 "
                "AppSuggestEvent（app_list 取白名单里已装的那个视频 App）后"
                "回桌面实时找卡；每天上限 2 次、置顶 15 分钟、距上次出卡要隔 "
                "2 小时。用哪个 App 可以在参数里选，默认优先国内 App。"
                "播放中（能力 57）默认直接报拦截、不打断你的视频；要在播放中出卡，"
                "可在参数「播放中怎么办」里选「自动暂停播放后出卡」。",
        icon="video",
        card="video",
        keywords=scenario_life_card.VIDEO_KEYWORDS,
        params=[_WAIT_PARAM, _VIDEO_PKG_PARAM, _VIDEO_STOP_PARAM],
        specs=[
            {"k": "应用", "v": "白名单任一（抖音 / B站 / 快手 / 腾讯视频…）"},
            {"k": "时机", "v": "不在播放 + 10:00~22:00"},
            {"k": "播放中", "v": "能力 57 拦下即不出卡，默认不暂停你的视频"},
            {"k": "规则", "v": "10102 / video_recommend"},
            {"k": "每天上限", "v": "2 次"},
            {"k": "出卡间隔", "v": "距上次至少 2 小时（能力 21）"},
        ],
    ),
    _life_card(
        cid="music_recent_widget",
        title="通用音乐卡片",
        tag="life · music",
        desc="桌面智慧建议里的通用音乐卡（「为你推荐 / 专属音乐」）。可以指定音乐 App。"
             "不带耳机时按所选 App 投递推荐事件；带耳机时固件还会按当前时段的使用习惯选 App，"
             "若选中其他 App 会明确报错。",
        icon="music",
        card="music",
        keywords=scenario_life_card.MUSIC_KEYWORDS,
        params=[_MUSIC_HEADSET_PARAM, _WAIT_PARAM, _MUSIC_PKG_PARAM],
        specs=[
            {"k": "应用", "v": "网易云 / 酷狗 / YouTube Music；没装会自动从共享盘装"},
            {"k": "时机", "v": "不在播放 + 10:00~22:00"},
            {"k": "规则", "v": "不带耳机 10043 / 带耳机 10042"},
            {"k": "每天上限", "v": "2 次"},
            {"k": "出卡间隔", "v": "距上次至少 2 小时（能力 21）"},
        ],
    ),
    _life_card(
        cid="ximalaya_audiobook_widget",
        title="听书卡片（喜马拉雅）",
        tag="life · audiobook · ximalaya",
        desc="桌面智慧建议里的喜马拉雅听书卡：展示最近订阅的听书内容，"
                "没有订阅时兜底显示「暂无已订阅的专辑 / 发现专辑」。"
                "触发条件：喜马拉雅已装 + 前台累计满 30 分钟（最近 7 天）+ "
                "country=CN + 中文。两次间隔至少 2 小时，每天最多 2 次，需 TCS 放行听书意图。会自动从网络共享路径装包，发 "
                "AppSuggestEvent（app_list=com.ximalaya.ting.android）；"
                "时长不够时保持前台攒够（结尾按 HOME 让 brain 结算会话）。",
        icon="headphones",
        card="audiobook",
        keywords=scenario_life_card.AUDIOBOOK_KEYWORDS,
        params=[_WAIT_PARAM, _ACCUM_PARAM],
        specs=[
            {"k": "应用", "v": "喜马拉雅"},
            {"k": "门槛", "v": "前台满 30 分钟"},
            {"k": "规则", "v": "10056 / audiobook"},
            {"k": "安装包", "v": "共享盘 Ximalaya_android.apk"},
        ],
    ),
    {
        "id": "visha_music_suggest",
        "title": "Visha 音乐建议",
        "tag": "life · visha",
        "desc": "自动定位 2×2 智慧建议，出卡后截图入库。当天额度用满时顺延一天。",
        "module": scenario_visha_music,
        "group": "生活",
        "icon": "music",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_visha_music.CARD_KEYWORDS,
        "params": [
            {"key": "headset", "type": "select", "label": "耳机状态",
             "value": "disconnected", "options": [
                 {"v": "connected", "t": "模拟已连接（TOP8）"},
                 {"v": "disconnected", "t": "模拟未连接（TOP2 / 习惯时段）"},
                 {"v": "keep", "t": "保留手机实际状态"},
             ]},
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 60, "min": 5, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "应用", "v": "Visha（com.transsion.magicshow），当前实测无需登录"},
            {"k": "资格", "v": "近 30 天收藏 / 分享 / 搜索 ≥3 次；无需登录"},
            {"k": "宿主", "v": "现有 2×2 智慧建议；不自动添加小部件"},
            {"k": "频控", "v": "每天 2 次，两种触发方式共用"},
        ],
    },
    {
        "id": "boomplay_recent_music",
        "title": "最近音乐卡片",
        "tag": "boomplay · music",
        "desc": "Boomplay 随机播放一首海外音乐约 10 秒，mock 发 AppSuggestEvent"
                "（app_list=com.afmobi.boomplayer）；再打开系统蓝牙、"
                "mock 发 HEADSET_PLUG（state=1,type=1）连上耳机，卡片即出现。"
                "重触发前先把时间拨到 2 小时后或隔天（每天上限 2 次、冷却 2 小时）。",
        "module": scenario_boomplay_music,
        "group": "BoomPlay",
        "icon": "music",
        "retryable": False,
        "card_keywords": ("最近播放", "Boomplay", "boomplay", "音乐", "music", "recently played",
                          "تشغيل حديث", "موسيقى", "تم تشغيله مؤخرًا"),
        "params": [
            {"key": "gap", "type": "select", "label": "间隔（频率控制）",
             "value": "2h",
             "options": [
                 {"v": "2h", "t": "2 小时后（过冷却）"},
                 {"v": "next_day", "t": "隔天（重置每日额度）"},
                 {"v": "skip", "t": "不改时间（首次触发）"},
             ]},
            {"key": "wait_sec", "type": "number", "label": "等待卡片",
             "value": 30, "min": 5, "max": 300, "unit": "秒"},
            {"key": "play_sec", "type": "number", "label": "播放时长",
             "value": 10, "min": 3, "max": 120, "unit": "秒"},
        ],
        "hidden": {"app_package": "com.afmobi.boomplayer"},
        "specs": [
            {"k": "应用", "v": "Boomplay"},
            {"k": "mock 事件", "v": "AppSuggestEvent + HEADSET_PLUG"},
            {"k": "每天上限", "v": "2 次"},
            {"k": "触发冷却", "v": "2 小时"},
        ],
    },
    {
        "id": "satellite_call",
        "title": "卫星通话卡片",
        "tag": "tips · satellite",
        "desc": "先确认 ro.tr_telephony.satellite.support=1（目前只有 X6766 满足）；"
                "清掉原子化模拟器 com.transsion.atomicbrain，断网再重连；日期推到 "
                "3 天后（>72h）、时间设 09:59:30 等 TimeTick 自然跨过 10:00。"
                "注意规则 10003 还要求 ability 15（已展示 3 次）与 17（联网 >3 天），"
                "真机通常卡在这两条，桌面不一定会出卡。",
        "module": scenario_satellite,
        "group": "玩机技巧卡片",
        "icon": "satellite",
        "retryable": False,
        "card_keywords": ("卫星通话", "卫星", "satellite", "Satellite",
                          "مكالمة عبر القمر الصناعي", "قمر صناعي"),
        "params": [
            {"key": "wait_sec", "type": "number", "label": "10点后等待",
             "value": 75, "min": 65, "max": 300, "unit": "秒"},
        ],
        "specs": [
            {"k": "支持", "v": "satellite.support=1（仅 X6766）"},
            {"k": "联网", "v": "3 天（>72h）"},
            {"k": "时间", "v": "10:00（09:59:30 起等）"},
        ],
    },
]
