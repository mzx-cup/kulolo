"""隐私保护、礼拜模式、电池与存储省空间注册数据。"""
from __future__ import annotations

import app.cards.card_probe as card_probe
import app.scenarios.scenario_anti_peek_notice as scenario_anti_peek_notice
import app.scenarios.scenario_app_lock as scenario_app_lock
import app.scenarios.scenario_battery as scenario_battery
import app.scenarios.scenario_dual_system as scenario_dual_system
import app.scenarios.scenario_personal_knowledge as scenario_personal_knowledge
import app.scenarios.scenario_storage_saving as scenario_storage_saving
import app.scenarios.scenario_storage_saving_video as scenario_storage_saving_video
import app.scenarios.scenario_worship_mode as scenario_worship_mode


SCENARIOS = [
    {
        "id": "enable_app_lock",
        "title": "开启应用锁",
        "tag": "privacy · app lock · 应用锁",
        "desc": "手机联网后启动白名单银行应用 com.wave.personal，验证未开启应用锁时的提醒。"
                "第 1 次在基准日期后 3 天、第 2/3 次分别在上一次提醒后 7/30 天触发。默认走真实规则链路，"
                "不回退、不兜底：当日满额逐日顺延，其它未放行最多试 3 天，"
                "仍不出卡就报错并说明卡在哪；设备端三次提醒额度用完后直接提示重置手机。"
                "只想把卡片渲染出来看效果，可把「触发方式」切到「直投渲染」。"
                "场景只启动应用，不会输入账户信息；每次运行后恢复自动校时。",
        "module": scenario_app_lock,
        "group": "隐私合规",
        "icon": "lock",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_app_lock.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实规则触发（推荐）"},
                         {"v": "mock", "t": "直投渲染（不改时间·不消耗额度）"}]},
            {"key": "trigger_no", "type": "select", "label": "第几次触发", "value": "1",
             "options": [
                 {"v": "1", "t": "第 1 次（基准日后 3 天）"},
                 {"v": "2", "t": "第 2 次（上次提醒后 7 天）"},
                 {"v": "3", "t": "第 3 次（上次提醒后 30 天）"},
             ]},
        ],
        "specs": [
            {"k": "触发", "v": "联网后启动白名单应用 com.wave.personal"},
            {"k": "节点", "v": "第 1 次 基准日后 3 天；第 2·3 次 上次提醒后 7·30 天"},
            {"k": "额度", "v": "总共 3 次 · 用完提示重置手机"},
            {"k": "重试", "v": "当日满额逐日顺延，其它未放行最多试 3 天"},
        ],
    },
    {
        "id": "enable_dual_system",
        "title": "开启双系统",
        "tag": "privacy · dual system · xhide · vault · 双系统",
        "desc": "手机联网后打开 X6766 的 XHide/Vault 功能，验证未开启双系统时的提醒。"
                "第 1 次在基准日期后 3 天、第 2/3 次分别在上一次提醒后 7/30 天触发。默认走真实规则链路，"
                "不回退、不兜底：当日满额逐日顺延，其它未放行最多试 3 天，"
                "仍不出卡就报错并说明卡在哪；设备端三次提醒额度用完后直接提示重置手机。"
                "只想把卡片渲染出来看效果，可把「触发方式」切到「直投渲染」。"
                "若 Vault 首次使用要求设置密码，请先在手机上完成初始化；场景不会代设密码。"
                "每次运行后恢复自动校时。",
        "module": scenario_dual_system,
        "group": "隐私合规",
        "icon": "layers",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_dual_system.CARD_KEYWORDS,
        "params": [
            {"key": "mode", "type": "select", "label": "触发方式", "value": "real",
             "options": [{"v": "real", "t": "真实规则触发（推荐）"},
                         {"v": "mock", "t": "直投渲染（不改时间·不消耗额度）"}]},
            {"key": "trigger_no", "type": "select", "label": "第几次触发", "value": "1",
             "options": [
                 {"v": "1", "t": "第 1 次（基准日后 3 天）"},
                 {"v": "2", "t": "第 2 次（上次提醒后 7 天）"},
                 {"v": "3", "t": "第 3 次（上次提醒后 30 天）"},
             ]},
        ],
        "specs": [
            {"k": "触发", "v": "联网后打开 XHide/Vault"},
            {"k": "节点", "v": "第 1 次 基准日后 3 天；第 2·3 次 上次提醒后 7·30 天"},
            {"k": "额度", "v": "总共 3 次 · 用完提示重置手机"},
            {"k": "重试", "v": "当日满额逐日顺延，其它未放行最多试 3 天"},
        ],
    },
    {
        "id": "anti_peek_notice",
        "title": "建议开启防窥通知",
        "tag": "privacy · notification · 防偷窥 · anti-peek",
        "desc": "在原子化模拟器的测试环境中验证桌面智慧建议。手机联网，"
                "两项防窥开关关闭时，从当地工作日 08:00–12:00 的首次解锁触发。"
                "后续优先按首次后 7 天和 30 天验证。部分固件在第 3 次会按第 2 次"
                "重新计算 30 天，频控拦截时会补试。缺少前序记录时先验证前序，"
                "并点击让前一张卡消失。遇周末顺延到工作日。",
        "module": scenario_anti_peek_notice,
        "group": "隐私合规",
        "icon": "shield",
        "retryable": False,
        "no_cache_clear": True,
        "card_keywords": scenario_anti_peek_notice.CARD_KEYWORDS,
        "params": [
            {"key": "trigger_no", "type": "select", "label": "第几次触发", "value": "1",
             "options": [
                 {"v": "1", "t": "第 1 次（首次）"},
                 {"v": "2", "t": "第 2 次（首次后 7 天）"},
                 {"v": "3", "t": "第 3 次（首次后 30 天）"},
             ]},
        ],
        "specs": [
            {"k": "第几次触发", "from": "trigger_no"},
            {"k": "解锁窗口", "v": "工作日 08:00–12:00"},
            {"k": "频控", "v": "首次 · 首次后 7 天 · 首次后 30 天"},
        ],
    },
    {
        "id": "personal_knowledge",
        "title": "个人知识库授权卡片",
        "tag": "privacy · knowledge · card",
        "desc": "蓝色底图的个人知识库服务授权卡片（TPK serviceId=66071 / "
                "规则 10061）。①DemoHost 调试功能下发云端配置；②设置/系统/"
                "增强服务/个人知识库服务关闭（必须点确认弹层）；③把时间拨到"
                "关闭后第 1/4/6/36/72/108 天的 12:35，息屏亮屏解锁出卡。"
                "卡片是自绘 View（控件树无文字），用蓝色像素占比 + 派发日志判定。",
        "module": scenario_personal_knowledge,
        "group": "隐私合规",
        "icon": "spark",
        "retryable": False,
        "params": [
            # 「第几次触发」= ability 15 的「总共最多 6 次」额度消耗到第几个。
            # 6 个节点日各对应一次额度，选 N 就只拨到第 N 个节点日去验：
            #   1→D+1、2→D+4、3→D+6、4→D+36、5→D+72、6→D+108。
            # 选「自动」= 把 6 次额度全跑一遍（原来 days 留空的行为）。
            {"key": "trigger_no", "type": "select", "label": "第几次触发",
             "value": "0",
             "options": [
                 {"v": "1", "t": "第 1 次（关闭后 D+1）"},
                 {"v": "2", "t": "第 2 次（关闭后 D+4）"},
                 {"v": "3", "t": "第 3 次（关闭后 D+6）"},
                 {"v": "4", "t": "第 4 次（关闭后 D+36）"},
                 {"v": "5", "t": "第 5 次（关闭后 D+72）"},
                 {"v": "6", "t": "第 6 次（关闭后 D+108）"},
                 {"v": "0", "t": "自动（6 次全跑）"},
             ]},
            {"key": "days", "type": "text", "label": "节点日（填了覆盖上面）",
             "value": "",
             "placeholder": "留空=按「第几次」；或 1,4,6,36,72,108"},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 12, "m": 35},
            {"key": "off_sec", "type": "number", "label": "息屏",
             "value": 8, "min": 3, "max": 60, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 8, "min": 3, "max": 60, "unit": "秒"},
        ],
        "specs": [
            {"k": "规则", "v": "10061 · 蓝色授权卡"},
            {"k": "第几次", "v": "1→D+1 · 2→D+4 · 3→D+6 · 4→D+36 · 5→D+72 · 6→D+108",
             "from": "trigger_no"},
            {"k": "节点日", "from": "days"},
            {"k": "额度", "v": "总共 6 次 · 每天 1 次"},
        ],
    },
    {
        "id": "worship_mode",
        "title": "开启礼拜模式卡片",
        "tag": "worship · prayer · BD · card",
        "desc": "青绿色清真寺底图的「启用礼拜模式」卡片（规则 10098 · "
                "intent AITIPS_Worship_Mode）。①OOBE 国家必须是孟加拉 BD"
                "（ability 29）；②设置/声音与振动/礼拜模式必须关闭"
                "（ability 59）；③时钟 App 里打开穆斯林时钟并授予定位权限；"
                "④把系统时间拨到所选礼拜前 15~30 分钟，息屏亮屏解锁出卡。"
                "频控：总共 3 次 / 30 天 2 次 / 间隔 7 天，正式环境只有恢复出厂才重置"
                "——所以前端用「第几次触发」直接选：第 1 次=当天、第 2 次=顺延 8 "
                "天（过 7 天间隔）、第 3 次=顺延 38 天（过 30 天 2 次），"
                "选「自动」则按 1→2→3 依次试（被 ability 21/43 拦下会自动换下一"
                "个候选日期，最多试 3 次）。"
                "「礼拜时段」可选自动/晨礼/晌礼/晡礼/昏礼/宵礼，自动=当天最早"
                "一个减掉提前量后仍落在 10:00~23:59 的礼拜。"
                "TACS 侧两张表（意图定义 / TPK 服务 18808）会被云端清单整表替换"
                "删掉，缺了就 filter by intentDefinition 或 filter by service "
                "not found 直接丢弃、永不出卡——场景已内置自愈：断网后"
                " pm clear com.transsion.atomiccore，TACS 重启即从 APK assets"
                " 整表重建（实测服务数 133 → 156、18808 回归），联网重建会被云端"
                "同步再删掉，所以这一步必须先断网，无需手动处理。",
        "module": scenario_worship_mode,
        "group": "礼拜模式",
        "icon": "moon",
        "retryable": False,
        # 声明关键词 → main._confirm_fn 会走「识别 + 抠图入库」这条链路。
        # 场景里已经用 card_probe 认出卡片并放进 r.pre_hit，_confirm_fn 看到
        # pre_hit 就直接抠图，不再回桌面重扫 90 秒（重扫会把轮播划走）。
        "card_keywords": scenario_worship_mode.CARD_KEYWORDS,
        "params": [
            # 「第几次触发」直接对应频控三条：1=当天，2=+8 天（过 ability 21
            # 的 7 天间隔），3=+38 天（过 ability 43 的 30 天 2 次）。
            # 设备当天已经触发过一次时，选 1 必然被 21 拦下——这就是用户
            # 反馈的「第二次点一键运行还是拨当天时间」的根治办法。
            {"key": "trigger_no", "type": "select", "label": "第几次触发",
             "value": "0",
             "options": [
                 {"v": "1", "t": "第 1 次（当天）"},
                 {"v": "2", "t": "第 2 次（顺延 8 天）"},
                 {"v": "3", "t": "第 3 次（顺延 38 天）"},
                 {"v": "0", "t": "自动（依次试 1/2/3）"},
             ]},
            # 五次礼拜：选中就拨到「该礼拜前 lead_min 分钟」
            {"key": "prayer", "type": "select", "label": "礼拜时段",
             "value": "auto",
             "options": [
                 {"v": "auto", "t": "自动（当天最早可用）"},
                 {"v": "fajr", "t": "晨礼 Fajr"},
                 {"v": "dhuhr", "t": "晌礼 Dhuhr"},
                 {"v": "asr", "t": "晡礼 Asr"},
                 {"v": "maghrib", "t": "昏礼 Maghrib"},
                 {"v": "isha", "t": "宵礼 Isha"},
             ]},
            {"key": "lead_min", "type": "number", "label": "提前量",
             "value": 18, "min": 15, "max": 30, "unit": "分钟（礼拜前 15~30）"},
            {"key": "off_sec", "type": "number", "label": "息屏",
             "value": 6, "min": 3, "max": 60, "unit": "秒"},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 10, "min": 3, "max": 90, "unit": "秒"},
            # 1 = pm clear atomicbrain 清掉三条频控计数并重新拉起引擎。
            # 只用于测试环境；正式环境只有恢复出厂才该重置。
            {"key": "reset_freq", "type": "number", "label": "重置频控",
             "value": 0, "min": 0, "max": 1, "unit": "（1=清计数并重启引擎）"},
        ],
        "specs": [
            {"k": "规则", "v": "10098 · 孟加拉礼拜模式"},
            {"k": "国家", "v": "OOBE 必须选孟加拉（BD）"},
            {"k": "额度", "v": "总共 3 次 · 30 天 2 次 · 间隔 7 天"},
            {"k": "第几次", "v": "1=当天 · 2=+8 天 · 3=+38 天 · 自动=依次试",
             "from": "trigger_no"},
            {"k": "礼拜", "v": "自动 / 晨礼 / 晌礼 / 晡礼 / 昏礼 / 宵礼",
             "from": "prayer"},
        ],
    },
    {
        "id": "battery",
        "title": "电量提醒卡片",
        "tag": "battery · low power · card",
        "desc": "白色圆角电量卡（intent transsion.intent.buddy.BATTERY_REMINDER）。"
                "①电量从 >10% 掉到 ≤10%（adb dumpsys battery set level 模拟）；"
                "②手机未进入省电模式（low_power=0）→ AI Suggestions 轮播出现电量卡"
                "（剩余时间 + 省电模式按钮）。每次都派发（syncBatteryReminder），可靠，"
                "常排在轮播后面需竖滑找白卡。",
        "module": scenario_battery,
        "group": "电量管理",
        "icon": "battery",
        "retryable": False,
        # 电量卡以图像渲染（无文字 rid），触发成功靠「派发 + 白卡可见」判定；
        # 不设 card_keywords 避免 _confirm_fn 走 90 秒文字重扫（图像卡扫不到）。
        "params": [
            {"key": "wait_sec", "type": "number", "label": "找卡超时",
             "value": 20, "min": 5, "max": 120, "unit": "秒"},
        ],
        "specs": [
            {"k": "触发", "v": "电量 >10% → ≤10% 且未进省电模式"},
            {"k": "意图", "v": "buddy.BATTERY_REMINDER"},
            {"k": "可靠性", "v": "每次都派发 · 滑轮播找白卡"},
        ],
    },
    {
        "id": "storage_saving_img",
        "title": "图片省存储卡片",
        "tag": "phonemaster · storage · low storage · img compress",
        "desc": "PhoneMaster 低存储建议卡（intent transsion.intent.aitips.AITIPS_STORAGE，"
                "serviceId 00211，卡名 Aitips_Storage）。按可用空间分三档："
                "A 剩余≥50%、B 20%~50%、C <20%。B/C 看可压缩量阈值（256G 机 B 5GB / C 3GB，"
                "7/3 天频控）；A 档不比压缩阈值，要求图片总量≥标称容量 10%（或视频≥10%，"
                "先图片后视频）。场景会先堆够图片素材（占标称容量约 11%，先清残留母本）"
                "再用 /data/local/tmp 的 1G 填充块把剩余空间调到目标档位，然后"
                "「改时间到 10 点后 → 进 Phone Master → 等远端低存储配置 → 回桌面 → "
                "灭屏等低存储扫描 → 解锁回桌面」，且必须匹配本轮 logcat 的 "
                "sendAtomicCoreData 派发证据，避免把轮播旧卡当成功；卡面标题为「图片压缩」。",
        "module": scenario_storage_saving,
        "group": "存储清理",
        "icon": "battery",
        "retryable": False,
        # 只放图片卡的词：视频压缩卡同链路、会一直挂在轮播里，混进来就会把
        # 上一轮留下的视频卡认成本场景成功（实测踩过）
        "card_keywords": ("图片压缩", "Compress Images", "ضغط الصور"),
        "params": [
            # inline=True：这一项贴在卡片上的运行按钮上方，像「第几次触发」那样
            # 一眼能改（这张卡没有有意义的触发次数，档位才是要先选的那一项）。
            {"key": "band", "type": "select", "label": "存储档位", "value": "C",
             "inline": True,
             "options": [
                 {"v": "A", "t": "A · 剩余 >50%"},
                 {"v": "B", "t": "B · 剩余 20%~50%"},
                 {"v": "C", "t": "C · 剩余 <20%"},
             ]},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 10, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
            {"key": "scan_sec", "type": "number", "label": "等扫描超时",
             "value": 300, "min": 30, "max": 600, "unit": "秒"},
            {"key": "reset_freq", "type": "number", "label": "重置频控",
             "value": 1, "min": 0, "max": 1, "unit": "（1=pm clear PhoneMaster）"},
        ],
        "specs": [
            {"k": "触发", "v": "可用<20% / 20%~50% / >50% 三档"},
            {"k": "意图", "v": "aitips.AITIPS_STORAGE · 00211"},
            {"k": "卡面", "v": "图片压缩 3.13 GB · 18.26 GB/128 GB"},
            {"k": "闸门", "v": "B/C: 可压缩量≥2/3/5/8G 或 1/2/3/5G（7/3天频控）· A: 图片总量≥10%标称容量（先图后视频）"},
            {"k": "档位", "from": "band"},
            {"k": "息屏", "from": "scan_sec", "suffix": "s"},
        ],
    },
    {
        "id": "storage_saving_video",
        "title": "视频省存储卡片",
        "tag": "phonemaster · storage · low storage · video compress",
        "desc": "和图片省存储卡走同一条 PhoneMaster 低存储链路（intent "
                "transsion.intent.aitips.AITIPS_STORAGE，serviceId 00211），发卡时 "
                "type 取 «24»（视频）。B/C 看视频可压缩量阈值（256G 机 B 5GB / C 3GB，"
                "7/3 天频控），A 档不比阈值而要求视频总量≥标称容量 10%。场景会先清掉"
                "图片场景自造的竞争素材（图片分支优先，图片过线会先发图片卡），再用 ffmpeg "
                "并行造真实可解码的 1280x720@40M mp4（单条约 1.05G，按目标条数补齐）推到"
                "自建目录并入库 MediaStore，再用 /data/local/tmp 的 1G 填充块把剩余空间调到"
                "目标档位，然后「改时间到 10 点后 → 进 Phone Master → 等远端低存储配置 → "
                "回桌面 → 灭屏等扫描 → 解锁回桌面」，必须匹配本轮 sendAtomicCoreData 与"
                "「视频压缩」卡面的派发证据（避免旧轮播卡误判）；卡面标题为「视频压缩」。",
        "module": scenario_storage_saving_video,
        "group": "存储清理",
        "icon": "video",
        "retryable": False,
        "card_keywords": (
            "视频压缩", "Video Compression", "ضغط الفيديو",
        ),
        "params": [
            {"key": "band", "type": "select", "label": "存储档位", "value": "B",
             "inline": True,
             "options": [
                 {"v": "A", "t": "A · 剩余 >50%"},
                 {"v": "B", "t": "B · 剩余 20%~50%"},
                 {"v": "C", "t": "C · 剩余 <20%"},
             ]},
            {"key": "hour", "type": "time", "label": "系统时间", "h": 10, "m": 30},
            {"key": "wait_sec", "type": "number", "label": "解锁后等卡片",
             "value": 90, "min": 20, "max": 240, "unit": "秒"},
            {"key": "scan_sec", "type": "number", "label": "等扫描超时",
             "value": 300, "min": 30, "max": 600, "unit": "秒"},
            {"key": "reset_freq", "type": "number", "label": "重置频控",
             "value": 1, "min": 0, "max": 1, "unit": "（1=pm clear PhoneMaster）"},
        ],
        "specs": [
            {"k": "触发", "v": "可用<20% / 20%~50% / >50% 三档"},
            {"k": "意图", "v": "aitips.AITIPS_STORAGE · 00211"},
            {"k": "卡面", "v": "视频压缩 8.41 GB · 90.25 GB/256 GB"},
            {"k": "闸门", "v": "B/C: 视频可压缩量≥2/3/5/8G 或 1/2/3/5G（7/3天频控）· A: 视频总量≥10%标称容量（图片优先）"},
            {"k": "档位", "from": "band"},
            {"k": "息屏", "from": "scan_sec", "suffix": "s"},
        ],
    },
]
