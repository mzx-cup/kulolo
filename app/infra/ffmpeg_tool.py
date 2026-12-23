r"""ffmpeg 按需获取：安装包里不再带它（省 ~105 MB），第一次造视频素材时下载。

为什么改成按需下载
--------------------------------------------------
只有「视频省存储卡片」这一个场景需要 ffmpeg，而 imageio-ffmpeg 自带的
`ffmpeg-win-x86_64-v9.0.2.exe` 解压后 105 MB —— 打进安装包意味着**每台电脑
都要为一年用不上一次的功能多装 105 MB**，而且它「基本永不变化」，程序内更新
的增量差集也永远拖着它。改成按需下载后安装包从 ~142 MB 降到 ~37 MB。

查找顺序
--------------------------------------------------
1. 环境变量 `PHONE_REMOTE_FFMPEG`（显式指定，最高优先）
2. 状态目录里已经下载过的那份 `%APPDATA%\phone-remote\bin\ffmpeg.exe`
3. 系统 PATH 里的 `ffmpeg`（自己装过的就别再下一份）
4. 现场下载：PyPI 上 imageio-ffmpeg 0.8.2 的 Windows wheel（38.9 MB），
   校验 sha256 后只取里面的 ffmpeg 可执行文件，解压到状态目录 `bin/`。

下载源有主备两个（PyPI 官方 + 阿里云镜像），任一可用即可；wheel 与解出来的
可执行文件都要过 sha256，校验不过就换一个源重试，绝不把没验过的二进制喂给
`subprocess`。整个过程只写状态目录，不碰安装目录。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import app.infra.runtime_paths as runtime_paths

# PyPI imageio-ffmpeg 0.8.2 的 Windows wheel（内含 ffmpeg 9.0.2 静态构建）。
WHEEL_URLS = (
    "https://files.pythonhosted.org/packages/d9/07/"
    "73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/"
    "imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl",
    "https://mirrors.aliyun.com/pypi/web/packages/d9/07/"
    "73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/"
    "imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl",
)
WHEEL_SHA256 = "c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7"
WHEEL_SIZE = 38893844
# wheel 里那个可执行文件的路径，以及它解出来之后的 sha256 / 大小。
EXE_MEMBER = "imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
EXE_SHA256 = "3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec"
EXE_SIZE = 105423872
# 低于这个大小一定不是完整的 ffmpeg（防止半截文件被当成可用）。
MIN_EXE_SIZE = 60 * 1000 * 1000

EXE_NAME = "ffmpeg.exe"
# 同进程里多台设备同时跑这个场景时，只让一个线程去下载。
_lock = threading.Lock()


class FfmpegUnavailable(RuntimeError):
    """找不到也下载不到可用的 ffmpeg。"""


def _bin_dir() -> Path:
    return runtime_paths.state_dir() / "bin"


def local_exe() -> Path | None:
    """状态目录里已经下载好的那份（没有或明显不完整就返回 None）。"""
    p = _bin_dir() / EXE_NAME
    try:
        if p.is_file() and p.stat().st_size >= MIN_EXE_SIZE:
            return p
    except OSError:
        pass
    return None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, report) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "phone-remote/ffmpeg-fetch"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        last = 0
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if report and total and done - last >= 8 << 20:
                last = done
                report("下载 ffmpeg %.0f%%（%.1f / %.1f MB）"
                       % (done * 100.0 / total, done / 1048576.0, total / 1048576.0))


def _fetch_one(url: str, bin_dir: Path, report) -> Path:
    """从一个源下载 wheel → 校验 → 解出可执行文件 → 原子替换到位。"""
    tmp = bin_dir / ("ffmpeg-download-%d.whl" % os.getpid())
    try:
        if report:
            report("首次使用：正在下载 ffmpeg（约 39 MB，仅此一次）")
        _download(url, tmp, report)
        size = tmp.stat().st_size
        if size != WHEEL_SIZE:
            raise FfmpegUnavailable("下载大小不对：%d ≠ %d" % (size, WHEEL_SIZE))
        digest = _sha256(tmp)
        if digest != WHEEL_SHA256:
            raise FfmpegUnavailable("下载校验失败：%s" % digest)
        if report:
            report("下载完成，正在解压 ffmpeg…")
        staged = bin_dir / ("ffmpeg-%d.exe.part" % os.getpid())
        try:
            with zipfile.ZipFile(tmp) as zf:
                with zf.open(EXE_MEMBER) as src, open(staged, "wb") as dst:
                    shutil.copyfileobj(src, dst, length=1 << 20)
            if staged.stat().st_size != EXE_SIZE or _sha256(staged) != EXE_SHA256:
                raise FfmpegUnavailable("解压出来的 ffmpeg 校验失败")
            final = bin_dir / EXE_NAME
            # 另一个进程可能刚好也下完了：替换是原子的，谁后写谁赢，内容一样。
            os.replace(staged, final)
            return final
        finally:
            staged.unlink(missing_ok=True)
    finally:
        tmp.unlink(missing_ok=True)


def _download_into(bin_dir: Path, report) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for url in WHEEL_URLS:
        for attempt in range(2):
            try:
                return _fetch_one(url, bin_dir, report)
            except (urllib.error.URLError, OSError, zipfile.BadZipFile, FfmpegUnavailable) as exc:
                errors.append("%s → %s: %s" % (url.split("/")[2], type(exc).__name__, exc))
                if attempt == 0:
                    time.sleep(1.5)
    raise FfmpegUnavailable(
        "自动下载 ffmpeg 失败（已试 %d 个源）：%s。请联网后重试，或把 ffmpeg.exe 放进 PATH，"
        "也可以用环境变量 PHONE_REMOTE_FFMPEG 指定。" % (len(WHEEL_URLS), "；".join(errors))
    )


def ensure(report=None) -> str:
    """返回可用的 ffmpeg 可执行文件路径；都没有就现场下载一份。

    `report` 是可选的进度回调 `report(msg: str) -> None`，用来把下载进度
    写进运行日志（场景的 `r.log`）。
    """
    env = os.environ.get("PHONE_REMOTE_FFMPEG")
    if env and os.path.isfile(env):
        return env
    with _lock:
        cached = local_exe()
        if cached is not None:
            return str(cached)
        found = shutil.which("ffmpeg")
        if found:
            return found
        try:
            return str(_download_into(_bin_dir(), report))
        except FfmpegUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001 —— 落盘失败（只读盘/权限）也要给出人话
            raise FfmpegUnavailable(
                "下载 ffmpeg 时出错：%s: %s。请把 ffmpeg.exe 放进 PATH，"
                "或用环境变量 PHONE_REMOTE_FFMPEG 指定。" % (type(exc).__name__, exc)
            ) from exc
