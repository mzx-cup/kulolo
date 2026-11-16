"""Find all call sites (methods) that invoke a given method name needle."""
from __future__ import annotations

import logging
import sys

logging.disable(logging.CRITICAL)
try:
    from loguru import logger

    logger.remove()
except Exception:
    pass

from androguard.core.dex import DEX  # noqa: E402

path = sys.argv[1]
needle = sys.argv[2]

with open(path, "rb") as fh:
    d = DEX(fh.read())

for c in d.get_classes():
    for m in c.get_methods():
        code = m.get_code()
        if code is None:
            continue
        detail = ""
        for ins in code.get_bc().get_instructions():
            out = ins.get_output()
            if needle in out:
                detail = out.strip()
                break
        if detail:
            print(f"{c.get_name()} -> {m.get_name()}{m.get_descriptor()}")
            print(f"      {detail}")
