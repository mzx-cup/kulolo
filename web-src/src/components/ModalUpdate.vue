<script lang="ts">
import { computed, defineComponent } from "vue";
import { state } from "@/stores/core";
import { useModal } from "@/lib/modal";
import { updateInfo, checkUpdate, applyUpdate, fmtBytes } from "@/actions/update";

/** 检查更新。
 *
 *  安装版：显示当前/最新版本、差集大小（「只需下载 7.2 MB」），一键更新。
 *  源码直跑：只显示版本号并说明「自动更新只在安装版可用」—— 免得开发时
 *  点了之后后端 409、用户以为坏了。
 */
export default defineComponent({
  name: "ModalUpdate",
  setup() {
    const { shown, hidden } = useModal(computed(() => state.updateOpen));

    function dismiss(): void {
      if (updateInfo.applying) return;   // 正在替换文件，别让浮层中途消失
      state.updateOpen = false;
    }

    const st = computed(() => updateInfo.status);
    const pct = computed(() => {
      const s = st.value;
      if (!s) return 0;
      if (s.bytes_total > 0) return Math.min(100, Math.round((s.bytes_done / s.bytes_total) * 100));
      if (s.total > 0) return Math.min(100, Math.round((s.done / s.total) * 100));
      return 0;
    });

    const busy = computed(
      () => updateInfo.applying || (st.value?.state ?? "idle") === "downloading" ||
        (st.value?.state ?? "idle") === "applying" || (st.value?.state ?? "idle") === "restarting",
    );

    return { shown, hidden, dismiss, updateInfo, checkUpdate, applyUpdate, fmtBytes, st, pct, busy };
  },
});
</script>

<template>
  <div
    id="update-modal"
    class="modal"
    :class="{ show: shown }"
    :hidden="hidden"
    data-dismissible="true"
    @click.self="dismiss"
  >
    <div class="modal-card upd-card tone-blue" role="dialog" aria-modal="true" aria-labelledby="upd-title">
      <span class="modal-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 3.5v10" />
          <path d="M8 9.5l4 4 4-4" />
          <path d="M4.5 15.5v2.2a2.3 2.3 0 0 0 2.3 2.3h10.4a2.3 2.3 0 0 0 2.3-2.3v-2.2" />
        </svg>
      </span>
      <span class="eyebrow">update&nbsp;·&nbsp;in&nbsp;place</span>
      <h3 id="upd-title">检查更新</h3>

      <!-- 版本行 -->
      <div class="upd-vers">
        <span class="upd-ver">
          <em>当前</em><b>v{{ updateInfo.current || "…" }}</b>
        </span>
        <span class="upd-arrow" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 12h15M14 7l5 5-5 5" />
          </svg>
        </span>
        <span class="upd-ver" :class="{ dim: !updateInfo.check?.newer }">
          <em>最新</em>
          <b>{{ updateInfo.check?.latest ? "v" + updateInfo.check.latest : "—" }}</b>
        </span>
      </div>

      <!-- 渠道未配置 -->
      <p v-if="updateInfo.check && !updateInfo.check.configured" class="v-detail upd-msg">
        {{ updateInfo.check.message || "没有连上更新渠道。" }}<br />
        安装版程序会从共享盘读取更新；连不上时请联系维护者。
      </p>

      <!-- 已是最新 -->
      <p
        v-else-if="updateInfo.check?.configured && !updateInfo.check.newer"
        class="v-detail upd-msg"
      >
        已经是最新版本，不需要更新。
        <br /><span class="upd-sub">改代码的小版本只替换主程序那 7 MB，不会重下整个安装包。</span>
      </p>

      <!-- 有新版本 -->
      <template v-else-if="updateInfo.check?.newer">
        <p class="v-detail upd-msg">
          发现 <b>v{{ updateInfo.check.latest }}</b>，本次只需下载
          <b>{{ fmtBytes(updateInfo.check.bytes || 0) }}</b>
          （{{ updateInfo.check.files || 0 }} 个文件）——
          <span class="upd-sub">不是整个 260 MB 的安装包。</span>
        </p>
        <pre v-if="updateInfo.check.notes" class="upd-notes">{{ updateInfo.check.notes }}</pre>
      </template>

      <!-- 还没查过 -->
      <p v-else-if="!updateInfo.check && !updateInfo.checking && !updateInfo.error" class="v-detail upd-msg">
        点下面的「检查更新」看看有没有新版本。
        <br /><span class="upd-sub">已装用户日常升级只下变化的几 MB，不用重下安装包。</span>
      </p>

      <!-- 源码模式提示 -->
      <p v-if="!updateInfo.frozen && updateInfo.current" class="upd-mode">
        当前是源码直跑（{{ updateInfo.installRoot }}），自动更新只在安装版里可用。
      </p>

      <!-- 进度 -->
      <div v-if="busy || st?.state === 'error' || st?.state === 'done'" class="upd-prog">
        <div class="upd-bar"><i :style="{ width: pct + '%' }" /></div>
        <span class="upd-prog-txt">
          {{ st?.detail || "准备中…" }}
          <template v-if="st?.state === 'downloading' && st.bytes_total">
            · {{ fmtBytes(st.bytes_done) }} / {{ fmtBytes(st.bytes_total) }}
          </template>
        </span>
      </div>

      <p v-if="updateInfo.error" class="upd-err">{{ updateInfo.error }}</p>

      <div class="v-actions upd-actions">
        <button
          v-if="updateInfo.check?.newer && updateInfo.frozen"
          id="btn-update-apply"
          class="vbtn ok"
          type="button"
          :disabled="busy"
          @click="applyUpdate"
        >
          {{ busy ? "正在更新…" : "立即更新并重启" }}
        </button>
        <button
          v-else
          id="btn-update-check"
          class="vbtn ok"
          type="button"
          :disabled="updateInfo.checking || busy"
          @click="checkUpdate"
        >
          {{ updateInfo.checking ? "检查中…" : "检查更新" }}
        </button>
        <button
          id="btn-update-close"
          class="vbtn plain"
          type="button"
          :disabled="busy"
          @click="dismiss"
        >
          {{ busy ? "更新中，请勿关闭程序" : "关闭" }}
        </button>
      </div>
    </div>
  </div>
</template>
