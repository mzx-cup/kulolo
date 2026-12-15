/** 每台设备「上次停留在哪张卡片上」的记账。
 *
 *  为什么要按串号分开记：多机并发时主界面一次只看一台。设备 A 在跑重要日、
 *  设备 B 在跑停电建议 —— 切到 B 时当然要看 B 正在触发的那张卡；可看完 B
 *  再切回 A，A 要是已经跑完了，就该回到「我离开 A 之前停在的那张卡」，
 *  而不是停在 B 的卡上（全局只有一个 `ui.lastScenario`，谁最后选就记谁，
 *  切回 A 时就会看到停电建议）。
 *
 *  存在 localStorage 里：刷新页面后这个对应关系还在，不用重新点一遍。
 *  串号是设备唯一标识，换机器不会串。 */

import { STORAGE_KEYS, readJSON, writeJSON } from "./storage";

type Memory = Record<string, string>;

let cache: Memory | null = null;

function load(): Memory {
  if (cache) return cache;
  const raw = readJSON<unknown>(STORAGE_KEYS.viewMemory, {});
  cache = raw && typeof raw === "object" && !Array.isArray(raw) ? (raw as Memory) : {};
  return cache;
}

/** 记下「这台设备现在停在哪个场景上」。传空串号直接忽略（还没连设备时）。 */
export function rememberScenario(serial: string | null | undefined, id: string | null | undefined): void {
  if (!serial || !id) return;
  const mem = load();
  if (mem[serial] === id) return;
  mem[serial] = id;
  writeJSON(STORAGE_KEYS.viewMemory, mem);
}

/** 这台设备上次停留在哪个场景上；没记录返回 null（调用方保持现状别乱跳）。 */
export function recallScenario(serial: string | null | undefined): string | null {
  if (!serial) return null;
  return load()[serial] ?? null;
}
