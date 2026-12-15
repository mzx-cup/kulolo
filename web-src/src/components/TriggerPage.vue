<script lang="ts">
import { computed, defineComponent, ref } from "vue";
import CategoryNav from "./CategoryNav.vue";
import ScenarioStage from "./ScenarioStage.vue";
import DevicePanel from "./DevicePanel.vue";
import RecentBar from "./RecentBar.vue";
import TaskShelf from "./TaskShelf.vue";
import FlowConsole from "./FlowConsole.vue";
import { consoleState } from "@/lib/consoleState";

/** 触发页 = 左侧分类导航 + 中央卡片轮播工作台。
 *  单独成组件是为了让 <KeepAlive> 缓存它——切去「消失」页再切回来时
 *  不整页重挂，页面切换的渐现曲线才顺，舞台/日志状态也原样保留。
 *  onKey 透传给内部的 ScenarioStage（App 的 ←→ 方向键用）。
 *  根节点上的 console-* 是给抽屉让位的：抽屉档位下页面要多出一段
 *  padding-bottom，否则滚到底时最后一段内容会被钉在底部的抽屉盖住。 */
export default defineComponent({
  name: "TriggerPage",
  components: { CategoryNav, ScenarioStage, DevicePanel, RecentBar, TaskShelf, FlowConsole },
  setup(_, { expose }) {
    const stageRef = ref<{ onKey: (dir: number) => void } | null>(null);
    expose({
      onKey: (dir: number) => stageRef.value?.onKey(dir),
    });
    const consoleMode = computed(() => consoleState.mode);
    return { stageRef, consoleMode };
  },
});
</script>

<template>
  <div class="page-trigger" :class="`console-${consoleMode}`">
    <CategoryNav />
    <div class="workspace">
      <ScenarioStage ref="stageRef" />
      <DevicePanel />
      <RecentBar />
      <TaskShelf />
      <FlowConsole />
    </div>
  </div>
</template>
