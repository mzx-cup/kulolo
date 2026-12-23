"""17.1 停电恢复卡片（DemoHost 地区 Mock + Notice 真实拉取）。

与老的 scenario_power_restore 不是一条路：那条靠 KPLC 接口 + root 改机型，只能在有
root 的老机器上跑。这条走 17.1 的公告链路，LK7k 这种无 root 设备也能跑。

停电的两个 type：power_outage_warning（规则 64379，见 scenario_power_outage_171）
与恢复（规则 64381 / AITIPS_Power_outage_restoration）。恢复卡的 type 字符串在
不同固件上可能是 power_outage_restore / power_outage_restoration，骨架的
_NOTICE 正则按整串匹配，所以这里在 pull 之前先跑一次「探 type」不划算 —— 直接
用 RESTORE_TYPES 两个都收（_pick_windows 支持传 tuple）。
"""
from app.scenarios.scenario_notice_171 import run_notice as _run

SPEC = {
    "label": "停电恢复",
    "hint": "停电恢复",
    "notice_type": ("power_outage_restore", "power_outage_restoration"),
    # 老卡的关键词照抄，去掉最泛的「恢复时间」（它也会命中交通/停水恢复卡）。
    # 实测 LK7k 上这张卡的标题是「停电恢复通知」、正文「电力供应已恢复正常」，
    # 老卡那套「电力恢复 / 供电已恢复」一个都不在里面（「电力供应已恢复」≠
    # 「电力恢复」），所以把实测文案放最前面，老词留作其它固件的兜底。
    "keywords": (
        "停电恢复", "电力供应已恢复", "电力供应恢复正常", "电力供应已恢复正常",
        "电力恢复", "供电已恢复", "电力已恢复", "恢复供电",
        "Power Restoration", "Power supply has been restored", "Power Restored", "Power Restore",
        "استعادة الكهرباء",
    ),
    # 停电子类是 PH 有数据（与 171 停电预警一致）。
    "fallback": ({"country": "PH", "city": "Nagcarlan"}, {"country": "PH", "city": "Rizal"}),
    "day_offsets": (0,),
}


def run(dev=None, emit=None, *, country="PH", county="", city="San Pablo City",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, spec=SPEC, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
