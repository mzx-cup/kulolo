"""kplc_site 解析 + scenario_power_outage._resolve_target_date 的离线单测。

不联网：官网/接口都 monkeypatch 掉，只验「解析出来的日期对不对」和
「官网读不到时会不会偷偷退回写死日期」这两件最容易出错的事。
"""
import datetime as dt
import unittest
from unittest.mock import patch

import app.domain.kplc_site as kplc_site
import app.scenarios.scenario_power_outage as spo


class FakeRunner:
    def __init__(self):
        self.steps = []
        self.oks = []
        self.logs = []

    def step(self, title):
        self.steps.append(title)

    def ok(self, detail=""):
        self.oks.append(detail)

    def log(self, msg):
        self.logs.append(msg)


def entry(region="NAIROBI REGION", area="PART OF MUTHAIGA", day=(2026, 12, 15),
         time_range="9.00 A.M. -5.00 P.M."):
    return kplc_site.Entry(region=region, county="", area=area,
                           date=dt.date(*day), time_range=time_range, start=(9, 0))


NOTICE = kplc_site.Notice(published="Dec 10, 2026 12:58 pm",
                          notice_date=dt.date(2026, 12, 10),
                          url="https://www.kplc.co.ke/storage/x.pdf")


class ParseEntriesTest(unittest.TestCase):
    LINES = [
        "NAIROBI REGION",
        "AREA: PART OF MUTHAIGA",
        "DATE: Tuesday 15.12.2026",
        "TIME: 9.00 A.M. -5.00 P.M.",
        "PARTS OF MACHAKOS COUNTY",
        "AREA: MLOLONGO",
        "DATE: Sunday 13.12.2026",
        "TIME: 8.00 A.M. -5.00 P.M.",
        "WESTERN REGION",
        "AREA: MALAKISI, BUTONGE",
        "DATE: Tuesday 15.12.2026",
        "TIME: 9.00 A.M. -5.00 P.M.",
    ]

    def test_region_area_date_time_are_bound_together(self):
        got = kplc_site.parse_entries(self.LINES)
        self.assertEqual(len(got), 3)
        self.assertEqual(got[0].region, "NAIROBI REGION")
        self.assertEqual(got[0].area, "PART OF MUTHAIGA")
        self.assertEqual(got[0].date, dt.date(2026, 12, 15))
        self.assertEqual(got[0].start, (9, 0))
        # 县行不清掉上一条的区域 —— MLOLONGO 仍属 NAIROBI REGION
        self.assertEqual(got[1].county, "PARTS OF MACHAKOS COUNTY")
        self.assertEqual(got[1].region, "NAIROBI REGION")
        self.assertEqual(got[2].region, "WESTERN REGION")

    def test_area_truncated_when_next_label_glued_on(self):
        got = kplc_site.parse_entries([
            "NAIROBI REGION",
            "AREA: PART OF MUTHAIGA DATE: Tuesday 15.12.2026",
        ])
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].area, "PART OF MUTHAIGA")
        self.assertEqual(got[0].date, dt.date(2026, 12, 15))

    def test_clean_dashes_collapses_en_dash_and_nul(self):
        self.assertEqual(kplc_site._clean_dashes("9.00 A.M. \x00\u20135.00 P.M."),
                         "9.00 A.M. -5.00 P.M.")
        self.assertEqual(kplc_site._clean_dashes("9.00 A.M. -\u20135.00 P.M."),
                         "9.00 A.M. -5.00 P.M.")


class SuggestTest(unittest.TestCase):
    def test_picks_nairobi_and_trigger_is_day_before(self):
        entries = [entry(region="WESTERN REGION"), entry()]
        sug = kplc_site.suggest(entries, NOTICE, today=dt.date(2026, 12, 14))
        self.assertEqual(sug.outage_date, dt.date(2026, 12, 15))
        self.assertEqual(sug.trigger_date, dt.date(2026, 12, 14))

    def test_outage_today_is_skipped(self):
        """停电日 == today 时触发日落到昨天，手机时间拨到过去会连带常住区证据失效。"""
        entries = [entry(day=(2026, 12, 14)), entry(day=(2026, 12, 16))]
        sug = kplc_site.suggest(entries, NOTICE, today=dt.date(2026, 12, 14))
        self.assertEqual(sug.outage_date, dt.date(2026, 12, 16))

    def test_accept_filters_device_side_mismatch(self):
        entries = [entry(day=(2026, 12, 15)), entry(day=(2026, 12, 16), area="MACHAKOS")]
        seen = []

        def accept(day):
            seen.append(day)
            return day == dt.date(2026, 12, 16)

        sug = kplc_site.suggest(entries, NOTICE, today=dt.date(2026, 12, 14), accept=accept)
        self.assertEqual(sug.outage_date, dt.date(2026, 12, 16))
        self.assertEqual(seen, [dt.date(2026, 12, 15), dt.date(2026, 12, 16)])

    def test_no_nairobi_entry_raises(self):
        with self.assertRaises(kplc_site.KplcSiteError):
            kplc_site.suggest([entry(region="WESTERN REGION")], NOTICE,
                              today=dt.date(2026, 12, 14))

    def test_all_rejected_by_accept_raises(self):
        with self.assertRaises(kplc_site.KplcSiteError):
            kplc_site.suggest([entry()], NOTICE, today=dt.date(2026, 12, 14),
                              accept=lambda day: False)


class ResolveTargetDateTest(unittest.TestCase):
    def test_site_uses_notice_and_device_api(self):
        r = FakeRunner()
        with patch.object(kplc_site, "fetch_entries",
                          return_value=([entry()], NOTICE)),              patch.object(spo.kplc_api, "fetch", return_value=[{"region": "NAIROBI REGION",
                                                               "area": "PART OF MUTHAIGA",
                                                               "county": "",
                                                               "noticeId": 58,
                                                               "outageDate": "2026-12-15T00:00:00.000+00:00",
                                                               "startTime": "2026-12-15T06:00:00.000+00:00",
                                                               "endTime": "2026-12-15T14:00:00.000+00:00"}]):
            target, info = spo._resolve_target_date(r, source="site",
                                                    year=2026, month=12, day=1,
                                                    today=dt.date(2026, 12, 14))
        self.assertEqual(target, dt.date(2026, 12, 14))
        self.assertEqual(info["kplc_outage_date"], "2026-12-15")
        self.assertEqual(info["date_source"], "site")

    def test_site_failure_never_falls_back_to_hardcoded_date(self):
        r = FakeRunner()
        with patch.object(kplc_site, "fetch_entries",
                          side_effect=kplc_site.KplcSiteError("读不到")):
            with self.assertRaises(spo.UiError) as ctx:
                spo._resolve_target_date(r, source="site", year=2026, month=12, day=1)
        self.assertIn("读 KPLC 官网失败", str(ctx.exception))

    def test_device_api_failure_skips_day_instead_of_crashing(self):
        r = FakeRunner()
        entries = [entry(day=(2026, 12, 15)), entry(day=(2026, 12, 16), area="MACHAKOS")]

        def flaky(day):
            if day == dt.date(2026, 12, 15):
                raise RuntimeError("接口抖动")
            return [{"region": "NAIROBI REGION", "area": "MACHAKOS", "county": "",
                     "noticeId": 58,
                     "outageDate": "2026-12-16T00:00:00.000+00:00",
                     "startTime": "2026-12-16T06:00:00.000+00:00",
                     "endTime": "2026-12-16T14:00:00.000+00:00"}]

        with patch.object(kplc_site, "fetch_entries", return_value=(entries, NOTICE)),              patch.object(spo.kplc_api, "fetch", side_effect=flaky):
            target, _ = spo._resolve_target_date(r, source="site",
                                                 year=2026, month=12, day=1,
                                                 today=dt.date(2026, 12, 14))
        self.assertEqual(target, dt.date(2026, 12, 15))

    def test_manual_keeps_hardcoded_date(self):
        r = FakeRunner()
        target, info = spo._resolve_target_date(r, source="manual",
                                                year=2026, month=12, day=1)
        self.assertEqual(target, dt.date(2026, 12, 1))
        self.assertEqual(info, {})

    def test_unknown_source_rejected(self):
        with self.assertRaises(spo.UiError):
            spo._resolve_target_date(FakeRunner(), source="bogus",
                                     year=2026, month=12, day=1)

    def test_bad_manual_date_rejected(self):
        with self.assertRaises(spo.UiError):
            spo._resolve_target_date(FakeRunner(), source="manual",
                                     year=2026, month=2, day=31)


if __name__ == "__main__":
    unittest.main()
