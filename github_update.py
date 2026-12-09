"""GitHub 正式版整包更新。下载并校验后交给独立进程覆盖安装。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import app_version
import runtime_paths
import updater

REPO = "mzx-cup/kulolo"
RELEASE_ENDPOINT = f"https://api.github.com/repos/{REPO}/releases/latest"
UPDATE_BUSY = ("downloading", "applying", "restarting")
_RESULT = "github-update-result.json"


def _request(url: str, *, api: bool = False):
    headers = {"User-Agent": f"phone-remote/{app_version.VERSION}"}
    if api:
        headers["Accept"] = "application/vnd.github+json"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20)


def _release() -> tuple[dict, dict | None]:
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


def check() -> dict:
    data = {"current": app_version.VERSION, "channel": "github"}
    try:
        release, asset = _release()
    except (ValueError, OSError) as error:
        return {**data, "ok": False, "configured": False, "message": f"检查 GitHub 更新失败：{error}"}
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


def reserve() -> str:
    """在 HTTP 场景锁内调用，避免开始下载时同时派发新场景。"""
    if _desktop() is None:
        return "请从安装版桌面窗口启动更新"
    if updater.snapshot()["state"] in UPDATE_BUSY:
        return "更新已经在进行了"
    updater._set(state="downloading", detail="正在检查 GitHub 安装包…",
                 done=0, total=1, bytes_done=0, bytes_total=0, target="")
    return ""


def _download(asset: dict, directory: Path) -> Path:
    target = directory / asset["name"]
    part = target.with_suffix(".part")
    expected = asset["size"]
    digest = hashlib.sha256()
    downloaded = 0
    try:
        with _request(asset["browser_download_url"]) as response, part.open("wb") as output:
            while chunk := response.read(256 * 1024):
                downloaded += len(chunk)
                if downloaded > expected:
                    raise ValueError("安装包超出 GitHub 声明的大小")
                digest.update(chunk)
                output.write(chunk)
                updater._set(bytes_done=downloaded)
        if downloaded != expected or "sha256:" + digest.hexdigest() != asset["digest"]:
            raise ValueError("安装包大小或 SHA-256 校验失败")
        part.replace(target)
        return target
    finally:
        part.unlink(missing_ok=True)


_INSTALL = r"""
$ErrorActionPreference = 'Stop'
$plan = Get-Content -LiteralPath $env:PHONE_REMOTE_UPDATE_PLAN -Raw -Encoding UTF8 | ConvertFrom-Json
$state = 'error'
$detail = ''
$restart = $false
try {
    foreach ($id in @($plan.windowPid, $plan.backendPid)) {
        $running = Get-Process -Id $id -ErrorAction SilentlyContinue
        if ($running) { Wait-Process -InputObject $running -Timeout 30 }
    }
    $restart = $true
    $actual = (Get-FileHash -LiteralPath $plan.setup -Algorithm SHA256).Hash
    if ($actual -ne $plan.sha256) { throw 'Installer checksum changed after download' }
    $dirArg = '/DIR="' + (Split-Path -Parent $plan.host) + '"'
    $logArg = '/LOG="' + $plan.log + '"'
    $setup = Start-Process -FilePath $plan.setup -ArgumentList @(
        '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/NORESTARTAPPLICATIONS',
        '/NOCLOSEAPPLICATIONS', $dirArg, $logArg
    ) -WindowStyle Hidden -Wait -PassThru
    if ($setup.ExitCode -ne 0) { throw "Installer exit code $($setup.ExitCode)" }
    $state = 'done'
} catch {
    $detail = $_.Exception.Message
} finally {
    @{state=$state; detail=$detail; target=$plan.version} | ConvertTo-Json -Compress |
        Set-Content -LiteralPath $plan.result -Encoding UTF8
    if ($restart -and (Test-Path -LiteralPath $plan.host)) {
        Start-Process -FilePath $plan.host -WorkingDirectory (Split-Path -Parent $plan.host) -WindowStyle Hidden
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
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(script)],
            env={**os.environ, "PHONE_REMOTE_UPDATE_PLAN": str(plan)},
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        updater._set(state="restarting", detail="安装包校验通过，正在退出并安装…", done=1)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        updater._set(state="error", detail=f"GitHub 更新失败：{error}")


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
