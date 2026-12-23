"""共享参数声明与场景字典工厂。"""
from __future__ import annotations

import app.domain.locale_kit as locale_kit
import app.scenarios.scenario_life_card as scenario_life_card
import app.scenarios.scenario_train_card as scenario_train_card


# 重要日类卡片的认领文案，按「卡片类型」分三组。
#
# 这些卡大多是**锁屏卡片**：标题里带这一轮随机生成的名字（Bday110792 之类），
# 副标题随卡片不同而不同。所以主判据一律用 `r.card_hint`（场景跑到一半把
# 名字写进来），拿不到再退到各类型的固定文案。
#
# 为什么按类型分：策划案卡是「xx·生日 · 3 天后」、考前提醒是「考试还有 3 天」
# 这类，跟祝福卡的「今天是xx / 抽取你的幸运四叶草」完全不重叠；用一套通用
# 词会把「没出卡」误判成「出了别的卡」。
GREETING_CARD_KEYWORDS = (
    "今天是", "幸运四叶草", "抽取你的", "四叶草", "祝你顺利", "clover",
    # 中文机实测：嗨，BdayNNNNNN快乐！ / 生成视频
    "快乐", "生成视频",
    # 英文机实测：Happy BdayNNNNNN！ / Generate Video
    "Happy", "Generate Video",
    # 阿拉伯语机实测：كل عام وأنت بخير（祝你安好）/ إنشاء فيديو（生成视频）
    # 注意不要把「عيد ميلاد」（生日）放进来：策划案卡的阿语标题也带这个词，
    # 放进来会让生日策划案被 greeting 组误命中。
    "كل عام", "عام وأنت بخير", "إنشاء فيديو",
)
# 策划案卡（生日/纪念日/考试前 3 天）：文案形如「xx·生日 · 3 天后」
PLAN_CARD_KEYWORDS = (
    "天后", "策划案", "还有 3 天", "3 天后", "days later", "in 3 days",
    "birthday plan", "upcoming",
    # 阿拉伯语文案：بعد 3 أيام（3 天后）/ خطة（计划）
    "بعد 3 أيام", "بعد ثلاثة أيام", "خطة", "قادم",
)
# 追星 / 重要日提醒类：文案更泛，靠名字 + 通用词兜底
#
# 【不要往这里加 "today"】英文机的「Good Morning」晨报卡文案是
# 「Be gentle with yourself and everything around you today.」/
# 「Go for it today!」，都含 today —— 加了就会把晨报卡认成重要日卡片，
# 实测已经踩过：collect_id.py 采到的 en_important_day / en_show_day
# 两张图打开全是 Good Morning 晨报卡。英文侧一律靠 card_hint 里的
# ASCII 名字（BdayNNNNNN）命中，不再加泛化词。
REMINDER_CARD_KEYWORDS = (
    "今天是", "提醒", "重要日", "观演", "追星", "演出", "reminder",
    # 阿拉伯语文案：تذكير（提醒）/ اليوم（今天）/ حدث（活动）
    "تذكير", "اليوم", "حدث", "مهم",
)


def important_day_keywords(kind: str):
    """按卡片类型造一个 callable：优先本轮随机名字，再退到该类型的固定文案。"""
    fallbacks = {
        "greeting": GREETING_CARD_KEYWORDS,
        "plan": PLAN_CARD_KEYWORDS,
        "reminder": REMINDER_CARD_KEYWORDS,
    }[kind]

    def _kw(r) -> tuple[str, ...]:
        name = (getattr(r, "card_hint", "") or "").strip()
        own = (name,) if name else ()
        return own + fallbacks

    return _kw


# 兼容旧名字（exam_greeting 等场景已用）
greeting_keywords = important_day_keywords("greeting")

# 时间管理三张卡片的触发方式：真实触发要改系统时间 + 建/关闹钟 + 息屏等待；
# Mock 触发靠 TransAtomicBrain 调试页一键注入事件，几秒钟出卡。
METHOD_OPTIONS = [
    {"v": "real", "t": "真实触发（改时间 + 建闹钟）"},
    {"v": "mock", "t": "Mock 触发（TransAtomicBrain 一键出卡）"},
]

# 触发前要求手机使用哪种系统语言。选中的值会在跑场景之前写进
# `settings put system system_locales` 并重启一次（约 1~2 分钟），
# 让整轮触发都在同一种界面语言下进行。和当前语言一致时自动跳过重启。
LOCALE_OPTIONS = [{"v": code, "t": name} for code, name in locale_kit.TRIGGER_LOCALES]
METHOD_PARAM = {"key": "method", "type": "select", "label": "触发方式",
                "value": "real", "options": METHOD_OPTIONS}
LOCALE_PARAM = {"key": "locale", "type": "select", "label": "触发语言",
                "value": locale_kit.DEFAULT_LOCALE, "options": LOCALE_OPTIONS}

# 生活卡片（导航 / 听歌 / 视频 / 音乐 / 听书）：七张卡走同一条触发链路
# （AppSuggestEvent → atomicbrain 规则引擎 → 桌面智慧建议小部件），
# 差异全在 scenario_life_card.CARDS 里，这里只负责把它们暴露给前端。
_WAIT_PARAM = {"key": "wait_sec", "type": "number", "label": "实时检查",
               "value": 20, "min": 5, "max": 120, "unit": "秒"}
_ACCUM_PARAM = {"key": "accum_min", "type": "number",
                "label": "补前台时长（0 = 按差额自动算）",
                "value": 0, "min": 0, "max": 60, "unit": "分钟"}
_MUSIC_HEADSET_PARAM = {
    "key": "headset", "type": "select", "label": "耳机模式", "inline": True,
    "value": "disconnected", "options": [
        {"v": "disconnected", "t": "不带耳机"},
        {"v": "connected", "t": "带耳机"},
    ],
}

# 音乐卡用哪个 App 发推荐事件。留空 = 自动，按「网易云 → 酷狗 →
# YouTube Music」挑第一个已装的；一个都没装就按同样顺序去共享盘找包安装。
# 为什么要让用户选：规则 10043 的白名单是「任一个都行」，原来写死 YouTube
# Music 且已装就直接用，国内机器上它经常装着但打不开（没网/没登录），
# 用户明明在用网易云，卡片却推荐一个点不开的 App。
#
# 选中的包名同时决定两件事：发 AppSuggestEvent 时 app_list 里传谁，以及
# **卡片点开后跳到哪个 App**（实测点击走的是 brain 的推断结果，跟 TPK 里
# 写的 packageName 无关）。所以这里选网易云就必须真的装上网易云。
#
# 10043 白名单（95 条）里有 com.netease.cloudmusic / com.kugou.android /
# com.google.android.apps.youtube.music。酷我因官方包名与固件白名单不一致已取消。
# 注意 com.tencent.qqmusic 不在这条白名单里（它走 10044），别加进来。
_MUSIC_PKG_PARAM = {
    "key": "pkg", "type": "select", "label": "用哪个 App",
    "value": "",
    "options": [
        {"v": "", "t": "自动（优先网易云音乐）"},
        {"v": "com.netease.cloudmusic", "t": "网易云音乐"},
        {"v": "com.kugou.android", "t": "酷狗音乐"},
        {"v": "com.google.android.apps.youtube.music", "t": "YouTube Music"},
    ],
}

# 视频卡用哪个 App 发推荐事件。留空 = 自动，按「抖音 → B 站 → 快手 → 腾讯
# 视频 → 爱奇艺 → 优酷 → YouTube」挑第一个已装的。
# 理由和音乐卡一样：10102 的 ability 9 是白名单「任一个都行」，原来写死
# com.google.android.youtube 且已装就直接用，国内机器上它经常装着但打不开，
# 用户明明在用抖音/B站，卡片却推荐一个点不开的 App。
# 下面每个包都逐条核对过在 10102 的白名单里（白名单共 59 条）。
_VIDEO_PKG_PARAM = {
    "key": "pkg", "type": "select", "label": "用哪个 App",
    "value": "",
    "options": [
        {"v": "", "t": "自动（优先国内 App）"},
        {"v": "com.ss.android.ugc.aweme", "t": "抖音"},
        {"v": "tv.danmaku.bili", "t": "哔哩哔哩"},
        {"v": "com.smile.gifmaker", "t": "快手"},
        {"v": "com.tencent.qqlive", "t": "腾讯视频"},
        {"v": "com.qiyi.video", "t": "爱奇艺"},
        {"v": "com.youku.phone", "t": "优酷"},
        {"v": "com.google.android.youtube", "t": "YouTube"},
        {"v": "com.instagram.android", "t": "Instagram"},
    ],
}


# 「播放中怎么办」：PD 规定能力 57（media playing）不满足就不出卡。默认不替用户
# 暂停正在播放的视频（发媒体键会把小窗视频关掉），只把拦截原因报出来；用户显式
# 选「自动暂停播放后出卡」时才发媒体键并重试。
_VIDEO_STOP_PARAM = {
    "key": "stop_playback", "type": "select", "label": "播放中怎么办",
    "value": "",
    "options": [
        {"v": "", "t": "不暂停（按 PD 规则，播放中不出卡）"},
        {"v": "auto", "t": "自动暂停播放后出卡（会打断正在播放的视频）"},
    ],
}


# 「第几次触发」：给所有带频控的卡片用。
#
# 为什么要它：频控计数（ability 21/22/35/43）存在设备里，同一个卡在一个周期内
# 只投一次。以前的做法是「跑失败了再问用户要不要下个月」——用户既不知道
# 已经触发过几次，也没法主动指定「我要测第 2 次」。这里把次数摊开成参数：
# 选 1 就是当天正常跑，选 2/3 就是开局先把设备日期推过相应周期（等于「这个
# 周期已用过」），自动挡则按 freq_control.SCENARIO_FREQ 的阶梯从 1 开始试。
TRIGGER_NO_PARAM = {
    "key": "trigger_no", "type": "select", "label": "第几次触发",
    "value": "1",
    "options": [
        {"v": "1", "t": "第 1 次（当天，默认）"},
        {"v": "2", "t": "第 2 次（先顺延一个周期）"},
        {"v": "3", "t": "第 3 次（再顺延一个周期）"},
        {"v": "0", "t": "自动（没出卡就自己顺延重试）"},
    ],
}

# 自动重试开关 + 上限。默认开：用户点一次「一键运行」就想要结果，
# 不该再让他盯着失败弹窗点第二次。
AUTO_RETRY_PARAM = {
    "key": "auto_retry", "type": "select", "label": "没出卡时",
    "value": "1",
    "options": [
        {"v": "1", "t": "自动换时间重试（推荐）"},
        {"v": "0", "t": "只跑一次，失败就报原因"},
    ],
}


def _life_card(*, cid: str, title: str, tag: str, desc: str, icon: str,
               card: str, keywords, params: list, specs: list) -> dict:
    """拼一个生活卡片场景（字段顺序和其它场景保持一致）。"""
    item = {
        "id": cid,
        "title": title,
        "tag": tag,
        "desc": desc,
        "module": scenario_life_card,
        "group": "生活",
        "icon": icon,
        "retryable": False,
        "card_keywords": keywords,
        "params": params,
        "hidden": {"card": card},
        "specs": specs,
    }
    return item


def _train_card(*, cid: str, title: str, tag: str, desc: str, kind: str,
                supported: bool, params: list, specs: list) -> dict:
    """拼一个火车卡片场景。

    火车卡不走 AppSuggestEvent 规则，而是「写 12306 短信 → 感知器解析入库 →
    派发 TimeTickEvent 驱动 checkTrain」这条独立链路，所以不能用 _life_card。
    国内管线开关（persist.sys.fans.support）现在由 trip_environment.ensure_fans_pipeline()
    在 root 机上自动补写，所以不再按 ROM 版本预判能不能跑；supported=False
    只是历史分支，当前没有调用点。
    """
    item = {
        "id": cid,
        "title": title,
        "tag": tag,
        "desc": desc,
        "module": scenario_train_card,
        "group": "出行&快递服务",
        "icon": "train",
        "retryable": False,
        "card_keywords": scenario_train_card.CARD_KEYWORDS,
        "params": params,
        "hidden": {"kind": kind},
        "specs": specs,
    }
    if not supported:
        item["unsupported_note"] = (
            "这台设备打不开国内管线（persist.sys.fans.support 既不是 1，"
            "adb 也不是 root，补不上）。接驳卡与退票/停运都走 "
            "TrainChinaUtils 那条国内管线，会被 "
            "EventManager.shouldRunChinaTrainPipeline() 整条拦掉。"
        )
    return item


# 「用哪个 App 承接接驳」：接驳卡底部那两个按钮真的靠滴滴 / 支付宝的包名跳转，
# 所以「只看某一种形态」和「设备上装了什么」是同一件事，得让用户能选。
# 空值不提交（前端 collectParams 跳过空串）= 按设备现状复刻真实链路。
TRIGGER_APP_PARAM = {
    "key": "trigger_app", "type": "select", "label": "用哪个 App 承接",
    "value": "",
    "options": [
        {"v": "", "t": "自动（照设备现状，＝真实链路）"},
        {"v": "didi", "t": "只要滴滴 → 底部只剩「打车」"},
        {"v": "alipay", "t": "只要支付宝 → 底部只剩「公交地铁」"},
        {"v": "both", "t": "两个都装 → 两个按钮都显示"},
        {"v": "none", "t": "都不装 → 有些机器根本不出卡"},
    ],
}

# 只留一个 App 时，另一个要不要卸掉。
# 为什么需要：直投可以硬塞 pageId，所以「看某一页」不必真卸；但真实链路是
# 靠 isAppInstalled 选页的，两个都装着时永远出「两个按钮」那一版。
DROP_OTHER_PARAM = {
    "key": "drop_other", "type": "select", "label": "另一个 App",
    "value": "1",
    "options": [
        {"v": "1", "t": "卸掉（真实链路也会切成这一页）"},
        {"v": "0", "t": "留着（只切渲染页，点按钮仍可能跳不过去）"},
    ],
}

# 易安检卡只跟支付宝有关：规则 10099 的「app installed check」只列了
# com.eg.android.AlipayGphone，卡片上 onClickCard 与 onClickReserve 也都是
# alipays:// deeplink。所以这里没有滴滴、也没有「另一个 App」，只有装/卸/不管。
# 键名沿用 trigger_app，后端 scenario_airport_security 直接转给
# transfer_apps.resolve_alipay（它认 ALIPAY_TRIGGERS = ("", "alipay", "none")）。
ALIPAY_APP_PARAM = {
    "key": "trigger_app", "type": "select", "label": "支付宝",
    "value": "alipay",
    "options": [
        {"v": "", "t": "不动设备（直投照样出卡）"},
        {"v": "alipay", "t": "确保装着"},
        {"v": "none", "t": "卸掉 → 真实链路出不了卡、点了也没反应"},
    ],
}


def _notice_171_card(sid: str, title: str, module, group: str, icon: str,
                     country: str, city: str, region_note: str) -> dict:
    """Register a 17.1 notice card with the same inputs as its run() function."""
    notice_type = module.SPEC["notice_type"]
    if isinstance(notice_type, tuple):
        notice_type = notice_type[0]
    return {
        "id": sid, "title": title, "tag": f"公告 · 17.1 · {notice_type}",
        "desc": "自动切换测试环境，设置 Mock 地区，拉取真实公告并读取展示时间窗；"
                "将手机时间调到窗口中间，亮屏后确认智慧建议实卡。",
        "module": module, "group": group, "icon": icon, "retryable": False,
        "card_keywords": module.SPEC["keywords"],
        "params": [
            {"key": "country", "type": "text", "label": "国家码", "value": country},
            {"key": "county", "type": "text", "label": "County", "value": ""},
            {"key": "city", "type": "text", "label": "City", "value": city},
            {"key": "area", "type": "text", "label": "Area", "value": ""},
            {"key": "wait_sec", "type": "number", "label": "每次等待公告", "value": 35,
             "min": 20, "max": 60, "unit": "秒"},
        ],
        "specs": [
            {"k": "系统", "v": "17.1"},
            {"k": "测试数据", "v": region_note},
            {"k": "验收", "v": "公告展示窗口内的智慧建议实卡"},
            {"k": "运行后", "v": "保留展示时间，可从设备面板恢复自动校时"},
        ],
    }
