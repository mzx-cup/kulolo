"""17.1 交通管制预警卡片。

链路与停水/停电公告完全一致（见 scenario_notice_171 顶部说明），这里只给出这张卡
自己的参数：日志里的 type、认卡关键词、Mock 地区兜底和探测日期顺序。

实测（LK7k · 测试环境 · PH）：traffic_warning 的 showTime→dismissTime 只有 1 小时
（例如 12:00→13:00），startTime 是管制开始的 14:00 —— 也就是「管制还没开始就先提醒」，
所以亮屏时间必须落在 show 与 dismiss 之间，不能按 startTime 走。
"""
from app.scenarios.scenario_notice_171 import run_notice as _run

SPEC = {
    "label": "交通管制预警",
    "hint": "交通管制",
    "notice_type": "traffic_warning",
    # 顺序即优先级：先试「交通管制」这种卡片主标题，再退到更泛的绕行文案。
    # 不要写裸的「交通」——交通恢复卡也有这两个字，会误认。
    "keywords": (
        "交通管制", "道路封闭", "绕行",
        "Traffic Control", "Please plan a detour", "Road Closure", "Traffic Advisory",
        "تحكم المرور",
    ),
    # 实测（LK7K · 测试环境 · 2026-12-14）：交通公告只有 NG 有数据——Lagos、Ibadan
    # 能拉到；Abuja、Onitsha、Port Harcourt、Kano、Kaduna 拉不到；KE 也没有（PH 一条都
    # 拉不到）。有数据的排前面，其余留作换城市的备选：某个城市没有公告时骨架会
    # 自动换下一个城市重试。这正是用户说的「停水停电交通管制的国家码、city 不一致」。
    "fallback": ({"country": "NG", "city": "Lagos"}, {"country": "NG", "city": "Ibadan"},
                 {"country": "NG", "city": "Abuja"}, {"country": "NG", "city": "Onitsha"},
                 {"country": "NG", "city": "Port Harcourt"}, {"country": "NG", "city": "Kano"},
                 {"country": "NG", "city": "Kaduna"}, {"country": "KE", "city": "Nairobi"}),
    # 公告数据是按天生成的，只要当天那份；换日期没用，别浪费时间。
    "day_offsets": (0,),
}


def run(dev=None, emit=None, *, country="NG", county="", city="Lagos",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, spec=SPEC, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
