<script lang="ts">
import { computed, defineComponent } from "vue";
import { state } from "@/stores/core";
import { retryRun, declineRetry } from "@/actions/run";
import { useModal } from "@/lib/modal";

export default defineComponent({
  name: "ModalRetry",
  setup() {
    const { shown, hidden } = useModal(computed(() => state.retryOpen));
    /* 这张弹窗出现的条件已经变过一轮，文案要跟上：
       actions/run.ts 里只有「这张卡 retryable（会认 offset_months）且后端
       **这一轮没有自动换时间重试过**」才会弹。所以真正的原因是下面两种之一 ——
       a) 参数里把「自动重试」选成了「只跑一次」；
       b) 这张卡没登记频控周期（后端不知道该往后推多久）。
       以前这里写死「这张卡没有登记频控周期」，而 retryable 的 8 张重要日卡其实
       都登记了 freq=(month,1,3)，只有把自动重试关掉才会走到弹窗 —— 文案是错的。 */
    const why = computed(() => (state.cardFailText || "").trim());
    const cycle = computed(() => state.selected?.freq?.label ?? "一个周期");
    return { shown, hidden, retryRun, declineRetry, why, cycle };
  },
});
</script>

<template>
  <div id="retry" class="modal corner" :class="{ show: shown }" :hidden="hidden">
    <div class="modal-card tone-amber" role="dialog" aria-modal="false" aria-labelledby="retry-title">
      <span class="modal-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
          <path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1" /><path d="M3.5 4.2v5.2h5.2" />
        </svg>
      </span>
      <span class="eyebrow">retry&nbsp;·&nbsp;未触发</span>
      <h3 id="retry-title">要把时间往后挪再试一次吗？</h3>
      <p class="v-detail">
        <template v-if="why">没出卡的原因：{{ why }}<br /></template>
        <template v-else>这张卡这次没出来。<br /></template>
        这一轮后端没有自动换时间重试（自动重试被关掉了，或者这张卡没登记频控周期）。
        可以手动把设备日期顺延 {{ cycle }}，再完整跑一遍。
      </p>
      <div class="v-actions">
        <button id="btn-retry-yes" class="vbtn ok" type="button" @click="retryRun">重新触发</button>
        <button id="btn-retry-no" class="vbtn bad" type="button" @click="declineRetry">不再重试</button>
      </div>
    </div>
  </div>
</template>
