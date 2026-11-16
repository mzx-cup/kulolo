"""Dump a method with real dalvik addresses (code units) so branch targets resolve.

Usage: python tools\\_tmp_method_addr.py <dex> <classneedle> <methodneedle>
"""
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


def main() -> None:
    dex_path, cls_needle, meth_needle = sys.argv[1], sys.argv[2], sys.argv[3]
    d = DEX(open(dex_path, "rb").read())
    for c in d.get_classes():
        name = c.get_name()
        if cls_needle not in name:
            continue
        for m in c.get_methods():
            if meth_needle not in m.get_name():
                continue
            code = m.get_code()
            if code is None:
                continue
            print("=" * 70)
            print(f"{name} {m.get_name()}{m.get_descriptor()}")
            addr = code.get_start() if hasattr(code, "get_start") else 0
            for ins in code.get_bc().get_instructions():
                out = ins.get_output()
                txt = out if isinstance(out, str) else " ".join(str(x) for x in out)
                print(f"  {addr:5d}  {ins.get_name():18s} {txt}")
                addr += ins.get_length()


if __name__ == "__main__":
    main()
