<script setup lang="ts">
import { computed } from "vue";
import { state } from "@/stores/core";
import { batch, shelfTab, steps, toggleShelf } from "@/actions/sequence";
import { consoleState } from "@/lib/consoleState";
import { useConsoleStatus } from "@/lib/consoleStatus";
import { setDockPage as go } from "@/actions/dock";
import { ui } from "@/lib/interface";
import { useFloatingDock } from "@/lib/useFloatingDock";

const { shell, moving, down, move, end, click, keys, reset } = useFloatingDock();
const { tone, busy, statusText, progressPct, toggle } = useConsoleStatus();
const running = computed(() => Object.values(state.multiRuns).filter(r => r?.running).length);
function openTasks() {
  shelfTab.value = null;
  ui.dialog = "tasks";
}
</script>

<template>
  <div class="dockbar">
    <div ref="shell" class="dockbar-shell" :class="{ moving }" @pointerdown="down" @pointermove="move"
      @pointerup="end" @pointercancel="end" @lostpointercapture="end" @click.capture="click">
      <span aria-hidden="true" class="dock-beads"><i/><i/><i/></span>
      <button type="button" class="dock-grip" aria-label="移动 Dock，方向键微调，Home 复位" title="拖动 Dock · 双击复位 · 方向键微调"
        @dblclick="reset" @keydown="keys" @click="!$event.detail && reset()">
        <svg viewBox="0 0 12 20" fill="currentColor" aria-hidden="true"><circle v-for="n in 6" :key="n" :cx="n%2 ? 3 : 9" :cy="4 + Math.floor((n-1)/2)*6" r="1.4"/></svg>
      </button>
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
        <span class="ink-wake" :class="{ right: state.dockPage === 'dismiss' }" aria-hidden="true" />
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
        </div>
      </template>
      <button id="dock-tasks" type="button" class="dock-tasks" aria-haspopup="dialog" aria-controls="tasks-dialog"
        :aria-expanded="ui.dialog === 'tasks'" :title="running ? running + ' 台正在运行 · 打开任务中心' : '任务中心 · 编排卡片和管理设备'" @click="openTasks">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/><path d="M10 6h6q2 0 2 2v6M14 18H8q-2 0-2-2v-6"/></svg>
        <span>任务<span class="dock-detail">中心</span></span>
        <b v-if="running || steps.length" :class="{ live: running || batch.active }">{{ running ? running + '台' : steps.length }}</b>
      </button>
    </div>
  </div>
</template>
