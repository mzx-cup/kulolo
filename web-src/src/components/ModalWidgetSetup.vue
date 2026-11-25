<script setup lang="ts">
import { computed } from "vue";
import { state } from "@/stores/core";
import { labelOf } from "@/actions/multi";
import { useModal } from "@/lib/modal";

const open = computed(() => state.widgetSetupOpen && state.widgetSetupSerial === state.selectedSerial);
const { shown, hidden } = useModal(open);
const deviceName = computed(() => state.widgetSetupSerial ? labelOf(state.widgetSetupSerial) : "当前手机");
function dismiss(): void {
  state.widgetSetupOpen = false;
}
</script>

<template>
  <div class="modal" :class="{ show: shown }" :hidden="hidden" @click.self="dismiss">
    <div class="modal-card tone-amber" role="dialog" aria-modal="true" aria-labelledby="widget-setup-title">
      <span class="eyebrow">{{ deviceName }}</span>
      <h3 id="widget-setup-title">请先添加 4×2 智慧建议</h3>
      <p class="v-detail">{{ state.widgetSetupPrompt }}</p>
      <p class="v-detail">本次任务已停止。添加完成后点击“一键运行”，程序会重新检查桌面。</p>
      <details v-if="state.widgetSetupDetail" class="v-detail">
        <summary>查看未能自动添加的原因</summary>
        <p>{{ state.widgetSetupDetail }}</p>
      </details>
      <div class="v-actions">
        <button class="vbtn plain" type="button" @click="dismiss">知道了，先去添加</button>
      </div>
    </div>
  </div>
</template>
