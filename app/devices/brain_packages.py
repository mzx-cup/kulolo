"""按当前卡片需要的调试能力选择 AtomicBrain，缓存仅按 APK 内容复用。"""
import hashlib
from pathlib import Path
import re
import shlex
import shutil
import struct
import tempfile
import zipfile
import zlib

import app.devices.apk_share as apk_share
from app.devices.phone_ctl import UiError
from app.scenarios.scenario_app_suggest import _adb

PACKAGE = "com.transsion.atomicbrain"
WEATHER = "simulate_weather_memory"
KPLC = {"et_kplc_area", "et_kplc_date", "btn_kplc_query", "text_kplc_result", "text_kplc_log"}
BUTTONS = {"delay": "btn_mock_early_wakeup_alarm_delay", "open": "btn_mock_early_alarm_open",
           "close": "btn_mock_early_alarm_dismissal"}
REQUIRED = {key: {value} for key, value in BUTTONS.items()}
REQUIRED.update(restore=KPLC, saving=KPLC | {"btn_mock_battery_30"})
RULES = {"theme": "AITIPS_Theme_Recommendation",
         "traffic_memory": "SMART_TRAFFIC", "traffic": "SMART_TRAFFIC", "open": "AITIPS_Early_alarm_open",
         "close": "AITIPS_Early_alarm_dismissal", "delay": "AITIPS_Wakeup_alarm_delay",
         "saving": "AITIPS_Power_outage_saving", "restore": "AITIPS_Power_outage_restoration"}
_cache = {}


def inspect_apk(path):
    with zipfile.ZipFile(path) as z:
        manifest = z.read("AndroidManifest.xml")
        if apk_share.axml_package(manifest) != PACKAGE:
            return set()
        pool, _ = apk_share._string_pool(manifest, 8)
        components = {s.removeprefix(PACKAGE) for s in pool}
        features = set()
        if (f"assets/rule/{RULES['theme']}.json" in z.namelist()
                and any(b"ThemeIntent" in z.read(n) for n in z.namelist()
                        if re.fullmatch(r"classes\d*\.dex", n))):
            features.add("theme")
        if ".debug.Test" in components and "resources.arsc" in z.namelist():
            table = z.read("resources.arsc")
            for key, ids in REQUIRED.items():
                if all(name.encode() in table or name.encode("utf-16le") in table for name in ids):
                    features.add(key)
        if "assets/rule/SMART_TRAFFIC.json" in z.namelist():
            service = {WEATHER, "target_date", "abnormal_type"}
            memory = {"memory_current_status", "currentAbnormalWeather", "abnormalWeatherType", "weatherName"}
            for name in z.namelist():
                if re.fullmatch(r"classes\d*\.dex", name):
                    dex = z.read(name)
                    service = {k for k in service if k.encode() + b"\0" not in dex}
                    memory = {k for k in memory if k.encode() + b"\0" not in dex}
                    if not service and not memory:
                        break
            if not service and ".debug.DebugService" in components:
                features.add("traffic")
            if not memory:
                features.add("traffic_memory")
        return {key for key in features if f"assets/rule/{RULES[key]}.json" in z.namelist()}


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _current(dev):
    paths = dev.shell(f"pm path {PACKAGE}").splitlines()
    for line in paths:
        if line.startswith("package:"):
            path = line[8:].strip()
            match = re.match(r"[0-9a-f]{64}", dev.shell("sha256sum " + shlex.quote(path)))
            return path, match[0] if match else ""
    return "", ""


def _available(dev, feature):
    if feature == "traffic":
        cmd, component = "query-services", ".debug.DebugService"
    else:
        cmd, component = "resolve-activity", ".debug.Test"
    out = dev.shell(f"cmd package {cmd} --brief -n {PACKAGE}/{component}")
    return any(f"{PACKAGE}/{prefix}{component}" in out for prefix in ("", PACKAGE))


def candidates():
    files = []
    for path in apk_share.SHARE_DIR.iterdir():
        if path.suffix.lower() == ".apk" and apk_share.package_of(path) == PACKAGE:
            try:
                files.append((path.stat().st_mtime_ns, path))
            except OSError:
                continue
    return [path for _, path in sorted(files, reverse=True)]


_BAD = (OSError, ValueError, KeyError, zipfile.BadZipFile, zlib.error, EOFError, struct.error, IndexError, RuntimeError)


def _usable(dev, feature, features, memory_probe):
    if feature == "theme":
        # 主题推荐由解锁事件触发，无需 .debug.Test。
        return feature in features
    if feature in features and _available(dev, feature):
        return True
    return (feature == "traffic" and "traffic_memory" in features
            and memory_probe is not None and memory_probe(dev))


def ensure_installed(dev, r, feature, *, exclude=(), memory_probe=None):
    """已装包可用则不访问共享盘。只覆盖安装，交给系统验证签名和兼容性。"""
    if feature not in RULES:
        raise ValueError(feature)
    r.step(f"检查 AtomicBrain 测试包能力：{feature}")
    remote, current = _current(dev)
    seen = set(exclude)
    with tempfile.TemporaryDirectory(prefix="brain-") as tmp:
        local = Path(tmp) / "base.apk"
        if remote and current not in seen:
            if current not in _cache and not _adb(dev, "pull", remote, str(local))[0]:
                try:
                    current = _digest(local)
                    _cache[current] = inspect_apk(local)
                except _BAD as exc:
                    r.log(f"无法解析已装包：{exc}")
            if current not in seen and _usable(dev, feature, _cache.get(current, ()), memory_probe):
                r.ok(f"复用已装 AtomicBrain（{current[:10]}）")
                return current
        seen.add(current)
        try:
            sources = candidates()
        except OSError as exc:
            raise UiError(f"无法访问 Brain 测试包目录 {apk_share.SHARE_DIR}：{exc}") from exc
        for source in sources:
            r.log(f"检查 {source.name}")
            try:
                shutil.copyfile(source, local)
                digest = _digest(local)
                if digest in seen:
                    continue
                seen.add(digest)
                if digest not in _cache:
                    _cache[digest] = inspect_apk(local)
                memory_candidate = (feature == "traffic" and memory_probe is not None
                                    and "traffic_memory" in _cache[digest])
                if feature not in _cache[digest] and not memory_candidate:
                    r.log(f"跳过 {source.name}，缺少 {feature} 所需规则、接口或控件")
                    continue
                with zipfile.ZipFile(local) as z:
                    if z.testzip():
                        raise ValueError("APK 校验失败")
            except _BAD as exc:
                r.log(f"跳过 {source.name}：{exc}")
                continue
            r.log(f"覆盖安装 {source.name}（允许测试包降级，保留数据）")
            rc, out = _adb(dev, "install", "-r", "-t", "-d", str(local))
            if rc or "Success" not in out:
                r.log(f"安装失败 {source.name}：{out.strip()[:300]}")
                continue
            remote, actual = _current(dev)
            if remote and (not actual or actual == digest) and _usable(dev, feature, _cache[digest], memory_probe):
                r.ok(f"已安装并确认调试入口：{source.name}（{digest[:10]}）")
                return digest
            r.log(f"{source.name} 安装后未通过设备校验")
    raise UiError(f"未找到可用的 AtomicBrain 测试包（{feature}），请检查 {apk_share.SHARE_DIR} 和上方日志。")
