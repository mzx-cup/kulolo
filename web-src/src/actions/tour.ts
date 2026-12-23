/** 新手引导：步骤定义 + 开关。
 *
 *  只负责「走到第几步」「看过没有」，DOM 定位和高亮交给 OnboardingTour.vue；
 *  这样引导的文案改起来不用碰组件，组件也能单独调样式。
 *
 *  sel 里的锚点是页面上长期存在的元素（顶栏 / 中央卡 / 运行按钮 / 步骤条 /
 *  日志 / 手机画面；id 或稳定 class 都行）。浮层之类「有第二台设备才出现」
 *  的元素放在 also 里：
 *  找不到就退回主锚点，再找不到就退成居中的纯讲解卡 —— 绝不因为少一个
 *  元素就卡住整条引导。 */
import { state } from "@/stores/core";
import { STORAGE_KEYS, readText, writeText } from "@/lib/storage";

export interface TourStep {
  /** 高亮哪块区域（主锚点） */
  sel?: string;
  /** 主锚点不可见时的备选（例如单机时没有设备胶囊） */
  also?: string[];
  /** 小标题上面的序号标签，比如「第 1 步」由组件自己算，这里写场景词 */
  tag?: string;
  title: string;
  body: string;
  /** 一句更细的操作提示，弱化显示 */
  tip?: string;
}

export const TOUR_STEPS: TourStep[] = [
  {
    tag: "快速上手",
    title: "欢迎使用手机遥控台",
    body: "连接手机，在场景中心选择卡片，确认参数后点击「一键运行」。你可以在实时画面和控制台查看结果。",
    tip: "运行时请保持 USB 连接。点击右上角的「新手引导」可随时回顾操作步骤。",
  },
  {
    sel: "#devstatus",
    tag: "第 1 步",
    title: "确认手机已连接",
    body: "连接成功后，这里会显示设备型号。如果手机弹出 USB 调试授权请求，请在手机上确认。",
    tip: "点击设备状态可以重新检测连接。",
  },
  {
    sel: "#devpick",
    also: ["#devstatus"],
    tag: "第 2 步",
    title: "切换当前设备",
    body: "连接多台手机时，点击设备名称可以切换实时画面。「一键运行」只操作当前查看的设备。",
    tip: "要同时运行多台手机，请在「任务中心」中选择执行设备。",
  },
  {
    sel: "#cat-search",
    also: [".catnav"],
    tag: "第 3 步",
    title: "查找场景",
    body: "按分类浏览，或输入「生日」「节日」「火车」等关键词。搜索会匹配场景名、标签和说明。",
    tip: "按 Ctrl + K 或 / 可以快速定位到搜索框。",
  },
  {
    sel: ".stage-card.is-center",
    also: [".stage-viewport", ".stage"],
    tag: "第 4 步",
    title: "预览当前卡片",
    body: "查看场景说明和触发条件，点击卡面可以放大。点击页码可以在当前列表中搜索并跳转。",
    tip: "也可以用左右方向键、滚轮或横向拖动切换场景。",
  },
  {
    sel: ".stage-card.is-center .stage-run",
    also: [".stage-run", ".stage-card.is-center"],
    tag: "第 5 步",
    title: "确认参数并运行",
    body: "确认触发语言后，点击「参数」查看其他设置。准备好后点击「一键运行」，或按 Ctrl + Enter。",
    tip: "运行中可以暂停或结束任务。按钮变灰时，请先检查设备和场景要求。",
  },
  {
    sel: "#device-screen",
    tag: "第 6 步",
    title: "查看手机画面",
    body: "点击截图可放大查看。右上角的刷新按钮可以立即获取一张新截图。",
    tip: "自动刷新间隔可设为 1 到 60 秒。运行期间会暂停自动刷新。",
  },
  {
    sel: ".dock-console",
    also: ["#steps", "#log"],
    tag: "第 7 步",
    title: "查看进度和日志",
    body: "打开控制台，查看执行到哪一步、每一步是否成功，以及卡片识别结果。",
    tip: "想一直看到日志，可以在控制台选择「停靠页面」。",
  },
  {
    sel: "#dock-tasks",
    tag: "第 8 步",
    title: "安排多张卡片和多台设备",
    body: "在任务中心排列卡片、勾选手机，查看每台手机的进度。同一步在各台手机上同时执行，全部成功才会继续。",
    tip: "拖动 Dock 左侧手柄可移动整栏，双击手柄可复位。"
  },
];

export const tourSeen = (): boolean => readText(STORAGE_KEYS.onboarding) === "1";

export function markTourSeen(): void {
  writeText(STORAGE_KEYS.onboarding, "1");
}

export function openTour(from = 0): void {
  state.tourStep = Math.max(0, Math.min(TOUR_STEPS.length - 1, from));
  state.tourOpen = true;
}

/** 关掉。done=true 时记成「看过了」，下次进站不再自动弹。 */
export function closeTour(done = true): void {
  state.tourOpen = false;
  state.tourStep = 0;
  if (done) markTourSeen();
}

export function tourNext(): void {
  if (state.tourStep >= TOUR_STEPS.length - 1) {
    closeTour();
    return;
  }
  state.tourStep += 1;
}

export function tourPrev(): void {
  if (state.tourStep > 0) state.tourStep -= 1;
}

export const tourIsLast = (): boolean => state.tourStep >= TOUR_STEPS.length - 1;
