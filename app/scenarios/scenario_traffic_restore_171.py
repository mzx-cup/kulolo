"""17.1 交通恢复卡片。

与交通管制预警同一个 intentId（AITIPS_Traffic_Control），只差 type=traffic_restore。
实测 showTime→dismissTime 经常跨天（23:00 → 次日 00:00），骨架里是按完整日期解析的。
"""
from app.scenarios.scenario_notice_171 import run_notice as _run

SPEC = {
    "label": "交通恢复",
    "hint": "交通恢复",
    "notice_type": "traffic_restore",
    # 「交通恢复」放最前，其次英文与阿语；裸「交通」会误认管制卡，绝不能用。
    "keywords": (
        "交通恢复", "道路通行已恢复", "通行恢复正常",
        "Traffic Restored", "Traffic has returned to normal", "Traffic Restore", "Road Reopened",
        "استعادة المرور",
    ),
    # 实测（LK7K · 测试环境 · 2026-12-14）：交通公告只有 NG 有数据——Lagos、Ibadan
    # 能拉到；Abuja、Onitsha、Port Harcourt、Kano、Kaduna 拉不到；KE 也没有。
    # 有数据的排前面，某个城市没有公告时骨架会自动换下一个城市重试。
    "fallback": ({"country": "NG", "city": "Lagos"}, {"country": "NG", "city": "Ibadan"},
                 {"country": "NG", "city": "Abuja"}, {"country": "NG", "city": "Onitsha"},
                 {"country": "NG", "city": "Port Harcourt"}, {"country": "NG", "city": "Kano"},
                 {"country": "NG", "city": "Kaduna"}, {"country": "KE", "city": "Nairobi"}),
    "day_offsets": (0,),
}


def run(dev=None, emit=None, *, country="NG", county="", city="Lagos",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, spec=SPEC, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
