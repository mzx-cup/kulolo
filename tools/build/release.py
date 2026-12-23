"""发版一条龙：校验版本 → 构建 → 打安装包 → 推增量清单。

用法
--------------------------------------------------
    python release.py                 # 构建 + 安装包 + 推到共享盘（默认）
    python release.py --skip-build    # 已 build 过，只重打安装包/重推清单
    python release.py --no-setup      # 不重打安装包（只更新增量渠道）
    python release.py --dry-run       # 只算差集，不写任何文件
    python release.py --to D:\\tmp\\rel # 推到别的目录（本地测更新用）
    python release.py --no-publish --sign # Windows 签名发布：后端主程序/桌面宿主/安装包全部 Authenticode 签名并校验（缺凭据即失败）

它做的事，按顺序
--------------------------------------------------
1. **校版本**：读 `app_version.VERSION`，到 CHANGELOG 里找 `### v<版本>` 标题；
   找不到就拒绝发版（防止「改了代码忘了加更新日志」）。
2. **构建**：`python build_exe.py` → `dist/手机遥控台/`，同时写出
   `_manifest.json`（每个文件的 sha256）。
3. **打安装包**：调 Inno Setup 的 ISCC 编译 `installer/phone-remote.iss`
   → `dist/release/setup_v<版本>.exe`。
4. **推渠道**（默认共享盘 `phone-remote-release/`）：
       update.json              ← 新清单（版本 / 更新日志 / 路径→sha256）
       blobs/<sha256>           ← 只上传本地还没有的 blob（增量！）
       setup_v<版本>.exe        ← 安装包
       setup.exe                ← 最新安装包的稳定链接（首次安装用）
       history/update-<版本>.json

为什么渠道按 sha256 存 blob
--------------------------------------------------
每个版本完整打出来是 264 MB，但相邻版本 99% 的文件字节完全一样。按内容
寻址后，发一次版只往共享盘写真正变了的 7~10 MB；老版本清单引用的 blob
不动，随时可以回滚。`--prune` 按最近 N 个清单清掉没人引用的 blob。

首次安装 vs 日常更新
--------------------------------------------------
* 新同事：装一次的 `setup_v<版本>.exe`（或者 `setup.exe`），264 MB 来自
  局域网共享盘，几秒钟。
* 老用户：程序里点「检查更新」，只下变化的几个文件（通常 7 MB 左右），
  校验后在原目录替换并自动重启。**不需要重下 264 MB。**
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DIST = ROOT / "dist"
APP_NAME = "手机遥控台"
BUILD_DIR = DIST / APP_NAME            # build_exe.py 的 onedir 产物
MANIFEST = BUILD_DIR / "_manifest.json"
SETUP_OUT = DIST / "release"           # ISCC 输出目录

ISCC_CANDIDATES = (
    Path(os.environ.get("ISCC", "")) if os.environ.get("ISCC") else None,
    Path(os.environ["LOCALAPPDATA"]) / "Programs/Inno Setup 6/ISCC.exe" if os.environ.get("LOCALAPPDATA") else None,
    Path(r"D:\Users\admin\AppData\Local\Programs\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
    Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
)

# 清单声明「归我管」的路径前缀：只在这里面的多余文件才会被更新时删除，
# 绝不碰用户自己放进安装目录的东西。
MANAGED_PREFIXES = ["_internal/"]

HISTORY_KEEP = 5     # 保留最近几个版本的清单（--prune 用）


def say(msg: str) -> None:
    print(f"[release] {msg}", flush=True)


def fail(msg: str) -> None:
    print(f"[release] 失败：{msg}", file=sys.stderr, flush=True)
    raise SystemExit(1)


# ---------------------------------------------------------------- 版本 / 日志

def read_version() -> str:
    import app.infra.app_version as app_version
    return app_version.VERSION


def changelog_notes(version: str) -> str:
    """从 CHANGELOG.md 截取 `### v<版本>` 那一节，作为更新说明。

    只取到下一个 `## ` 级标题为止；返回纯文本（保留 `- ` 列表）。
    找不到返回空串 —— 调用方决定是报错还是 Warning。
    """
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    pat = re.compile(rf"^###\s+v{re.escape(version)}\b.*$", re.M)
    m = pat.search(text)
    if not m:
        return ""
    start = m.end()
    nxt = re.search(r"^##\s+", text[start:], re.M)
    body = text[start: start + nxt.start()] if nxt else text[start:]
    lines = [ln.rstrip() for ln in body.strip().splitlines()]
    return "\n".join(lines).strip()


# ---------------------------------------------------------------- 构建

WEB_SRC = ROOT / "web-src"
WEB_OUT = ROOT / "web"


def web_is_stale() -> bool:
    """`web/` 里的产物比 `web-src/` 的源码旧（或没有产物）就该重编前端。

    build_exe.py 只检查「web/ 存在」，所以漏跑 npm run build 时不会报错，
    打出来的 exe 里是旧界面 —— 发出去以后才发现，得再发一版。这里把
    「改完前端忘了构建」变成一个自动动作。
    """
    js = list((WEB_OUT / "assets").glob("index-*.js")) if (WEB_OUT / "assets").is_dir() else []
    if not js:
        return True
    newest_out = max(p.stat().st_mtime for p in js)
    # node_modules 动辄几万个文件，用 os.walk 在目录层就剪掉，别进去枚举。
    skip = {"node_modules", ".build-temp", "dist"}
    src_suffixes = (".ts", ".vue", ".scss", ".css", ".html", ".json")
    newest_src = 0.0
    for dirpath, dirnames, filenames in os.walk(WEB_SRC):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for name in filenames:
            if name.endswith(src_suffixes):
                try:
                    newest_src = max(newest_src, os.path.getmtime(os.path.join(dirpath, name)))
                except OSError:
                    pass
    return newest_src > newest_out


def build_web() -> None:
    """跑 `npm run build`。TMP/TEMP 指到 web-src 下的临时目录：
    项目在 D:\\代码 下，默认 %TEMP% 的可写性在这台机器上不一定可靠。"""
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        fail("找不到 npm。改了 web-src/ 就必须重新构建前端，请先装 Node.js")
    say("前端源码有更新，先构建 web/（vue-tsc + vite）…")
    env = dict(os.environ)
    tmp = WEB_SRC / ".build-temp"
    tmp.mkdir(parents=True, exist_ok=True)
    env["TMP"] = env["TEMP"] = str(tmp)
    r = subprocess.run([npm, "run", "build"], cwd=WEB_SRC, env=env, shell=(os.name == "nt"))
    if r.returncode != 0:
        fail("npm run build 失败")


def _sign_artifacts(paths: list[Path]) -> None:
    """要求签名并严格校验；不打印密码，只输出文件名/状态/证书指纹。"""
    from tools.build import signing
    try:
        results = signing.sign_files(paths, required=True)
    except signing.SigningError as exc:
        fail(str(exc))
    for item in results:
        say(f"Authenticode 已签名：{Path(str(item['file'])).name} [{item.get('status')}]")


def _verify_artifacts(paths: list[Path]) -> None:
    from tools.build import signing
    try:
        results = signing.verify_files(paths)
    except signing.SigningError as exc:
        fail(f"签名校验失败：{exc}")
    for item in results:
        say(f"Authenticode 校验通过：{Path(str(item['file'])).name} [{item.get('status')}]")


def build(sign: bool = False) -> None:
    if web_is_stale():
        build_web()
    else:
        say("前端产物是最新的，跳过 npm run build")
    say("构建 onedir（约 1~3 分钟）…")
    env = dict(os.environ)
    tmp = ROOT / ".dsh-tmp" / "exetmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env["TMP"] = env["TEMP"] = str(tmp)
    cmd = [sys.executable, str(ROOT / "tools" / "build" / "build_exe.py")]
    if sign:
        cmd.append("--sign")  # 在写 _manifest.json 之前签主程序，清单记录签名字节
    r = subprocess.run(cmd, cwd=ROOT, env=env)
    if r.returncode != 0:
        fail("tools/build/build_exe.py 失败")
    if not MANIFEST.is_file():
        fail(f"没有生成 {MANIFEST}")


def find_iscc() -> Path:
    for p in ISCC_CANDIDATES:
        if p and p.is_file():
            return p
    fail("找不到 ISCC.exe（Inno Setup 6）。装上 Inno Setup 6，"
         "或用环境变量 ISCC 指定编译器路径。")


DESKTOP_PS1 = ROOT / "desktop" / "build.ps1"


def build_desktop(reuse_backend: bool = False) -> Path:
    """用 C# 桌面宿主把 onedir 包一层，返回它的 app 目录。

    build_exe.py 单独跑出来的是「Python 后端 onedir」，双击还是开浏览器；
    安装版要的是「C# 窗口 + 后端」，入口再 build_exe.py 之上叠一层 publish。
    这里复用 desktop/build.ps1 -StageOnly，避免 PowerShell 和 Python 各维护一份拼装逻辑。
    """
    if not DESKTOP_PS1.is_file():
        fail(f"没有 {DESKTOP_PS1}，桌面宿主源码不见了")
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        fail("找不到 pwsh / powershell，无法构建 WPF 桌面宿主")
    say("构建 C# 桌面宿主（publish win-x64，约 1 分钟）…")
    switches = ["-StageOnly", "-SkipWeb"]
    if reuse_backend:
        switches.append("-SkipBackend")
    r = subprocess.run(
        [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(DESKTOP_PS1)] + switches,
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    stage = None
    for line in (r.stdout or "").splitlines():
        if line.startswith("STAGE="):
            stage = Path(line[len("STAGE="):].strip())
    if r.returncode != 0 or stage is None or not stage.is_dir():
        detail = "\n".join((r.stdout or "").splitlines()[-15:] + (r.stderr or "").splitlines()[-15:])
        fail(f"desktop/build.ps1 失败（rc={r.returncode}）：\n{detail}")
    say(f"桌面宿主暂存目录：{stage}")
    return stage


def build_setup(version: str, source_dir: Path = BUILD_DIR, base: str | None = None) -> Path:
    import app.infra.app_version as app_version
    iscc = find_iscc()
    out = SETUP_OUT
    out.mkdir(parents=True, exist_ok=True)
    base = base or f"setup_v{version}"
    cmd = [
        str(iscc),
        f"/DAppVersion={version}",
        # Inno 的 VersionInfoVersion 必须纯数字，`1.7.3beta` 直接编译失败；
        # 另外传一份 `1.7.3.0` 专门喂给版本资源。AppVersion（展示用）保持原文。
        f"/DAppVersionNumeric={app_version.numeric_version(version)}",
        f"/DSourceDir={source_dir}",
        f"/DOutputDir={out}",
        f"/DSetupBaseName={base}",
        str(ROOT / "installer" / "phone-remote.iss"),
    ]
    say(f"编译安装包：{iscc.name} → {base}.exe")
    r = subprocess.run(cmd, cwd=ROOT)
    exe = out / f"{base}.exe"
    if r.returncode != 0 or not exe.is_file():
        fail(f"Inno Setup 编译失败（rc={r.returncode}），看上面的 ISCC 输出")
    say(f"安装包：{exe} ({exe.stat().st_size / 1e6:.1f} MB)")
    return exe


def write_github_manifest(version: str, setup: Path) -> Path:
    """GitHub API 限流时，从同一条正式 Release 读取这个附件。"""
    out = setup.with_name("phone-remote-update.json")
    data = {
        "version": version,
        "sha256": sha256_of(setup),
        "size": setup.stat().st_size,
        "notes": changelog_notes(version),
    }
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    say(f"GitHub 更新清单：{out}")
    return out


def write_release_metadata(version: str, setup: Path) -> tuple[Path, Path]:
    """生成供 GitHub Release 说明与人工下载校验的附属文本（不参与客户端更新哈希）。"""
    notes = setup.with_name(f"release-notes-v{version}.md")
    notes.write_text(f"# 手机遥控台 v{version}\n\n{changelog_notes(version)}\n", encoding="utf-8")
    update = setup.with_name("phone-remote-update.json")
    sums = setup.with_name("SHA256SUMS.txt")
    sums.write_text(f"{sha256_of(setup)}  {setup.name}\n{sha256_of(update)}  {update.name}\n", encoding="utf-8")
    say(f"Release 说明：{notes.name}；校验和：{sums.name}")
    return notes, sums


def prepare_github_asset(version: str, setup: Path) -> Path:
    """把安装包改成 github_update.py 认得的名字，并写出配套的清单。

    客户端（github_update.py）按 `phone-remote-setup-<tag>.exe` 硬匹配 asset 名，
    Inno 的默认产物叫 `setup_v<版本>.exe`，两者对不上就永远「没有可用更新」。
    改名 + 同目录放 `phone-remote-update.json`（API 限流时的退路）一次做完，
    传 GitHub Release 时把这两个文件一起拖上去即可。
    """
    target = setup.with_name(f"phone-remote-setup-v{version}.exe")
    if target != setup:
        if target.exists():
            target.unlink()
        setup.replace(target)
        say(f"安装包改名为 GitHub asset 约定名：{target.name}")
    write_github_manifest(version, target)
    write_release_metadata(version, target)
    say("上传提示：Release tag 用 `v" + version + "`，assets 需同时包含 "
        f"{target.name} 与 phone-remote-update.json")
    return target


# ---------------------------------------------------------------- 渠道

def channel_root(override: str | None) -> Path:
    if override:
        return Path(override)
    env = (os.environ.get("PHONE_REMOTE_UPDATE_URL") or "").strip()
    if env and not env.lower().startswith(("http://", "https://")):
        return Path(env)
    import app.infra.updater as updater
    return Path(updater.DEFAULT_SHARED_ROOT)


def sha256_of(p: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def make_manifest(version: str, notes: str) -> dict:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    files = data.get("files") or {}
    if not files:
        fail("_manifest.json 里没有文件列表")
    return {
        "app": APP_NAME,
        "version": version,
        "published": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "notes": notes,
        "files": files,
        "managed_prefixes": MANAGED_PREFIXES,
    }


def publish(root: Path, manifest: dict, setup: Path | None, dry: bool) -> None:
    """把清单 + 缺失的 blob + 安装包推到渠道目录。只写增量。"""
    version = manifest["version"]
    blob_dir = root / "blobs"
    hist_dir = root / "history"

    new_blobs: list[tuple[str, Path, int]] = []
    missing_local = []
    for rel, meta in manifest["files"].items():
        sha = meta["sha256"]
        src = BUILD_DIR / rel
        if not src.is_file():
            missing_local.append(rel)
            continue
        dst = blob_dir / sha
        if dst.exists() and dst.stat().st_size == meta["size"]:
            continue                      # 共享盘上已经有了，跳过
        new_blobs.append((sha, src, meta["size"]))
    if missing_local:
        fail(f"产物里缺少清单声明的文件：{missing_local[:3]}")

    new_bytes = sum(sz for _, _, sz in new_blobs)
    total_bytes = sum(m["size"] for m in manifest["files"].values())
    say(f"清单 {len(manifest['files'])} 个文件 / {total_bytes / 1e6:.1f} MB；"
        f"本次需新增 {len(new_blobs)} 个 blob / {new_bytes / 1e6:.1f} MB")
    if dry:
        for sha, src, sz in new_blobs[:20]:
            say(f"  + {sha[:12]}  {sz / 1e6:7.2f} MB  {src.relative_to(BUILD_DIR)}")
        if len(new_blobs) > 20:
            say(f"  … 另外 {len(new_blobs) - 20} 个")
        say("--dry-run：未写任何文件")
        return

    root.mkdir(parents=True, exist_ok=True)
    blob_dir.mkdir(parents=True, exist_ok=True)
    hist_dir.mkdir(parents=True, exist_ok=True)

    for i, (sha, src, _sz) in enumerate(new_blobs, 1):
        dst = blob_dir / sha
        part = blob_dir / (sha + ".part")
        shutil.copy2(src, part)
        part.replace(dst)
        if i % 20 == 0 or i == len(new_blobs):
            say(f"  blob {i}/{len(new_blobs)}")

    hist = hist_dir / f"update-{version}.json"
    hist.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    if setup is not None:
        shutil.copy2(setup, root / setup.name)
        shutil.copy2(setup, root / "setup.exe")   # 首次安装的稳定链接
        say(f"安装包已推到渠道：{setup.name} / setup.exe")

    # 清单最后写：中途失败时老清单仍然可用，不会把用户指到还没传完的版本。
    tmp = root / "update.json.part"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(root / "update.json")
    say(f"清单已发布：{root / 'update.json'}（v{version}）")


def prune(root: Path, keep: int = HISTORY_KEEP, dry: bool = False) -> None:
    """按 history 里最近 keep 个清单，删掉没人引用的 blob。"""
    hist_dir = root / "history"
    if not hist_dir.is_dir():
        return
    manifests = sorted(hist_dir.glob("update-*.json"), key=lambda p: p.stat().st_mtime,
                       reverse=True)[:keep]
    alive: set[str] = set()
    for p in manifests:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        for meta in (data.get("files") or {}).values():
            if meta.get("sha256"):
                alive.add(meta["sha256"])
    blob_dir = root / "blobs"
    if not blob_dir.is_dir():
        return
    dead = [p for p in blob_dir.iterdir()
            if p.is_file() and p.name not in alive and not p.name.endswith(".part")]
    freed = sum(p.stat().st_size for p in dead)
    say(f"清理：保留 {len(manifests)} 个版本的 {len(alive)} 个 blob，"
        f"可删 {len(dead)} 个 / {freed / 1e6:.1f} MB")
    if dry:
        return
    for p in dead:
        try:
            p.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- 入口

def main() -> None:
    ap = argparse.ArgumentParser(description="发版：构建 + 安装包 + 增量清单")
    ap.add_argument("--skip-build", action="store_true", help="跳过构建，直接用现有 dist")
    ap.add_argument("--no-setup", action="store_true", help="不重打安装包")
    ap.add_argument("--python-only", action="store_true",
                    help="安装包里只放 Python 后端（旧的会开浏览器的形态），调试用")
    ap.add_argument("--no-publish", action="store_true", help="只在本地产出，不推渠道")
    ap.add_argument("--sign", action="store_true",
                    help="要求 Windows Authenticode 签名并严格校验后端主程序、桌面宿主与安装包；缺凭据/不受信任即失败")
    ap.add_argument("--dry-run", action="store_true", help="只算差集，不写文件")
    ap.add_argument("--prune", action="store_true", help="清理渠道上没人引用的旧 blob")
    ap.add_argument("--keep", type=int, default=HISTORY_KEEP, help="--prune 保留几个版本")
    ap.add_argument("--to", default=None, help="渠道目录（默认共享盘 / PHONE_REMOTE_UPDATE_URL）")
    args = ap.parse_args()

    version = read_version()
    say(f"版本：v{version}")

    notes = changelog_notes(version)
    if not notes:
        fail(f"CHANGELOG.md 里没有 `### v{version}` 这一节 —— 先补更新日志再发版")
    say(f"更新日志：{len(notes)} 字（取自 CHANGELOG v{version}）")

    backend_exe = BUILD_DIR / f"{APP_NAME}.exe"
    if not args.skip_build:
        build(sign=args.sign)
    elif not MANIFEST.is_file():
        fail(f"--skip-build 但 {MANIFEST} 不存在，先跑 python build_exe.py")
    elif args.sign:
        # 只有 build_exe.py --sign 才能保证清单哈希对应签名字节；旧 dist 不代签。
        _verify_artifacts([backend_exe])
        say("--skip-build --sign：复用已签名的 dist 后端（必须由 build_exe.py --sign 构建）")

    man_ver = json.loads(MANIFEST.read_text(encoding="utf-8")).get("version")
    if man_ver != version:
        fail(f"产物版本 {man_ver} 与 app_version.VERSION={version} 不一致，重新构建")

    setup: Path | None = None
    stage_app: Path | None = None
    if not args.no_setup:
        if args.python_only:
            say("--python-only：安装包只含 Python 后端，双击会开浏览器")
            setup = build_setup(version)
        else:
            # 安装版要的是「C# 窗口 + 后端」，不是裸 onedir。
            # 走到这里 dist\手机遥控台 必然刚建好（上面 build() 或 --skip-build 的 MANIFEST 校验），
            # 所以后端直接复用，别让 PyInstaller 白跑第二遍。
            stage_app = build_desktop(reuse_backend=True)
            if args.sign:
                _sign_artifacts([stage_app / f"{APP_NAME}.exe"])
            setup = build_setup(version, source_dir=stage_app)
        if args.sign:
            # 必须先签安装包再写 SHA-256 更新清单，否则客户端下载到的字节与哈希不符。
            _sign_artifacts([setup])
            artifacts = [backend_exe, setup]
            if stage_app is not None:
                artifacts += [stage_app / f"{APP_NAME}.exe", stage_app / "backend" / f"{APP_NAME}.exe"]
            _verify_artifacts(artifacts)
        if stage_app is not None:
            setup = prepare_github_asset(version, setup)
    else:
        say("跳过安装包")

    if args.no_publish:
        say("--no-publish：只产出本地文件")
        return

    root = channel_root(args.to)
    manifest = make_manifest(version, notes)
    if not args.dry_run:
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            fail(f"渠道不可写：{root}（{exc}）")
    publish(root, manifest, setup, args.dry_run)
    if args.prune:
        prune(root, args.keep, args.dry_run)

    if not args.dry_run:
        say("")
        say("完成。同事的机器上：")
        say("  · 首次安装：双击渠道目录里的 setup.exe")
        say("  · 已装用户：打开程序 → 右上角「检查更新」→ 一键更新（只下变化的几 MB）")


if __name__ == "__main__":
    main()
