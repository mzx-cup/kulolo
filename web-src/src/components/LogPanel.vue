<script lang="ts">
import { computed, defineComponent, ref } from "vue";
import { toast } from "@/actions/toast";
import { state } from "@/stores/core";
import { clearLog } from "@/actions/session";
import { refs } from "@/lib/refs";

export default defineComponent({
  name: "LogPanel",
  setup() {
    const countText = computed(() => (state.logs.length ? `${state.logs.length} 行` : ""));
    const errorsOnly = ref(false);
    const lines = computed(() => errorsOnly.value ? state.logs.filter(l => l.kind === "err") : state.logs);
    async function copy() {
      try {
        await navigator.clipboard.writeText(lines.value.map(l => l.ts + "  " + l.text).join("\n"));
        toast("已复制可见日志");
      } catch { toast("无法访问剪贴板，请手动选择日志复制", true); }
    }
    return { state, countText, clearLog, lines, errorsOnly, copy };
  },
  mounted() {
    refs.logEl = this.$refs.box as HTMLElement;
  },
});
</script>

<template>
  <section class="panel log-panel reveal" style="--i: 2">
    <div class="panel-head">
      <div class="panel-title">
        <h3>运行日志</h3>
        <span id="logcount" class="head-note">{{ countText }}</span>
      </div>
      <div class="log-tools">
        <button class="log-chip" type="button" :aria-pressed="errorsOnly" @click="errorsOnly = !errorsOnly">仅错误</button>
        <button class="log-chip" type="button" :disabled="!lines.length" @click="copy">复制</button>
      <button id="btn-clear-log" class="icon-btn sm" type="button" title="清空日志" aria-label="清空日志" @click="clearLog">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M4 7h16M9 7V5h6v2M7 7l.8 12h8.4L17 7M10 11v4M14 11v4" />
        </svg>
      </button>
      </div>
    </div>
    <div id="log" ref="box" class="log" role="log" aria-live="polite">
      <p v-if="!lines.length" class="log-empty">{{ errorsOnly ? "暂无错误日志" : "等待运行，日志将在这里实时更新" }}</p>
      <div v-for="l in lines" :key="l.id" class="logline" :class="l.kind">
        <span class="ts">{{ l.ts }}</span><span class="msg">{{ l.text }}</span>
      </div>
    </div>
  </section>
</template>
