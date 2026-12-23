import { state } from "@/stores/core";
import type { RunHistoryItem } from "@/stores/core";
import type { RunSnapshot } from "@/types/api";
import { STORAGE_KEYS, readJSON } from "@/lib/storage";
import { api } from "@/lib/api";
import { toast } from "./toast";

let loading: Promise<void> | null = null;
let lastRead = 0;

/** Backend is authoritative; old browser records are migrated once, only on success. */
export function loadRunHistory(): Promise<void> {
  if (loading) return loading;
  loading = (async () => {
    try {
      const old = readJSON<RunHistoryItem[]>(STORAGE_KEYS.runHistory, []);
      const data = Array.isArray(old) && old.length
        ? await api.migrateRunHistory(old.slice(-800)) : await api.runHistory();
      // 轮询返回相同数据时保留图表当前缩放和悬停状态。
      if (JSON.stringify(state.runHistory) !== JSON.stringify(data.records)) state.runHistory = data.records;
      if (Array.isArray(old) && old.length) {
        try { localStorage.removeItem(STORAGE_KEYS.runHistory); } catch { /* retry migration safely */ }
      }
      lastRead = Date.now();
    } catch {
      toast("历史记录读取失败，请确认后端已更新并重启；已有数据仍保留在本地文件。", true);
    }
  })().finally(() => { loading = null; });
  return loading;
}

export function syncRunHistory(runs?: Record<string, RunSnapshot>): void {
  if (!runs || Date.now() - lastRead < 5000) return;
  if (Object.values(runs).some(r => !r.running && (r.result || r.error))) {
    lastRead = Date.now();
    void loadRunHistory();
  }
}

export function exportRunHistory(records: RunHistoryItem[] = state.runHistory): void {
  const blob = new Blob([JSON.stringify({ version: 1, exportedAt: new Date().toISOString(), records }, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `card-history-${new Date().toISOString().slice(0, 10)}.json`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
