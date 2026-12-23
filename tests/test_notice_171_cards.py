"""The five 17.1 notice cards must be selectable and parse their real log windows."""
import datetime as dt
import unittest

from app.runtime import context, registry
from app.scenarios.scenario_notice_171 import MAX_REGIONS, _pick_windows


IDS = {
    "traffic_warning_171": ("NG", "Lagos"),
    "traffic_restore_171": ("NG", "Lagos"),
    "power_outage_restore_171": ("PH", "San Pablo City"),
    "water_outage_warning_171": ("TZ", "Pwani"),
    "water_outage_restore_171": ("TZ", "Pwani"),
}


class Notice171CardsTest(unittest.TestCase):
    def test_catalog_registration(self):
        api_cards = {item["id"]: item for item in context._scenarios_json()}
        for sid, (country, city) in IDS.items():
            with self.subTest(sid=sid):
                card = registry.SCENARIOS_BY_ID[sid]
                self.assertFalse(card["retryable"])
                self.assertTrue(card["card_keywords"])
                params = {p["key"]: p["value"] for p in card["params"]}
                self.assertEqual((params["country"], params["city"]), (country, city))
                self.assertTrue(callable(card["module"].run))
                self.assertIn(sid, api_cards)
                self.assertEqual(api_cards[sid]["group"], card["group"])
                self.assertEqual(context._allowed_params(card, params)["city"], city)

    def test_fallback_covers_multiple_cities(self):
        # 某国没有公告时整轮要能自动换到另一个国家/城市重试；列表不能比 MAX_REGIONS
        # 还长，否则排在后面的备选城市会被静默截掉。
        for sid, (country, city) in IDS.items():
            if not sid.startswith(("traffic_", "water_outage_")):
                continue
            with self.subTest(sid=sid):
                fallback = registry.SCENARIOS_BY_ID[sid]["module"].SPEC["fallback"]
                pairs = [(r["country"], r["city"]) for r in fallback]
                self.assertEqual(pairs[0], (country, city))
                self.assertGreaterEqual(len(pairs), 4)
                self.assertGreaterEqual(len({c for c, _ in pairs}), 2)
                self.assertLessEqual(len(pairs), MAX_REGIONS)

    def test_cross_midnight_and_power_alias(self):
        logs = "\n".join([
            "noticeItem[0] type=traffic_restore intentId=X showTime=2026-11-21 23:00 "
            "dismissTime=2026-11-22 00:00 startTime=2026-11-21 14:00 endTime=null",
            "noticeItem[1] type=power_outage_restoration intentId=Y showTime=2026-11-21 20:00 "
            "dismissTime=2026-11-21 21:00 startTime=2026-11-21 09:00 endTime=2026-11-21 19:00",
        ])
        traffic = _pick_windows(logs, "traffic_restore", dt.date(2026, 11, 21))
        power = _pick_windows(logs, ("power_outage_restore", "power_outage_restoration"),
                              dt.date(2026, 11, 21))
        self.assertEqual(len(traffic), 1)
        self.assertEqual(traffic[0][1].date(), dt.date(2026, 11, 22))
        self.assertEqual(len(power), 1)
        self.assertEqual(power[0][0].hour, 20)


if __name__ == "__main__":
    unittest.main()
