"""17.1 停水恢复卡片。

用户实拍（LK7k）：卡片标题「停水恢复通知」，副标题「今天 22:00」，正文
「供水已恢复正常」。实测窗口 20:00→21:00（1 小时），startTime 是停水开始 14:00，
endTime 是计划恢复 22:00 —— 所以亮屏时间取 show/dismiss 中间，而不是 endTime。
"""
from scenario_notice_171 import run_notice as _run

SPEC = {
    "label": "停水恢复",
    "hint": "停水恢复",
    "notice_type": "water_outage_restore",
    "keywords": (
        "停水恢复", "供水已恢复", "供水恢复正常",
        "Water Restored", "Water Supply Restored", "Water Restore",
        "استعادة المياه",
    ),
    "fallback": ({"country": "TZ", "city": "Pwani"}, {"country": "TZ", "city": "Dar es Salaam"},
                 {"country": "KE", "city": "Nairobi"}),
    "day_offsets": (0, -56, -30, -7, 1),
}


def run(dev=None, emit=None, *, country="TZ", county="", city="Pwani",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, spec=SPEC, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
