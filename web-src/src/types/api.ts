/**
 * 后端 /api/* 的接口形状，全部集中在这里。
 *
 * 这些类型是照着 main.py 的 _scenarios_json() / _events_after() / _status()
 * 手抄出来的；后端字段变了，这里没有跟着改，typecheck 会立刻报错 —— 这正是
 * 换成 TS 最主要的目的（以前靠人肉记住 25 个场景的字段名）。
 */

/** ── 场景参数 ─────────────────────────────────────────────────── */

export type ParamType = "number" | "time" | "text" | "select";

export interface SelectOption {
  /** 提交给后端的值 */
  v: string;
  /** 展示给用户的文案 */
  t: string;
}

export interface ScenarioParam {
  key: string;
  type: ParamType;
  label?: string;
  /** number 型的默认值 */
  value?: string | number;
  /** time 型的「时」默认值，缺省按 9 处理 */
  h?: number;
  /** time 型的「分」默认值，缺省按 30 处理 */
  m?: number;
  min?: number;
  max?: number;
  unit?: string;
  placeholder?: string;
  options?: SelectOption[];
  /** 后端标了这个参数要「贴在卡片上」直接改（不用点开参数浮层）。
   *  目前只有 select 型会渲染成行内下拉，数字/文本仍留在浮层里。 */
  inline?: boolean;
}

/** Hero 面板右上角那排「规格」：k = 名称，v = 静态值；
 *  带 from 的表示要实时读某个参数输入框。 */
export interface ScenarioSpec {
  k: string;
  v?: string | number;
  /** 关联的参数 key，有值就实时同步显示 */
  from?: string;
  prefix?: string;
  suffix?: string;
}

/** 场景的设备前置条件（后端 app/devices/capabilities.py 生成）。 */
export type CapabilityRequirementOp = "must_be_true" | "must_not_be_true" | "must_not_be_false";

export interface CapabilityRequirement {
  /** 能力键：tranos_17_1 / sim_present / root / oobe_country_cn / oobe_country_bd / is_note_series / fans_rom */
  capability: string;
  require: CapabilityRequirementOp;
  /** 按钮/目录上的短文案 */
  label: string;
  /** 完整原因模板；{tranos_version} 等占位符由前端填空 */
  reason: string;
  /** 可选参数条件；未声明则恒生效 */
  when?: { param: string; equals: string };
}

export interface Scenario {
  id: string;
  title: string;
  tag: string;
  desc?: string;
  group?: string;
  icon?: string;
  /** 后端标注「这个机型不支持」的说明；有值时前端打标并禁用运行 */
  unsupported_note?: string;
  /** 后端标注「这个功能还没做完」的说明（如某条链路还没打通）。
   *  和 unsupported_note 分开：前者是功能缺、与机型无关，后者是这台机器跑不了。 */
  wip_note?: string;
  params?: ScenarioParam[];
  specs?: ScenarioSpec[];
  retryable?: boolean;
  /** 频控周期（后端 freq_control.SCENARIO_FREQ 下发）。有值才说明这张卡会
   *  自动顺延时间重试；label 形如「1 个月」「2 小时」，直接拼进文案。 */
  freq?: { unit: string; step: number; max: number; label: string };
  /** 卡片运行所在的云环境（后端 _scenario_env）：prod 正式 / test 测试 /
   *  follow 跟随设备当前云环境。只用于目录/舞台上打小字标注。 */
  env?: "prod" | "test";
  /** 设备前置条件（/api/scenarios 下发，后端按场景 id 生成） */
  requirements?: CapabilityRequirement[];
}

/** 前端渲染时给场景补上的派生字段 */
export interface ScenarioView extends Scenario {
  /** 在整张清单里的序号（1 起），用于 UI 上显示 01 / 02 */
  _no: number;
  /** 归一化后的分组名（后端可能没给 group） */
  _group: string;
}

export interface ScenarioGroup {
  name: string;
  list: ScenarioView[];
  /** 该分组的强调色，形如 var(--tone-rose) */
  tone: string;
}

/** ── 运行事件（/api/events） ───────────────────────────────────── */

export type StepState = "start" | "ok" | "fail";

interface EventBase {
  id: number;
  t: string;
  /** 事件发生时刻（秒，后端 Session.emit 统一盖章）。
   *  切机型重放日志时用它卡「这一轮 run 从什么时候开始」的时间窗。 */
  ts?: number;
  /** 事件来自哪台设备（多机并发时前端据此分派到各自的日志/步骤条）。
   *  单机时后端也会带上，老逻辑忽略它即可。 */
  serial?: string;
}

export interface StepEvent extends EventBase {
  t: "step";
  no: number;
  state: StepState;
  title?: string;
  detail?: string;
  ms?: number;
}

export interface LogEvent extends EventBase {
  t: "log";
  msg?: string;
  train_rollover_date?: string;
  requested_travel_date?: string;
}

export interface FlightSearchEvent extends EventBase {
  t: "flight_search";
  status: "checking" | "excluded" | "selected";
  number: string;
  route?: string;
  detail?: string;
  index?: number;
}

export interface ShotEvent extends EventBase {
  t: "shot";
  no: number;
  tag?: string;
  png_b64: string;
}

export interface TickEvent extends EventBase {
  t: "tick";
  remain: number;
}

export interface ErrorEvent extends EventBase {
  t: "error";
  msg?: string;
}

export interface DoneEvent extends EventBase {
  t: "done";
}

export interface ConfirmEvent extends EventBase {
  t: "confirm";
}

export interface AskEvent extends EventBase {
  t: "ask";
  prompt?: string;
}

export interface WidgetSetupEvent extends EventBase {
  t: "widget_setup_required";
  prompt: string;
  detail?: string;
}

export interface PauseEvent extends EventBase {
  t: "pause";
}

export interface ResumeEvent extends EventBase {
  t: "resume";
}

export interface StopEvent extends EventBase {
  t: "stop";
}

/** 服务端自动识别卡片的结果（取代以前人工点「已触发/未触发」的 confirm 事件）。
 *
 *  `ok=false` 只表示「翻完轮播没认出来」，不代表场景失败；真出错走 error 事件。 */
export interface CardEvent extends EventBase {
  t: "card";
  ok: boolean;
  scenario?: string;
  /** 控件树里命中的那条文案 */
  text?: string;
  keyword?: string;
  /** home（桌面轮播）/ lock（锁屏） */
  where?: string;
  /** 有没有把截图存进卡片库 */
  has_shot?: boolean;
  /** 没出卡时的机器码：freq_interval / freq_quota / freq_cooldown /
   *  lock_only / morning_window / rule_blocked / not_rendered
   *  （见后端 freq_control.classify_failure） */
  reason?: string;
  /** 上面那个代码的人话版本，可以直接显示给用户 */
  reason_text?: string;
}

export type RunEvent =
  | StepEvent
  | LogEvent
  | FlightSearchEvent
  | ShotEvent
  | TickEvent
  | ErrorEvent
  | DoneEvent
  | ConfirmEvent
  | AskEvent
  | WidgetSetupEvent
  | CardEvent
  | PauseEvent
  | ResumeEvent
  | StopEvent
  | StateEvent;

/** 设备状态账本里的一个状态（前端从 state 事件归约出来的当前视图） */
export type StatePolicy = "restore" | "keep";
export type StateStatus = "pending" | "kept" | "restored" | "failed";
export interface DeviceStateItem {
  key: string;
  title: string;
  policy: StatePolicy;
  status: StateStatus;
  detail: string;
}

/** 场景通过 Runner.track/keep/restore 驱动的设备状态账本。 */
export interface StateEvent extends EventBase {
  t: "state";
  action: "track" | "keep" | "restore";
  key: string;
  title: string;
  policy: StatePolicy;
  status: StateStatus;
  /** restore：失败原因；keep：保留理由；成功恢复通常为空 */
  detail?: string;
  /** 仅 action=restore 的完成事件携带 */
  ok?: boolean;
}

/** 场景 run() 的返回值，只有前端真正读的字段写进来 */
export interface ScenarioResult {
  /** 卡片是否确认触发；缺省表示这个场景不询问 */
  confirmed_ok?: boolean;
  summary?: string;
  ok?: boolean;
  steps?: number;
  /** 后端自动换时间重试了几轮（main.py 在 attempt>1 时写） */
  retry_rounds?: number;
  /** 自动重试时把设备日期顺延了几次、单位是什么（day / month / hour）。
   *  后端一直在写，但前端从来没显示过 —— 用户只看到「试了 3 次都没出」
   *  却不知道系统已经把日期推了 3 天，容易以为是原地重试。 */
  shifted?: number;
  shift_unit?: string;
  /** 没出卡时的机器码与人话（见 freq_control.classify_failure） */
  reason?: string;
  reason_text?: string;
  /** 出卡成功后后端把设备时间留在了触发时刻（main.py 的 _keep_time_after_run）
   *  时给的当前时钟文本（YYYY-MM-DD HH:MM:SS）；没保留时缺省。 */
  kept_clock?: string;
  [key: string]: unknown;
}

export interface RunSnapshot {
  running: boolean;
  paused: boolean;
  result: ScenarioResult | null;
  error: string | null;
  /** 这台设备上一轮跑的是什么场景（多机并发下前端要用它显示「哪台在跑哪张卡」） */
  scenario?: string | null;
  serial?: string;
  started_at?: number | null;
  finished_at?: number | null;
}

export interface EventsResponse {
  /** 不指定 serial 时：优先给「正在跑的那台」，都没跑则给视图设备 */
  run: RunSnapshot;
  events: RunEvent[];
  /** 所有设备的运行快照：serial → 快照（多机浮层用） */
  runs?: Record<string, RunSnapshot>;
}

/** ── 设备状态（/api/status） ───────────────────────────────────── */

export interface DeviceEntry {
  serial: string;
  state: string;
  /** 机型名（如 Infinix X6765），界面上优先展示它而不是串号。
   *  后端已排除 ro.product.model 这类占位名（传音机上它是 XYZ）。 */
  model?: string;
  /** 界面直接用的唯一设备名。同机型插两台时会带上串号尾段
   *  （Infinix X6765 · 4405 / Infinix X6765 · 1993），避免两行长得一样。 */
  label?: string;
}

/** 已采集到的一张卡片实拍图（卡片库里按场景 id 存的那张）。
 *
 *  后端 `card_gallery.record()` 写进 `%APPDATA%\phone-remote\cards\cards.json`，
 *  `/api/status` 和 `/api/cards` 都会带出来。图本身走
 *  `/api/cards/<scenario>.png`。 */
export interface CardShot {
  /** 场景 id，和 Scenario.id 对齐 */
  scenario: string;
  /** 场景标题，卡片库自己留的一份（场景改名了也看得出这是谁） */
  title?: string;
  /** 控件树里命中的那条文案（如「今天是Bday110792」） */
  text?: string;
  /** 命中的是哪个关键词 */
  keyword?: string;
  /** 在哪儿看到的：home（桌面轮播）/ lock（锁屏） */
  where?: string;
  /** 采集时间，Unix 秒 */
  ts: number;
  /** 相对 cards 目录的文件名 */
  file: string;
  /** 是哪台设备拍的（老记录没有这个字段） */
  serial?: string;
}

/** 设备 OOBE 国家检测结果（节日卡片要求中国）。
 *
 *  `is_cn` 为 `null` 表示读不到 —— 这时前端**不**拦，宁可放行也不误判。 */
export interface CountryInfo {
  /** 原始值：OOBE 国家码（如 "CN"）或 locale（如 "zh-Hans-CN"） */
  country: string;
  /** true=中国 / false=非中国 / null=未知 */
  is_cn: boolean | null;
  /** true=孟加拉 BD / false=非孟加拉 / null=未知（开启礼拜模式卡要求 BD） */
  is_bd?: boolean | null;
  /** 数据来源：oobe（persist.tr_oobe.country）/ locale（persist.sys.locale） */
  source: string;
}

/** 设备 root 检测结果（停电建议三张卡要求 root 版设备）。
 *
 *  `is_root` 为 `null` 表示读不到 —— 这时前端**不**拦，宁可放行也不误判。 */
export interface RootInfo {
  /** true=root / false=非 root（普通 shell）/ null=未知 */
  is_root: boolean | null;
  /** `adb shell id` 的原始输出（截断），排障用 */
  uid: string;
}

/** 设备 FANS 版检测结果（出行卡：待出行接驳/火车检票口/航班出行要求国内管线）。
 *
 *  `is_fans` 为 `null` 表示读不到 —— 这时前端**不**拦，宁可放行也不误判。 */
export interface FansInfo {
  /** true=FANS 版 / false=非 FANS 版 / null=未知 */
  is_fans: boolean | null;
  /** `getprop persist.sys.fans.support` 的原始值（"1"/"0"/""），排障用 */
  prop: string;
}

/** 设备型号检测结果（NOTE 系列上纪念日策划案卡不出卡）。
 *
 *  `is_note` 为 `null` 表示读不到 —— 这时前端**不**拦。 */
export interface ModelInfo {
  /** Transsion 系统版本，例 hios17.1.0 */
  tranos_version?: string;
  is_17_1?: boolean;
  has_sim?: boolean;
  /** `ro.product.model`（实测这台是占位名 "XYZ"，不可靠，仅展示） */
  model: string;
  /** 更可信的型号串，形如 "X6766-OP" */
  device: string;
  /** 命中的 NOTE 型号（如 "X6766"）；空串表示不是 NOTE 系列 */
  note_match: string;
  /** true=NOTE 系列 / false=非 NOTE / null=读不到 */
  is_note: boolean | null;
  /** 原始属性表，排障用 */
  props?: Record<string, string>;
}

export interface StatusResponse {
  snWarning?: string;
  connected: boolean;
  /** 找到的 scrcpy.exe 路径；空表示没找到，前端据此禁用按钮 */
  scrcpy?: string;
  serial?: string;
  /** 正在看的那台的机型显示名（后端给的是多属性拼出来的可读名，不是 XYZ） */
  model?: string;
  /** 正在看的那台的唯一设备名（同机型多台时带串号尾段） */
  label?: string;
  width?: number;
  height?: number;
  keyguard?: boolean;
  error?: string;
  /** connected=false 时区分两种「没设备」：true = 刚才还有、USB 正在重新枚举 /
   *  adb transport 重注册（插第二台同型号机时最常见），几秒内自己恢复；
   *  缺省 = 一直没见过设备，真的是没插线。见 main.py 的 _status()。 */
  transient?: boolean;
  devices?: DeviceEntry[];
  /** 用户手动指定的设备 serial（多机时） */
  selected?: string | null;
  run?: RunSnapshot;
  /** 卡片库索引（跨设备取最新一张）：scenario id → 实拍图记录 */
  cards?: Record<string, CardShot>;
  /** 按设备分开的卡片实拍：serial → { scenario id → 记录 }。多机时各显示各的 */
  cardsBySerial?: Record<string, Record<string, CardShot>>;
  /** 电量百分比 0~100；-1 表示读不到（前端隐藏电量徽标） */
  battery?: number;
  /** 充电状态：charging / discharging / full / not-charging / unknown */
  battery_status?: string;
  /** 系统版本，形如 "Android 14"；空串表示读不到 */
  android?: string;
  /** OOBE 国家检测：非中国时节日卡片会被前端置灰 */
  country?: CountryInfo;
  /** root 检测：非 root 时停电建议三张卡会被前端置灰 */
  root?: RootInfo;
  /** FANS 版检测：非 FANS 版时出行卡（接驳/检票口/航班）会被前端置灰 */
  fans?: FansInfo;
  /** 型号检测：NOTE 系列上纪念日策划案卡会被前端置灰 */
  modelInfo?: ModelInfo;
  /** 所有设备的运行快照：serial → 快照 */
  runs?: Record<string, RunSnapshot>;
  /** 正在跑的设备串号列表（可能不止一台） */
  running?: string[];
  /** adb 视角下所有 transport 及其状态：serial → device/offline/unauthorized */
  targets?: Record<string, string>;
  /** 每台设备各自的能力快照（国家/root/FANS/型号），并发时前端要按设备判断能不能跑 */
  caps?: Record<string, DeviceCaps>;
}

/** 一台设备的能力快照：决定某张卡在这台机器上能不能跑。
 *  与 /api/status 顶层同名字段同构，只是按 serial 分开。 */
export interface DeviceCaps {
  country?: CountryInfo;
  root?: RootInfo;
  fans?: FansInfo;
  modelInfo?: ModelInfo;
}

/** ── 通用响应 ─────────────────────────────────────────────────── */

export interface ErrorResponse {
  error: string;
}

export interface ScenariosResponse {
  scenarios: Scenario[];
}

/** POST /api/scenario/<id> 的请求体：参数 + 重试附加项 */
export type RunRequestBody = Record<string, string | number>;

/** ── 版本与更新 ────────────────────────────────────────────────
 *  对应 main.py 的 /api/version、/api/update/check、/api/update/status。
 *  安装版（onedir + Inno Setup）才有意义；源码直跑也能查，但 apply 会拒绝。 */

export interface VersionResponse {
  version: string;
  /** 是否跑在打包后的 exe 里（源码直跑为 false） */
  frozen: boolean;
  install_root: string;
}

export interface UpdateCheckResponse {
  ok: boolean;
  configured: boolean;
  current: string;
  /** configured=false 时的说明（渠道连不上） */
  message?: string;
  /** 渠道上最新版本 */
  latest?: string;
  /** latest 是否比 current 新 */
  newer?: boolean;
  notes?: string;
  published?: string;
  /** 需要下载的文件数 / 字节数（差集，不是整包） */
  files?: number;
  bytes?: number;
  /** 需要删除的文件数 */
  removals?: number;
  channel?: "http" | "file" | "github" | "share";
}

/** 更新进度：前端轮询 /api/update/status */
export interface UpdateStatusResponse {
  state: "idle" | "checking" | "downloading" | "downloaded" | "applying" | "ready_to_restart" | "restarting" | "done" | "error";
  detail: string;
  done: number;
  total: number;
  bytes_done: number;
  bytes_total: number;
  target: string;
}
