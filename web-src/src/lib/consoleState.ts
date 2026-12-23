import { reactive } from "vue";
import { STORAGE_KEYS, readText, writeText } from "@/lib/storage";

/** 底部「执行序列 + 运行日志」控制台抽屉的档位。
 *
 *  inline = 停靠页面（原来的样子：跟在「最近使用」下面，滚到才能看）
 *  folded = 收进底部 Dock
 *  half   = 半开（约 250px）
 *  full   = 全开（最多占视口 46%）
 *
 *  为什么默认不再是 inline：运行期最需要的三样（卡片 / 设备 / 步骤+日志）
 *  原来排在一条竖线上，想看日志必须往下滑，而能滚页的只剩页面边缝。
 *  现在步骤+日志钉在视口底部，页面随便滚它都在。 */
export type ConsoleMode = "inline" | "folded" | "half" | "full";

const MODES: ConsoleMode[] = ["inline", "folded", "half", "full"];

export const consoleState = reactive({
  mode: "folded" as ConsoleMode,
  /** 用户点过「停靠页面」后就不再自动接管（见 autoConsole） */
  auto: true,
});

/** 读回上次选的档位。没存过就是 folded（底栏控制台入口）。 */
export function loadConsole(): void {
  const m = readText(STORAGE_KEYS.consoleMode);
  if (m && (MODES as string[]).includes(m)) consoleState.mode = m as ConsoleMode;
  consoleState.auto = readText(STORAGE_KEYS.consoleAuto) !== "0";
}

/** 用户手动选档位。只有「停靠页面」会永久关掉自动接管。 */
let autoOpened = false;
export function setAutoConsole(on: boolean): void {
  consoleState.auto = on;
  writeText(STORAGE_KEYS.consoleAuto, on ? "1" : "0");
}

export function setConsoleMode(mode: ConsoleMode): void {
  autoOpened = false;
  consoleState.mode = mode;
  writeText(STORAGE_KEYS.consoleMode, mode);
  if (mode === "inline") {
    setAutoConsole(false);
  }
}

/** 运行开始 → 折叠条自动升到半开；运行结束 → 收回成折叠条。
 *
 *  只做「升档」不做「降档」：用户手动开到全开时，结束后不该被收走
 *  （他正盯着日志复盘）。用户选了停靠页面就完全不碰。 */
export function autoConsole(running: boolean): void {
  if (!consoleState.auto) return;
  const m = consoleState.mode;
  if (m === "inline") return;
  let next: ConsoleMode = m;
  if (running && m === "folded") { next = "half"; autoOpened = true; }
  else if (!running && m === "half" && autoOpened) { next = "folded"; autoOpened = false; }
  if (next === m) return;
  consoleState.mode = next;

}
