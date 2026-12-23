import { spawn } from "node:child_process";
import { readdirSync, statSync } from "node:fs";
import { resolve } from "node:path";
import { createInterface } from "node:readline";

const root = resolve("..");

async function read(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(2500) });
  if (!response.ok) throw new Error("HTTP " + response.status);
  return response.json();
}

// 开发宿主会按版本号复用源码服务。版本不变时还需核对 Python 文件修改时间。
// 后端已拆分到 app/ 包：递归检查 app/**/*.py 与根入口 main.py。
function newestPythonMtime(dir) {
  let newest = 0;
  let entries;
  try {
    entries = readdirSync(dir, { withFileTypes: true });
  } catch {
    return newest;
  }
  for (const entry of entries) {
    const full = resolve(dir, entry.name);
    if (entry.isDirectory()) newest = Math.max(newest, newestPythonMtime(full));
    else if (entry.name.endsWith(".py")) newest = Math.max(newest, statSync(full).mtimeMs);
  }
  return newest;
}

export function previewBackend() {
  let child;
  let original;
  return {
    name: "phone-remote-preview-backend",
    apply: "serve",
    async config(config) {
      const target = config.server?.proxy?.["/api"];
      if (!/^http:\/\/127\.0\.0\.1:(8765|18765)$/.test(target)) return;
      const [info, health] = await Promise.all([
        read(target + "/api/version"), read(target + "/api/health"),
      ]).catch(() => []);
      if (!info || info.frozen || resolve(info.install_root) !== root || health.running?.length !== 0) return;
      const started = Date.now() - health.uptime * 1000;
      const newest = Math.max(
        statSync(resolve(root, "main.py")).mtimeMs,
        newestPythonMtime(resolve(root, "app")),
      );
      const stale = newest > started + 1000;
      if (!stale) return;

      const python = resolve(root, ".venv", "Scripts", "python.exe");
      child = spawn(python, ["-u", "main.py", "--desktop-child", "--no-open", "--port", "0"], {
        cwd: root, windowsHide: true, stdio: ["pipe", "pipe", "inherit"],
        env: { ...process.env, PYTHONIOENCODING: "utf-8" },
      });
      const ready = new Promise((ok, fail) => {
        child.once("error", fail);
        child.once("exit", code => fail(new Error("开发后端退出 " + code)));
        createInterface({ input: child.stdout }).on("line", line => {
          const match = /^PHONE_REMOTE_READY (http:\/\/127\.0\.0\.1:\d+)$/.exec(line);
          if (match) ok(match[1]);
        });
      });
      let url;
      try {
        url = await ready;
        const status = await read(url + "/api/health");
        if (!status.ok) throw new Error("开发后端尚未就绪");
      } catch (error) {
        child.stdin.end();
        throw error;
      }
      original = target;
      config.server.proxy["/api"] = url;
      console.info("开发预览已加载最新 Python 源码", url);
    },
    configureServer(server) {
      if (!child) return;
      // 与桌面宿主相同，关闭标准输入让 Python 正常退出。
      server.httpServer?.once("close", () => child.stdin.end());
      server.middlewares.use(async (req, res, next) => {
        if (req.method !== "POST" || !req.url?.startsWith("/api/scenario/")) return next();
        if (/^\/api\/scenario\/(pause|resume|stop|ask|confirm)$/.test(req.url)) return next();
        const health = await read(original + "/api/health").catch(() => null);
        if (!health?.running?.length) return next();
        res.writeHead(409, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: "原服务仍在执行任务，请等任务完成后再运行。" }));
      });
    },
  };
}
