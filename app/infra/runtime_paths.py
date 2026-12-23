"""运行时路径解析：源码直跑 / 打包成 exe 后都能用。

为什么要单独一个模块
--------------------------------------------------
打包成单文件 exe 后，`__file__` 指向的是 PyInstaller 解压出来的
临时目录（`%TEMP%\\_MEIxxxxx`），进程一退出就整个删掉。任何往它旁边
写的状态文件（fixtures.json、boomplay 记账、日志、截图）都会**悄悄丢失**，
而且换台机器、换个用户都读不到。

所以这里把两类路径彻底分开：

* **只读资源**（web/ 前端产物、adb.exe、scrcpy.exe）
  -> `resource_path()`。打包后在 `sys._MEIPASS` 里，源码直跑时就是
     脚本所在目录。

* **可写状态**（fixtures.json、*.json 记账、screenshots/、日志）
  -> `state_dir()`。永远落在 `%APPDATA%\\phone-remote`（可用环境变量
     PHONE_REMOTE_STATE 覆盖），跟 exe 放哪、是不是临时目录无关。
     这样升级 exe、换个目录放 exe，设备记录和记账都还在。

顺带解决 adb 的定位：打包后 PATH 里通常没有 adb，但 adb.exe 就在
资源目录里，于是设置 `ADBUTILS_ADB_PATH` 让 adbutils 直接用内置那份。
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "phone-remote"


def is_frozen() -> bool:
    """是否跑在打包后的 exe 里。"""
    return bool(getattr(sys, "frozen", False))


def resource_path(*parts: str) -> Path:
    """只读资源目录（或其中的某个路径）。

    打包后：PyInstaller 的 `sys._MEIPASS`（onefile 是临时解压目录）。
    源码直跑：仓库根目录（本文件位于 app/infra/）。
    """
    base = getattr(sys, "_MEIPASS", None)
    # 源码直跑：本文件位于 app/infra/，仓库根在上两级
    root = Path(base) if base else Path(__file__).resolve().parents[2]
    return root.joinpath(*parts) if parts else root


def state_dir() -> Path:
    """可写的状态目录，保证存在。

    优先级：环境变量 PHONE_REMOTE_STATE > %APPDATA%\\phone-remote >
    用户主目录下的 .phone-remote。源码直跑时也用同一个目录，
    避免「开发时找不到设备记录、打包后又好了」这类假问题。
    """
    env = os.environ.get("PHONE_REMOTE_STATE")
    if env:
        p = Path(env).expanduser()
    else:
        appdata = os.environ.get("APPDATA")
        if appdata:
            p = Path(appdata) / APP_NAME
        else:
            p = Path.home() / f".{APP_NAME}"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        # 极端情况下（只读盘、权限异常）退回临时目录，至少别让整个程序崩掉
        import tempfile

        p = Path(tempfile.gettempdir()) / APP_NAME
        p.mkdir(parents=True, exist_ok=True)
    return p


def state_path(name: str) -> Path:
    """状态目录里的某个文件。"""
    return state_dir() / name


def screenshots_dir() -> Path:
    """截图输出目录，保证存在。"""
    p = state_dir() / "screenshots"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return p


def adb_temp_dir() -> Path | None:
    """adb daemon 备用日志目录（应用目录旁），供 main.py 启动 daemon 失败时兜底。

    为什么放在应用目录旁而不是状态目录 / %TEMP%
    ------------------------------------------
    内置 adb 36.0.0 启动 daemon 时**必定**去写 `<TEMP>\\adb.log`，写不了就
    `Fatal: cannot open ...adb.log: Permission denied` 直接退出，之后所有 adb
    命令统一报 `cannot connect to daemon`，设备「凭空消失」。

    实测（2026-11-07）：本机 `%TEMP%`、`%LOCALAPPDATA%` 以及
    `%APPDATA%\\phone-remote` 下的目录，Python 都能写，但**adb daemon 这个
    detached 子进程写不了**；只有应用目录（工作区）里的目录能写。所以兜底
    目录选在 `resource_path()` 旁边——那是源码直跑 / 打包后都确定可写的地方
    （打包后 `_MEIPASS` 本身就是解压出来的可写临时目录）。

    注意：不能用「Python 能不能写 adb.log」来判断，这样会误判为正常（实测
    Python 写 OK 但 adb 仍失败），必须由 main.py 真的 `adb start-server`
    一次，看返回码再决定用不用这个目录。
    """
    try:
        p = resource_path("_adb_tmp")
        p.mkdir(parents=True, exist_ok=True)
        return p
    except OSError:
        return None


def find_adb() -> str | None:
    """定位 adb 可执行文件。

    顺序：环境变量 ADBUTILS_ADB_PATH > PATH > 资源目录 > adbutils 自带的 adb。
    两条调用链都使用同一份可执行文件，即使源码环境的 PATH 没有 adb。
    """
    env = os.environ.get("ADBUTILS_ADB_PATH")
    if env and Path(env).is_file():
        return env

    found = shutil.which("adb")
    if found:
        os.environ["ADBUTILS_ADB_PATH"] = found
        return found

    # macOS 上的 adb 基本都来自 Homebrew，而 Homebrew 的 bin 不一定在 PATH 里：
    # 从 Finder 启动的 GUI 进程只用 launchd 的默认 PATH（/usr/bin:/bin:...），
    # Codex / VS Code 的任务沙箱也会把 PATH 换成它自己那套精简值。这两种情况下
    # shutil.which("adb") 都是 None，而设备明明插着、adb 也确实装着，于是整个
    # 应用表现为「检测不到设备」。所以显式再探一遍标准安装位置。
    if os.name != "nt":
        for cand in ("/opt/homebrew/bin/adb", "/usr/local/bin/adb"):
            if Path(cand).is_file():
                os.environ["ADBUTILS_ADB_PATH"] = cand
                return cand

    exe = "adb.exe" if os.name == "nt" else "adb"
    for cand in (resource_path("adb", exe), resource_path(exe), resource_path("bin", exe)):
        if cand.is_file():
            os.environ["ADBUTILS_ADB_PATH"] = str(cand)
            return str(cand)
    import adbutils

    if env:
        os.environ.pop("ADBUTILS_ADB_PATH", None)
    try:
        found = adbutils.adb_path()
    except (adbutils.AdbError, OSError):
        return None
    os.environ["ADBUTILS_ADB_PATH"] = found
    return found


def bootstrap() -> str | None:
    """启动时调一次：定位 adb、准备状态目录、返回 adb 路径。

    幂等，重复调用没有副作用。
    """
    state_dir()
    screenshots_dir()
    return find_adb()
