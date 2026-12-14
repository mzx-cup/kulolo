<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { state } from "@/stores/core";
import { updateInfo, openUpdate, fmtBytes } from "@/actions/update";
import { pickMascotPose } from "@/lib/mascot";

// 悬浮条每次出现时随机挑一个动作，整段只放它。
// 注意 <UpdateDock /> 在 App.vue 里是常驻挂载的，v-if 在里层的 button 上，
// 所以不能只在 setup 里抽一次 —— 那会变成「整个会话永远同一个动作」。
const pose = ref(pickMascotPose());
const poseStyle = computed(() => ({
  "--pose-row": String(pose.value.row),
  "--pose-frames": String(pose.value.frames),
  animationDuration: pose.value.seconds + "s",
  animationTimingFunction: "steps(" + pose.value.frames + ")",
}));

const status = computed(() => updateInfo.status);
const visible = computed(() => !state.updateOpen && ["downloading", "downloaded", "ready_to_restart", "error"].includes(status.value?.state || ""));
const percent = computed(() => {
  const s = status.value;
  return s?.bytes_total ? Math.min(100, Math.round(s.bytes_done / s.bytes_total * 100)) : 0;
});
const title = computed(() => status.value?.state === "downloading" ? "Codi 正在后台下载" :
  status.value?.state === "error" ? "更新遇到问题" : "更新包已准备好");
watch(visible, (v) => { if (v) pose.value = pickMascotPose(); });
</script>

<template>
  <button v-if="visible" class="update-dock" type="button" @click="openUpdate" aria-label="打开更新进度">
    <span class="update-dock-mascot" aria-hidden="true"><i :style="poseStyle" /></span>
    <span class="update-dock-body">
      <strong>{{ title }}</strong>
      <small>{{ status?.detail || '正在准备更新' }}</small>
      <span v-if="status?.state === 'downloading'" class="update-dock-track" role="progressbar" :aria-valuenow="percent" aria-valuemin="0" aria-valuemax="100">
        <i :style="{ width: percent + '%' }" />
      </span>
      <small v-if="status?.state === 'downloading' && status.bytes_total">{{ percent }}% · {{ fmtBytes(status.bytes_done) }} / {{ fmtBytes(status.bytes_total) }}</small>
    </span>
  </button>
</template>
