import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";

const cursorDir = new URL("../public/cursors/anya/", import.meta.url);
const pngSignature = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
const readCursor = (name: string) => readFileSync(fileURLToPath(new URL(name, cursorDir)));

function assertPng(name: string, bytes: Buffer, size: number): void {
  assert.deepEqual(bytes.subarray(0, pngSignature.length), pngSignature, `${name} 不是有效 PNG`);
  assert.equal(bytes.readUInt32BE(16), size, `${name} 宽度错误`);
  assert.equal(bytes.readUInt32BE(20), size, `${name} 高度错误`);
}

test("可拖拽与拖动中光标是真实的移动图标，不再复用确认手型", () => {
  for (const suffix of ["", "@2x"]) {
    const size = suffix ? 64 : 32;
    const pointer = readCursor(`pointer${suffix}.png`);
    const grab = readCursor(`grab${suffix}.png`);
    const grabbing = readCursor(`grabbing${suffix}.png`);
    for (const [name, bytes] of [["pointer", pointer], ["grab", grab], ["grabbing", grabbing]] as const) {
      assertPng(`${name}${suffix}.png`, bytes, size);
    }
    assert.notDeepEqual(grab, pointer, `grab${suffix}.png 不能是确认手型 pointer 的复印件`);
    assert.notDeepEqual(grabbing, pointer, `grabbing${suffix}.png 不能是确认手型 pointer 的复印件`);
    // 悬停与拖动共用同一枚 move.ani；Dock 扫过按钮/缝隙时不应再看到第二套图标。
    assert.deepEqual(grabbing, grab, `grab${suffix}.png 与 grabbing${suffix}.png 必须完全一致`);
  }
});

test("拖拽光标的生成来源是 move.ani，而不是 link.ani", () => {
  const source = readFileSync(fileURLToPath(new URL("../../tools/make_anya_cursors.py", import.meta.url)), "utf8");
  for (const name of ["grab", "grabbing"]) {
    assert.match(source, new RegExp(`"${name}":\\s+\\(BASE / "move\\.ani"`));
  }
});

test("替换过的拖拽光标 URL 带版本，避免 Chromium 复用已解码的旧位图", () => {
  const css = readFileSync(new URL("../src/styles/_cursor.scss", import.meta.url), "utf8");
  for (const name of ["grab", "grabbing", "grab@2x", "grabbing@2x"]) {
    const refs = css.match(new RegExp(`cursors/anya/${name}\\.png(?:\\?v=2)?`, "g")) ?? [];
    assert.ok(refs.length >= 1, `${name}.png 应被引用`);
    assert.ok(refs.every((ref) => ref.endsWith("?v=2")), `${name}.png 每条 cursor 资源引用都要带 ?v=2`);
  }
});

test("拖拽光标与待机、确认光标共用左上角弹出锚点，不按图案几何中心对齐", () => {
  const css = readFileSync(new URL("../src/styles/_cursor.scss", import.meta.url), "utf8");
  const code = css.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, "");
  assert.doesNotMatch(code, /\b16 16\b/, "拖拽热点不应再使用几何中心 16 16");
  // 每个规则有 url() 兜底与 image-set() 升级两条声明，结束位置都要写左上角锚点。
  for (const [keyword, expected] of [["grab", 2], ["grabbing", 4]] as const) {
    const hits = code.match(new RegExp("\\) 0 0, " + keyword + " !important", "g")) ?? [];
    assert.equal(hits.length, expected, keyword + " 的所有兜底与 image-set 声明都应使用 0 0");
  }
});
