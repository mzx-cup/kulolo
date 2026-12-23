"""GitHub 正式版整包更新。下载并校验后交给独立进程覆盖安装。"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import app.infra.app_version as app_version
import app.infra.runtime_paths as runtime_paths
import app.infra.updater as updater

REPO = "mzx-cup/kulolo"
RELEASE_ENDPOINT = f"https://api.github.com/repos/{REPO}/releases/latest"
SHARED_DIR = Path(updater.DEFAULT_SHARED_ROOT)
SOURCES = ("github", "share")
UPDATE_BUSY = ("downloading", "applying", "restarting")
_RESULT = "github-update-result.json"
_PENDING = "download.json"
# release-assets CDN 偶尔会把连接重置（实测同一地址三次里断一次），整包 148MB
# 断在中途等于白下，所以远端下载失败要能自己重来。
DOWNLOAD_ATTEMPTS = 3
DOWNLOAD_RETRY_DELAY = 2.0


def _request(url: str, *, api: bool = False):
    headers = {"User-Agent": f"phone-remote/{app_version.VERSION}"}
    if api:
        headers["Accept"] = "application/vnd.github+json"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20)


def _github_release() -> tuple[dict, dict | None]:
    try:
        with _request(RELEASE_ENDPOINT, api=True) as response:
            info = json.load(response)
    except OSError:
        info = _public_release()
    tag = info.get("tag_name", "")
    if info.get("draft") or info.get("prerelease") or not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("GitHub 没有可用的正式版本")
    if not app_version.is_newer(tag[1:], app_version.VERSION):
        return info, None
    name = f"phone-remote-setup-{tag}.exe"
    url = f"https://github.com/{REPO}/releases/download/{tag}/{name}"
    for asset in info.get("assets", []):
        if (asset.get("name") == name and asset.get("browser_download_url") == url
                and asset.get("state") == "uploaded"
                and re.fullmatch(r"sha256:[0-9a-f]{64}", asset.get("digest") or "")
                and isinstance(asset.get("size"), int) and 0 < asset["size"] <= 1024**3):
            return info, asset
    raise ValueError(f"GitHub Releases 缺少可校验的 Windows 安装包 {name}")


def _shared_release() -> tuple[dict, dict | None]:
    manifest = json.loads((SHARED_DIR / "phone-remote-update.json").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("共享盘更新清单无效")
    version = manifest.get("version", "")
    digest = manifest.get("sha256", "")
    size = manifest.get("size")
    if (not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version)
            or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or type(size) is not int or not 0 < size <= 1024**3):
        raise ValueError("共享盘更新清单无效")
    release = {"tag_name": f"v{version}", "body": manifest.get("notes") or ""}
    if not app_version.is_newer(version, app_version.VERSION):
        return release, None
    name = f"phone-remote-setup-v{version}.exe"
    setup = SHARED_DIR / name
    if not setup.is_file() or setup.stat().st_size != size:
        raise ValueError(f"共享盘缺少安装包 {name}，或文件大小不符")
    return release, {"name": name, "browser_download_url": str(setup),
                     "size": size, "digest": f"sha256:{digest}"}


def _release(source: str = "github") -> tuple[dict, dict | None]:
    if source == "github":
        return _github_release()
    if source == "share":
        return _shared_release()
    raise ValueError("未知更新来源")


def _public_release() -> dict:
    base = f"https://github.com/{REPO}/releases"
    with _request(base + "/latest") as reply:
        match = re.fullmatch(re.escape(base) + r"/tag/(v\d+\.\d+\.\d+)", reply.geturl())
    if not match:
        raise ValueError("无法确认 GitHub 最新正式版本")
    tag = match[1]
    info = {"tag_name": tag}
    if not app_version.is_newer(tag[1:], app_version.VERSION):
        return info
    with _request(f"{base}/download/{tag}/phone-remote-update.json") as reply:
        manifest = json.load(reply)
    if manifest.get("version") != tag[1:]:
        raise ValueError("GitHub 安装包的版本清单不匹配")
    name = f"phone-remote-setup-{tag}.exe"
    return {**info, "body": manifest.get("notes"), "assets": [{
        "name": name, "browser_download_url": f"{base}/download/{tag}/{name}",
        "state": "uploaded", "size": manifest.get("size"),
        "digest": f"sha256:{manifest.get('sha256')}",
    }]}


def check(source: str = "github") -> dict:
    data = {"current": app_version.VERSION, "channel": source}
    try:
        release, asset = _release(source)
    except (ValueError, OSError) as error:
        return {**data, "ok": False, "configured": False, "message": f"检查更新失败：{error}"}
    return {**data, "ok": True, "configured": True, "newer": asset is not None,
            "latest": release["tag_name"][1:], "notes": release.get("body") or "",
            "published": release.get("published_at") or "", "files": int(asset is not None),
            "bytes": asset["size"] if asset else 0, "removals": 0}


def _desktop() -> tuple[int, Path] | None:
    if not runtime_paths.is_frozen():
        return None
    pid = os.environ.get("PHONE_REMOTE_DESKTOP_PID", "")
    host = Path(sys.executable).resolve().parents[1] / "手机遥控台.exe"
    if not pid.isdecimal() or int(pid) <= 0 or not host.is_file():
        return None
    return int(pid), host


def reserve(source: str = "github") -> str:
    """在 HTTP 场景锁内调用，避免开始下载时同时派发新场景。"""
    if _desktop() is None:
        return "请从安装版桌面窗口启动更新"
    if source not in SOURCES:
        return "未知更新来源"
    if updater.snapshot()["state"] in (*UPDATE_BUSY, "downloaded", "ready_to_restart"):
        return "更新已经在进行了"
    updater._set(state="downloading", detail=f"正在检查{'共享盘' if source == 'share' else 'GitHub'}安装包…",
                 done=0, total=1, bytes_done=0, bytes_total=0, target="")
    return ""


class _Truncated(Exception):
    """收到的字节数少于声明大小：多半是连接被掐断，重试有意义。"""


def _retryable(error: Exception) -> bool:
    """这次失败值不值得自己重来一次。

    连接被重置、超时、响应提前结束都是 CDN 抖动，重来多半能好；
    404 / 403 这类说明资产本身有问题，重来只会白等。
    """
    if isinstance(error, urllib.error.HTTPError):
        return error.code == 429 or error.code >= 500
    return isinstance(error, (_Truncated, OSError, http.client.HTTPException))


def _fetch(url: str, part: Path, expected: int) -> str:
    """把 url 整包写进 part，返回内容的 sha256 十六进制。"""
    digest = hashlib.sha256()
    downloaded = 0
    stream = _request(url) if url.startswith("https://") else Path(url).open("rb")
    with stream as response, part.open("wb") as output:
        while chunk := response.read(256 * 1024):
            downloaded += len(chunk)
            if downloaded > expected:
                raise ValueError("安装包超出 GitHub 声明的大小")
            digest.update(chunk)
            output.write(chunk)
            updater._set(bytes_done=downloaded)
    if downloaded != expected:
        raise _Truncated(f"只收到 {downloaded}/{expected} 字节")
    return digest.hexdigest()


def _download(asset: dict, directory: Path) -> Path:
    target = directory / asset["name"]
    part = target.with_suffix(".part")
    url = asset["browser_download_url"]
    # 共享盘是本地文件，读失败重试没有意义；只有远端才重试。
    attempts = DOWNLOAD_ATTEMPTS if url.startswith("https://") else 1
    detail = updater.snapshot()["detail"]
    try:
        for attempt in range(1, attempts + 1):
            try:
                digest = _fetch(url, part, asset["size"])
            except Exception as error:
                if not _retryable(error):
                    raise
                if attempt == attempts:
                    raise ValueError(
                        f"安装包下载失败（试了 {attempts} 次）：{error}") from error
                updater._set(bytes_done=0,
                             detail=f"下载中断，正在重试（第 {attempt + 1}/{attempts} 次）…")
                time.sleep(DOWNLOAD_RETRY_DELAY)
                continue
            if attempt > 1:
                updater._set(detail=detail)
            if "sha256:" + digest != asset["digest"]:
                raise ValueError("安装包大小或 SHA-256 校验失败")
            part.replace(target)
            return target
        raise ValueError("安装包下载失败")
    finally:
        part.unlink(missing_ok=True)


_INSTALL = r"""
$ErrorActionPreference = 'Stop'
$plan = Get-Content -LiteralPath $env:PHONE_REMOTE_UPDATE_PLAN -Raw -Encoding UTF8 | ConvertFrom-Json
$state = 'error'
$detail = ''
$restart = Test-Path -LiteralPath $plan.host
$scriptLog = Join-Path (Split-Path -Parent $plan.log) 'install-script.log'
function Write-UpdateLog([string]$text) {
    try {
        $line = ('{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $text)
        Add-Content -LiteralPath $scriptLog -Value $line -Encoding UTF8
    } catch { }
}
try {
    Write-UpdateLog "install script started (windowPid=$($plan.windowPid) backendPid=$($plan.backendPid) version=$($plan.version))"
    foreach ($id in @($plan.windowPid, $plan.backendPid)) {
        if (-not (Get-Process -Id $id -ErrorAction SilentlyContinue)) { continue }
        # 给程序一点自己退出的时间（宿主读到 restarting 会关窗，后端随 stdin 关闭退出）。
        # 旧版用 Wait-Process -Timeout 30：超时直接抛错，结果既不安装也不重启。
        $deadline = (Get-Date).AddSeconds(8)
        while ((Get-Date) -lt $deadline) {
            if (-not (Get-Process -Id $id -ErrorAction SilentlyContinue)) { break }
            Start-Sleep -Milliseconds 200
        }
        if (Get-Process -Id $id -ErrorAction SilentlyContinue) {
            Write-UpdateLog "process $id still running after grace period, terminating it"
            # 只杀这一个进程，不能带 /T：本脚本自己是后端的子进程，杀进程树会把脚本自己也带走。
            try { Stop-Process -Id $id -Force -ErrorAction Stop } catch { Write-UpdateLog "stop $id failed: $($_.Exception.Message)" }
            $killDeadline = (Get-Date).AddSeconds(5)
            while ((Get-Date) -lt $killDeadline -and (Get-Process -Id $id -ErrorAction SilentlyContinue)) {
                Start-Sleep -Milliseconds 150
            }
        }
    }
    # PyInstaller 单文件后端还有一个 bootloader 父进程（和 Python 子进程不同 pid），
    # 以及可能残留的宿主进程：同目录下的 手机遥控台.exe 全部收掉，避免安装器替换文件失败。
    $installDir = (Split-Path -Parent $plan.host).TrimEnd('\') + '\'
    $left = @(Get-CimInstance Win32_Process -Filter "Name='手机遥控台.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($installDir, [System.StringComparison]::OrdinalIgnoreCase) })
    foreach ($proc in $left) {
        Write-UpdateLog "stopping leftover process $($proc.ProcessId) $($proc.ExecutablePath)"
        try { Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop } catch { Write-UpdateLog "stop $($proc.ProcessId) failed: $($_.Exception.Message)" }
    }
    if ($left.Count -gt 0) { Start-Sleep -Milliseconds 600 }
    $actual = (Get-FileHash -LiteralPath $plan.setup -Algorithm SHA256).Hash
    if ($actual -ne $plan.sha256) { throw 'Installer checksum changed after download' }
    $dirArg = '/DIR="' + (Split-Path -Parent $plan.host) + '"'
    $logArg = '/LOG="' + $plan.log + '"'
    Write-UpdateLog "running installer $($plan.setup) -> $(Split-Path -Parent $plan.host)"
    $setup = Start-Process -FilePath $plan.setup -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/NORESTARTAPPLICATIONS',
        '/NOCLOSEAPPLICATIONS', $dirArg, $logArg
    ) -WindowStyle Hidden -Wait -PassThru
    Write-UpdateLog "installer exited with $($setup.ExitCode)"
    if ($setup.ExitCode -ne 0) { throw "Installer exit code $($setup.ExitCode)" }
    $state = 'done'
} catch {
    $detail = $_.Exception.Message
    Write-UpdateLog "install failed: $detail"
} finally {
    try {
        $resultDir = Split-Path -Parent $plan.result
        if ($resultDir -and -not (Test-Path -LiteralPath $resultDir)) {
            New-Item -ItemType Directory -Path $resultDir -Force | Out-Null
        }
        @{state=$state; detail=$detail; target=$plan.version} | ConvertTo-Json -Compress |
            Set-Content -LiteralPath $plan.result -Encoding UTF8
    } catch {
        Write-UpdateLog "write result failed: $($_.Exception.Message)"
    }
    # 不管安装成功与否，只要宿主还在就把它拉起来（失败时用户看到的是旧版本，而不是窗口消失）。
    if ($restart -and (Test-Path -LiteralPath $plan.host)) {
        Start-Sleep -Milliseconds 500
        Write-UpdateLog "restarting host $($plan.host)"
        Start-Process -FilePath $plan.host -WorkingDirectory (Split-Path -Parent $plan.host)
    }
}
"""


def apply() -> None:
    try:
        desktop = _desktop()
        if desktop is None:
            raise ValueError("请从安装版桌面窗口启动更新")
        window_pid, host = desktop
        release, asset = _release()
        if asset is None:
            updater._set(state="done", detail="当前已经是最新版本")
            return
        version = release["tag_name"][1:]
        state = runtime_paths.state_dir()
        directory = state / "github-update"
        directory.mkdir(exist_ok=True)
        updater._set(detail=f"正在从 GitHub 下载 v{version}…", bytes_total=asset["size"], target=version)
        setup = _download(asset, directory)
        script = directory / "install.ps1"
        script.write_text(_INSTALL, encoding="utf-8")
        plan = directory / "install.json"
        plan.write_text(json.dumps({"windowPid": window_pid, "backendPid": os.getpid(),
                                    "host": str(host), "setup": str(setup), "version": version,
                                    "sha256": asset["digest"][7:], "result": str(state / _RESULT),
                                    "log": str(directory / "install.log")}), encoding="utf-8")
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(script)],
            env={**os.environ, "PHONE_REMOTE_UPDATE_PLAN": str(plan)},
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        updater._set(state="restarting", detail="安装包校验通过，正在退出并安装…", done=1)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        updater._set(state="error", detail=f"GitHub 更新失败：{error}")


def _pending_path() -> Path:
    return runtime_paths.state_dir() / "github-update" / _PENDING


def _verified_pending() -> dict:
    data = json.loads(_pending_path().read_text(encoding="utf-8"))
    setup = Path(data["setup"])
    if not setup.is_file() or setup.stat().st_size != data["size"]:
        raise ValueError("已下载的安装包不存在或大小不符，请重新下载")
    digest = hashlib.sha256()
    with setup.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    if digest.hexdigest() != data["sha256"]:
        raise ValueError("安装包校验失败，请重新下载")
    if not app_version.is_newer(data["version"], app_version.VERSION):
        raise ValueError("这个安装包已不是新版本")
    return data


def download(source: str = "github") -> None:
    try:
        if _desktop() is None:
            raise ValueError("请在安装版桌面窗口中更新")
        release, asset = _release(source)
        if asset is None:
            updater._set(state="done", detail="当前已经是最新版本")
            return
        version = release["tag_name"][1:]
        directory = _pending_path().parent
        directory.mkdir(exist_ok=True)
        _pending_path().unlink(missing_ok=True)
        updater._set(detail=f"正在从{'共享盘' if source == 'share' else 'GitHub'}下载 v{version}…",
                     bytes_total=asset["size"], target=version)
        setup = _download(asset, directory)
        _pending_path().write_text(json.dumps({"setup": str(setup), "version": version,
            "sha256": asset["digest"][7:], "size": asset["size"]}), encoding="utf-8")
        updater._set(state="downloaded", detail="下载完成，安装包已校验", done=1, total=1)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        updater._set(state="error", detail=f"更新下载失败：{error}")


def prepare_install() -> None:
    try:
        pending = _verified_pending()
        updater._set(state="ready_to_restart", detail="安装准备完成，点击重启后自动安装新版本",
                     target=pending["version"], done=1, total=1,
                     bytes_done=pending["size"], bytes_total=pending["size"])
    except (ValueError, OSError, KeyError) as error:
        updater._set(state="error", detail=f"安装准备失败：{error}")


def restart() -> str:
    desktop = _desktop()
    if desktop is None:
        return "请在安装版桌面窗口中更新"
    if updater.snapshot()["state"] != "ready_to_restart":
        return "请先下载并准备安装"
    try:
        pending = _verified_pending()
        window_pid, host = desktop
        directory = _pending_path().parent
        script = directory / "install.ps1"
        script.write_text(_INSTALL, encoding="utf-8")
        plan = directory / "install.json"
        plan.write_text(json.dumps({"windowPid": window_pid, "backendPid": os.getpid(),
            "host": str(host), "setup": pending["setup"], "version": pending["version"],
            "sha256": pending["sha256"], "result": str(runtime_paths.state_dir() / _RESULT),
            "log": str(directory / "install.log")}), encoding="utf-8")
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(script)],
            env={**os.environ, "PHONE_REMOTE_UPDATE_PLAN": str(plan)},
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        _pending_path().unlink(missing_ok=True)
        updater._set(state="restarting", detail="正在重启并安装更新…", done=1)
        return ""
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        return f"无法开始重启：{error}"


def restore_pending() -> None:
    if _desktop() is None or updater.snapshot()["state"] != "idle":
        return
    try:
        pending = _verified_pending()
    except (ValueError, OSError, KeyError):
        return
    updater._set(state="downloaded", detail="安装包已下载，等待安装", target=pending["version"],
                 done=1, total=1, bytes_done=pending["size"], bytes_total=pending["size"])


def restore_result() -> None:
    if _desktop() is None:
        return
    result = runtime_paths.state_dir() / _RESULT
    try:
        data = json.loads(result.read_text(encoding="utf-8-sig"))
        result.unlink()
        target = data["target"]
        if data["state"] == "done" and not app_version.is_newer(target):
            updater._set(state="done", detail=f"已更新到 v{app_version.VERSION}", target=target, done=1, total=1)
        else:
            updater._set(state="error", detail=f"安装失败：{data.get('detail') or '版本未生效'}", target=target)
    except (FileNotFoundError, OSError, KeyError, ValueError):
        pass
