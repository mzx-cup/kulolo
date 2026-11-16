"""Extract all classes*.dex from an apk into a folder."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

apk = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(exist_ok=True)
with zipfile.ZipFile(apk) as zf:
    names = [n for n in zf.namelist() if n.endswith(".dex")]
    for n in names:
        (out / Path(n).name).write_bytes(zf.read(n))
print(len(names), "dex ->", out)
