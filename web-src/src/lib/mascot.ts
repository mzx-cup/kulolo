/** 小人动作表（Codi）。
 *
 *  精灵图 web-src/public/miyu-update.png 与烘焙版 miyu-update-dock.png 都是
 *  8 列 x 3 行，每行一个动作：第 0 行 waiting（6 帧）、第 1 行 wave（4 帧）、
 *  第 2 行 jump（5 帧）；每行后面几格是透明占位，帧数必须按实际内容给，
 *  否则每圈都会走到空白格 —— 小人周期性消失。
 *
 *  以前动作由状态驱动（空闲 / 忙 / 开心），而状态每 450ms 轮询一次，
 *  小人就在几个动作之间来回跳，看着很闹。现在改成：每次出现时随机挑一个动作，
 *  整段只放它，不再切换；帧速也放慢了一档。 */
export interface MascotPose {
  /** 精灵图的行号 */
  row: number;
  /** 这一行实际有内容的帧数 */
  frames: number;
  /** 播完一圈的时长（秒） */
  seconds: number;
}

export const MASCOT_POSES: MascotPose[] = [
  { row: 0, frames: 6, seconds: 1.6 }, // waiting
  { row: 1, frames: 4, seconds: 1.4 }, // wave
  { row: 2, frames: 5, seconds: 1.5 }, // jump
];

let lastRow = -1;

/** 随机挑一个动作，尽量不与上一次重复 —— 否则连着三次抽到同一个，
 *  看起来就像根本没随机。 */
export function pickMascotPose(): MascotPose {
  const pool = MASCOT_POSES.length > 1 ? MASCOT_POSES.filter((p) => p.row !== lastRow) : MASCOT_POSES;
  const pose = pool[Math.floor(Math.random() * pool.length)] ?? MASCOT_POSES[0];
  lastRow = pose.row;
  return pose;
}
