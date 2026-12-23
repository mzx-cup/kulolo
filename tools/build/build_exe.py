"""打包：`python build_exe.py`（默认目录式）或 `python build_exe.py --onefile`。

两种产物
--------------------------------------------------
**目录式（默认，推荐）**
    dist/手机遥控台/
        手机遥控台.exe           ~7 MB   ← 全部 Python 代码 + 依赖
        _internal/web/           ~45 MB  ← 前端产物 + 卡片图
        _internal/adb/           ~6 MB
        _internal/scrcpy/        ~10 MB

    好处：改代码时只有那 7 MB 的 exe 会变，其它文件字节不变。配合
    `release.py` + 程序内「检查更新」，日常升级只下几 MB 而不是 200 MB。
    代价：一个文件夹，首次安装用 `release.py` 打出来的 setup.exe 更省事。

**单文件（`--onefile`，旧方式）**
    dist/手机遥控台.exe         ~200 MB
    双击即用、只有一个文件，但每次升级都得整包重下。

打进去的东西
--------------------------------------------------
* 全部 .py 源码
* `web/`（前端构建产物，必须先跑 `cd web-src && npm run build`）
* `adb/adb.exe` + `AdbWinApi.dll` + `AdbWinUsbApi.dll`
  —— 从本机已装的 adb 复制过来（默认 `C:\\Program Files\\ADB`，
     可用 `ADB_SRC` 环境变量覆盖）。目标机不用再装 adb。
* `scrcpy/`（可选）—— 本机找到 scrcpy 就一起塞进去，找不到就不塞，
  网页上对应按钮会自动置灰。

不打的状态文件：`fixtures.json`、`boomplay_music_state.json` 这类都落在
`%APPDATA%\\phone-remote`（见 runtime_paths.py），升级不会丢设备记录。

裁剪无用依赖
--------------------------------------------------
本项目的 Python 环境里装了不少跟运行无关的包（scipy/pandas/matplotlib/
IPython/jedi 是工具脚本或间接依赖带进来的），PyInstaller 会把它们整个
打进产物。实测它们占 ~110 MB 且运行时一个都不 import，所以 `EXCLUDES`
里显式排除。**如果以后某个场景真的用上了其中某个包，打包会正常成功、
但运行时才 ImportError** —— 所以新增这类依赖时记得到这里去掉对应名字。

图标
--------------------------------------------------
有 `assets/app.ico` 就用它（随仓库提供，由 `tools/make_icon.py` 生成），
没有就用 PyInstaller 默认图标。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BUILD = ROOT / "build"
DIST = ROOT / "dist"
STAGE = BUILD / "stage"          # 收集好要打进去的外部资源
APP_NAME = "手机遥控台"

ADB_SRC_DEFAULT = r"C:\Program Files\ADB"
ADB_FILES = ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll")

# 运行时用不到的大包。数字是实测占用（onedir）：
#   scipy 48 + scipy.libs 20 + pandas 13 + matplotlib 15 + jedi 13 + IPython ~8
# 全部来自工具脚本 / 间接依赖，主程序从不 import。
# `--exclude-module` 只是告诉 PyInstaller「别分析这些」，源码里真有 import
# 时会照样打进去，所以排除是安全的 —— 唯一风险是「只在异常分支里 import」，
# 那种情况本仓库没有（make_card_art 的 scipy 是 try/except ImportError 降级）。
EXCLUDES = (
    "scipy", "pandas", "matplotlib", "IPython", "jedi", "traitlets",
    "ipykernel", "ipywidgets", "notebook", "jupyter_client", "jupyter_core",
    "PyQt5", "PyQt6", "PySide2", "PySide6", "wx",
    "pytest", "_pytest", "unittest2", "nose",
    # ffmpeg（约 105 MB）只有「视频省存储卡片」一个场景用到，改成首次使用时由
    # ffmpeg_tool.py 下载到状态目录 —— 源码里的 import 在 ffmpeg_tool 之外没有了，
    # 排除掉不会缺模块（缺失时那个场景会提示下载失败，而不是 ImportError）。
    "imageio_ffmpeg",
)

HIDDEN_IMPORTS = ("adbutils", "PIL.Image", "retry", "deprecation")


def say(msg: str) -> None:
    print(f"[build] {msg}", flush=True)


def fail(msg: str) -> None:
    print(f"[build] 失败：{msg}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def check_web() -> None:
    """前端产物必须存在，否则打出来的 exe 打开是白屏。"""
    index = ROOT / "web" / "index.html"
    assets = ROOT / "web" / "assets"
    if not index.is_file():
        fail("web/index.html 不存在。先在 web-src 里跑 npm run build。")
    js = list(assets.glob("index-*.js")) if assets.is_dir() else []
    css = list(assets.glob("style-*.css")) if assets.is_dir() else []
    if not js or not css:
        fail("web/assets 里没有构建产物。先在 web-src 里跑 npm run build。")
    say(f"前端产物 OK：{index.name} + {js[0].name} ({js[0].stat().st_size} B) "
        f"+ {css[0].name} ({css[0].stat().st_size} B)")


def stage_adb() -> None:
    src_dir = Path(os.environ.get("ADB_SRC", ADB_SRC_DEFAULT))
    have = {p.name.lower(): p for p in src_dir.glob("*")} if src_dir.is_dir() else {}
    missing = [n for n in ADB_FILES if n.lower() not in have]
    if missing:
        # 退一步：PATH 里的 adb 是哪来的就从哪儿拷 dll
        which = shutil.which("adb")
        if which:
            src_dir = Path(which).parent
            have = {p.name.lower(): p for p in src_dir.glob("*")}
            missing = [n for n in ADB_FILES if n.lower() not in have]
    if missing:
        # 再退一步：adbutils 自带一份 adb（它本来就是运行依赖），
        # 机器上没单独装 platform-tools 时这里一定能拿到。
        try:
            import adbutils
            bundled = Path(adbutils.__file__).parent / "binaries"
        except ImportError:
            bundled = None
        if bundled is not None and bundled.is_dir():
            candidate = {p.name.lower(): p for p in bundled.glob("*")}
            if all(n.lower() in candidate for n in ADB_FILES):
                src_dir = bundled
                have = candidate
                missing = []
    if missing:
        fail(f"找不到 adb 文件 {missing}（在 {src_dir}）。"
             f"用 ADB_SRC 环境变量指定 adb 所在目录。")

    out = STAGE / "adb"
    out.mkdir(parents=True, exist_ok=True)
    for name in ADB_FILES:
        shutil.copy2(have[name.lower()], out / name)
    total = sum((out / n).stat().st_size for n in ADB_FILES)
    say(f"adb 已收集：{src_dir} -> {out} ({total / 1e6:.1f} MB)")


def stage_scrcpy() -> bool:
    """本机有 scrcpy 就一起打包；没有就跳过（不是必需功能）。"""
    cand_dirs = [
        Path(r"D:\APPS\scrcpy-win64-v3.3.3"),
        Path(r"D:\tools\scrcpy"),
        Path(r"C:\tools\scrcpy"),
        Path(r"D:\scrcpy"),
        Path(r"C:\scrcpy"),
    ]
    env = os.environ.get("SCRCPY_SRC")
    if env:
        cand_dirs.insert(0, Path(env))

    src: Path | None = None
    for d in cand_dirs:
        if (d / "scrcpy.exe").is_file():
            src = d
            break
    if src is None:
        which = shutil.which("scrcpy")
        if which:
            src = Path(which).parent

    if src is None:
        say("未找到 scrcpy，跳过（网页上的 scrcpy 按钮会置灰）")
        return False

    out = STAGE / "scrcpy"
    if out.exists():
        shutil.rmtree(out)
    # 只带运行必需的那几个，别把文档/示例一起塞进去
    keep = {"scrcpy.exe", "scrcpy-server", "SDL2.dll", "libusb-1.0.dll",
            "avcodec-61.dll", "avformat-61.dll", "avutil-59.dll",
            "swresample-5.dll", "icon.png"}
    out.mkdir(parents=True, exist_ok=True)
    copied = 0
    for p in src.iterdir():
        if p.is_file() and (p.name in keep or p.suffix.lower() == ".dll"):
            shutil.copy2(p, out / p.name)
            copied += 1
    if not (out / "scrcpy-server").is_file():
        # scrcpy-server 缺失的话别的都白搭，干脆不打
        say("scrcpy 目录里没有 scrcpy-server，跳过 scrcpy")
        shutil.rmtree(out, ignore_errors=True)
        return False
    size = sum(p.stat().st_size for p in out.iterdir() if p.is_file())
    say(f"scrcpy 已收集：{src} -> {out} ({copied} 个文件, {size / 1e6:.1f} MB)")
    return True


def check_deps() -> None:
    """打包用的 Python 里必须有这些模块，否则打出来的 exe 双击就崩。

    PyInstaller 只会把**能 import 到**的包打进 exe：
    缺 adbutils 时打包照样「成功」，但产物一启动就
    `ModuleNotFoundError: No module named 'adbutils'`，
    要等用户双击才发现。所以这里先验一遍，缺了立刻失败。

    注意 `retry2` 这个包装下来的模块名是 `retry`（见 run_pyinstaller 里的注释），
    所以要验的是 `retry` 而不是 `retry2`。
    """
    import importlib.util

    required = {
        "adbutils": "adbutils",
        "PIL": "Pillow",
        "retry": "retry2",
        "deprecation": "deprecation",
    }
    missing = [pip for mod, pip in required.items()
               if importlib.util.find_spec(mod) is None]
    if missing:
        fail("当前 Python 缺这些包：" + "、".join(missing) +
             f"\n        用的是 {sys.executable}"
             "\n        先装上再打包："
             f"\n        {sys.executable} -m pip install " + " ".join(missing))

    # PyInstaller 自己也要有
    if importlib.util.find_spec("PyInstaller") is None:
        fail("当前 Python 没装 PyInstaller：" +
             f"\n        {sys.executable} -m pip install pyinstaller")

    say(f"依赖 OK：{'、'.join(required.values())} + PyInstaller（{sys.executable}）")


def _build_env() -> dict:
    """给 PyInstaller 一个确定可写的 TMP。

    本机 `%TEMP%` 被 ACL 拒过（见 README 里 PyInstaller/bootstrap 那段的
    踩坑记录），PyInstaller 在 clean 阶段要删自己的临时目录，写不了就整包
    失败。固定指到仓库下的 .dsh-tmp（已 gitignore），和手工构建时一致。
    """
    tmp = ROOT / ".dsh-tmp" / "exetmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["TMP"] = env["TEMP"] = str(tmp)
    return env


def find_icon() -> Path | None:
    for name in ("assets/app.ico", "app.ico"):
        p = ROOT / name
        if p.is_file():
            return p
    return None


def run_pyinstaller(with_scrcpy: bool, onefile: bool, dist: Path, work: Path,
                    spec: Path) -> Path:
    """跑 PyInstaller，返回 exe 路径。

    onefile=True 时产物是 `dist/手机遥控台.exe`；否则是
    `dist/手机遥控台/手机遥控台.exe`（资源在旁边的 `_internal/`）。
    """
    dist.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    spec.mkdir(parents=True, exist_ok=True)

    sep = ";" if os.name == "nt" else ":"
    cmd: list[str] = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile" if onefile else "--onedir",
        "--console",
        "--name", APP_NAME,
        "--distpath", str(dist),
        "--workpath", str(work),
        "--specpath", str(spec),
        # web/ 与 adb/ 是只读资源，由 runtime_paths.resource_path() 找
        "--add-data", f"{ROOT / 'web'}{sep}web",
        "--add-data", f"{STAGE / 'adb'}{sep}adb",
        # 离线班次表：flight_routes.py 用 resource_path() 读它，
        # 不打进去的话打包版按城市对搜航班会退化成「没有这条城市对」。
        "--add-data", f"{ROOT / 'flight_routes.json'}{sep}.",
    ]
    if with_scrcpy:
        cmd += ["--add-data", f"{STAGE / 'scrcpy'}{sep}scrcpy"]
    icon = find_icon()
    if icon:
        cmd += ["--icon", str(icon)]
        say(f"图标：{icon}")
    else:
        say("没有 assets/app.ico，用默认图标")

    # 隐式导入：adbutils 有些子模块是运行时才 import 的。
    # 注意 `retry2` 这个包（0.9.5）装下来的**模块名是 `retry`**，不是 retry2
    # —— 写 `--hidden-import retry2` 会报 not found（不致命，但会少打模块，
    # 而 adbutils.shell / screenrecord 里 `from retry import retry` 就要用到它）。
    for hidden in HIDDEN_IMPORTS:
        cmd += ["--hidden-import", hidden]

    for mod in EXCLUDES:
        cmd += ["--exclude-module", mod]

    cmd.append(str(ROOT / "main.py"))
    say("开始打包（首次约 1~3 分钟）…")
    r = subprocess.run(cmd, cwd=ROOT, env=_build_env())
    if r.returncode != 0:
        fail(f"PyInstaller 返回 {r.returncode}")

    exe = dist / f"{APP_NAME}.exe" if onefile else dist / APP_NAME / f"{APP_NAME}.exe"
    if not exe.is_file():
        fail(f"没有生成 {exe}")
    return exe


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_manifest(agg: Path) -> Path:
    """在产物根目录写 `_manifest.json`：版本 + 每个文件的 sha256。

    这个文件是给 `release.py` 用的（生成 update.json 时直接读它，省得再哈希
    一遍 264 MB）。它自己也进清单 —— 版本号变了它必然变，属于正常差集。
    """
    import app.infra.app_version as app_version

    files = {}
    for p in sorted(agg.rglob("*")):
        if not p.is_file():
            continue
        if p.name == "_manifest.json":
            continue
        rel = p.relative_to(agg).as_posix()
        files[rel] = {"size": p.stat().st_size, "sha256": sha256_file(p)}
    man = {
        "app": APP_NAME,
        "version": app_version.VERSION,
        "files": files,
    }
    out = agg / "_manifest.json"
    out.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(v["size"] for v in files.values())
    say(f"清单：{out} （{len(files)} 个文件, {total / 1e6:.1f} MB）")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="打包手机遥控台")
    ap.add_argument("--onefile", action="store_true",
                    help="打成单个 200MB 的 exe（旧方式；默认是目录式）")
    ap.add_argument("--out", default=None,
                    help="产物所在目录（默认 dist；预览版自己指定一个）")
    ap.add_argument("--sign", action="store_true",
                    help="Windows 发布构建：给主程序做 Authenticode 签名（缺凭据即失败）；须在写清单之前完成，清单哈希才对应已签名字节")
    args = ap.parse_args()

    import app.infra.app_version as app_version
    dist_root = Path(args.out).resolve() if args.out else DIST
    onefile = args.onefile
    work = BUILD / ("work_onefile" if onefile else "work_onedir")
    spec = BUILD / ("spec_onefile" if onefile else "spec_onedir")

    say(f"项目根目录：{ROOT}")
    say(f"版本：v{app_version.VERSION}   形态：{'单文件' if onefile else '目录式'}")
    check_deps()
    check_web()
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True, exist_ok=True)
    stage_adb()
    with_scrcpy = stage_scrcpy()

    exe = run_pyinstaller(with_scrcpy, onefile, dist_root, work, spec)
    if args.sign:
        # Manifest hashes must describe the signed executable. Sign after
        # PyInstaller has finished writing the PE and before write_manifest().
        from tools.build import signing
        try:
            results = signing.sign_files([exe], required=True)
        except signing.SigningError as exc:
            fail(str(exc))
        for item in results:
            say(f"Authenticode 签名：{exe.name} [{item.get('status')}]")

    if onefile:
        size = exe.stat().st_size
        say(f"完成：{exe} ({size / 1e6:.1f} MB)")
        say("双击即可运行；首次启动约 2~5 秒（单文件要解压到临时目录）。")
    else:
        agg = exe.parent           # dist/手机遥控台/
        write_manifest(agg)
        total = sum(p.stat().st_size for p in agg.rglob("*") if p.is_file())
        say(f"完成：{agg} ({total / 1e6:.1f} MB)")
        say(f"主程序：{exe.name} ({exe.stat().st_size / 1e6:.1f} MB) —— 改代码只会动它")
        say("下一步：python tools/build/release.py  生成安装包 + update.json")


if __name__ == "__main__":
    main()
