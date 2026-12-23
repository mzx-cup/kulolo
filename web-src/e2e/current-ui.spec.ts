import { test, expect } from "@playwright/test";
import { DIAGNOSTIC_ID, SERIAL, mockApi, type HistoryFixture } from "./mockApi";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    // Skip onboarding/update prompts and keep the execution console inline so
    // the new device-state ledger is inspectable in the page.
    localStorage.setItem("ui.onboarding", "1");
    localStorage.setItem("ui.updateAutoCheck", "false");
    localStorage.setItem("ui.consoleMode", "inline");
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
});

test("loads the current console with mocked local APIs", async ({ page }) => {
  const api = await mockApi(page);
  const errors: string[] = [];
  page.on("pageerror", (err) => errors.push(err.message));

  await page.goto("/");
  const center = page.locator(".stage-card.is-center");
  await expect(center).toHaveAttribute("data-card-id", "greeting");
  await expect(page.locator("#sc-title")).toHaveText("早安问候");
  await expect(center.locator(".stage-run")).toBeEnabled();
  expect(api.calls).toContain("GET /api/status");
  expect(api.calls).toContain("GET /api/scenarios");
  expect(api.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("wheeling over the stage card changes cards without scrolling the page", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  const center = page.locator(".stage-card.is-center");
  await expect(center).toHaveAttribute("data-card-id", "greeting");
  expect(await page.evaluate(() => document.documentElement.scrollHeight > window.innerHeight)).toBe(true);
  await center.hover();
  await page.mouse.wheel(0, 300);
  await expect(center).not.toHaveAttribute("data-card-id", "greeting");
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});

test("runs a mocked scenario and renders live state plus the done receipt", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");
  const runButton = page.locator(".stage-card.is-center .stage-run");
  await expect(runButton).toBeEnabled();
  await runButton.click();

  await expect.poll(() => api.started).toBe(true);
  expect(api.lastRunBody).toMatchObject({ serial: SERIAL, wait_sec: 60 });
  await expect(page.locator(".state-ledger")).toContainText("屏幕常亮");
  await expect(page.locator("#step-1")).toContainText("准备设备");
  await expect(page.locator(".stage-card.is-center .stage-runstate")).toContainText("E2E 模拟完成");
  await expect(page.locator(".state-ledger")).toContainText("已恢复");
  expect(api.unexpected).toEqual([]);
});

test("card insights page exposes the run diagnostics download link", async ({ page }) => {
  const history: HistoryFixture[] = [{
    key: "e2e-run-1", scenarioId: "greeting", title: "早安问候", group: "重要日", method: "mock",
    ok: true, ts: Date.now() - 60_000, durationSec: 12, serial: SERIAL, diagnosticId: DIAGNOSTIC_ID,
  }];
  const api = await mockApi(page, { history });
  await page.goto("/");
  await page.locator(".dock-btn.is-dismiss").click();
  await expect(page.locator(".cards-page")).toBeVisible();
  const row = page.locator("#run-history .history-row");
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("早安问候");
  const link = row.locator(".history-diag");
  await expect(link).toBeVisible();
  await expect(link).toHaveAttribute("href", `/api/diagnostics/${DIAGNOSTIC_ID}.zip`);
  await expect(link).toHaveAttribute("download", `phone-remote-diag-${DIAGNOSTIC_ID}.zip`);
  // Headless Edge cancels anchor downloads before issuing the request, so
  // verify the same-origin target from inside the browser instead of relying
  // on the download manager. The href/download attributes above are the UI
  // contract; real ZIP headers/bytes are covered by the HTTP tests.
  const target = await link.evaluate(async (el) => {
    const response = await fetch((el as HTMLAnchorElement).href);
    return {
      status: response.status,
      contentType: response.headers.get("content-type"),
      bytes: Array.from(new Uint8Array(await response.arrayBuffer())),
    };
  });
  expect(target).toEqual({ status: 200, contentType: "application/zip", bytes: [0x50, 0x4b, 0x03, 0x04] });
  await expect.poll(() => api.diagnosticRequests).toEqual([`/api/diagnostics/${DIAGNOSTIC_ID}.zip`]);
  expect(api.unexpected).toEqual([]);
});
