<script lang="ts">
import { computed, defineComponent, onBeforeUnmount, ref, watch } from "vue";
import { state } from "@/stores/core";
import LiquidProgress from "./LiquidProgress.vue";
import { useModal } from "@/lib/modal";
import { pickMascotPose, type MascotPose } from "@/lib/mascot";
import {
  updateInfo, checkUpdate, downloadUpdate, prepareUpdate, restartUpdate,
  setAutoCheck, setAutoDownload, setUpdateSource, fmtBytes,
} from "@/actions/update";

export default defineComponent({
  name: "ModalUpdate",
  components: { LiquidProgress },
  setup() {
    const { shown, hidden } = useModal(computed(() => state.updateOpen));
    const st = computed(() => updateInfo.status);
    const phase = computed(() => st.value?.state || "idle");
    const busy = computed(() => updateInfo.applying || ["downloading", "applying", "restarting"].includes(phase.value));
    const pct = computed(() => {
      const s = st.value;
      if (!s) return 0;
      if (s.bytes_total > 0) return Math.min(100, Math.round(s.bytes_done / s.bytes_total * 100));
      return s.total > 0 ? Math.min(100, Math.round(s.done / s.total * 100)) : 0;
    });
    // 小人不再跟着状态换动作：状态每 450ms 轮询一次，来回切动作看着很闹。
    // 改成每次打开弹窗随机挑一个动作，整段只放它。
    const pose = ref<MascotPose>(pickMascotPose());
    const poseStyle = computed(() => ({
      "--pose-row": String(pose.value.row),
      "--pose-frames": String(pose.value.frames),
      animationDuration: pose.value.seconds + "s",
      animationTimingFunction: `steps(${pose.value.frames})`,
    }));
    const stopPose = watch(() => state.updateOpen, (open) => {
      if (open) pose.value = pickMascotPose();
    });
    onBeforeUnmount(stopPose);
    function dismiss(): void { if (!["applying", "restarting"].includes(phase.value)) state.updateOpen = false; }
    return { shown, hidden, dismiss, updateInfo, checkUpdate, downloadUpdate,
      prepareUpdate, restartUpdate, setAutoCheck, setAutoDownload, fmtBytes,
      setUpdateSource,
      st, phase, busy, pct, poseStyle };
  },
});
</script>

<template>
  <div id="update-modal" class="modal" :class="{ show: shown }" :hidden="hidden"
    data-dismissible="true" @click.self="dismiss">
    <div class="modal-card upd-card" role="dialog" aria-modal="true" aria-labelledby="upd-title">
      <div class="upd-hero">
        <div class="upd-mascot-wrap" aria-hidden="true">
          <span class="upd-sparkle upd-sparkle-a">✦</span>
          <span class="upd-mascot"><i :style="poseStyle" /></span>
          <span class="upd-sparkle upd-sparkle-b">✧</span>
        </div>
        <div>
          <span class="eyebrow">CODI'S UPDATE DESK</span>
          <h3 id="upd-title">软件更新</h3>
          <p>检查版本，管理下载来源和更新偏好。</p>
        </div>
      </div>

      <div class="upd-vers">
        <span class="upd-ver"><em>正在使用</em><b>v{{ updateInfo.current || "—" }}</b></span>
        <span class="upd-arrow" aria-hidden="true">→</span>
        <span class="upd-ver" :class="{ dim: !updateInfo.check?.newer }">
          <em>最新版本</em><b>{{ updateInfo.check?.latest ? "v" + updateInfo.check.latest : "—" }}</b>
        </span>
      </div>

      <fieldset class="upd-sources" :disabled="busy || updateInfo.checking || ['downloaded', 'ready_to_restart'].includes(phase)">
        <legend>选择下载来源</legend>
        <label :class="{ selected: updateInfo.source === 'share' }">
          <input type="radio" name="update-source" value="share" :checked="updateInfo.source === 'share'"
            @change="setUpdateSource('share')" />共享盘 <small>局域网内通常更快</small>
        </label>
        <label :class="{ selected: updateInfo.source === 'github' }">
          <input type="radio" name="update-source" value="github" :checked="updateInfo.source === 'github'"
            @change="setUpdateSource('github')" />GitHub <small>外网可用</small>
        </label>
      </fieldset>

      <div class="upd-preferences">
        <label class="upd-pref">
          <span><b>自动检测更新</b><small>启动时检查，之后每小时自动检查一次</small></span>
          <input type="checkbox" :checked="updateInfo.autoCheck" @change="setAutoCheck(($event.target as HTMLInputElement).checked)" />
          <i aria-hidden="true" />
        </label>
        <label class="upd-pref">
          <span><b>自动获取并下载</b><small>发现新版本后，自动下载并校验安装包</small></span>
          <input type="checkbox" :checked="updateInfo.autoDownload" @change="setAutoDownload(($event.target as HTMLInputElement).checked)" />
          <i aria-hidden="true" />
        </label>
      </div>

      <p v-if="!updateInfo.frozen && updateInfo.current" class="upd-mode">
        当前为源码运行模式，自动安装仅在独立 APP 中可用。
      </p>
      <p v-else-if="updateInfo.check && !updateInfo.check.configured" class="upd-msg">
        {{ updateInfo.check.message || "暂时没能连接更新来源，可以切换另一个试试。" }}
      </p>
      <p v-else-if="phase === 'ready_to_restart'" class="upd-msg">
        安装包已经校验并准备好。点击重启后，程序会自动安装并打开新版本。
      </p>
      <p v-else-if="phase === 'downloaded'" class="upd-msg">
        安装包已经下载好啦，点击“安装”进行最后的校验和准备。
      </p>
      <p v-else-if="updateInfo.check?.configured && !updateInfo.check.newer" class="upd-msg">
        当前已是最新版本。
      </p>
      <p v-else-if="updateInfo.check?.newer" class="upd-msg">
        发现 <b>v{{ updateInfo.check.latest }}</b>，安装包约 {{ fmtBytes(updateInfo.check.bytes || 0) }}。
      </p>
      <p v-else class="upd-msg">点击“检查更新”获取最新版本信息。</p>

      <pre v-if="updateInfo.check?.newer && updateInfo.check.notes" class="upd-notes">{{ updateInfo.check.notes }}</pre>

      <div v-if="busy || ['downloaded', 'ready_to_restart', 'error', 'done'].includes(phase)" class="upd-prog" aria-live="polite">
        <LiquidProgress label="更新进度" :value="pct / 100" :active="busy" :tone="phase === 'error' ? 'fail' : undefined" />
        <span class="upd-prog-txt">
          {{ st?.detail || "正在准备…" }}
          <template v-if="phase === 'downloading' && st?.bytes_total">
            · {{ fmtBytes(st.bytes_done) }} / {{ fmtBytes(st.bytes_total) }}
          </template>
        </span>
      </div>
      <p v-if="updateInfo.error" class="upd-err" role="alert">{{ updateInfo.error }}</p>

      <div class="v-actions upd-actions">
        <button v-if="phase === 'ready_to_restart'" class="vbtn ok" type="button" @click="restartUpdate">重启并完成更新</button>
        <button v-else-if="phase === 'downloaded'" class="vbtn ok" type="button" :disabled="busy" @click="prepareUpdate">安装</button>
        <button v-else-if="updateInfo.check?.newer && updateInfo.frozen && !busy" class="vbtn ok" type="button" @click="downloadUpdate">下载更新</button>
        <button v-else-if="phase === 'downloading'" class="vbtn ok" type="button" disabled>
          {{ st?.bytes_total ? `下载中 ${pct}%` : "下载中…" }}
        </button>
        <button v-else-if="busy" class="vbtn ok" type="button" disabled>
          {{ phase === "applying" ? "准备安装…" : phase === "restarting" ? "重启中…" : "准备中…" }}
        </button>
        <button v-else class="vbtn ok" type="button" :disabled="updateInfo.checking" @click="checkUpdate()">
          {{ updateInfo.checking ? "检查中…" : "检查更新" }}
        </button>
        <button class="vbtn plain" type="button" :disabled="['applying', 'restarting'].includes(phase)" @click="dismiss">{{ phase === 'downloading' ? '后台下载' : '关闭' }}</button>
      </div>
    </div>
  </div>
</template>
