import { state } from "@/stores/core";
import type { DeviceCaps, Scenario } from "@/types/api";

/** 设备前置条件门禁：某些卡片要求设备满足特定条件，不满足时「一键运行」置灰。
 *
 *  目前两条：
 *    * **OOBE 国家=中国** —— 节日祝福卡片（festival_*）；
 *    * **设备已 root** —— 停电建议三张卡（要发 START_TCE_SERVICE 保护的 action）。
 *
 *  为什么做成「置灰」而不是跑到一半再报错
 *  ------------------------------------
 *  以前节日场景跑到一半会弹「是否已在 OOBE 里把国家调整到中国？」让人点；
 *  停电卡则是在 `_check_root()` 里抛错中止。两者都要先白等一两分钟才发现
 *  条件不满足。而这些条件后端一查就知道（`/api/status` 的 country / root），
 *  所以改成开跑前检测、按钮置灰并写明原因，用户点不动也就不会误跑。
 *
 *  判据读不到（null）时**一律放行** —— 宁可放行也别误拦。
 */

/** 依赖中国 OOBE 的场景前缀。 */
const CN_REQUIRED_PREFIX = "festival_";

/** 依赖 root 的场景 id：停电建议三张卡要向 TceService 发 action，
 *  该服务受 signature|privileged 的 START_TCE_SERVICE 保护。 */
const ROOT_REQUIRED_IDS = new Set([
  "power_outage_warning",
  "power_outage_saving",
  "power_outage_restore",
]);

/** 依赖「非 NOTE 系列」的场景 id：纪念日策划案卡在 NOTE 系列上实测不出卡。
 *
 *  为什么改成实时检测而不是写死 `unsupported_note`：
 *  这台设备是 X6766（NOTE 系列）确实跑不出卡，但同一份代码拿到其它机型上
 *  应该能正常跑。写死会把所有机型都拦掉，所以改成按 `/api/status` 的
 *  `modelInfo.is_note` 实时判断。 */
const NON_NOTE_REQUIRED_IDS = new Set(["anniversary"]);

/** 依赖「FANS 版（粉丝版/周版本）」的场景 id：出行卡里走国内管线的那几张。
 *
 *  为什么：`EventManager.shouldRunChinaTrainPipeline()` 的判据是
 *  `persist.sys.fans.support == "1"`，非 FANS ROM 上 TrainChinaUtils / FlightManager
 *  这条国内线整条不执行，卡片永远出不来。与其跑到一半才发现，不如开跑前
 *  就按 `/api/status` 的 `fans.is_fans` 实时置灰。
 *
 *  FANS 专属（非 FANS 完全不出卡）：待出行接驳 train_transfer_ride、
 *  火车检票口 train_ticket_gate、航班出行 flight_*。火车首次展示/改签走的是
 *  国际线 TrainUtils，非 FANS 也能出，所以不在此列。 */
const FANS_REQUIRED_IDS = new Set([
  "train_transfer_ride",
  "train_ticket_gate",
]);

/** 依赖「OOBE 国家=孟加拉 BD」的场景 id：开启礼拜模式卡。
 *
 *  规则 10098（AITIPS_Worship_Mode）带 `ability 29 CountryArea CONTAIN ["BD"]`，
 *  读的是 `persist.tr_oobe.country`，非孟加拉设备这条规则根本不评，卡片永不出。
 *  判据同样读不到（is_bd === null）时放行，不误拦。 */
const BD_REQUIRED_IDS = new Set(["worship_mode"]);

/** 这个场景为什么不能跑；能跑返回 null。
 *
 *  返回的是**完整说明文案**，前端直接拿来做按钮 title 和卡面小字。 */
export function oobeBlockReason(
  sc: Scenario | null | undefined,
  caps?: DeviceCaps | null,
): string | null {
  if (!sc) return null;
  // 多机并发：每台设备的 country / root / modelInfo / fans 各不相同，
  // 所以判据允许从外部传进来（状态浮层按设备判断「这台能不能跑这张卡」）；
  // 不传就退回「当前正在看的这台」的单例快照，老调用点因此不用改。
  const country = caps ? caps.country : state.country;
  const modelInfo = caps ? caps.modelInfo : state.modelInfo;
  const root = caps ? caps.root : state.root;
  const fans = caps ? caps.fans : state.fans;

  // ── 开启礼拜模式：必须 OOBE 国家=孟加拉 ──────────────────────
  if (BD_REQUIRED_IDS.has(sc.id)) {
    const cn = country;
    if (cn && cn.is_bd === false) {
      const where = cn.country ? `（当前 ${cn.country}）` : "";
      return `OOBE 未选择孟加拉：开启礼拜模式卡片由规则 10098 控制，`
        + `ability 29 要求设备国家含 BD（孟加拉）才会出卡${where}。`
        + `请先恢复出厂并在 OOBE 里把国家选成孟加拉。`;
    }
  }

  // ── 纪念日策划案：NOTE 系列不支持 ────────────────────────────
  if (NON_NOTE_REQUIRED_IDS.has(sc.id)) {
    const mi = modelInfo;
    if (mi && mi.is_note === true) {
      const which = mi.note_match ? `（${mi.note_match}）` : "";
      return `NOTE 系列手机不支持：纪念日策划案卡片在这类机型上不出卡${which}。`
        + `换一台非 NOTE 系列设备即可正常触发。`;
    }
  }

  // ── 停电建议：必须 root ──────────────────────────────────────
  if (ROOT_REQUIRED_IDS.has(sc.id)) {
    const rt = root;
    if (rt && rt.is_root === false) {
      return "设备未 root：停电建议卡片需要向 TceService 注入事件"
        + "（START_TCE_SERVICE 受 signature|privileged 保护，普通 shell 会被拒），"
        + "请换 userdebug/eng 版机型或先执行 adb root。";
    }
  }

  // ── 节日祝福：必须 OOBE 国家=中国 ────────────────────────────
  if (sc.id.startsWith(CN_REQUIRED_PREFIX)) {
    const cn = country;
    if (cn && cn.is_cn === false) {
      const where = cn.country ? `（当前 ${cn.country}）` : "";
      return `OOBE 未选择中国：节日祝福卡片需要设备国家为中国才能触发${where}。`
        + `请先在手机 OOBE 里把国家调整到中国。`;
    }
  }

  // ── 出行卡（接驳/检票口/航班）：必须 FANS 版 ──────────────────
  if (FANS_REQUIRED_IDS.has(sc.id)) {
    const fa = fans;
    if (fa && fa.is_fans === false) {
      const prop = fa.prop ? `（persist.sys.fans.support=${fa.prop}）` : "";
      return `非 FANS 版（粉丝版/周版本）：这张出行卡走国内管线 TrainChinaUtils/FlightManager，`
        + `总开关是 persist.sys.fans.support=1，当前设备不是 FANS 版${prop}，`
        + `这条线整条不执行、卡片出不来。请刷 userfan 粉丝版/周版本后再跑。`;
    }
  }

  return null;
}

/** 按钮上显示的**短文案**（完整原因放 title / toast）。 */
export function oobeBlockLabel(
  sc: Scenario | null | undefined,
  caps?: DeviceCaps | null,
): string {
  const why = oobeBlockReason(sc, caps);
  if (!why) return "";
  if (NON_NOTE_REQUIRED_IDS.has(sc!.id)) return "NOTE 系列不支持";
  if (ROOT_REQUIRED_IDS.has(sc!.id)) return "需要 root 设备";
  if (BD_REQUIRED_IDS.has(sc!.id)) return "需要孟加拉国家";
  return FANS_REQUIRED_IDS.has(sc!.id) ? "需要 FANS 版" : "OOBE 未选择中国";
}

/** 设备整体是否处于「节日卡片不可用」状态（用于顶栏提示）。 */
export function countryBlocksFestivals(): boolean {
  return state.country?.is_cn === false;
}

/** 国家检测结果的简短文案，给顶栏/提示用。 */
export function countryLabel(): string {
  const cn = state.country;
  if (!cn || !cn.country) return "国家未知";
  if (cn.is_cn === true) return "中国";
  if (cn.is_cn === false) return `非中国 · ${cn.country}`;
  return cn.country;
}

/** root 检测结果的简短文案，给顶栏/提示用。 */
export function rootLabel(): string {
  const rt = state.root;
  if (!rt || rt.is_root === null) return "未知";
  return rt.is_root ? "已 root" : "未 root";
}

