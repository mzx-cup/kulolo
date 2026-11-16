"""Locate which classes*.dex inside an APK contains a class/string needle."""
from __future__ import annotations

import logging
import sys
import zipfile

logging.disable(logging.CRITICAL)
try:
    from loguru import logger

    logger.remove()
except Exception:
    pass

from androguard.core.dex import DEX  # noqa: E402

apk = sys.argv[1]
needle = sys.argv[2]
mode = sys.argv[3] if len(sys.argv) > 3 else "cls"

with zipfile.ZipFile(apk) as zf:
    names = [n for n in zf.namelist() if n.startswith("classes") and n.endswith(".dex")]
    for n in sorted(names):
        data = zf.read(n)
        d = DEX(data)
        if mode == "cls":
            hits = [c.get_name() for c in d.get_classes() if needle in c.get_name()]
        else:
            hits = [s for s in d.get_strings() if needle in s]
        if hits:
            print(f"{n}  ({len(data)} B)  {len(hits)} hit(s)")
            for h in hits[:20]:
                print("   ", h)
