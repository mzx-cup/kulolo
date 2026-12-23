/** 安装版自动检查更新的节拍。UI、存储与定时器由 actions/update.ts 负责。 */
export const UPDATE_CHECK_INTERVAL_MS = 60 * 60 * 1000;

/** 没有记录、记录无效或系统时钟回拨时都视为到期，避免被旧时间戳卡住。 */
export function isUpdateCheckDue(lastChecked: number, now: number, interval = UPDATE_CHECK_INTERVAL_MS): boolean {
  if (!Number.isFinite(lastChecked) || lastChecked <= 0 || !Number.isFinite(now) || lastChecked > now) return true;
  return now - lastChecked >= interval;
}

/** 距离下一次自动检查还需等待多少毫秒；到期返回 0。 */
export function updateCheckDelay(lastChecked: number, now: number, interval = UPDATE_CHECK_INTERVAL_MS): number {
  if (isUpdateCheckDue(lastChecked, now, interval)) return 0;
  return Math.max(0, interval - (now - lastChecked));
}
