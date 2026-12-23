"""设备能力矩阵的契约测试。

矩阵是前端门禁的唯一真相源：新增/修改场景前置条件时，既要更新声明，也要同步
这里期望的 requirements；不允许把场景 id 集合重新散落回前端或业务模块。
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from app.devices import capabilities
from app.runtime import registry
from app.runtime.context import _scenarios_json


def _by_id(items):
    return {item["id"]: item for item in items}


def _req(capability, require, label, reason, **when):
    out = {"capability": capability, "require": require, "label": label, "reason": reason}
    if when:
        out["when"] = when
    return out


class CapabilityMatrixTests(unittest.TestCase):
    def test_classification_lists_and_prefixes_match_published_catalog(self):
        ids = [s["id"] for s in registry.SCENARIOS]
        self.assertEqual(len(ids), 72)
        self.assertEqual(set(ids), set(registry.SCENARIOS_BY_ID))

        expected_171 = {
            "power_outage_warning_171", "power_outage_warning_171_24",
            "traffic_warning_171", "traffic_restore_171",
            "power_outage_restore_171", "water_outage_warning_171",
            "water_outage_restore_171", "unsent_sms_171", "theme_recommend_171",
        }
        self.assertEqual({sid for sid in ids if capabilities.requires_171(sid)}, expected_171)

        expected_trip_root = {sid for sid in ids if sid.startswith(("train_", "flight_"))} | {
            "airport_security", "baggage_carousel", "transfer_ride",
        }
        self.assertEqual({sid for sid in ids if capabilities.trip_requires_root(sid)}, expected_trip_root)
        self.assertIn("train_gate", expected_trip_root)
        self.assertNotIn("courier_parcel", expected_trip_root)

        expected_cn = {sid for sid in ids if sid.startswith("festival_")} - {
            "festival_shengdan", "festival_shengdanye",
        }
        self.assertEqual({sid for sid in ids if capabilities.requires_cn_oobe(sid)}, expected_cn)

    def test_only_known_scenarios_are_gated_and_sim_cards_have_two_requirements(self):
        gated = {s["id"]: capabilities.requirements_for(s["id"]) for s in registry.SCENARIOS}
        gated = {sid: reqs for sid, reqs in gated.items() if reqs}
        expected_ids = {
            "anniversary", "festival_xinnian", "festival_duanwu", "festival_zhongqiu",
            "festival_guoqing", "festival_dongzhi", "festival_chunjie",
            "unsent_sms_171", "theme_recommend_171",
            "flight_reminder", "airport_security", "baggage_carousel", "transfer_ride",
            "train_first_show", "train_change", "train_transfer_ride",
            "train_gate_change", "train_gate",
            "power_outage_warning", "power_outage_saving", "power_outage_restore",
            "power_outage_warning_171", "power_outage_warning_171_24",
            "power_outage_restore_171", "traffic_warning_171", "traffic_restore_171",
            "water_outage_warning_171", "water_outage_restore_171", "worship_mode",
        }
        self.assertEqual(set(gated), expected_ids)
        self.assertEqual(len(gated), 29)
        self.assertEqual([r["capability"] for r in gated["unsent_sms_171"]], ["tranos_17_1", "sim_present"])
        self.assertEqual([r["capability"] for r in gated["theme_recommend_171"]], ["tranos_17_1", "sim_present"])
        self.assertEqual([r["capability"] for r in gated["power_outage_warning_171_24"]], ["tranos_17_1"])
        for sid, reqs in gated.items():
            self.assertTrue(reqs, sid)
            for req in reqs:
                self.assertEqual(list(req)[:4], ["capability", "require", "label", "reason"])
                self.assertIn(req["require"], {"must_be_true", "must_not_be_true", "must_not_be_false"})
                self.assertTrue(req["label"])
                self.assertTrue(req["reason"])

    def test_representative_requirements_lock_semantics_labels_and_text(self):
        req = capabilities.requirements_for
        self.assertEqual(req("worship_mode"), [_req(
            "oobe_country_bd", "must_not_be_false", "需要孟加拉国家",
            "OOBE 未选择孟加拉：开启礼拜模式卡片由规则 10098 控制，"
            "ability 29 要求设备国家含 BD（孟加拉）才会出卡{country_suffix}。"
            "请先恢复出厂并在 OOBE 里把国家选成孟加拉。",
        )])
        self.assertEqual(req("anniversary"), [_req(
            "is_note_series", "must_not_be_true", "NOTE 系列不支持",
            "NOTE 系列手机不支持：纪念日策划案卡片在这类机型上不出卡{note_suffix}。"
            "换一台非 NOTE 系列设备即可正常触发。",
        )])
        self.assertEqual(req("festival_xinnian"), [_req(
            "oobe_country_cn", "must_not_be_false", "OOBE 未选择中国",
            "OOBE 未选择中国：节日祝福卡片需要设备国家为中国才能触发{country_suffix}。"
            "请先在手机 OOBE 里把国家调整到中国。",
        )])
        self.assertEqual(req("flight_reminder"), [_req(
            "root", "must_not_be_false", "需要 root 手机",
            "设备未 root：火车、航班及其附属卡片需要 root 手机，请连接已开启 adb root 的测试设备。",
        )])
        self.assertEqual(req("unsent_sms_171"), [
            _req("tranos_17_1", "must_be_true", "仅支持 17.1",
                 "此卡仅支持 17.1；当前系统版本 {tranos_version}。"),
            _req("sim_present", "must_be_true", "请插入 SIM 卡",
                 "未检测到 SIM 卡，请插卡后重试。"),
        ])
        self.assertEqual(req("power_outage_saving"), [_req(
            "root", "must_not_be_false", "真实触发需要 root",
            "设备未 root：停电建议卡片默认走真实链路，需要向 TceService 注入常住区"
            "（START_TCE_SERVICE 受 signature|privileged 保护，普通 shell 会被拒）。"
            "换 userdebug/eng 版机型 / 先执行 adb root；"
            "只验证卡片渲染时可把「触发方式」临时改成「直投」。",
            param="mode", equals="real",
        )])
        # 同一张卡的直投模式不触发 root；由前端 when 条件跳过。
        self.assertEqual(req("power_outage_saving")[0]["when"], {"param": "mode", "equals": "real"})

    def test_ungated_and_exempt_scenarios_stay_open(self):
        for sid in ("festival_shengdan", "festival_shengdanye",
                    "birthday", "courier_parcel", "smart_traffic", "unknown_scenario"):
            self.assertEqual(capabilities.requirements_for(sid), [], sid)
        for sid in ("power_outage_warning_171", "power_outage_warning_171_24",
                    "traffic_warning_171", "unsent_sms_171"):
            self.assertTrue(capabilities.requires_171(sid), sid)

    def test_fans_requirement_branch_exists_but_no_scenario_requires_it_yet(self):
        self.assertEqual(capabilities.FANS_REQUIRED_IDS, frozenset())
        # 解析后的目录不应因为历史错误集合把直投火车卡/航班卡拦掉。
        for sid in ("train_transfer_ride", "train_gate_change", "flight_reminder"):
            caps = [r["capability"] for r in capabilities.requirements_for(sid)]
            self.assertNotIn("fans_rom", caps, sid)

    def test_requirements_are_derived_for_api_without_mutating_catalog_snapshot(self):
        published = _by_id(_scenarios_json())
        self.assertEqual(len(published), 72)
        for scenario in registry.SCENARIOS:
            sid = scenario["id"]
            self.assertNotIn("requirements", scenario, sid)
            self.assertEqual(published[sid]["requirements"], capabilities.requirements_for(sid), sid)
        self.assertEqual(published["worship_mode"]["requirements"][0]["capability"], "oobe_country_bd")
        self.assertEqual(len(published["unsent_sms_171"]["requirements"]), 2)

    def test_capabilities_module_stays_pure_stdlib(self):
        path = Path(capabilities.__file__)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module)
        self.assertTrue(all(name in {"__future__", "dataclasses"} for name in imports), imports)


if __name__ == "__main__":
    unittest.main()
