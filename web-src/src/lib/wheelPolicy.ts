/**
 * 舞台滚轮归属的唯一判定入口（纯函数，不碰 DOM，便于离线单测）。
 *
 * 鼠标停在卡片舞台上时，滚轮只归舞台处理：切卡，或滚动舞台内部真正
 * 可滚的说明/状态区；任何情况下都不把滚动链传给整页。
 */
export type NestedWheelTarget = "none" | "scrollable" | "static";

export interface StageWheelInput {
  deltaX: number;
  deltaY: number;
  /** none=卡片本体/空白；scrollable=可滚动文本或状态；static=折叠描述等 */
  nested: NestedWheelTarget;
  /** nested=scrollable 时，内部还能否继续向上/向下滚 */
  canScrollUp?: boolean;
  canScrollDown?: boolean;
  /** 运行中/启动中：不能切卡，但仍吞掉滚轮，避免页面跳动 */
  locked?: boolean;
}

export interface StageWheelDecision {
  preventDefault: boolean;
  /** +1 下一张 / -1 上一张 / 0 不切卡 */
  direction: -1 | 0 | 1;
}

export function decideStageWheel(input: StageWheelInput): StageWheelDecision {
  const { deltaX, deltaY, nested, locked = false } = input;

  // 舞台内部的可滚内容优先。只有它还能沿主方向继续滚时才交给浏览器，
  // 滚到边界就由舞台接管 preventDefault，不能顺势把整页带走。
  if (nested !== "none") {
    const verticalDominant = Math.abs(deltaY) >= Math.abs(deltaX);
    if (nested === "scrollable" && verticalDominant && deltaY !== 0) {
      const canContinue = deltaY > 0 ? Boolean(input.canScrollDown) : Boolean(input.canScrollUp);
      if (canContinue) return { preventDefault: false, direction: 0 };
    }
    return { preventDefault: true, direction: 0 };
  }

  // 卡片表面（包括空白、侧卡、按钮和参数行）一律不滚页面。
  // 位移太小或运行中只吞事件，不切换卡片。
  const delta = Math.abs(deltaX) >= Math.abs(deltaY) ? deltaX : deltaY;
  if (locked || Math.abs(delta) < 4) {
    return { preventDefault: true, direction: 0 };
  }
  return { preventDefault: true, direction: delta > 0 ? 1 : -1 };
}
