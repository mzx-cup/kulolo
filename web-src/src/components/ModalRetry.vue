<script lang="ts">
import { computed, defineComponent } from "vue";
import { state } from "@/stores/core";
import { retryRun, declineRetry } from "@/actions/run";
import { useModal } from "@/lib/modal";

export default defineComponent({
  name: "ModalRetry",
  setup() {
    const { shown, hidden } = useModal(computed(() => state.retryOpen));
    /* 这张弹窗现在只在一种情况下出现：这张卡没有登记频控周期（后端不知道
       该往后推多久），所以它不敢自作主张替用户改时间。因此文案必须把
       「为什么没出」和「往后推一个周期」都说清楚，而不是笼统地说
       「多半是触发过了」—— 后者在大多数情况下是错的。 */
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
        这张卡没有登记频控周期，所以没有自动改时间。可以手动把设备日期顺延 {{ cycle }}，
        再完整跑一遍。
      </p>
      <div class="v-actions">
        <button id="btn-retry-yes" class="vbtn ok" type="button" @click="retryRun">重新触发</button>
        <button id="btn-retry-no" class="vbtn bad" type="button" @click="declineRetry">不再重试</button>
      </div>
    </div>
  </div>
</template>
