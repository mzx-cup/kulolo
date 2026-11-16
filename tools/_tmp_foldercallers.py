"""Scan a folder of dex files for a method-call needle and report file+class+method."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

logging.disable(logging.CRITICAL)
try:
    from loguru import logger

    logger.remove()
except Exception:
    pass

from androguard.core.dex import DEX  # noqa: E402

folder = Path(sys.argv[1])
needle = sys.argv[2]

for path in sorted(folder.glob("*.dex")):
    with open(path, "rb") as fh:
        d = DEX(fh.read())
    for c in d.get_classes():
        for m in c.get_methods():
            code = m.get_code()
            if code is None:
                continue
            for ins in code.get_bc().get_instructions():
                out = ins.get_output()
                if needle in out:
                    print(f"{path.name}: {c.get_name()} -> {m.get_name()}{m.get_descriptor()}")
                    print(f"        {out.strip()}")
                    break
