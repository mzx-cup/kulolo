"""17.1 停水预警卡片。

停水的两种 type（water_outage_warning / water_outage_restore）共用 intentId
AITIPS_Water_Suspension，靠 type 区分，别指望 intent 能分开。
"""
from scenario_notice_171 import run_notice as _run

SPEC = {
    "label": "停水预警",
    "hint": "停水提醒",
    "notice_type": "water_outage_warning",
    # 恢复卡的文案是「停水恢复通知」，含「停水」但不含下面任何一条，所以安全。
    "keywords": (
        "停水通知", "停水提醒", "停水预警", "计划停水",
        "Water Outage", "Water Suspension", "Water Supply Interruption",
        "انقطاع المياه",
    ),
    # 停水公告只有 TZ 有数据（PH / NG 都拉不到），与交通管制是不同国家。
    "fallback": ({"country": "TZ", "city": "Pwani"}, {"country": "TZ", "city": "Dar es Salaam"},
                 {"country": "KE", "city": "Nairobi"}),
    # 公告源偶尔在当天返回空列表；换探测日期重新拉取，窗口时间仍以真实日志为准。
    "day_offsets": (0, -56, -30, -7, 1),
}


def run(dev=None, emit=None, *, country="TZ", county="", city="Pwani",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, spec=SPEC, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
