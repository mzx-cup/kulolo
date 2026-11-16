"""Dump instructions for a class+method, with optional slice."""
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

path, cls_needle, meth_needle = sys.argv[1], sys.argv[2], sys.argv[3]
start = int(sys.argv[4]) if len(sys.argv) > 4 else 0
end = int(sys.argv[5]) if len(sys.argv) > 5 else 10**9

with open(path, "rb") as fh:
    d = DEX(fh.read())

for c in d.get_classes():
    name = c.get_name()
    if cls_needle not in name:
        continue
    for m in c.get_methods():
        if meth_needle not in m.get_name():
            continue
        print("=" * 70)
        print(name, m.get_name(), m.get_descriptor())
        code = m.get_code()
        if code is None:
            print("  (no code)")
            continue
        for i, ins in enumerate(code.get_bc().get_instructions()):
            if i < start:
                continue
            if i > end:
                break
            print(f"{i:5d}  {ins.get_name():16s} {ins.get_output()}")
