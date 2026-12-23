"""程序内自动更新：查清单 → 只下变了的文件 → 校验 → 原地替换 → 重启。

为什么不做「每次下整个 exe」
--------------------------------------------------
单文件 exe 是 200 MB：PIL/前端卡片图全塞在一个自解压包里，改一行
Python 也得整包重下。换成目录式（默认构建）之后实测：

    手机遥控台.exe            7 MB   ← 全部 Python 代码+依赖就在这
    _internal/web             45 MB   ← 只有前端改版时才变
    _internal/adb / scrcpy    17 MB   ← 永不变化

ffmpeg（约 105 MB）从 v1.7.10 起不再进包：只有「视频省存储卡片」一个场景用它，
改为首次使用时由 ffmpeg_tool.py 下载到状态目录。老安装升级时 plan() 会把它
算进 remove（落在 managed_prefixes 下）自动删掉。

所以日常改代码的更新只动那个 7 MB 的 exe；只有改前端时才多 1 MB 左右的
hash 资源。按文件哈希做差集，一次更新通常 7~10 MB，而不是 200 MB。

更新渠道
--------------------------------------------------
**默认走局域网共享盘**（和 DemoHost APK 同一个共享目录），因为仓库是
private 的，GitHub 下载要 token，装到同事机器上没法免登录拉取。共享盘
本来就在用，不引入任何服务器。

    <共享盘>/phone-remote-release/
        update.json              ← 清单：版本、说明、路径 → sha256
        blobs/<sha256>           ← 按内容寻址的文件本体（版本间自动去重）
        setup_v1.7.3.exe         ← 首次安装用
        history/update-1.7.2.json

为什么按 sha256 存而不按版本存整棵树：每个版本打出来都是 264 MB，但
相邻版本之间重叠 99%。按内容寻址后，一次发版往共享盘上只新增变化的
那 7~10 MB，老版本引用的 blob 不变。清理按 history 里最近几个清单做。

也可用环境变量 PHONE_REMOTE_UPDATE_URL 指一个 http(s) 地址或本地目录，
清单和 blob 都按同样的相对路径找。两者都不可达时「检查更新」安静地报
「未配置」。

安全与原子性
--------------------------------------------------
只接受 sha256 与清单一致的文件；下载先写 `.part` 再改名；替换前把旧文件
改名成 `.old-<pid>` 保留，替换完再删。运行中的 exe 不能直接覆盖，先改名
再放新的。若某个 dll / pyd 正被本进程加载而替换不了，就把剩下的交给一个
独立的 PowerShell 小脚本：等本进程退出后再复制并重新启动 —— 否则会留下
「exe 是新的、依赖还是旧的」这种半新半旧状态。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import app.infra.app_version as app_version
import app.infra.runtime_paths as runtime_paths

# 和 DemoHost APK 用同一个共享盘，只是换成 release 子目录
DEFAULT_SHARED_ROOT = r"\\10.205.4.20\Odc_Temp_File\archermind\zixin.mei\phone-remote-release"
MANIFEST_NAME = "update.json"
BLOB_DIR = "blobs"
STAGE_NAME = ".update-stage"
PLAN_NAME = ".update-plan.json"
LOG_NAME = ".update.log"
# 替换完成、即将重启时写下的标记：新进程启动时读它，把 /api/update/status
# 直接报成 done。否则重启后前端还在轮询，看到的是全新进程的 idle，
# 会一直等到 5 分钟超时才放弃 —— 用户看到的就是「转圈转了很久」。
DONE_NAME = ".update-done.json"

# 下载/校验过程中的进度，前端轮询 /api/update/status 读它
_progress: dict = {
    "state": "idle",          # idle | checking | downloading | applying | restarting | done | error
    "detail": "",
    "done": 0,
    "total": 0,
    "bytes_done": 0,
    "bytes_total": 0,
    "target": "",
}
_lock = threading.Lock()


def _set(**kw) -> None:
    with _lock:
        _progress.update(kw)


def _write_done(root: Path, version: str) -> None:
    """记一笔「刚更新到 version，马上重启」。

    重启之后原进程的 _progress 全没了，新进程只能靠这个文件把结果告诉前端。
    带时间戳是为了让过期标记（比如重启没成功、用户过几天才打开）自动失效。
    """
    try:
        (root / DONE_NAME).write_text(
            json.dumps({"version": version, "at": time.time()}, ensure_ascii=False),
            encoding="utf-8")
    except OSError:
        pass


def _consume_done(root: Path) -> None:
    """启动时读一次重启标记，把状态补成 done（读完即删）。"""
    p = root / DONE_NAME
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError:
        return
    # 不管内容能不能解析都先删掉：半截写入的坏文件留着也只会在每次启动时
    # 白白读一遍，而且会挡住下一次更新写新标记（同一路径）。
    try:
        p.unlink()
    except OSError:
        pass
    try:
        data = json.loads(raw)
    except ValueError:
        return
    if not isinstance(data, dict):
        return
    # 标记里写的是「要更新到哪个版本」。新进程的版本必须 ≥ 它才算这次更新
    # 真的生效了：小于说明替换没成功（或改的是别的安装目录），不能谎报成功。
    # 用 ≥ 而不是 == 是为了容错「只改了前端、exe 字节没变、版本号却变了」这种
    # 情况 —— 那种时候新进程读到的还是旧版本号，严格相等会白白空转 5 分钟。
    if app_version.is_newer(str(data.get("version") or ""), app_version.VERSION):
        return
    if time.time() - float(data.get("at") or 0) > 600:
        return
    _set(state="done", detail=f"已更新到 v{app_version.VERSION}",
         target=app_version.VERSION)


def snapshot() -> dict:
    with _lock:
        return dict(_progress)


# ---------------------------------------------------------------- 渠道与清单

def channel() -> tuple[str, str]:
    """返回 (kind, base)，kind 是 "http" 或 "file"。

    PHONE_REMOTE_UPDATE_URL 优先（方便临时指向测试服务器），否则用共享盘。
    """
    env = (os.environ.get("PHONE_REMOTE_UPDATE_URL") or "").strip()
    if env:
        return ("http", env.rstrip("/")) if env.lower().startswith(("http://", "https://")) \
            else ("file", env.rstrip("\\/"))
    return "file", DEFAULT_SHARED_ROOT


def _read_url(base: str, kind: str, rel: str, timeout: float = 20.0) -> bytes:
    if kind == "http":
        url = base + "/" + rel.lstrip("/")
        req = urllib.request.Request(url, headers={"User-Agent": "phone-remote-updater"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    return (Path(base) / rel).read_bytes()


def fetch_manifest(timeout: float = 20.0) -> dict | None:
    """读 update.json；渠道不可达就返回 None（不是错误，只是没配/没连上）。"""
    kind, base = channel()
    try:
        raw = _read_url(base, kind, MANIFEST_NAME, timeout=timeout)
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if not isinstance(data, dict) or not data.get("version"):
        return None
    return data


# ---------------------------------------------------------------- 本地文件

def install_root() -> Path:
    """安装目录（更新时所有相对路径的基准）。

    * 打包后：exe 所在目录（onedir 是 `<安装目录>/手机遥控台.exe`，
      资源在 `<安装目录>/_internal`）；
    * 源码直跑：仓库根目录。
    """
    if runtime_paths.is_frozen():
        return Path(sys.executable).resolve().parent
    return runtime_paths.resource_path()


def local_files() -> dict[str, dict]:
    """安装目录里所有需要参与差集的文件的 {相对路径: {size, sha256}}。

    跳过用户状态、临时文件、上一版留下的 `.old-*`。
    """
    out: dict[str, dict] = {}
    root = install_root()
    if not runtime_paths.is_frozen():
        # 源码模式：只比较只读资源，避免把 .git 也哈希一遍（几十万文件）
        res = runtime_paths.resource_path()
        for sub in ("web", "adb", "scrcpy"):
            d = runtime_paths.resource_path(sub)
            if not d.is_dir():
                continue
            for p in d.rglob("*"):
                if p.is_file():
                    out[p.relative_to(res).as_posix()] = _file_meta(p)
        return out

    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        name = p.name
        if ".old-" in name or ".new-" in name:
            continue  # 上次更新留下的临时件
        if rel.startswith("_adb_tmp/") or rel.startswith("_internal/_adb_tmp/"):
            continue  # adb daemon 的兜底日志目录
        if rel in (PLAN_NAME, LOG_NAME, DONE_NAME) or rel == "_manifest.json":
            continue  # 构建/升级过程文件，不参与差集
        out[rel] = _file_meta(p)
    return out


def _file_meta(p: Path) -> dict:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return {"size": p.stat().st_size, "sha256": h.hexdigest()}


# ---------------------------------------------------------------- 比较

def _remote_files(manifest: dict) -> dict[str, dict]:
    remote = manifest.get("files") or {}
    if isinstance(remote, list):  # 允许写成数组形式
        remote = {e["path"]: e for e in remote}
    return remote


def plan(manifest: dict) -> dict:
    """对比清单与本地，得出要下载/删除的文件。

    返回 {need: [(rel, meta)], remove: [rel], bytes: int, up_to_date: bool}
    """
    remote = _remote_files(manifest)
    local = local_files()

    need = []
    for rel, meta in remote.items():
        cur = local.get(rel)
        if not cur or cur["size"] != meta.get("size") or cur["sha256"] != meta.get("sha256"):
            need.append((rel, meta))
    # 远端已经删掉的文件：从本地清掉（只清理清单声明管的范围，不碰别的）
    managed = manifest.get("managed_prefixes") or []
    remove = []
    for rel in local:
        if rel in remote:
            continue
        if any(rel.startswith(pre) for pre in managed):
            remove.append(rel)
    return {
        "need": need,
        "remove": remove,
        "bytes": sum(int(m.get("size") or 0) for _, m in need),
        "up_to_date": not need and not remove,
    }


def check() -> dict:
    """查一次更新，返回给 /api/update/check 的 JSON。"""
    _set(state="checking", detail="正在读取更新清单…", done=0, total=0,
         bytes_done=0, bytes_total=0)
    manifest = fetch_manifest()
    if manifest is None:
        _set(state="idle", detail="没有连上更新渠道")
        kind, base = channel()
        return {"ok": False, "configured": False, "channel": kind, "base": base,
                "current": app_version.VERSION,
                "message": "未配置更新渠道（共享盘不可达或未设置 PHONE_REMOTE_UPDATE_URL）"}
    latest = str(manifest.get("version") or "")
    newer = app_version.is_newer(latest)
    p = plan(manifest) if newer else {"need": [], "remove": [], "bytes": 0, "up_to_date": True}
    _set(state="idle", detail="")
    return {
        "ok": True,
        "configured": True,
        "current": app_version.VERSION,
        "latest": latest,
        "newer": newer,
        "notes": manifest.get("notes") or "",
        "published": manifest.get("published") or "",
        "files": len(p["need"]),
        "bytes": p["bytes"],
        "removals": len(p["remove"]),
        "channel": channel()[0],
    }


# ---------------------------------------------------------------- 应用

def _download_one(kind: str, base: str, sha: str, dest: Path) -> None:
    """把一个 blob 下到 dest（先写 .part 再改名，避免半截文件被当成完整）。"""
    part = dest.with_name(dest.name + ".part")
    part.parent.mkdir(parents=True, exist_ok=True)
    if kind == "http":
        url = base + "/" + urllib.parse.quote(f"{BLOB_DIR}/{sha}")
        req = urllib.request.Request(url, headers={"User-Agent": "phone-remote-updater"})
        with urllib.request.urlopen(req, timeout=120) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            got = 0
            while True:
                chunk = r.read(1024 * 256)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                _bump(bytes_done=got, bytes_total=max(total, got))
    else:
        src = Path(base) / BLOB_DIR / sha
        with open(src, "rb") as r, open(part, "wb") as f:
            while True:
                chunk = r.read(1024 * 256)
                if not chunk:
                    break
                f.write(chunk)
                with _lock:
                    _progress["bytes_done"] += len(chunk)
    part.replace(dest)


def _bump(**kw) -> None:
    with _lock:
        for k, v in kw.items():
            _progress[k] = v


def _replace_in_place(rel: str, src: Path, root: Path, exe_path: Path | None,
                      pid: int) -> bool:
    """把 src 放到 root/rel。成功返回 True；文件被占用返回 False（交给外部脚本）。

    运行中的 exe 不能覆盖也不能删除，但可以**改名**；所以先改名成
    `.old-<pid>` 再复制新的进去。其它文件先改名旧版本再复制，出错就还原。
    """
    dst = root / rel
    old = dst.with_name(dst.name + f".old-{pid}")
    try:
        if dst == exe_path:
            try:
                old.unlink()
            except OSError:
                pass
            dst.rename(old)
            shutil.copy2(src, dst)
            return True

        if dst.exists():
            try:
                old.unlink()
            except OSError:
                pass
            dst.rename(old)
        shutil.copy2(src, dst)
        return True
    except OSError:
        # 还原：别把安装目录弄成少一个文件
        try:
            if old.exists() and not dst.exists():
                old.rename(dst)
        except OSError:
            pass
        return False


def apply_update(restart: bool = True) -> dict:
    """执行更新（阻塞，通常几秒到十几秒）。成功返回 {ok: True}。"""
    if not runtime_paths.is_frozen():
        _set(state="error", detail="源码模式不支持自动更新")
        return {"ok": False, "error": "当前是源码模式（python main.py），自动更新只在安装版可用"}
    manifest = fetch_manifest()
    if manifest is None:
        _set(state="error", detail="读不到更新清单")
        return {"ok": False, "error": "读不到更新清单（渠道不可达）"}
    latest = str(manifest.get("version") or "")
    if not app_version.is_newer(latest):
        _set(state="done", detail="已经是最新版本")
        return {"ok": True, "up_to_date": True, "current": app_version.VERSION}

    p = plan(manifest)
    if p["up_to_date"]:
        _set(state="done", detail="已经是最新版本")
        return {"ok": True, "up_to_date": True, "current": app_version.VERSION}

    kind, base = channel()
    root = install_root()
    _set(state="downloading", detail=f"正在更新到 v{latest}…", done=0,
         total=len(p["need"]), bytes_done=0, bytes_total=p["bytes"], target=latest)

    # 1) 下载到暂存目录并校验
    stage = root / STAGE_NAME
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True, exist_ok=True)
    try:
        for i, (rel, meta) in enumerate(p["need"], 1):
            sha = str(meta.get("sha256") or "")
            if not sha:
                raise RuntimeError(f"清单缺少 sha256：{rel}")
            dest = stage / rel
            _download_one(kind, base, sha, dest)
            got = _file_meta(dest)["sha256"]
            if got != sha:
                raise RuntimeError(f"校验失败：{rel}")
            _set(done=i)
    except Exception as exc:  # noqa: BLE001
        shutil.rmtree(stage, ignore_errors=True)
        _set(state="error", detail=f"{type(exc).__name__}: {exc}")
        return {"ok": False, "error": f"下载失败：{exc}"}

    # 2) 应用：能直接换的直接换，被占用的攒下来交给外部脚本
    _set(state="applying", detail="正在替换文件…")
    exe_path = Path(sys.executable).resolve()
    pid = os.getpid()
    pending: list[str] = []
    for rel, _meta in p["need"]:
        if not _replace_in_place(rel, stage / rel, root, exe_path, pid):
            pending.append(rel)

    if pending:
        # 有被占用的文件（通常是正在加载的 dll/pyd）。这时不能再半途重启：
        # 交给独立进程，等本进程退出后统一替换并重新启动。
        ok = _spawn_applier(root, latest, pending, p["remove"])
        if not ok:
            _set(state="error", detail="有文件被占用，且无法启动替换脚本")
            return {"ok": False,
                    "error": "有文件正被占用（可能是杀毒软件），请关闭程序后手动运行 setup"}
        _write_done(root, latest)
        _set(state="restarting", detail="正在重启以完成更新…", target=latest)
        time.sleep(0.4)
        os._exit(0)

    # 3) 删除远端已移除的文件
    for rel in p["remove"]:
        try:
            (root / rel).unlink()
        except OSError:
            pass

    shutil.rmtree(stage, ignore_errors=True)
    _set(state="done", detail=f"已更新到 v{latest}", target=latest)

    if restart:
        _write_done(root, latest)
        _restart()
    return {"ok": True, "updated": True, "version": latest}


def _spawn_applier(root: Path, version: str, files: list[str], remove: list[str]) -> bool:
    """起一个脱离的 PowerShell，等本进程退出后替换文件并重启。

    之所以用 PowerShell 而不是继续在本进程里等：被占用的是 python312.dll
    这类本进程正在加载的文件，只有进程退出才解得开；而退出之后就没代码
    可以跑了，只能靠外部小脚本。用 `-EncodedCommand`（UTF-16LE base64）
    传脚本，路径里有中文也不会有编码问题，也不受「禁止执行 .ps1 文件」
    的组策略影响（那条策略管的是脚本文件）。
    """
    plan_path = root / PLAN_NAME
    # args 一并记下来：重启时要原样带回去，否则 `--port 9000` 这类参数会丢，
    # 用户会发现程序起在别的端口上。正常双击启动时这一项是空列表。
    plan = {"version": version, "files": files, "remove": remove,
            "args": [a for a in sys.argv[1:]]}
    plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")

    exe_name = Path(sys.executable).name
    script = _applier_script(root, os.getpid(), exe_name)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    kwargs: dict = {"close_fds": True}
    if os.name == "nt":
        # 用 CREATE_NO_WINDOW + CREATE_NEW_PROCESS_GROUP，不是 DETACHED_PROCESS：
        # 实测 DETACHED 下 powershell.exe 起得来但什么都不执行（连日志都不写）。
        # NO_WINDOW 不弹黑框，且父进程退出后子进程照样活着（已验证）。
        kwargs["creationflags"] = 0x08000000 | 0x00000200
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            cwd=str(root), **kwargs)
    except OSError:
        return False
    return True


def _applier_script(root: Path, pid: int, exe_name: str) -> str:
    """生成替换脚本。所有路径用单引号字面量，PowerShell 里 '' 转义单引号。"""
    def q(p: str | Path) -> str:
        return "'" + str(p).replace("'", "''") + "'"

    r = q(root)
    return f"""$ErrorActionPreference = 'Stop'
$root = {r}
$log = Join-Path $root '{LOG_NAME}'
function Log($m) {{ Add-Content -LiteralPath $log -Value ('[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $m) -Encoding UTF8 }}
try {{
  Log 'applier start'
  $deadline = (Get-Date).AddSeconds(60)
  while ((Get-Process -Id {pid} -ErrorAction SilentlyContinue) -and ((Get-Date) -lt $deadline)) {{
    Start-Sleep -Milliseconds 300
  }}
  Start-Sleep -Milliseconds 400
  $plan = Get-Content -LiteralPath (Join-Path $root '{PLAN_NAME}') -Raw -Encoding UTF8 | ConvertFrom-Json
  $stage = Join-Path $root '{STAGE_NAME}'
  foreach ($rel in $plan.files) {{
    $src = Join-Path $stage $rel
    $dst = Join-Path $root $rel
    $dir = Split-Path -Parent $dst
    if ($dir -and -not (Test-Path -LiteralPath $dir)) {{ New-Item -ItemType Directory -Force -Path $dir | Out-Null }}
    Copy-Item -LiteralPath $src -Destination $dst -Force
    Log ('copy ' + $rel)
  }}
  foreach ($rel in $plan.remove) {{
    Remove-Item -LiteralPath (Join-Path $root $rel) -Force -ErrorAction SilentlyContinue
    Log ('rm ' + $rel)
  }}
  Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
  Remove-Item -LiteralPath (Join-Path $root '{PLAN_NAME}') -Force -ErrorAction SilentlyContinue
  Log 'restart'
  $env:PHONE_REMOTE_RESTARTING = '1'
  $progArgs = @()
  if ($plan.args) {{ foreach ($a in $plan.args) {{ $progArgs += [string]$a }} }}
  if ($progArgs.Count -gt 0) {{
    Start-Process -FilePath (Join-Path $root {q(exe_name)}) -WorkingDirectory $root -ArgumentList $progArgs
  }} else {{
    Start-Process -FilePath (Join-Path $root {q(exe_name)}) -WorkingDirectory $root
  }}
}} catch {{
  Log ('FAILED: ' + $_.Exception.Message)
}}
"""


def _restart() -> None:
    """启动新 exe 然后让本进程退出。

    用 subprocess.Popen 起一个脱离的进程，再 `os._exit`：服务器线程、adb
    子进程都会被系统回收，比慢慢 join 干净。
    """
    _set(state="restarting", detail="正在重启…")
    exe = Path(sys.executable)
    args = [str(exe)] + [a for a in sys.argv[1:]]
    # 告诉新进程「我是被更新拉起来的」：它要等旧进程放开端口再 bind，
    # 否则会撞上 0.6 秒的交接窗口，然后自己退出（见 main.py 的 bind 重试）。
    env = dict(os.environ)
    env["PHONE_REMOTE_RESTARTING"] = "1"
    kwargs: dict = {"close_fds": True, "env": env}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    try:
        subprocess.Popen(args, cwd=str(exe.parent), **kwargs)
    except OSError:
        return
    # 不要在这里等：旧进程还占着端口，新进程会自己重试 bind 最多 20 秒。
    # 反过来，如果新进程先起、旧进程迟迟不退，它在 20 秒后会正常报
    # 「端口被占用」并转去开浏览器 —— 不会出现两个实例同时写同一份状态。
    time.sleep(0.6)
    os._exit(0)


def cleanup_old() -> None:
    """启动时清理上一次更新留下的 `.old-*` / `.new-*` / 暂存目录。"""
    if not runtime_paths.is_frozen():
        return
    root = install_root()
    _consume_done(root)
    for p in root.rglob("*"):
        if p.is_file() and (".old-" in p.name or ".new-" in p.name):
            try:
                p.unlink()
            except OSError:
                pass
    stale = root / STAGE_NAME
    # 外部替换脚本还没跑完（plan 还在）时不能删暂存：它正要从那里取文件。
    if stale.exists() and not (root / PLAN_NAME).exists():
        shutil.rmtree(stale, ignore_errors=True)
