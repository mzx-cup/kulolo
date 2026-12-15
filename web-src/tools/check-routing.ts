// 在 web-src 下执行 npx esbuild tools/check-routing.ts --bundle --platform=node --alias:@=./src --outfile=.build-temp/routing.cjs && node .build-temp/routing.cjs
// 独立进程，所有请求都在内存里模拟，禁止访问真实设备。
import assert from "node:assert/strict";
Object.assign(globalThis, {
  window: globalThis, document: { createElement: () => ({}), title: "", addEventListener() {}, querySelector: () => null, getElementById: () => null },
  requestAnimationFrame: () => 0, addEventListener() {},
  fetch: async () => { throw Error("unexpected network request"); },
});

async function check() {
  const { state } = await import("@/stores/core");
  const { api } = await import("@/lib/api");
  const { poll, runScenario } = await import("@/actions/run");
  const { applyRunMemory, rememberRun } = await import("@/actions/session");
  const { toggleMultiSelect, selectAllDevices, followCurrent } = await import("@/actions/multi");
  const seq = await import("@/actions/sequence");
  const a = "LK7k", b = "6765";
  state.devices = [a,b].map(serial => ({ serial, label: serial, state: "device" }));
  state.selectedSerial = a;
  state.scenarios = ["first","second"].map(id => ({ id, title: id, params: [{ type:"number", key:"qty", value:4 }] }));
  state.selected = state.scenarios[0];
  state.params = { qty: "9" };
  let calls = [], runs = {}, mode = "pass", uid = 0;
  const idle = { running:false, serial:a };
  api.events = async (_, serial) => structuredClone({
    runs, run: (serial ? runs[serial] : runs[b]) ?? idle, events:[]
  });
  api.run = async (id, body) => {
    calls.push([body.serial, id, body.qty]);
    const run = { serial:body.serial, scenario:id, running:true, started_at:++uid };
    runs[body.serial] = run;
    if (mode === "cancel") seq.cancelSequence();
    setTimeout(() => {
      run.running = false;
      run.result = { confirmed_ok: !(mode === "fail" && body.serial === b) };
    }, body.serial === b ? 1150 : 10);
    return { started:true };
  };
  await poll();
  toggleMultiSelect(b);
  assert.deepEqual(seq.targets.value, [b]);
  runs[b] = { serial:b, running:true, scenario:"second", started_at:1 };
  await poll();
  assert.equal(state.running,false);
  assert.equal(state.progress,0);
  assert.equal(state.multiRuns[b].running,true);
  await runScenario();
  assert.deepEqual(calls, [[a,"first",9]]);
  rememberRun("first", { tone:"ok", text:"LK7k", progress:1 });
  state.selectedSerial = b;
  applyRunMemory();
  assert.equal(state.progress,0);
  state.selectedSerial = a;
  applyRunMemory();
  assert.equal(state.progress,1);
  seq.addStep("second");
  seq.addStep("first");
  seq.moveStep(1,-1);
  state.params.qty = "6";
  state.starting = false;
  state.running = true;
  state.progress = .42;
  state.multiRuns = {};
  runs = {};
  calls = [];
  await seq.startSequence();
  assert.equal(seq.batch.failed,false,seq.batch.message);
  assert.deepEqual(calls, [[b,"first",9],[b,"second",4]]);
  assert.equal(state.selected.id,"first");
  assert.equal(state.params.qty,"6");
  assert.equal(state.progress,.42);
  assert.equal(state.running,true);
  state.devices.pop();
  assert.match(seq.startBlock.value,/离线/);
  assert.deepEqual(seq.targets.value,[b]);
  toggleMultiSelect(b);
  assert.deepEqual(seq.targets.value,[]);
  followCurrent();
  assert.deepEqual(seq.targets.value,[a]);
  state.devices.push({ serial:b, label:b, state:"device" });
  selectAllDevices();
  for (mode of ["pass","fail","cancel"]) {
    calls = [];
    state.multiRuns = {};
    state.running = state.starting = false;
    await seq.startSequence();
    assert.equal(seq.batch.failed,mode === "fail",seq.batch.message);
    assert.deepEqual(calls, [[a,"first",9],[b,"first",9],[a,"second",4],[b,"second",4]].slice(0,mode === "pass" ? 4 : 2));
  }
  console.log("PASS: foreground, background, per-device state, offline, ordering, failure, cancellation");
}
check().then(() => process.exit(0), error => { console.error(error); process.exit(1); });

