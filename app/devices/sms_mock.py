"""复用 SmsMock.exe 内嵌 send-sms.ps1 的 UTF-8 脚本写入方式。"""
import re
import tempfile
import uuid
import os
import shutil
import subprocess
import time
from pathlib import Path

import app.cards.card_inject as card_inject
from app.devices.phone_ctl import UiError


def require_root(dev):
    identity = dev.shell("id").strip()
    if not identity.startswith("uid=0("):
        raise UiError("火车和航班卡片需要 root 手机（adb shell id 必须返回 uid=0）")


def build_script(sender, body):
    if not re.fullmatch(r"[+0-9]+", sender):
        raise UiError("短信发件人只能包含数字和加号")
    body = body.strip().replace("\r", "").replace("\n", " ").replace(":", "\\:")
    if not body or "'" in body:
        raise UiError("短信正文不能为空或包含半角单引号")
    return ("NOW=$(date +%s)000\n"
            "content insert --uri content://sms/inbox "
            f"--bind address:s:{sender} --bind date:l:$NOW --bind date_sent:l:$NOW "
            "--bind read:i:0 --bind seen:i:0 --bind type:i:1 --bind restricted:i:0 "
            f"--bind 'body:s:{body}'\n"
            "echo SMS_MOCK_TIMESTAMP=$NOW\n")


def skill_script():
    root = Path(os.environ.get("SMS_MOCK_SKILL_ROOT", str(Path.home() / ".dsh" / "skills" / "sms-mock")))
    return root / "scripts" / "send-sms.ps1"


def insert_sms(dev, r, *, sender, body, when=None, restricted=True, writer="auto"):
    require_root(dev)
    build_script(sender, body)  # 校验发件号、正文，防止 shell 参数注入。
    if writer not in ("auto", "skill", "builtin"):
        raise UiError("短信写入方式只能是 auto / skill / builtin")
    script = skill_script()
    if writer == "skill" or (writer == "auto" and script.is_file()):
        if not script.is_file():
            raise UiError(f"sms-mock skill 脚本不存在：{script}")
        before = dev.shell(f"content query --uri content://sms/inbox --projection _id --where \"address='{sender}'\"")
        last_id = max((int(x) for x in re.findall(r"_id=(\d+)", before)), default=0)
        with tempfile.TemporaryDirectory(prefix="phone_sms_skill_") as directory:
            source = Path(directory) / "body.txt"
            source.write_text(body.strip(), encoding="utf-8")
            env = os.environ.copy()
            env.update(TEMP=directory, TMP=directory)
            cmd = [shutil.which("powershell.exe") or "powershell.exe", "-NoProfile",
                   "-ExecutionPolicy", "Bypass", "-File", str(script),
                   "-BodyFile", str(source), "-Sender", sender, "-Serial", dev.serial, "-SkipRoot"]
            try:
                result = subprocess.run(cmd, capture_output=True, timeout=90, env=env)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise UiError(f"sms-mock skill 执行失败（未回退其他写入方式）：{exc}") from exc
        output = (result.stdout + result.stderr).decode("utf-8", "replace")
        rows = dev.shell("content query --uri content://sms/inbox "
                         "--projection _id:address:date:date_sent:restricted "
                         f'--where "address=\'{sender}\' AND _id>{last_id} AND restricted=0"')
        if result.returncode or "inserted" not in output or "Row:" not in rows:
            raise UiError(f"sms-mock skill 未确认新增短信：{output[-400:]}；{rows[:200]}")
        r.log("sms-mock skill 已写入新增短信（UTF-8 BodyFile，无 Cleanup）：" + rows[:220])
        return rows
    r.log("使用 SmsMock 内置同源写入方式；不清理收件箱或行程")
    return _insert_sms_builtin(dev, r, sender=sender, body=body)


def _insert_sms_builtin(dev, r, *, sender, body):
    """when 兼容旧调用；与 SmsMock 一致，入库时间始终取手机当前时钟。"""
    require_root(dev)
    remote = f"/data/local/tmp/phone_remote_sms_{uuid.uuid4().hex}.sh"
    with tempfile.TemporaryDirectory(prefix="phone_sms_") as directory:
        local = Path(directory) / "mock_sms.sh"
        local.write_text(build_script(sender, body), encoding="utf-8", newline="\n")
        rc, out = card_inject._adb(dev, "push", str(local), remote)
        if rc:
            raise UiError(f"传送短信 UTF-8 脚本失败：{out[:240]}")
        try:
            out = dev.shell(f"sh {remote} 2>&1")
        finally:
            dev.shell(f"rm -f {remote}")
    if re.search(r"error|exception|denied", out, re.I):
        raise UiError(f"SmsMock 写入失败：{out[:350]}")
    stamp = re.search(r"SMS_MOCK_TIMESTAMP=(\d+)", out)
    if not stamp:
        raise UiError("SmsMock 脚本没有返回手机短信时间")
    rows = dev.shell("content query --uri content://sms/inbox "
                     "--projection _id:address:date:date_sent:restricted "
                     f'--where "address=\'{sender}\' AND date={stamp[1]} AND date_sent={stamp[1]} AND restricted=0"')
    if "Row:" not in rows:
        raise UiError(f"SmsMock 写入后未能回查短信：{rows[:250]}")
    r.log("已按 SmsMock 方式写入短信：" + rows.strip()[:220])
    return rows


def insert_for_perception(dev, r, *, sender, body, writer="auto"):
    """仅在系统明确整批跳过且未投递时补写一次；不重试业务频控。"""
    rows = insert_sms(dev, r, sender=sender, body=body, writer=writer)
    ids = re.findall(r"_id=(\d+)", rows)
    if not ids:
        return rows
    sms_id = max(map(int, ids))
    time.sleep(.6)
    logs = dev.shell("logcat -d -s taps_p_SmsDataPercept:V | tail -30")
    skipped = any("bulk-import skipped dispatch" in line and
                  re.search(rf"maxId={sms_id}(?!\d)", line) for line in logs.splitlines())
    if skipped:
        r.log(f"短信 {sms_id} 被系统按批量导入跳过，未投递感知事件；保留收件箱和频控，补写同一短信一次")
        rows = insert_sms(dev, r, sender=sender, body=body, writer=writer)
        next_ids = re.findall(r"_id=(\d+)", rows)
        if not next_ids:
            raise UiError("补写短信未能确认新 ID，停止，不回退直投")
        time.sleep(.6)
        logs = dev.shell("logcat -d -s taps_p_SmsDataPercept:V | tail -30")
        if any("bulk-import skipped dispatch" in line and
               re.search(rf"maxId={max(map(int, next_ids))}(?!\d)", line) for line in logs.splitlines()):
            raise UiError("系统仍将新增短信当作批量导入，停止；未清收件箱、缓存或频控")
    return rows
