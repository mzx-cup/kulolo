<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{
  value: number;
  label: string;
  active?: boolean;
  estimated?: boolean;
  tone?: string;
}>();
const percent = computed(() => Number.isFinite(props.value) ? Math.min(100, Math.max(0, Math.round(props.value * 100))) : 0);
</script>

<template>
  <span class="liquid-track" :class="[tone, { active, starting: active && !percent }]"
    role="progressbar" :aria-label="label" aria-valuemin="0" aria-valuemax="100"
    :aria-valuenow="percent" :aria-valuetext="(estimated ? '约 ' : '') + percent + '%'">
    <i :style="{ width: percent + '%' }" />
  </span>
</template>
