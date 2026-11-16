"""Unpack an XAPK and install all its split APKs."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ADB = r"C:\Program Files\ADB\adb.exe"
SERIAL = "ASALE3741B000022"


def main() -> int:
    src = Path(sys.argv[1])
    print("unpacking", src.name, src.stat().st_size, "bytes")
    tmp = Path(tempfile.mkdtemp(prefix="xapk_"))
    try:
        with zipfile.ZipFile(src) as zf:
            zf.extractall(tmp)
        pkg = ""
        mods: list[str] = []
        man = tmp / "manifest.json"
        if man.exists():
            meta = json.loads(man.read_text(encoding="utf-8"))
            pkg = meta.get("package_name", "")
            raw = meta.get("split_apks", [])
            mods = [m.get("file", "") if isinstance(m, dict) else m for m in raw]
            mods = [m for m in mods if m]
            print("package:", pkg, "splits:", mods)
        apks = [str(tmp / m) for m in mods if (tmp / m).exists()]
        if not apks:
            apks = [str(p) for p in tmp.rglob("*.apk")]
        print("installing", len(apks), "apks")
        rc = subprocess.run(
            [ADB, "-s", SERIAL, "install-multiple", "-r", "-t", "-d", *apks],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=1800,
        )
        print("rc", rc.returncode)
        print((rc.stdout or "")[-800:])
        print((rc.stderr or "")[-800:])
        if pkg:
            chk = subprocess.run([ADB, "-s", SERIAL, "shell", "pm", "path", pkg],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=60)
            print("pm path:", (chk.stdout or "").strip()[:300])
        return rc.returncode
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
