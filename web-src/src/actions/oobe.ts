import { state } from "@/stores/core";
import type { CapabilityRequirement, DeviceCaps, Scenario } from "@/types/api";
import {
  firstBlockedRequirement,
  formatRequirementReason,
  type RequirementParamReader,
} from "@/lib/capabilityPolicy";

/** 设备前置条件门禁：某些卡片要求设备满足特定条件，不满足时「一键运行」置灰。
 *
 *  场景要求由后端 app/devices/capabilities.py 生成，随 /api/scenarios 下发的
 *  `requirements` 是唯一真相源；本文件只把 /api/status 的实时能力交给求值器，
 *  不再维护任何按场景 id/前缀硬编码的前端集合。新增前置条件只改后端矩阵。
 *
 *  为什么做成「置灰」而不是跑到一半再报错
 *  ------------------------------------
 *  以前节日场景跑到一半会弹「是否已在 OOBE 里把国家调整到中国？」让人点；
 *  停电卡则是在 `_check_root()` 里抛错中止。两者都要先白等一两分钟才发现
 *  条件不满足。而这些条件后端一查就知道（/api/status 的 country / root），
 *  所以改成开跑前检测、按钮置灰并写明原因，用户点不动也就不会误跑。
 *
 *  判据读不到（null/undefined）时按 require 语义处理：must_be_true 视为不满足，
 *  must_not_be_* 放行 —— 宁可放行也别误拦未知状态。
 */

/** 当前场景可用参数的读取器。
 *
 *  取值优先级：调用方显式传入的参数（组合任务正在编辑的值）> 当前选中场景的
 *  state.params > 场景声明里的默认值。state.params 只对当前选中的场景有效，
 *  目录里其它场景一律按自己的默认值算，不能借用当前场景的输入。 */
function paramReader(sc: Scenario, params?: Record<string, string>): RequirementParamReader {
  return (key) => {
    const decl = sc.params?.find((p) => p.key === key);
    const editing = params ? params[key] : sc.id === state.selected?.id ? state.params[key] : undefined;
    return editing ?? decl?.value;
  };
}

function effectiveCaps(caps?: DeviceCaps | null): DeviceCaps {
  return caps ?? {
    country: state.country ?? undefined,
    modelInfo: state.modelInfo ?? undefined,
    root: state.root ?? undefined,
    fans: state.fans ?? undefined,
  };
}

function blockedRequirement(
  sc: Scenario | null | undefined,
  caps?: DeviceCaps | null,
  params?: Record<string, string>,
): CapabilityRequirement | null {
  if (!sc) return null;
  return firstBlockedRequirement(sc.requirements, effectiveCaps(caps), paramReader(sc, params));
}

/** 这个场景为什么不能跑；能跑返回 null。返回完整说明文案（按钮 title/卡面小字）。 */
export function oobeBlockReason(
  sc: Scenario | null | undefined,
  caps?: DeviceCaps | null,
  params?: Record<string, string>,
): string | null {
  const req = blockedRequirement(sc, caps, params);
  return req ? formatRequirementReason(req, effectiveCaps(caps)) : null;
}

/** 按钮上显示的短文案（完整原因放 title / toast）。 */
export function oobeBlockLabel(
  sc: Scenario | null | undefined,
  caps?: DeviceCaps | null,
): string {
  return blockedRequirement(sc, caps)?.label ?? "";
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
