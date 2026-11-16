"""Dump all string constants from a dex that contain a given substring."""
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
needles = sys.argv[2:]

with open(path, "rb") as fh:
    raw = fh.read()
d = DEX(raw)
seen = set()
for s in d.get_strings():
    try:
        t = s.decode("utf-8", "ignore") if isinstance(s, bytes) else str(s)
    except Exception:
        continue
    if any(n in t for n in needles) and t not in seen:
        seen.add(t)
        print(repr(t))
