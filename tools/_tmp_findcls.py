"""Find classes whose name matches a needle; optionally show methods."""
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
show = len(sys.argv) > 3

with open(path, "rb") as fh:
    d = DEX(fh.read())

for c in d.get_classes():
    name = c.get_name()
    if needle not in name:
        continue
    print(name)
    if show:
        for m in c.get_methods():
            print("   ", m.get_name(), m.get_descriptor())
