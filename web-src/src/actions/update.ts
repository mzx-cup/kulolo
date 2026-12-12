import { reactive } from "vue";
import { state } from "@/stores/core";
import { api, ApiError } from "@/lib/api";
import type { UpdateCheckResponse, UpdateStatusResponse } from "@/types/api";
import { toast } from "./toast";

const CHECK_KEY = "ui.updateAutoCheck";
const DOWNLOAD_KEY = "ui.updateAutoDownload";
const LAST_KEY = "ui.updateCheckedAt";
const SOURCE_KEY = "ui.updateSource";
const AUTO_GAP_MS = 6 * 60 * 60 * 1000;

function savedBoolean(key: string, fallback: boolean): boolean {
  try { const value = localStorage.getItem(key); return value === null ? fallback : value === "true"; }
  catch { return fallback; }
}

function savedSource(): "github" | "share" {
  try { return localStorage.getItem(SOURCE_KEY) === "share" ? "share" : "github"; }
  catch { return "github"; }
}

export const updateInfo = reactive({
  current: "", frozen: false, installRoot: "",
  check: null as UpdateCheckResponse | null,
  status: null as UpdateStatusResponse | null,
  checking: false, applying: false,
  autoCheck: savedBoolean(CHECK_KEY, true),
  autoDownload: savedBoolean(DOWNLOAD_KEY, false),
  source: savedSource(),
  error: "",
});

export async function setUpdateSource(source: "github" | "share"): Promise<void> {
  if (updateInfo.source === source || updateInfo.applying || updateInfo.checking) return;
  if (["downloading", "downloaded", "applying", "ready_to_restart", "restarting"].includes(updateInfo.status?.state || "")) return;
  updateInfo.source = source;
  updateInfo.check = null;
  updateInfo.error = "";
  try { localStorage.setItem(SOURCE_KEY, source); } catch { /* Storage may be disabled. */ }
  await checkUpdate();
}

export function setAutoCheck(value: boolean): void {
  updateInfo.autoCheck = value;
  if (!value) updateInfo.autoDownload = false;
  try {
    localStorage.setItem(CHECK_KEY, String(value));
    localStorage.setItem(DOWNLOAD_KEY, String(updateInfo.autoDownload));
  } catch { /* Storage may be disabled. */ }
}

export function setAutoDownload(value: boolean): void {
  updateInfo.autoDownload = value;
  if (value) updateInfo.autoCheck = true;
  try {
    localStorage.setItem(CHECK_KEY, String(updateInfo.autoCheck));
    localStorage.setItem(DOWNLOAD_KEY, String(value));
  } catch { /* Storage may be disabled. */ }
  if (value && updateInfo.check?.newer && updateInfo.status?.state !== "downloaded"
      && updateInfo.status?.state !== "ready_to_restart") void downloadUpdate();
}

export function fmtBytes(n: number): string {
  if (!n || n < 0) return "0 B";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
}

async function loadVersion(): Promise<void> {
  const v = await api.version();
  updateInfo.current = v.version;
  updateInfo.frozen = v.frozen;
  updateInfo.installRoot = v.install_root;
}

function sameStatus(a: UpdateStatusResponse | null, b: UpdateStatusResponse): boolean {
  return !!a && a.state === b.state && a.detail === b.detail && a.done === b.done && a.total === b.total
    && a.bytes_done === b.bytes_done && a.bytes_total === b.bytes_total && a.target === b.target;
}

function applyStatus(status: UpdateStatusResponse): void {
  // 状态没变就原样留着，别每 450ms 换一个对象把整棵响应式树和动画重跑一遍。
  if (sameStatus(updateInfo.status, status)) return;
  updateInfo.status = status;
}

export async function refreshUpdateStatus(): Promise<void> {
  try { applyStatus(await api.updateStatus()); } catch { /* Backend may be restarting. */ }
}

export async function openUpdate(): Promise<void> {
  state.updateOpen = true;
  updateInfo.error = "";
  await refreshUpdateStatus();
  if (!updateInfo.current) {
    try { await loadVersion(); } catch { /* Keep the dialog usable offline. */ }
  }
}

export async function autoCheckUpdate(): Promise<void> {
  try { await loadVersion(); } catch { return; }
  if (!updateInfo.frozen) return;
  await refreshUpdateStatus();
  if (!updateInfo.autoCheck) return;
  try {
    const last = Number(sessionStorage.getItem(`${LAST_KEY}:${updateInfo.source}`) || "0");
    if (Date.now() - last < AUTO_GAP_MS) return;
    sessionStorage.setItem(`${LAST_KEY}:${updateInfo.source}`, String(Date.now()));
  } catch { /* Check anyway when session storage is unavailable. */ }
  await checkUpdate(true);
}

export async function checkUpdate(silent = false): Promise<void> {
  if (updateInfo.checking || updateInfo.applying) return;
  updateInfo.checking = true;
  updateInfo.error = "";
  try {
    updateInfo.check = await api.updateCheck(updateInfo.source);
    if (updateInfo.check.newer && updateInfo.autoDownload && updateInfo.frozen
        && !["downloading", "downloaded", "applying", "ready_to_restart", "restarting"].includes(updateInfo.status?.state || "")) {
      await downloadUpdate();
    }
  } catch (err) {
    if (!silent) updateInfo.error = err instanceof ApiError ? `检查失败（${err.status}）` : "检查失败";
  } finally { updateInfo.checking = false; }
}

async function startAndPoll(start: () => Promise<{ error?: string }>, terminal: string[]): Promise<void> {
  if (updateInfo.applying) return;
  updateInfo.applying = true;
  updateInfo.error = "";
  try {
    const result = await start();
    if (result.error) throw new Error(result.error);
    const deadline = Date.now() + 20 * 60 * 1000;
    while (Date.now() < deadline) {
      await new Promise((resolve) => window.setTimeout(resolve, 450));
      const status = await api.updateStatus();
      applyStatus(status);
      if (status.state === "error") throw new Error(status.detail || "更新失败");
      if (terminal.includes(status.state)) return;
    }
    throw new Error("操作超时，请稍后重试");
  } catch (err) {
    updateInfo.error = err instanceof Error ? err.message : "更新操作失败";
    await refreshUpdateStatus();
  } finally { updateInfo.applying = false; }
}

export async function downloadUpdate(): Promise<void> {
  if (!updateInfo.frozen) return;
  await startAndPoll(() => api.updateDownload(updateInfo.source), ["downloaded", "done"]);
  if (updateInfo.status?.state === "downloaded") toast("更新包下载好啦");
}

export async function prepareUpdate(): Promise<void> {
  await startAndPoll(api.updatePrepare, ["ready_to_restart"]);
  if (updateInfo.status?.state === "ready_to_restart") toast("安装准备好啦，点击重启完成更新");
}

export async function restartUpdate(): Promise<void> {
  if (updateInfo.applying) return;
  updateInfo.error = "";
  try {
    const result = await api.updateRestart();
    if (result.error) throw new Error(result.error);
    updateInfo.status = { ...updateInfo.status!, state: "restarting", detail: "正在重启并安装更新…" };
  } catch (err) { updateInfo.error = err instanceof Error ? err.message : "重启失败"; }
}
