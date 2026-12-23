import { test, expect } from "@playwright/test";
import { mockApi } from "./mockApi";

/** 自动更新检查发生在后台，不弹窗、不启动场景。这里用合成时钟验证真实生产包里的节拍。 */
test("auto update checks at startup, waits an hour, then checks hourly while resident", async ({ page }) => {
  await page.clock.install({ time: new Date("2026-12-23T10:00:00Z") });
  await page.addInitScript(() => {
    localStorage.setItem("ui.onboarding", "1");
    localStorage.setItem("ui.updateAutoCheck", "true");
    localStorage.setItem("ui.updateAutoDownload", "false");
    localStorage.setItem("ui.updateSource", "github");
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  const api = await mockApi(page);
  const checks = () => api.calls.filter((call) => call === "GET /api/update/check").length;
  await page.goto("/");
  await expect.poll(checks).toBe(1);
  await expect(page.locator("#sc-title")).toHaveText("早安问候");

  await page.clock.fastForward(59 * 60 * 1000);
  expect(checks()).toBe(1);
  await page.clock.fastForward(60 * 1000);
  await expect.poll(checks).toBe(2);

  await page.clock.fastForward(59 * 60 * 1000);
  expect(checks()).toBe(2);
  await page.clock.fastForward(60 * 1000);
  await expect.poll(checks).toBe(3);
  expect(api.unexpected).toEqual([]);
});
