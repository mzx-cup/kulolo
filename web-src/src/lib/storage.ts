/** localStorage 的薄封装：所有读写都可能抛（隐私模式 / 配额），
 *  出错时一律静默降级，绝不让界面因为存不了东西而崩。 */

export const STORAGE_KEYS = {
  theme: "ui.theme",
  shotGap: "shotGapSec",
  last: "ui.lastScenario",
  recent: "ui.recent",
  /* 分组折叠记录。末尾的 .v2 是一次有意的「重置」：
     以前首访默认全部收起，程序会把 10 个分组名都写进来 —— 那串值和
     「用户自己把所有分组都收起来」在数据上分不开。现在默认改成全部展开，
     换个 key 让老的那份默认值自动失效，用户的真实选择照常记在新 key 里，
     不需要靠猜。 */
  collapsed: "ui.collapsedGroups.v2",
  favorites: "ui.favorites",
  taskSequence: "ui.taskSequence.v1",
  dockPage: "ui.dockPage",
  dockPosition: "ui.dockPosition.v1",
  pointerLight: "ui.pointerLight",
  quietMotion: "ui.quietMotion",
  dismissObs: "ui.dismissObs",
  /** 本机运行历史，只保留轻量统计字段；卡片数据页据此生成真实图表 */
  runHistory: "ui.runHistory.v1",
  /** 新手引导是否已经看过（"1" = 别自动弹了；手动点帮助仍会打开） */
  onboarding: "ui.onboarding",
  /** 串号 → 这台设备上次停留在哪个场景上。多机切台时用它回到原位，
   *  见 lib/viewMemory.ts。 */
  viewMemory: "ui.viewMemory.v1",
  /** 底部「执行序列 + 运行日志」控制台抽屉的档位：inline / folded / half / full */
  consoleMode: "ui.consoleMode.v1",
  /** "0" = 用户点过「停靠页面」，运行开始/结束时不再自动接管抽屉档位 */
  consoleAuto: "ui.consoleAuto.v1",
} as const;

export function readJSON<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function writeJSON(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* 隐私模式下无法写入，忽略 */
  }
}

export function writeText(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* 同上 */
  }
}

export function readText(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
