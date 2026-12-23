"""17.1 停电预警 24 小时入口，与 72 小时入口共用真实链路。"""
from __future__ import annotations

from app.scenarios.scenario_power_outage_171 import run as _run


def run(dev=None, emit=None, *, country="PH", county="", city="Rizal",
        area="", wait_sec=35, control=None, confirm_fn=None, ask_fn=None):
    return _run(dev, emit, country=country, county=county, city=city,
                area=area, wait_sec=wait_sec, lead_hours=24, control=control,
                confirm_fn=confirm_fn, ask_fn=ask_fn)
