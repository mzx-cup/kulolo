"""设备能力矩阵：场景前置条件的唯一真相源。

后端按场景 id 生成声明式 requirements，随 /api/scenarios 下发；前端只负责
读取 /api/status 的实时 caps 并通用求值，不再维护一组硬编码的场景 id 集合。

每条 requirement：
    capability   设备能力键（前端映射到 caps 字段）
    require      判定语义：must_be_true / must_not_be_true / must_not_be_false
                 （读不到/None 时 only 后两者放行，保持旧门禁“未知不误拦”）
    label        按钮/目录短文案
    reason       完整原因模板；{占位符} 由前端根据当前设备信息填充
    when         可选参数条件：{"param": "mode", "equals": "real"}

新增能力要求时只改本模块；tests/test_capabilities.py 锁定每个场景的期望。
"""
from __future__ import annotations

from dataclasses import dataclass

# 仅这些场景走 17.1 卡片链路或 17.1 专属通知/短信链路。
NOTICE_171_IDS = frozenset({
    "traffic_warning_171", "traffic_restore_171", "power_outage_restore_171",
    "water_outage_warning_171", "water_outage_restore_171",
})
SIM_171_IDS = frozenset({"unsent_sms_171", "theme_recommend_171"})
POWER_OUTAGE_WARNING_171_PREFIX = "power_outage_warning_171"

# 这些场景在 mode=real 时需要 root 才能向 TceService 注入状态。
ROOT_REAL_MODE_IDS = frozenset({
    "power_outage_warning", "power_outage_saving", "power_outage_restore",
})
# 火车、航班及其附属卡片任何时候都需要 root；具体包含 train_/flight_ 前缀。
TRIP_ROOT_EXTRA_IDS = frozenset({"airport_security", "baggage_carousel", "transfer_ride"})

# 节日祝福依赖中国 OOBE；圣诞/圣诞夜走国际节日期，不依赖。
CN_REQUIRED_PREFIX = "festival_"
CN_EXEMPT_IDS = frozenset({"festival_shengdan", "festival_shengdanye"})

# 纪念日策划案在 NOTE 系列上实测不出卡；孟加拉礼拜模式依赖 OOBE 国家。
NON_NOTE_REQUIRED_IDS = frozenset({"anniversary"})
BD_REQUIRED_IDS = frozenset({"worship_mode"})

# 当前没有必须 FANS 版的场景（详见历史调查：火车/航班主路走直投）。
# 能力键 fans_rom 与前端求值仍保留；将来真有需求时在这里登记即可。
FANS_REQUIRED_IDS: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class CapabilityRequirement:
    capability: str
    require: str
    label: str
    reason: str
    when: tuple[tuple[str, str], ...] = ()

    def to_json(self) -> dict:
        out: dict = {
            "capability": self.capability,
            "require": self.require,
            "label": self.label,
            "reason": self.reason,
        }
        if self.when:
            (key, value), = self.when
            out["when"] = {"param": key, "equals": value}
        return out


def requires_171(scenario_id: str) -> bool:
    """是否属于 17.1 专属卡片/通知/短信链路。"""
    return (
        scenario_id.startswith(POWER_OUTAGE_WARNING_171_PREFIX)
        or scenario_id in NOTICE_171_IDS
        or scenario_id in SIM_171_IDS
    )


def trip_requires_root(scenario_id: str) -> bool:
    return scenario_id.startswith(("train_", "flight_")) or scenario_id in TRIP_ROOT_EXTRA_IDS


def requires_cn_oobe(scenario_id: str) -> bool:
    return scenario_id.startswith(CN_REQUIRED_PREFIX) and scenario_id not in CN_EXEMPT_IDS


def requirements_for(scenario_id: str) -> list[dict]:
    """返回某个场景在 /api/scenarios 中应下发的 requirements（按检查优先级）。"""
    reqs: list[CapabilityRequirement] = []

    if requires_171(scenario_id):
        reqs.append(CapabilityRequirement(
            "tranos_17_1", "must_be_true", "仅支持 17.1",
            "此卡仅支持 17.1；当前系统版本 {tranos_version}。",
        ))
    if scenario_id in SIM_171_IDS:
        reqs.append(CapabilityRequirement(
            "sim_present", "must_be_true", "请插入 SIM 卡",
            "未检测到 SIM 卡，请插卡后重试。",
        ))
    if trip_requires_root(scenario_id):
        reqs.append(CapabilityRequirement(
            "root", "must_not_be_false", "需要 root 手机",
            "设备未 root：火车、航班及其附属卡片需要 root 手机，请连接已开启 adb root 的测试设备。",
        ))
    if scenario_id in BD_REQUIRED_IDS:
        reqs.append(CapabilityRequirement(
            "oobe_country_bd", "must_not_be_false", "需要孟加拉国家",
            "OOBE 未选择孟加拉：开启礼拜模式卡片由规则 10098 控制，"
            "ability 29 要求设备国家含 BD（孟加拉）才会出卡{country_suffix}。"
            "请先恢复出厂并在 OOBE 里把国家选成孟加拉。",
        ))
    if scenario_id in NON_NOTE_REQUIRED_IDS:
        reqs.append(CapabilityRequirement(
            "is_note_series", "must_not_be_true", "NOTE 系列不支持",
            "NOTE 系列手机不支持：纪念日策划案卡片在这类机型上不出卡{note_suffix}。"
            "换一台非 NOTE 系列设备即可正常触发。",
        ))
    if scenario_id in ROOT_REAL_MODE_IDS:
        reqs.append(CapabilityRequirement(
            "root", "must_not_be_false", "真实触发需要 root",
            "设备未 root：停电建议卡片默认走真实链路，需要向 TceService 注入常住区"
            "（START_TCE_SERVICE 受 signature|privileged 保护，普通 shell 会被拒）。"
            "换 userdebug/eng 版机型 / 先执行 adb root；"
            "只验证卡片渲染时可把「触发方式」临时改成「直投」。",
            when=(("mode", "real"),),
        ))
    if requires_cn_oobe(scenario_id):
        reqs.append(CapabilityRequirement(
            "oobe_country_cn", "must_not_be_false", "OOBE 未选择中国",
            "OOBE 未选择中国：节日祝福卡片需要设备国家为中国才能触发{country_suffix}。"
            "请先在手机 OOBE 里把国家调整到中国。",
        ))
    if scenario_id in FANS_REQUIRED_IDS:
        reqs.append(CapabilityRequirement(
            "fans_rom", "must_not_be_false", "需要 FANS 版",
            "非 FANS 版（粉丝版/周版本）：这张出行卡走国内管线 TrainChinaUtils/FlightManager，"
            "总开关是 persist.sys.fans.support=1，当前设备不是 FANS 版{prop_suffix}，"
            "这条线整条不执行、卡片出不来。请刷 userfan 粉丝版/周版本后再跑。",
        ))
    return [r.to_json() for r in reqs]
