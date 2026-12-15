import { state } from "@/stores/core";
import type { ScenarioView } from "@/types/api";
import { STORAGE_KEYS, readText } from "@/lib/storage";
import { api } from "@/lib/api";
import { buildGroups, currentVisible, loadPrefs, selectScenario, applyInitialCollapse } from "./catalog";
import { loadDockPage, loadDismissObs } from "./dock";
import { syncMetaColor } from "./theme";
import { toast } from "./toast";
import { loadRunHistory } from "./analytics";

/** 首次加载：拉场景 → 建分组 → 恢复上次选中的那个。 */

export function initTheme(): void {
  loadPrefs();
  /* dock 页码（触发/消失）与消失检测记录一并恢复 */
  loadDockPage();
  loadDismissObs();
  loadRunHistory();
  const saved = readText(STORAGE_KEYS.theme) ?? "dark";
  const valid = ["dark", "light", "rose", "mint", "violet", "midnight"];
  const t = (valid.includes(saved) ? saved : "dark") as "dark" | "light" | "rose" | "mint" | "violet" | "midnight";
  state.theme = t;
  document.documentElement.dataset.theme = t;
  /* 颜色只认 applyTheme 里那一份 META_COLOR，别再抄一遍 */
  syncMetaColor(t);
}

export async function loadScenarios(): Promise<void> {
  state.loading = true;
  state.loadError = "";

  let list: ScenarioView[] = [];
  try {
    const data = await api.scenarios();
    list = Array.isArray(data.scenarios) ? (data.scenarios as ScenarioView[]) : [];
  } catch {
    state.loading = false;
    state.loadError = "连不上本地服务，请确认 python main.py 仍在运行。";
    toast("读取场景列表失败", true);
    return;
  }

  if (!list.length) {
    state.loading = false;
    state.loadError = "服务没有返回任何场景。";
    return;
  }

  state.scenarios = list;
  buildGroups();

  if (state.activeFilter !== "all" && !state.groups.some((g) => g.name === state.activeFilter)) {
    state.activeFilter = "all";
  }
  state.recent = state.recent.filter((id) => state.scenarios.some((s) => s.id === id));

  const saved = readText(STORAGE_KEYS.last);
  const pick = state.scenarios.find((s) => s.id === saved) || state.scenarios[0];
  state.loading = false;
  /* memory: false —— 启动恢复的是全局「上次选的场景」，不能当成
     「当前这台设备停在哪儿」记进按串号的停留记录里。 */
  selectScenario(pick.id, { silent: true, force: true, memory: false });

  /* 首次访问时各分类默认展开（用户要的）；这里只负责把「默认全展开」
     落盘，免得下次刷新又被当成首次。 */
  applyInitialCollapse();
}

export { currentVisible };
