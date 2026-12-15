<script lang="ts">
import { computed, defineComponent } from "vue";
import { state } from "@/stores/core";
import {
  anyRunning,
  multiPause,
  multiStop,
  multiRows,
  viewDevice,
} from "@/actions/multi";
import { toast } from "@/actions/toast";

/** 右下角的多机进度浮层：哪台机型正在跑哪张卡、跑到哪了。
 *
 *  设备选择在组合面板完成，此处只保留运行进度、结果和单机控制。
 *
 *  为什么用环形而不是长条
 *  --------------------
 *  一台设备一行，行高被压得很紧，长条只能做到 4px 粗，看不出进度；
 *  环形同样占位却能塞下百分比，还能用颜色（琥珀/玉色/铁锈）直接表达
 *  「跑着 / 成了 / 挂了」。折叠起来只剩一个小球，不挡右下角。
 */
const R = 13;
const C = 2 * Math.PI * R;

export default defineComponent({
  name: "MultiRunDock",
  setup() {
    const rows = computed(() => multiRows());
    const running = computed(() => rows.value.filter((r) => r.running).length);
    const total = computed(() => state.devices.length || rows.value.length);
    const recentlyDone = computed(() => {
      const now = Date.now() / 1000;
      return Object.values(state.multiRuns).some(
        (r) => r && !r.running && r.finished_at && now - r.finished_at < 180,
      );
    });
    const visible = computed(() => {
      if (!rows.value.length) return false;
      return anyRunning() || recentlyDone.value;
    });

    function dash(p: number): string {
      const off = C * (1 - Math.max(0, Math.min(1, p)));
      return `${C.toFixed(2)} ${off.toFixed(2)}`;
    }

    function toggle(): void {
      state.multiDockOpen = !state.multiDockOpen;
    }

    /** 切主视图：顺手说一句去哪儿了，否则点完界面悄悄变了都不知道 */
    function focus(serial: string): void {
      if (serial === state.selectedSerial) return;
      const row = rows.value.find((r) => r.serial === serial);
      void viewDevice(serial);
      toast(`主视图切到 ${row?.label ?? serial}`);
    }

    const ballTitle = computed(() =>
      running.value
        ? `${running.value} 台正在运行，点开看详情`
        : "多机运行状态，点开看详情",
    );

    return {
      state, rows, running, total, visible, ballTitle, R, C,
      dash, toggle, focus, multiPause, multiStop,
    };
  },
});
</script>

<template>
  <section v-if="visible" class="mdock" :class="{ folded: !state.multiDockOpen }" aria-label="多机运行状态">
    <button
      v-if="!state.multiDockOpen"
      class="mdock-ball"
      type="button"
      :title="ballTitle"
      @click="toggle"
    >
      <span class="mdock-ball-num">{{ running }}<i>/{{ total }}</i></span>
      <span class="mdock-ball-ring" aria-hidden="true" />
    </button>

    <template v-else>
      <header class="mdock-head">
        <span class="mdock-title">多机运行</span>
        <span class="mdock-count">{{ running }}/{{ total }}</span>
        <button class="mdock-fold" type="button" title="收起" aria-label="收起" @click="toggle">
          <svg viewBox="0 0 12 12" aria-hidden="true">
            <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </button>
      </header>

      <ul class="mdock-list">
        <li
          v-for="r in rows"
          :key="r.serial"
          class="mdock-row"
          :class="[r.tone, { on: r.serial === state.selectedSerial, off: r.offline }]"
        >
          <button class="mdock-main" type="button" :title="`${r.label} · ${r.serial}`" @click="focus(r.serial)">
            <span class="mdock-ring" aria-hidden="true">
              <svg viewBox="0 0 32 32">
                <circle class="track" cx="16" cy="16" :r="R" />
                <circle
                  class="fill"
                  cx="16"
                  cy="16"
                  :r="R"
                  :stroke-dasharray="dash(r.progress)"
                  transform="rotate(-90 16 16)"
                />
              </svg>
              <span class="mdock-pct">{{ Math.round(r.progress * 100) }}</span>
            </span>
            <span class="mdock-txt">
              <span class="mdock-dev">{{ r.label }}<i v-if="r.offline" class="mdock-off" title="这台已经不在 adb 在线列表里">已断开</i></span>
              <span class="mdock-card">{{ r.title }}</span>
            </span>
          </button>

          <span class="mdock-state" :title="r.detail">{{ r.text }}</span>

          <span v-if="r.running" class="mdock-acts">
            <button
              class="mdock-btn"
              type="button"
              :title="r.paused ? '继续' : '暂停'"
              :aria-label="r.paused ? '继续' : '暂停'"
              @click="multiPause(r.serial)"
            >
              <svg v-if="r.paused" viewBox="0 0 12 12" aria-hidden="true">
                <path d="M3 2.2 9.6 6 3 9.8Z" fill="currentColor" />
              </svg>
              <svg v-else viewBox="0 0 12 12" aria-hidden="true">
                <rect x="3" y="2.4" width="2.2" height="7.2" rx="0.8" fill="currentColor" />
                <rect x="6.8" y="2.4" width="2.2" height="7.2" rx="0.8" fill="currentColor" />
              </svg>
            </button>
            <button class="mdock-btn danger" type="button" title="结束" aria-label="结束" @click="multiStop(r.serial)">
              <svg viewBox="0 0 12 12" aria-hidden="true">
                <rect x="3" y="3" width="6" height="6" rx="1.1" fill="currentColor" />
              </svg>
            </button>
          </span>
        </li>
      </ul>
    </template>
  </section>
</template>
