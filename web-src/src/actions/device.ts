import { api, ApiError } from "@/lib/api";
import { deviceDisplayName, shortSerial } from "@/lib/format";
import { state } from "@/stores/core";
import type { DeviceEntry } from "@/types/api";
import { appendLine } from "./session";
import { toast } from "./toast";
import { shotStateRefresh, fetchShot } from "./shot";
import { primarySerial, reconcileView, serialRunning, syncMulti } from "./multi";

/** 设备状态轮询 + 多机切换 + 首次抓帧。 */

let lastConnected: boolean | null = null;
let firstShotTried = false;
let timer: number | null = null;

export const deviceConnected = (): boolean | null => lastConnected;

export async function refreshStatus(): Promise<void> {
  try {
    const s = await api.status();
    const conn = Boolean(s.connected);
    state.connected = conn;
    const warning = s.snWarning || "";
    if (warning && (warning !== state.snWarning || lastConnected === null)) {
      toast(warning, true);
    }
    state.snWarning = warning;

    if (conn) {
      state.devTone = "on";
      /* 顶栏胶囊只显示机型，串号放 tooltip（用户要求：别把手机编码摆在界面上）。
         机型名走后端多属性拼出来的显示名：ro.product.model 在传音机上是占位名
         XYZ，两台同型号插一起就都叫 XYZ 了。同型号多台时后端还会带串号尾段。 */
      const model = deviceDisplayName(s.label, s.model, s.serial, s.devices);
      const label = model + (s.keyguard ? " · 锁屏中" : "");
      state.devLabel = label;
      state.devTitle = `${model}${s.serial ? ` · ${s.serial}` : ""}\n点击立即重新检测设备`;
      state.devAria = `${label}，已连接。点击重新检测设备`;
      state.devMeta = `${s.width || "?"} × ${s.height || "?"} · ${s.keyguard ? "锁屏" : "亮屏"}`;
      /* 电量与系统版本：后端读不到时给的是 -1 / 空串，直接存下来，
         模板据此决定显不显示这一块。 */
      state.battery = typeof s.battery === "number" ? s.battery : -1;
      state.batteryStatus = s.battery_status || "";
      state.androidVer = s.android || "";
    } else {
      // 后端用 transient 区分「刚才还看得见、USB 正在重新枚举 / adb transport
      // 重注册」（几秒自愈，插第二台同型号机时最常见）与「一直没见过设备」
      // （真没插线）。前者别摆成故障态，否则用户会去拔插线，反而更慢。
      const transient = Boolean(s.transient);
      state.devTone = transient ? "loading" : "off";
      const label = warning ? "设备 SN 号重复" : transient
        ? "设备重连中…"
        : s.serial
          ? `设备异常 · ${s.serial}`
          : "未连接设备";
      state.devLabel = label;
      state.devTitle = s.error || "点击重新检测设备";
      state.devAria = transient
        ? "设备正在重新连接。点击立即重新检测设备"
        : `${label}。点击重新检测设备`;
      state.devMeta = warning ? "等待解除 SN 冲突" : transient ? "USB 重新枚举中…" : "等待设备接入…";
      state.battery = -1;
      state.batteryStatus = "";
      state.androidVer = "";
    }

    if (!warning && lastConnected !== null && lastConnected !== conn) {
      // 重连中是软态，不标红（第三个参数是「是否当成错误」）
      toast(
        conn
          ? "已自动连接设备"
          : s.transient
            ? "设备重连中…"
            : s.error || "设备断开，自动重连中…",
        !conn && !s.transient,
      );
    }
    lastConnected = conn;

    state.scrcpyPath = s.scrcpy || "";
    state.scrcpyDisabled = !s.scrcpy;
    state.devices = (s.devices || []).filter((d) => d.state === "device");
    /* 切主视图由用户点出来的，后端要等到 POST /api/device 落地后才会回新的
       selected。点选后一两秒内回来的那几次轮询里 selected 还是旧值，直接覆盖
       会把主视图弹回去（点浮层某一行 → 一眼没看清就跳回原来的机器）。
       所以本地点选先算数，等后端确认到位就清掉这个「愿望」。 */
    if (state.viewWanted && !state.devices.some((d) => d.serial === state.viewWanted)) {
      state.viewWanted = null;
    }
    reconcileView();
    const want = state.viewWanted;
    const fromServer = s.selected ?? null;
    if (want && fromServer === want) state.viewWanted = null;
    state.selectedSerial = state.viewWanted ?? fromServer;
    /* OOBE 国家：非中国时节日卡片会被置灰（见 actions/oobe.ts） */
    state.country = s.country ?? null;
    /* root 检测：非 root 时停电建议卡片会被置灰（见 actions/oobe.ts） */
    state.root = s.root ?? null;
    /* FANS 版检测：非 FANS 版时出行卡（接驳/检票口/航班）会被置灰 */
    state.fans = s.fans ?? null;
    /* 型号检测：NOTE 系列上纪念日策划案卡会被置灰 */
    state.modelInfo = s.modelInfo ?? null;
    /* 卡片库索引随状态一起下发：跑完一轮场景，缩略图会自动换新 */
    if (s.cards) state.cards = s.cards;
    if (s.cardsBySerial) state.cardsBySerial = s.cardsBySerial;
    /* 多机：每台设备各自的运行快照 / 能力快照 / 在线状态。
       主界面那几项（country/root/...）只描述「正在看的这台」，
       浮层判定「这台能不能跑这张卡」要看 multiCaps。 */
    syncMulti(s);

    shotStateRefresh();

    /* 设备刚连上时主动抓一帧，别让右侧空等自动刷新 */
    if (conn && !firstShotTried && !state.running && !state.starting && !state.hasShot) {
      firstShotTried = true;
      window.setTimeout(() => {
        if (state.connected === true && !state.running && !state.starting) {
          void fetchShot("初始画面 " + new Date().toLocaleTimeString());
        }
      }, 420);
    }
  } catch {
    state.connected = false;
    state.devTone = "off";
    state.devLabel = "服务无响应";
    state.devAria = "本地服务无响应。点击重新检测设备";
    state.devMeta = "本地服务无响应";
    if (lastConnected !== false) {
      toast("服务无响应，正在重试…", true);
      lastConnected = false;
    }
    state.scrcpyDisabled = true;
    state.devices = [];
    state.battery = -1;
    state.batteryStatus = "";
    state.androidVer = "";
    shotStateRefresh();
  }
}

/** 单独刷一次卡片库索引。
 *
 *  平时靠 `refreshStatus` 顺带更新；但这个函数是「刚跑完一轮、自动识别
 *  存了新图」时立刻要用的 —— 场景可能还要再跑几十秒，等下一轮状态轮询
 *  太慢，用户会以为图没存上。 */
export async function refreshCards(): Promise<void> {
  try {
    const r = await api.cards();
    if (r.cards) state.cards = r.cards;
    if (r.bySerial) state.cardsBySerial = r.bySerial;
  } catch {
    /* 拉不到就等下一次状态轮询；不打扰用户 */
  }
}

/** 点击设备徽标：清掉「上次连接状态」再重测，这样状态没变也会给个 toast */
export function recheckDevice(): void {
  lastConnected = null;
  toast("正在重新检测设备…");
  void refreshStatus();
}

export async function pickDevice(serial: string): Promise<void> {
  /* 先落地本地意图再发请求：请求在飞的那一两百毫秒里如果正好有一次
     /api/status 回来，不至于把刚点的主视图冲掉。 */
  state.viewWanted = serial;
  state.selectedSerial = serial;
  try {
    const r = await api.pickDevice(serial);
    if (r.error) {
      state.viewWanted = null;
      toast("选择设备失败：" + r.error, true);
      void refreshStatus();
      return;
    }
    state.viewWanted = null;
    state.selectedSerial = serial;
    const dev = state.devices.find((d) => d.serial === serial);
    appendLine("detail", `切换到设备 ${dev ? deviceLabel(dev) : shortSerial(serial)}`);
    void refreshStatus();
  } catch {
    toast("选择设备失败：本地服务无响应", true);
  }
}

/** 只操作正在预览的手机。请求期间即使切换了顶栏设备，也不能把结果写到新手机上。 */
export function deviceToolBlock(): string {
  const serial = primarySerial();
  if (!state.connected || !serial || !state.devices.some(d => d.serial === serial)) return "请先连接并选择手机";
  if (state.running || state.starting || serialRunning(serial)) return "请等当前设备的任务结束";
  if (state.restoreTimeBusy || state.restoreLocaleBusy) return "正在应用设备设置";
  return "";
}

/** 把设备「自动设置日期和时间」开关恢复成开。
 *
 *  为什么需要用户手动点：后端跑重要日卡 / 频控顺延时会把 auto_time 置 0 并把
 *  设备日期跳到某个假日期，跑完不恢复。之后这台机器的系统时间一直停在那个
 *  假日期上，再跑航班 / 火车 / 节日这些按**真实日期**算窗口的卡就会全部落空，
 *  而且不报错、只是不出卡。以前这件事只能手工 adb，前端没有入口。
 *
 *  现在**所有卡**都是这个口径（后端见 main.py 的 _keep_time_after_run）：只要
 *  触发成功就把时钟留在触发时刻，收尾不恢复 auto_time。因为卡能看见的前提就是
 *  「设备时间还在那一刻」—— 带存活期的卡（通用音乐卡 / 视频卡 置顶 15 分钟、
 *  存在 60 分钟）一恢复就立刻过期消失，重要日 / 节日这类按日期定的卡也会错位。
 *  没出卡的场景仍会自动恢复。看完卡点这个按钮回到真实时间。 */
export async function restoreDeviceTime(): Promise<void> {
  const serial = primarySerial();
  if (!serial || deviceToolBlock()) return;
  state.restoreLocaleText = "";
  state.restoreTimeBusy = true;
  state.restoreTimeText = "正在恢复…";
  try {
    const r = await api.restoreTime(serial);
    if (serial !== primarySerial()) return;
    if (r.error) {
      state.restoreTimeText = r.error;
      toast("恢复设备时间失败：" + r.error, true);
      return;
    }
    const tzNote = r.time_zone_before === "0" ? "、自动设置时区" : "";
    if (r.ok) {
      const when = r.clock ? `，当前 ${r.clock}` : "";
      state.restoreTimeText = "已恢复自动校时" + when;
      toast("已恢复自动设置时间" + tzNote + when);
      appendLine("ok", `已恢复设备自动设置时间（auto_time=1）${tzNote}` + when);
    } else {
      state.restoreTimeText = `未生效（auto_time 读回 ${r.after || "空"}${r.time_zone_before === "0" ? `，auto_time_zone 读回 ${r.time_zone_after || "空"}` : ""}）`;
      toast("恢复设备时间未生效，请检查设备连接", true);
    }
    void refreshStatus();
  } catch (e) {
    if (serial !== primarySerial()) return;
    state.restoreTimeText = e instanceof ApiError ? e.message : "本地服务无响应";
    toast("恢复设备时间失败：" + state.restoreTimeText, true);
  } finally {
    state.restoreTimeBusy = false;
  }
}

/** 目标与场景参数独立，实际生效的地区变体以设备回读为准。 */
export async function restoreDeviceLocale(target: string, label: string): Promise<void> {
  const serial = primarySerial();
  if (!serial || !target || deviceToolBlock()) return;
  state.restoreTimeText = "";
  state.restoreLocaleBusy = true;
  state.restoreLocaleText = "正在设置为" + label + "…";
  try {
    const r = await api.restoreLocale(serial, target);
    if (serial !== primarySerial()) return;
    if (!r.ok || r.error) {
      state.restoreLocaleText = r.error || `切换未生效，当前为 ${r.after || "未知语言"}`;
      toast(state.restoreLocaleText, true);
      return;
    }
    const applied = label + (r.after ? " · " + r.after : "");
    state.restoreLocaleText = "已设置为" + applied;
    toast("系统语言已设置为" + applied);
    appendLine("ok", `系统语言：${r.before || "未知"} → ${applied}`);
    void refreshStatus();
    void fetchShot("语言切换后");
  } catch (e) {
    if (serial !== primarySerial()) return;
    state.restoreLocaleText = e instanceof ApiError ? e.message : "本地服务无响应";
    toast("设置系统语言失败：" + state.restoreLocaleText, true);
  } finally {
    state.restoreLocaleBusy = false;
  }
}

export async function launchScrcpy(): Promise<void> {
  try {
    const r = await api.scrcpy();
    if (r.error) toast(r.error, true);
    else toast("已启动 scrcpy");
  } catch {
    toast("启动 scrcpy 失败：本地服务无响应", true);
  }
}

/** 设备状态轮询：连上时 5 秒一次，断开时 3 秒一次（尽快发现插上） */
export function statusSchedule(): void {
  if (timer !== null) clearTimeout(timer);
  timer = window.setTimeout(async () => {
    if (!document.hidden) await refreshStatus();
    statusSchedule();
  }, lastConnected ? 5000 : 3000);
}

/** 设备徽标文字：优先显示机型名（如 Infinix X6765），拿不到再退回串号缩写。
 *  同一型号插两台时会带串号尾段，保证两台的徽标一定不同（见 deviceDisplayName）。 */
export function deviceLabel(d: DeviceEntry): string {
  return deviceDisplayName(d.label, d.model, d.serial, state.devices);
}
