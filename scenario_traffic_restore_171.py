"""17.1 交通恢复卡片。

与交通管制预警同一个 intentId（AITIPS_Traffic_Control），只差 type=traffic_restore。
实测 showTime→dismissTime 经常跨天（23:00 → 次日 00:00），骨架里是按完整日期解析的。
"""
from scenario_notice_171 import run_notice as _run

SPEC = {
    "label": "交通恢复",
    "hint": "交通恢复",
    "notice_type": "traffic_restore",
    # 「交通恢复」放最前，其次英文与阿语；裸「交通」会误认管制卡，绝不能用。
    "keywords": (
        "交通恢复", "道路通行已恢复", "通行恢复正常",
        "Traffic Restored", "Traffic Restore", "Road Reopened",
        "استعادة المرور",
    ),
    "fallback": ({"country": "NG", "city": "Lagos"}, {"country": "NG", "city": "Abuja"},
                 {"country": "KE", "city": "Nairobi"}),
    "day_offsets": (0,),
}


def run(dev=None, emit=None, *, country="NG", county="", city="Lagos",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, spec=SPEC, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
