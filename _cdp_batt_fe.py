"""临时：CDP 验证前端电量卡（stage 卡图 + 灯箱三语 + 分组）。"""
import json
import subprocess
import sys
import time
import urllib.request
import websocket  # 用 node 的全局 WebSocket 替代，见下

# 直接复用之前 cdp 脚本模式：用 node 起 headless chrome
# 这里用 subprocess 调 node 跑内联脚本
import tempfile
import os

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765/"
OUT = sys.argv[2] if len(sys.argv) > 2 else r"D:\代码\.dsh-tmp\_batt_fe.png"
PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 9341

node_script = r"""
const CDP = require(process.argv[1] ? process.argv[1] : 'ws');
// 用原生 WebSocket（node 24 自带）
const { spawn } = require('child_process');

const CHROME = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const PORT = process.env.CDP_PORT || 9341;
const URL = process.env.CDP_URL || "http://127.0.0.1:8765/";
const OUT = process.env.CDP_OUT || "D:\\代码\\.dsh-tmp\\_batt_fe.png";

const args = [
  "--headless=new", "--window-size=1440,940",
  `--remote-debugging-port=${PORT}`,
  "--user-data-dir=" + process.env.TEMP + "\\cdp_batt_fe",
  "--no-first-run", "--no-default-browser-check", URL
];
const proc = spawn(CHROME, args, { stdio: "ignore" });

function sleep(ms){ return new Promise(r=>setTimeout(r,ms)); }

async function main(){
  // 等 chrome 起来
  let ws = null;
  for (let i=0;i<50;i++){
    await sleep(300);
    try {
      const res = await fetch(`http://127.0.0.1:${PORT}/json`);
      const pages = await res.json();
      const page = pages.find(p=>p.type==="page");
      if (page){ ws = new WebSocket(page.webSocketDebuggerUrl); break; }
    } catch(e){}
  }
  if (!ws){ console.log("no page"); proc.kill(); process.exit(1); }
  let id=0; const pend={};
  ws.onmessage = (ev)=>{ const m=JSON.parse(ev.data); if(m.id && pend[m.id]){ pend[m.id](m); delete pend[m.id]; } };
  await new Promise(r=>ws.onopen=r);
  const send=(method,params={})=>new Promise(r=>{ const i=++id; pend[i]=r; ws.send(JSON.stringify({id:i,method,params})); });

  await send("Page.enable");
  await sleep(2500);

  async function evaljs(expr){
    const r = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
    return r.result?.result?.value;
  }

  // 展开分组 + 选中电量卡
  const info = await evaljs(`(async()=>{
    const groups = [...document.querySelectorAll('.catnav-group')].map(g=>({
      name: g.querySelector('.catnav-name')?.textContent?.trim(),
      count: g.querySelector('.catnav-count')?.textContent?.trim()
    }));
    const batt = groups.find(g=>g.name.includes('电量'));
    // 展开电量管理组
    let item = null;
    for (const g of document.querySelectorAll('.catnav-group')) {
      const nm = g.querySelector('.catnav-name')?.textContent?.trim()||'';
      if (nm.includes('电量')) {
        const sub = g.querySelector('.catnav-sub');
        if (sub && !sub.classList.contains('open')) g.querySelector('.catnav-group-head')?.click();
      }
    }
    await new Promise(r=>setTimeout(r,400));
    // 找电量卡条目并点
    const items = [...document.querySelectorAll('.catnav-subitem')];
    const t = items.find(x=>(x.textContent||'').includes('电量'));
    if (t) t.click();
    await new Promise(r=>setTimeout(r,600));
    const stage = document.querySelector('.stage-card.is-center');
    const img = stage?.querySelector('img');
    const run = stage?.querySelector('.stage-run');
    return {
      battGroup: batt,
      itemText: t?.textContent?.trim(),
      imgSrc: img?.getAttribute('src'),
      imgNatural: img ? img.naturalWidth+'x'+img.naturalHeight : null,
      runText: run?.textContent?.trim(),
      runDisabled: run?.disabled,
    };
  })()`);
  console.log("INFO:", JSON.stringify(info));

  // 截全屏
  const shot = await send("Page.captureScreenshot", { format: "png" });
  require('fs').writeFileSync(OUT, Buffer.from(shot.result.data, 'base64'));
  console.log("saved", OUT);

  // 灯箱：点缩略图（.catnav-thumb）
  const lb = await evaljs(`(async()=>{
    const th = document.querySelector('.catnav-subitem.is-on .catnav-thumb, .catnav-subitem.on .catnav-thumb') || document.querySelector('.catnav-thumb');
    if (th) th.click();
    await new Promise(r=>setTimeout(r,500));
    const cv = document.querySelector('#card-view');
    const figs = cv ? [...cv.querySelectorAll('.card-zoom-item')].map(f=>({
      lang: f.getAttribute('lang'),
      src: f.querySelector('img')?.getAttribute('src'),
      tag: f.querySelector('.card-zoom-tag')?.textContent?.trim()
    })) : [];
    return { count: figs.length, figs };
  })()`);
  console.log("LIGHTBOX:", JSON.stringify(lb));

  ws.close();
  proc.kill();
  process.exit(0);
}
main().catch(e=>{ console.error(e); proc.kill(); process.exit(1); });
"""

with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False, encoding="utf-8") as f:
    f.write(node_script)
    script = f.name

env = dict(os.environ)
env["CDP_PORT"] = str(PORT)
env["CDP_URL"] = URL
env["CDP_OUT"] = OUT

p = subprocess.run(["node", script], env=env, capture_output=True, text=True, timeout=90)
print("STDOUT:", p.stdout)
if p.returncode != 0:
    print("STDERR:", p.stderr)
os.unlink(script)
