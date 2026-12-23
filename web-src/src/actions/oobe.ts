import { state } from "@/stores/core";
import type { DeviceCaps, Scenario } from "@/types/api";

/** 设备前置条件门禁：某些卡片要求设备满足特定条件，不满足时「一键运行」置灰。
 *
 *  目前五条：
 *    * **OOBE 国家=中国** —— 节日祝福卡片（festival_*）；
 *    * **设备已 root** —— 停电建议三张卡，**且只在把「触发方式」选成
 *      「只走真实链路」时才判**（默认档是直投，不需要 root，见下）；
 *    * **非 NOTE 系列** —— 纪念日策划案；
 *    * **OOBE 国家=孟加拉** —— 开启礼拜模式；
 *    * **FANS 版** —— 目前为空集（见下面 FANS_REQUIRED_IDS 的注释）。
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

/** 例外：圣诞 / 圣诞夜**不依赖**中国 OOBE。
 *
 *  后端 scenario_festival.py:61 的 `NO_OOBE_FESTIVALS = {"shengdan","shengdanye"}`
 *  就是给这两张开的：它们走的是国际节的日期，非中国国家也评。run() 里
 *  `needs_oobe = any(f["id"] not in NO_OOBE_FESTIVALS ...)` 为假时直接
 *  记一句「圣诞节/圣诞夜不依赖中国 OOBE，跳过国家检查」就继续跑。
 *  以前前端只按 `festival_` 前缀一刀切，把这两张也一起置灰了。 */
const CN_EXEMPT_IDS = new Set(["festival_shengdan", "festival_shengdanye"]);

/** 依赖 root 的场景 id：停电建议三张卡要向 TceService 发 action，
 *  该服务受 signature|privileged 的 START_TCE_SERVICE 保护。
 *
 *  ⚠️ 这三张卡**现在默认就是真实链路（mode=real）**，所以默认档就需要 root。
 *  只有显式把「触发方式」改成「直投（仅调试渲染）」才不需要 root —— 那条路
 *  绕开规则引擎，只验证卡片渲染，不能代表链路通。
 *
 *  历史上默认档是直投，非 root 机型上「一键运行」跑出的是直投卡；用户后来的
 *  要求是「预选就是真实触发、不要自动切直投」，所以默认值改成 real，这里跟着
 *  按「当前选中的触发方式」判（realModeChosen）。 */
const ROOT_REQUIRED_IDS = new Set([
  "power_outage_warning",
  "power_outage_saving",
  "power_outage_restore",
]);

const NOTICE_171_IDS = new Set([
  "traffic_warning_171", "traffic_restore_171", "power_outage_restore_171",
  "water_outage_warning_171", "water_outage_restore_171",
]);

const SIM_171_IDS = new Set(["unsent_sms_171", "theme_recommend_171"]);

export function requires171(id: string): boolean {
  return id.startsWith("power_outage_warning_171") || NOTICE_171_IDS.has(id) || SIM_171_IDS.has(id);
}

function tripRequiresRoot(id: string): boolean {
  return id.startsWith("train_") || id.startsWith("flight_")
    || ["airport_security", "baggage_carousel", "transfer_ride"].includes(id);
}

/** 这张卡当前选中的「触发方式」是不是「只走真实链路」（需要 root 才会被拦）。
 *
 *  取值优先级：参数浮层里正在编辑的值（state.params）> 注册表里的默认值。
 *  注意 state.params 只对**当前选中的场景**有效，别的场景（比如左侧目录里
 *  逐条打「不可用」点）一律按它自己的注册默认值算，不能借用当前这台的输入。 */
function realModeChosen(sc: Scenario, params?: Record<string, string>): boolean {
  const key = "mode";
  const decl = sc.params?.find((p) => p.key === key);
  const editing = params ? params[key] : sc.id === state.selected?.id ? state.params[key] : undefined;
  return String(editing ?? decl?.value ?? "") === "real";
}

/** 依赖「非 NOTE 系列」的场景 id：纪念日策划案卡在 NOTE 系列上实测不出卡。
 *
 *  为什么改成实时检测而不是写死 `unsupported_note`：
 *  这台设备是 X6766（NOTE 系列）确实跑不出卡，但同一份代码拿到其它机型上
 *  应该能正常跑。写死会把所有机型都拦掉，所以改成按 `/api/status` 的
 *  `modelInfo.is_note` 实时判断。 */
const NON_NOTE_REQUIRED_IDS = new Set(["anniversary"]);

/** 依赖「FANS 版（粉丝版/周版本）」的场景 id。
 *
 *  ⚠️ 现在是**空的** —— 原先这里放了 train_transfer_ride 和 train_ticket_gate，
 *  逐个查证后发现两处都错，会把本来能出卡的设备误拦掉：
 *
 *    * `train_ticket_gate` 这个 id 根本不存在（后端真 id 是 `train_gate`）；
 *    * 这两张卡走的都是**直投**（TPK intent + `.debug.DebugService`），
 *      模块里没有任何 `is_fans_rom` 判定 —— 见 main.py 里它们的 desc 原文
 *      「火车真实链路被 fans 门槛挡死…但直投不受影响」，真机非 FANS 也能出卡。
 *
 *  航班同理：scenario_flight 只有在 `mode == "sms"` 时才因非 FANS 抛错，
 *  mock / auto 主路走直投，不该被拦。
 *
 *  所以集合留空，但**保留常量与下面的判断分支**：以后真遇到「必须 FANS」的卡，
 *  把 id 加回来即可，不用再改函数体。 */
const FANS_REQUIRED_IDS = new Set<string>([]);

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
  params?: Record<string, string>,
): string | null {
  if (!sc) return null;
  // 多机并发：每台设备的 country / root / modelInfo / fans 各不相同，
  // 所以判据允许从外部传进来（状态浮层按设备判断「这台能不能跑这张卡」）；
  // 不传就退回「当前正在看的这台」的单例快照，老调用点因此不用改。
  const country = caps ? caps.country : state.country;
  const modelInfo = caps ? caps.modelInfo : state.modelInfo;
  const root = caps ? caps.root : state.root;
  const fans = caps ? caps.fans : state.fans;
  if (requires171(sc.id) && modelInfo?.is_17_1 !== true) {
    return `此卡仅支持 17.1；当前系统版本 ${modelInfo?.tranos_version || "未知"}。`;
  }
  if (SIM_171_IDS.has(sc.id) && modelInfo?.has_sim !== true) {
    return "未检测到 SIM 卡，请插卡后重试。";
  }
  if (tripRequiresRoot(sc.id) && root?.is_root === false) {
    return "设备未 root：火车、航班及其附属卡片需要 root 手机，请连接已开启 adb root 的测试设备。";
  }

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

  // ── 停电建议：只有「只走真实链路」才必须 root ────────────────
  //  默认档是直投（mode=mock），不需要 root。以前这里不看 mode 就整卡拦掉，
  //  非 root 机型连直投都跑不了 —— 后端能跑、前端调不出来。
  if (ROOT_REQUIRED_IDS.has(sc.id) && realModeChosen(sc, params)) {
    const rt = root;
    if (rt && rt.is_root === false) {
      return "设备未 root：停电建议卡片默认走真实链路，需要向 TceService 注入常住区"
        + "（START_TCE_SERVICE 受 signature|privileged 保护，普通 shell 会被拒）。"
        + "换 userdebug/eng 版机型 / 先执行 adb root；"
        + "只验证卡片渲染时可把「触发方式」临时改成「直投」。";
    }
  }

  // ── 节日祝福：必须 OOBE 国家=中国（圣诞两张除外）─────────────
  if (sc.id.startsWith(CN_REQUIRED_PREFIX) && !CN_EXEMPT_IDS.has(sc.id)) {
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
  if (SIM_171_IDS.has(sc!.id) && (caps ? caps.modelInfo : state.modelInfo)?.is_17_1) return "请插入 SIM 卡";
  if (requires171(sc!.id)) return "仅支持 17.1";
  if (tripRequiresRoot(sc!.id)) return "需要 root 手机";
  if (NON_NOTE_REQUIRED_IDS.has(sc!.id)) return "NOTE 系列不支持";
  if (ROOT_REQUIRED_IDS.has(sc!.id)) return "真实触发需要 root";
  if (BD_REQUIRED_IDS.has(sc!.id)) return "需要孟加拉国家";
  if (FANS_REQUIRED_IDS.has(sc!.id)) return "需要 FANS 版";
  // 以前这里的兜底是「OOBE 未选择中国」，任何新加的集合忘了写分支都会被误标成
  // 国家问题，用户照着提示去改 OOBE 国家也不会有用。改成按 id 真正对应。
  if (sc!.id.startsWith(CN_REQUIRED_PREFIX) && !CN_EXEMPT_IDS.has(sc!.id)) {
    return "OOBE 未选择中国";
  }
  return "设备前置条件不满足";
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

