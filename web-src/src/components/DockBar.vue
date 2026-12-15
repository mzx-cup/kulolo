<script lang="ts">
import { defineComponent } from "vue";
import { state } from "@/stores/core";
import { batch, shelfTab, toggleShelf } from "@/actions/sequence";
import { consoleState } from "@/lib/consoleState";
import { useConsoleStatus } from "@/lib/consoleStatus";
import { setDockPage } from "@/actions/dock";

/** 底部 dock：触发 / 卡片 是两个页面的切换器（不是动作按钮）。
 *  当前页高亮，下方滑块跟着走，页面切换动画在 App.vue 的 <Transition> 里。 */
export default defineComponent({
  name: "DockBar",
  setup() {
    function go(page: "trigger" | "dismiss"): void {
      setDockPage(page);
    }
    return { state, go, consoleState, shelfTab, toggleShelf, batch, ...useConsoleStatus() };
  },
});
</script>

<template>
  <div class="dockbar">
    <div class="dockbar-shell">
      <div class="dock-tabs" role="tablist" aria-label="页面切换">
        <button class="dock-btn is-trigger" type="button" role="tab"
          :aria-selected="state.dockPage === 'trigger'"
          :class="{ on: state.dockPage === 'trigger' }" @click="go('trigger')">
          <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
            <path d="M9 6.5 18 12l-9 5.5z" />
          </svg>
          <span>触发</span>
        </button>
        <button class="dock-btn is-dismiss" type="button" role="tab"
          :aria-selected="state.dockPage === 'dismiss'"
          :class="{ on: state.dockPage === 'dismiss' }" @click="go('dismiss')">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
            stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <rect x="4" y="5" width="16" height="14" rx="3" />
            <path d="M8 14l2.7-3 2.2 2.2L15 11l2 3" />
          </svg>
          <span>卡片</span>
        </button>
        <span class="dock-ink" :class="{ right: state.dockPage === 'dismiss' }" aria-hidden="true" />
      </div>
      <template v-if="state.dockPage === 'trigger' && consoleState.mode !== 'inline'">
        <span class="dock-divider" aria-hidden="true" />
        <button type="button" class="dock-console" aria-controls="execution-console"
          :aria-expanded="consoleState.mode !== 'folded'"
          :title="(consoleState.mode === 'folded' ? '展开' : '收起') + '控制台 · ' + (state.selected?.title || '未选择卡片')"
          @click="toggle">
          <i class="console-dot" :class="tone" aria-hidden="true" />
          <span>控制台</span>
          <span class="dock-state" :class="tone">{{ busy && !state.paused && !state.starting ? (state.countdown || progressPct + '%') : statusText }}</span>
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
            <path d="m4 10 4-4 4 4" />
          </svg>
        </button>
      </template>
      <template v-else-if="state.dockPage === 'trigger'">
        <span class="dock-divider" aria-hidden="true" />
        <div class="dock-tools">
          <button id="dock-favorites" type="button" aria-controls="shelf-favorites" :aria-expanded="shelfTab === 'favorites'" @click="toggleShelf('favorites')">
            <span aria-hidden="true">♡</span> 收藏
          </button>
          <button id="dock-tasks" type="button" aria-controls="shelf-tasks" :aria-expanded="shelfTab === 'tasks'" @click="toggleShelf('tasks')">
            <i v-if="batch.active" class="console-dot doing" />组合任务
          </button>
        </div>
      </template>
    </div>
  </div>
</template>
