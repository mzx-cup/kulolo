/** 检查更新：查版本 → 展示差集 → 一键下载替换重启。
 *
 *  为什么单独一个 action 文件：浮层组件只负责画，状态机和轮询放这里，
 *  和 run.ts / device.ts 的分工一致（core 存数据，actions 放逻辑）。
 *
 *  前端不自己算「哪个文件变了」—— 后端 updater.plan() 已经按 sha256 比过，
 *  这里只把 files/bytes 两个数字显示出来，让用户知道「这次只下 7 MB」。
 */
import { reactive } from "vue";
import { state } from "@/stores/core";
import { api, ApiError } from "@/lib/api";
import type { UpdateCheckResponse, UpdateStatusResponse } from "@/types/api";
import { toast } from "./toast";

/** 最近一次检查的结果；null = 还没查过。
 *  必须是 reactive：组件直接绑这里的字段，普通对象改了不会触发重渲染。 */
export const updateInfo = reactive({
  current: "",
  frozen: false,
  installRoot: "",
  check: null as UpdateCheckResponse | null,
  status: null as UpdateStatusResponse | null,
  checking: false,
  applying: false,
  error: "",
});

export function fmtBytes(n: number): string {
  if (!n || n < 0) return "0 B";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

/** 打开浮层并顺带查一次版本号（查更新要读网络，等用户点按钮再做）。 */
export async function openUpdate(): Promise<void> {
  state.updateOpen = true;
  updateInfo.error = "";
  if (!updateInfo.current) {
    try {
      const v = await api.version();
      updateInfo.current = v.version;
      updateInfo.frozen = v.frozen;
      updateInfo.installRoot = v.install_root;
    } catch {
      /* 版本号读不到不影响浮层：显示「未知版本」即可 */
    }
  }
}

const AUTO_KEY = "ui.updateCheckedAt";
const AUTO_GAP_MS = 6 * 60 * 60 * 1000;

/** 启动时静默查一次（6 小时内只查一次），有新版本就在顶栏按钮上点一个红点。
 *
 *  之所以要节流：渠道在共享盘上，断网/在家办公时 SMB 读清单要等超时（几十秒）。
 *  每次刷新页面都去读一遍会把服务端的请求线程占满。存在 sessionStorage 而不是
 *  localStorage：新开浏览器算一次新的，够用了。
 */
export async function autoCheckUpdate(): Promise<void> {
  try {
    const last = Number(sessionStorage.getItem(AUTO_KEY) || "0");
    if (Date.now() - last < AUTO_GAP_MS) return;
    sessionStorage.setItem(AUTO_KEY, String(Date.now()));
  } catch {
    return;
  }
  try {
    const v = await api.version();
    updateInfo.current = v.version;
    updateInfo.frozen = v.frozen;
    updateInfo.installRoot = v.install_root;
    if (!v.frozen) return;      // 源码直跑没有更新渠道，别去读共享盘
    updateInfo.check = await api.updateCheck();
  } catch {
    /* 静默失败：只是一个提示红点，不该打扰用户 */
  }
}

export async function checkUpdate(): Promise<void> {
  if (updateInfo.checking || updateInfo.applying) return;
  updateInfo.checking = true;
  updateInfo.error = "";
  try {
    updateInfo.check = await api.updateCheck();
  } catch (err) {
    updateInfo.check = null;
    updateInfo.error = err instanceof ApiError ? `检查失败（${err.status}）` : "检查失败";
  } finally {
    updateInfo.checking = false;
  }
}

/** 开始更新。后端在后台线程里做，这里轮询 status 直到 done/error/进程重启。 */
export async function applyUpdate(): Promise<void> {
  if (updateInfo.applying) return;
  updateInfo.applying = true;
  updateInfo.error = "";
  try {
    const r = await api.updateApply(true);
    if (r.error) {
      updateInfo.error = r.error;
      updateInfo.applying = false;
      return;
    }
    toast("开始下载更新…");
  } catch (err) {
    updateInfo.error = err instanceof ApiError ? `开始更新失败（${err.status}）` : "开始更新失败";
    updateInfo.applying = false;
    return;
  }

  /* 轮询到完成。进程重启时连接会断几秒，fetch 抛错是预期内的 —— 不要一断
     就放弃，那正好发生在「文件已经换好、正在拉起新进程」的时候，放弃等于
     前功尽弃。断连期间按「正在重启」显示，继续盯；新进程起来后会用
     `.update-done.json` 把状态补成 done，这里就能正常收尾。
     最多盯 5 分钟，超时就把控制权还回去，别让按钮永远转圈。 */
  const deadline = Date.now() + 5 * 60 * 1000;
  const restarting: UpdateStatusResponse = {
    state: "restarting", detail: "正在重启到新版本…", done: 0, total: 0,
    bytes_done: 0, bytes_total: 0, target: "",
  };
  let downSince = 0;
  while (Date.now() < deadline) {
    await new Promise((r) => window.setTimeout(r, 400));
    let st: UpdateStatusResponse;
    try {
      st = await api.updateStatus();
      downSince = 0;                       // 连上了，重置断连计时
    } catch {
      // 断开超过 90 秒还没起来，说明重启失败（或被安全软件拦了），别再装死。
      if (!downSince) downSince = Date.now();
      else if (Date.now() - downSince > 90_000) {
        updateInfo.applying = false;
        updateInfo.error = "更新已替换文件，但程序没能自动重启。请手动再打开程序。";
        return;
      }
      updateInfo.status = restarting;
      continue;
    }
    updateInfo.status = st;
    if (st.state === "done") {
      updateInfo.applying = false;
      toast(st.detail || "已更新到最新版本");
      try {
        // 版本号变了（重启后是新进程），把「当前版本」也刷新一下，
        // 否则浮层还显示旧版本、看起来像没更新成功。
        const v = await api.version();
        updateInfo.current = v.version;
        updateInfo.frozen = v.frozen;
        updateInfo.installRoot = v.install_root;
        updateInfo.check = await api.updateCheck();
      } catch {
        /* 忽略 */
      }
      return;
    }
    if (st.state === "error") {
      updateInfo.applying = false;
      updateInfo.error = st.detail || "更新失败";
      return;
    }
  }
  updateInfo.applying = false;
  updateInfo.error = "更新超时，请查看程序窗口里的日志";
}
