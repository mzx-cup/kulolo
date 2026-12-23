"""运行全部离线单测（排除需要真机的 test_event_persist.py）。

用法（仓库根或任意目录均可）：
    python tests/run_offline.py
    python tests/run_offline.py -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EXCLUDED = {"test_event_persist.py"}


def main() -> int:
    modules = [
        "tests." + p.stem
        for p in sorted(HERE.glob("test_*.py"))
        if p.name not in EXCLUDED
    ]
    loader = unittest.defaultTestLoader
    suite = unittest.TestSuite(loader.loadTestsFromName(name) for name in modules)
    verbosity = 2 if "-v" in sys.argv[1:] else 1
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
