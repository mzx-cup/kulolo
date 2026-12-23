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

test("every visible control uses an Anya cursor, including high-specificity buttons", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");
  await expect(page.locator(".stage-card.is-center")).toHaveAttribute("data-card-id", "greeting");
  const audit = await page.evaluate(() => {
    const leaks: Array<{ tag: string; cls: string; cursor: string }> = [];
    const kinds: Record<string, number> = {};
    for (const el of document.querySelectorAll("*")) {
      if (!(el instanceof HTMLElement || el instanceof SVGElement)) continue;
      const rect = el.getBoundingClientRect(), style = getComputedStyle(el);
      if (rect.width < 1 || rect.height < 1 || style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) continue;
      const match = style.cursor.match(/cursors\/anya\/([a-z-]+)\.png/);
      if (match) { kinds[match[1]] = (kinds[match[1]] ?? 0) + 1; continue; }
      if (el instanceof HTMLElement || el instanceof SVGElement) leaks.push({ tag: el.tagName.toLowerCase(), cls: el.getAttribute("class") ?? "", cursor: style.cursor });
    }
    const cursorOf = (selector: string) => { const el = document.querySelector(selector); return el ? getComputedStyle(el).cursor : null; };
    return {
      leaks: leaks.slice(0, 20), kinds,
      zoom: cursorOf(".stage-card-glyph"), tool: cursorOf(".tool-btn"), shelfRun: cursorOf(".shelf-run"),
      dock: cursorOf(".dockbar-shell"), dockButton: cursorOf(".dock-btn.is-trigger"),
      screen: cursorOf(".device-screen"),
    };
  });
  // A native keyword here means a component's cursor rule won the cascade;
  // the user then sees the Windows pointer instead of Anya.
  expect(audit.leaks).toEqual([]);
  expect(audit.kinds.arrow).toBeGreaterThan(0);
  expect(audit.kinds.pointer).toBeGreaterThan(0);
  expect(audit.kinds.grab).toBeGreaterThan(0);
  expect(audit.zoom).toContain("/cursors/anya/zoom-in.png");
  expect(audit.zoom).toContain("zoom-in");
  expect(audit.tool).toContain("/cursors/anya/pointer.png");
  expect(audit.shelfRun).toContain("/cursors/anya/pointer.png");
  expect(audit.dock).toContain("/cursors/anya/grab.png");
  // Drag/drop cursors share the idle arrow and confirm pointer origin (top-left),
  // so sweeping from the page onto the Dock never makes the icon jump up-left.
  expect(audit.dock).toContain(") 0 0,");
  expect(audit.tool).toContain(") 0 0,");
  expect(audit.screen).toContain(") 0 0,");
  expect(audit.dockButton).toBe(audit.dock);
  expect(audit.screen).toContain("/cursors/anya/arrow.png");
  expect(api.unexpected).toEqual([]);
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

test("floating dock stays under the grabbed pointer while dragging, then persists the drop", async ({ page }) => {
  // The moving scale is intentionally disabled under reduced motion, but the
  // displacement bug only appears when that scale is active.
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await mockApi(page);
  await page.goto("/");
  const shell = page.locator(".dockbar-shell");
  const grip = page.locator(".dock-grip");
  await expect(shell).toBeVisible();
  const before = await shell.boundingBox();
  const handle = await grip.boundingBox();
  if (!before || !handle) throw new Error("dock geometry unavailable");
  const from = { x: handle.x + handle.width / 2, y: handle.y + handle.height / 2 };
  const delta = { x: 120, y: -160 };

  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + delta.x, from.y + delta.y, { steps: 8 });
  await expect(shell).toHaveClass(/moving/);
  // Let the moving scale settle, then compare the dock's visual box with the
  // pointer movement. Its scale must not amplify its own translated position.
  await page.waitForTimeout(520);
  const during = await shell.boundingBox();
  if (!during) throw new Error("dock vanished while dragging");
  expect(Math.abs(during.x - before.x - delta.x)).toBeLessThan(4);
  expect(Math.abs(during.y - before.y - delta.y)).toBeLessThan(4);

  await page.mouse.up();
  await expect(shell).not.toHaveClass(/moving/);
  await page.waitForTimeout(520);
  const dropped = await shell.boundingBox();
  if (!dropped) throw new Error("dock vanished after dropping");
  expect(Math.abs(dropped.x - before.x - delta.x)).toBeLessThan(0.25);
  expect(Math.abs(dropped.y - before.y - delta.y)).toBeLessThan(0.25);
});

test("floating dock uses one Anya move cursor across gaps, buttons, drag and the bottom edge", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await mockApi(page);
  await page.goto("/");
  const shell = page.locator(".dockbar-shell");
  const grip = page.locator(".dock-grip");
  const tab = page.locator(".dock-btn.is-trigger");
  const cardTab = page.locator(".dock-btn.is-dismiss");
  const tasks = page.locator("#dock-tasks");
  await expect(shell).toBeVisible();
  const handle = await grip.boundingBox();
  if (!handle) throw new Error("dock grip unavailable");
  const cursorOf = (locator: typeof shell) => locator.evaluate((el) => getComputedStyle(el).cursor);
  const point = { x: handle.x + handle.width / 2, y: handle.y + handle.height / 2 };
  const viewport = page.viewportSize();
  if (!viewport) throw new Error("viewport unavailable");
  // Windows' native resize border covers the final few pixels of the WPF
  // client area. At rest the Dock must stay above that band.
  const rest = await shell.boundingBox();
  if (!rest) throw new Error("dock geometry unavailable");
  expect(viewport.height - rest.y - rest.height).toBeGreaterThanOrEqual(17.75);

  await page.mouse.move(point.x, point.y);
  // The whole Dock is one drag surface: pressing any button can start a drag.
  // Keep its move artwork and top-left origin over clickable children, so
  // sweeping across tabs and their 4px gaps cannot alternate move / pointer.
  // 0 0 matches the idle arrow and confirm pointer anchor; centring on 16 16
  // makes the Dock cursor visually pop half an icon up-left of the idle cursor.
  for (const locator of [shell, grip, tab, cardTab, tasks]) {
    await expect.poll(() => cursorOf(locator)).toContain("/cursors/anya/grab.png");
    await expect.poll(() => cursorOf(locator)).toContain(") 0 0,");
  }
  const gap = await page.evaluate(() => {
    const first = document.querySelector(".dock-btn.is-trigger")!.getBoundingClientRect();
    const second = document.querySelector(".dock-btn.is-dismiss")!.getBoundingClientRect();
    const x = (first.right + second.left) / 2;
    const y = first.top + first.height / 2;
    const hit = document.elementFromPoint(x, y);
    return {
      width: second.left - first.right,
      inDock: Boolean(hit?.closest(".dockbar-shell")),
      isButton: hit instanceof HTMLButtonElement,
      cursor: hit ? getComputedStyle(hit).cursor : "",
    };
  });
  expect(gap.width).toBeGreaterThan(0);
  expect(gap).toMatchObject({ inDock: true, isButton: false });
  expect(gap.cursor).toContain("/cursors/anya/grab.png");
  // Hit-test every horizontal pixel through the Dock centre, including all gaps
  // and button internals (icon/label), and require exactly one computed cursor.
  const cursorsAcrossDock = await shell.evaluate((el) => {
    const rect = el.getBoundingClientRect();
    const seen = new Set<string>();
    for (let x = Math.ceil(rect.left); x < rect.right; x += 1) {
      const hit = document.elementFromPoint(x, rect.top + rect.height / 2);
      if (!hit || !el.contains(hit)) throw new Error(`Dock scan escaped at x=${x}`);
      seen.add(getComputedStyle(hit).cursor);
    }
    return [...seen];
  });
  expect(cursorsAcrossDock).toHaveLength(1);
  expect(cursorsAcrossDock[0]).toContain("/cursors/anya/grab.png");

  await page.mouse.down();
  await page.mouse.move(point.x + 90, point.y - 100, { steps: 6 });
  await expect(shell).toHaveClass(/moving/);
  // Everything under the pointer during a drag, including the captured grip
  // and buttons, shows Anya's grabbing asset rather than the native cursor.
  for (const locator of [shell, grip, tab]) {
    await expect.poll(() => cursorOf(locator)).toContain("/cursors/anya/grabbing.png");
    await expect.poll(() => cursorOf(locator)).toContain(") 0 0,");
  }

  // The dock is clamped inside the viewport but the pointer can keep moving to
  // the very bottom edge. Hit-testing there lands outside the dock even though
  // the grip still has pointer capture, so the page itself must carry the drag cursor.
  const edge = { x: point.x + 90, y: viewport.height - 1 };
  await page.mouse.move(edge.x, edge.y, { steps: 8 });
  await expect(shell).toHaveClass(/moving/);
  const cursorAtEdge = () => page.evaluate(([x, y]) => {
    const hit = document.elementFromPoint(x, y);
    return {
      cursor: hit ? getComputedStyle(hit).cursor : "",
      insideDock: hit ? Boolean(hit.closest(".dockbar-shell")) : null,
      rootLocked: document.documentElement.classList.contains("dock-dragging"),
    };
  }, [edge.x, edge.y]);
  await expect.poll(cursorAtEdge).toEqual({
    cursor: expect.stringMatching(/grabbing\.png.*\) 0 0,/),
    insideDock: false,
    rootLocked: true,
  });

  await page.mouse.up();
  await expect(shell).not.toHaveClass(/moving/);
  await expect.poll(cursorAtEdge).toEqual({
    cursor: expect.stringMatching(/arrow\.png.*\) 0 0,/),
    insideDock: false,
    rootLocked: false,
  });
  for (const locator of [shell, grip, tab, cardTab, tasks]) {
    await expect.poll(() => cursorOf(locator)).toContain("/cursors/anya/grab.png");
    await expect.poll(() => cursorOf(locator)).toContain(") 0 0,");
  }

  // Dragging downward clamps at the safe inset, never under the native border.
  const again = await grip.boundingBox();
  if (!again) throw new Error("dock grip unavailable after reset");
  const start = { x: again.x + again.width / 2, y: again.y + again.height / 2 };
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(start.x, viewport.height - 1, { steps: 8 });
  await expect(shell).toHaveClass(/moving/);
  await page.mouse.up();
  await expect(shell).not.toHaveClass(/moving/);
  await page.waitForTimeout(520);
  const bottom = await shell.boundingBox();
  if (!bottom) throw new Error("dock vanished after drag");
  expect(viewport.height - bottom.y - bottom.height).toBeGreaterThanOrEqual(17.75);
  expect(bottom.y + bottom.height).toBeLessThanOrEqual(viewport.height - 17.75);
});
