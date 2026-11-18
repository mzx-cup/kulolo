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
    tag: "总览",
    title: "欢迎：这台工具帮你全自动跑完一张卡",
    body:
      "左边选卡片，中间点「一键运行」，右边实时看手机画面和每一步的结果。" +
      "全程自动，你只需要接好数据线、别拔。",
    tip: "下面 8 步走一遍，两分钟就能上手。以后想重看，点顶栏右上角的「?」。",
  },
  {
    sel: "#devstatus",
    tag: "第 1 步",
    title: "先确认设备连上了",
    body:
      "这里显示当前设备的型号。绿色 = 已连接；红色 = 没连上或还在等你点手机上的「允许 USB 调试」。",
    tip: "点它一下可以重新检测。换机、掉线、插拔线之后点这个。",
  },
  {
    sel: "#devpick",
    also: ["#devstatus"],
    tag: "第 2 步",
    title: "多台手机：点胶囊选择「一起跑」",
    body:
      "接了多台时这里会排出一串胶囊。点一下 = 把它加入「一起跑」名单，同时把主视图切到它；再点一下取消。",
    tip: "三台以上会出现「全选」。装不下就左右滑，别以为只有这几台。",
  },
  {
    /* 锚点用搜索框而不是顶栏的 #btn-catalog：那个按钮窄屏才显示，
       桌面端是 display:none，高亮不到。搜索框一直在左栏顶上。 */
    sel: "#cat-search",
    also: [".catnav"],
    tag: "第 3 步",
    title: "找卡片：左边这栏就是场景中心",
    body:
      "按分类一层层翻，或者直接在搜索框里打场景名 —— 搜「生日」「节日」「火车」都能找到。",
    tip: "Ctrl+K 也能直接跳到搜索框。",
  },
  {
    /* 中央卡是 coverflow 轮播（ScenarioStage 的 .stage-card.is-center），
       不是旧的 HeroPanel —— #hero / #btn-run 那些 id 在死组件里，页面上不存在。 */
    sel: ".stage-card.is-center",
    also: [".stage-viewport", ".stage"],
    tag: "第 4 步",
    title: "中间这张卡就是你要跑的",
    body:
      "卡片名字、说明、以及它需要什么前置条件（某些卡要求 root、某些只在特定国家出现）都写在这里。",
    tip: "前置条件不满足时，卡片右上角会标出来，运行按钮也会变灰并说明原因。",
  },
  {
    /* 侧卡也有 .stage-run（只是禁用），必须限定中央卡里的那个，
       否则 querySelector 抓到最左边侧卡的按钮，高亮位置会跑偏。 */
    sel: ".stage-card.is-center .stage-run",
    also: [".stage-run", ".stage-card.is-center"],
    tag: "第 5 步",
    title: "一键运行",
    body:
      "点这里开始。先点「参数」确认等待时长、循环次数这些，再按运行。",
    tip: "运行中按钮会变成暂停/结束。Ctrl+Enter 也是运行（多台时按设备逐台判断能不能跑）。",
  },
  {
    sel: "#device-screen",
    tag: "第 6 步",
    title: "实时画面",
    body:
      "右边这块是手机屏幕的实拍，会自动刷新。运行中暂停刷新以减少干扰，点一下可以放大看细节。",
    tip: "下方的「刷新间隔」可以调 1~60 秒；手动点刷新会立刻抓一张。",
  },
  {
    sel: "#steps",
    also: ["#log"],
    tag: "第 7 步",
    title: "进度和日志",
    body:
      "左边是步骤条：每一步在做什么、成功还是失败；右边是原始日志，出错时先看这里。",
    tip: "跑完会自动识别卡片有没有真的出现，识别结果也会落到步骤和日志里。",
  },
  {
    /* 只有 .mdock 自己，不做 also 备选：单机时它不出现，就退成居中讲解卡 ——
       以前退回 #devstatus 会「文案讲右下角浮层、高亮却在顶栏胶囊」，指错地方。 */
    sel: ".mdock",
    tag: "第 8 步",
    title: "多机进度浮层（右下角）",
    body:
      "同时跑好几台时，这里每一行是一台机器：环形进度、正在跑哪张卡、各自的暂停和结束。",
    tip: "点某一行就把主视图切过去。只有一台设备时它不出现，接了第二台才亮。",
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
