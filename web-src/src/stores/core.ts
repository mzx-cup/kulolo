import { reactive } from "vue";
import type {
  CardShot,
  CountryInfo,
  DeviceCaps,
  DeviceEntry,
  DeviceStateItem,
  FansInfo,
  ModelInfo,
  RootInfo,
  RunSnapshot,
  ScenarioGroup,
  ScenarioView,
} from "@/types/api";

/** 日志行：kind 决定颜色，text 是正文 */
export interface LogLine {
  /** 自增序号，仅用于 :key，避免同文本重复时复用错节点 */
  id: number;
  ts: string;
  kind: "evt" | "ok" | "err" | "detail";
  text: string;
}

/** 执行序列里的一步 */
export interface StepItem {
  no: number;
  title: string;
  state: "doing" | "ok" | "fail";
  ms: number;
  detail: string;
}

export type RunStateKind = "idle" | "doing" | "ok" | "fail";

export interface RunHistoryItem {
  key: string;
  scenarioId: string;
  title: string;
  group: string;
  method: string;
  ok: boolean;
  ts: number;
  durationSec: number;
  serial: string;
  /** 本次运行对应的脱敏诊断 ZIP id（旧记录没有这个可选字段） */
  diagnosticId?: string;
}

/** 整个界面共享的唯一一份状态。
 *
 *  为什么不用 Pinia：这份状态只有一个消费者树（App 一个根），
 *  没有跨路由复用需求，加一层 store 库只是多一个文件和一个依赖。
 *  拆成 core（只有数据）+ 若干 actions 文件（各自 import core），
 *  就避免了循环依赖。 */
export const state = reactive({
  /* ── 场景目录 ─────────────────────────────────────────────── */
  scenarios: [] as ScenarioView[],
  groups: [] as ScenarioGroup[],
  selected: null as ScenarioView | null,
  activeFilter: "all",
  query: "",
  collapsed: new Set<string>(),
  recent: [] as string[],
  /** 收藏的场景 id（收藏是纯前端偏好，不依赖后端） */
  favorites: [] as string[],
  loading: true,
  loadError: "",
  /** 连续 poll 失败时的提示文案，空串=连接正常 */
  apiError: "",
  catalogOpen: false,
  /** 运行参数浮层是否打开（贴着「调节参数」按钮向右展开） */
  paramsOpen: false,
  /** 浮层锚点：打开时那个按钮的视口矩形。
   *  浮层 Teleport 到 body 后用 fixed 定位，只能靠这份矩形算贴边位置；
   *  null 表示还没开过，浮层不渲染。 */
  paramsAnchor: null as { left: number; top: number; right: number; bottom: number; width: number; height: number } | null,
  /** 浮层当前归属的场景 id：切卡后旧面板要自动收起 */
  paramsAnchorId: "",

  /* ── 参数 ─────────────────────────────────────────────────── */
  /** 当前场景的参数值，key 与 ScenarioParam.key 一致。
   *  time 型存 "H" 与 "M" 两个字段，键名是 `<key>.h` / `<key>.m`。 */
  params: {} as Record<string, string>,

  /* ── 运行 ─────────────────────────────────────────────────── */
  steps: [] as StepItem[],
  stepsLive: false,
  logs: [] as LogLine[],
  logSeq: 0,
  /** 设备状态账本：显式 restore 的进度/结果与 keep 的决定，供执行序列面板展示 */
  deviceStates: [] as DeviceStateItem[],
  /** 进度条宽度，0~1（不叫 progressPct，避免和百分数混淆） */
  progress: 0,
  /** 已用时长，形如 "01:23" */
  elapsedText: "00:00",
  /** 结束后把已用时长淡出 */
  elapsedFade: false,
  countdown: "",
  countdownLive: false,
  running: false,
  paused: false,
  starting: false,
  /** 提交按钮上的文案：一键运行 / 启动中… / 运行中 */
  runLabel: "一键运行",
  runBusy: false,
  runDisabled: false,
  /** #runstate 状态胶囊的色调与文案 */
  runTone: "idle" as RunStateKind,
  runStateText: "就绪。点按钮后全程自动，请勿拔线。",
  /** 结算动效：显示中 / 已淡出 */
  fxOpen: false,
  fxKind: "ok" as "ok" | "fail",
  fxOut: false,

  /* ── 弹层 ─────────────────────────────────────────────────── */
  verifyOpen: false,
  askOpen: false,
  askPrompt: "",
  widgetSetupOpen: false,
  widgetSetupSerial: "" as string | null,
  widgetSetupPrompt: "",
  widgetSetupDetail: "",
  retryOpen: false,
  stopOpen: false,
  /** 「检查更新」浮层（安装版才有内容；源码直跑时只显示版本号） */
  updateOpen: false,
  lightboxOpen: false,
  pendingConfirm: false,
  pendingAsk: false,
  toastText: "",
  toastKind: "" as "" | "err",
  toastShow: false,

  /* ── 设备 ─────────────────────────────────────────────────── */
  connected: null as boolean | null,
  /** OOBE 国家检测：null=还没读到；is_cn=false 时节日卡片置灰 */
  country: null as CountryInfo | null,
  /** root 检测：null=还没读到；is_root=false 时停电建议卡片置灰 */
  root: null as RootInfo | null,
  /** FANS 版检测：null=还没读到；is_fans=false 时出行卡（接驳/检票口/航班）置灰 */
  fans: null as FansInfo | null,
  /** 型号检测：null=还没读到；is_note=true 时纪念日策划案卡置灰 */
  modelInfo: null as ModelInfo | null,
  snWarning: "",
  devLabel: "检测设备中…",
  devTone: "loading" as "loading" | "on" | "off",
  devTitle: "设备状态",
  devAria: "",
  devMeta: "等待设备接入…",
  /** 电量百分比 0~100；-1 表示不可用 */
  battery: -1,
  /** 充电状态：charging / discharging / full / not-charging / unknown */
  batteryStatus: "",
  /** 系统版本，形如 "Android 14"；空串表示不可用 */
  androidVer: "",
  /** 「恢复设备时间」的进行中标记：按钮挂 loading、避免连点 */
  restoreTimeBusy: false,
  /** 最近一次恢复结果的说明文案（成功/失败都写这里），给按钮旁边的提示用 */
  restoreTimeText: "",
  /** 「恢复设备语言」的进行中标记（与 restoreTimeBusy 同构） */
  restoreLocaleBusy: false,
  /** 最近一次语言恢复结果的说明文案 */
  restoreLocaleText: "",
  scrcpyPath: "",
  scrcpyDisabled: true,
  devices: [] as DeviceEntry[],
  /** 「正在看哪台」—— 决定主界面（大截图 / 步骤 / 日志 / 置灰判据）描述谁。
   *  和下面的 multiSelected 是两件事：同时决定普通触发目标，组合任务另行选择。 */
  selectedSerial: null as string | null,
  /** 本地刚点选、还在等后端确认的视图设备。
   *  轮询回来的 /api/status 里 selected 可能还是旧值（那次请求早在点选前就发出去了），
   *  没这个标记的话主视图会被它一秒内弹回去。见 actions/device.ts 的 refreshStatus。 */
  viewWanted: null as string | null,

  /* ── 多机并发 ─────────────────────────────────────────────── */
  /** 组合任务的显式名单。手动清空后不应自动改派给主设备。 */
  manualTargets: false,
  multiSelected: [] as string[],
  /** 每个串号一份运行快照（/api/status 的 runs） */
  multiRuns: {} as Record<string, RunSnapshot>,
  /** 每个串号一份能力快照（国家 / root / FANS / 型号），给每台分别置灰用 */
  multiCaps: {} as Record<string, DeviceCaps>,
  /** 每个串号当前的 adb 状态：device / offline / unauthorized */
  multiTargets: {} as Record<string, string>,

  /* ── 截图 ─────────────────────────────────────────────────── */
  shotSrc: "",
  shotTag: "手机截图",
  hasShot: false,
  /** 手动刷新进行中：给按钮挂 loading 旋转，避免「点了没反应」 */
  shotBusy: false,
  /** 换图瞬间给 <img> 挂 swap 动效 */
  shotSwap: false,
  shotGap: 5,
  shotStateText: "",
  shotStateOn: false,

  /* ── 卡片库 ───────────────────────────────────────────────── */
  /** 自动识别时采集到的卡片实拍图：scenario id → 记录。
   *  由 /api/status 一起带回来（每 3~5 秒刷新），跑完一轮自动出现新图。 */
  cards: {} as Record<string, CardShot>,
  /** 按设备分开的同一份索引：serial → { scenario id → 记录 }。
   *  多机时「我正在看的那台」应该显示它自己拍的那张，而不是别的机器拍的最新一张。 */
  cardsBySerial: {} as Record<string, Record<string, CardShot>>,
  /** 放大查看的卡片场景 id；空表示没开灯箱 */
  cardZoomId: "",
  /** 运行事件里最近一次「自动识别结果」，给 Steps 面板显示 */
  cardProbeText: "",
  cardProbeOk: null as boolean | null,
  /** 最近一次失败的机器码（freq_interval / morning_window / lock_only…），
   *  和它的人话版本。弹窗与状态胶囊都用这个，避免只报「没找到卡片」。 */
  cardFailReason: "",
  cardFailText: "",

  /* ── 底部 dock：触发工作台 / 卡片数据页 ────────────────────── */
  /** 内部值沿用 dismiss 以兼容已经落盘的页面偏好 */
  dockPage: "trigger" as "trigger" | "dismiss",
  /** 消失检测台的观察记录：行 id → "gone"=卡片消失 / "stay"=卡片仍在 */
  dismissObs: {} as Record<string, "gone" | "stay" | "">,
  /** 后端本地文件中的运行历史，打开卡片页时刷新 */
  runHistory: [] as RunHistoryItem[],

  /* ── 新手引导 ─────────────────────────────────────────────── */
  /** 引导是否打开。首次进站自动打开一次；之后只能从顶栏「?」按钮手动打开 */
  tourOpen: false,
  /** 当前看到第几步（0 起）。关闭再打开会从头，但用 « 退回去也行 */
  tourStep: 0,

  /* ── 外观 ─────────────────────────────────────────────────── */
  theme: "dark" as "dark" | "light" | "rose" | "mint" | "violet" | "midnight",
});
