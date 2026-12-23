"""17.1 停水预警卡片。

停水的两种 type（water_outage_warning / water_outage_restore）共用 intentId
AITIPS_Water_Suspension，靠 type 区分，别指望 intent 能分开。
"""
from app.scenarios.scenario_notice_171 import run_notice as _run

SPEC = {
    "label": "停水预警",
    "hint": "停水提醒",
    "notice_type": "water_outage_warning",
    # 恢复卡的文案是「停水恢复通知」，含「停水」但不含下面任何一条，所以安全。
    "keywords": (
        "停水通知", "停水提醒", "停水预警", "计划停水",
        "Water Outage Alert", "Water Outage", "Water Suspension", "Water Supply Interruption",
        "انقطاع المياه",
    ),
    # 实测（LK7K · 测试环境 · 2026-12-14）：TZ 的 Pwani、Dar es Salaam 能拉到停水
    # 公告；KE（Eldoret、Nairobi、Mombasa）与 TZ 的 Arusha、Mwanza、Mbeya、Dodoma
    # 拉不到（Mombasa 只有别类公告）。有数据的排前面，其余留作换城市的备选。
    # 某个城市没有公告时骨架会自动换下一个城市重试。
    "fallback": ({"country": "TZ", "city": "Pwani"}, {"country": "TZ", "city": "Dar es Salaam"},
                 {"country": "TZ", "city": "Dodoma"}, {"country": "TZ", "city": "Arusha"},
                 {"country": "TZ", "city": "Mwanza"}, {"country": "TZ", "city": "Mbeya"},
                 {"country": "KE", "city": "Eldoret"}, {"country": "KE", "city": "Nairobi"},
                 {"country": "KE", "city": "Mombasa"}),
    # 公告源偶尔在当天返回空列表；换探测日期重新拉取，窗口时间仍以真实日志为准。
    "day_offsets": (0, -56, -30, -7, 1),
}


def run(dev=None, emit=None, *, country="TZ", county="", city="Pwani",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, spec=SPEC, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
