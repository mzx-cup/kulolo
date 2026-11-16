"""Dump all const-string values in the flight/train packages to a text file.

用法: python tools\_tmp_fan_strings_dump.py <package_substring> <outfile>
"""
import logging
import sys

logging.disable(logging.CRITICAL)
sys.stdout.reconfigure(encoding="utf-8")

from androguard.core.dex import DEX

DEX_PATH = r"D:\代码\phone-remote\_tmp_dex_fan\classes.dex"
pkg = sys.argv[1] if len(sys.argv) > 1 else "data/flight"
outfile = sys.argv[2] if len(sys.argv) > 2 else r"D:\代码\phone-remote\_tmp_fan_strings.txt"

d = DEX(open(DEX_PATH, "rb").read())
lines = []
for c in d.get_classes():
    name = c.get_name()
    if pkg not in name:
        continue
    for m in c.get_methods():
        code = m.get_code()
        if code is None:
            continue
        strings = []
        for ins in code.get_bc().get_instructions():
            if "const-string" in ins.get_name():
                strings.append(ins.get_output().strip())
        if strings:
            lines.append(f"\n### {name} -> {m.get_name()}{m.get_descriptor()}")
            for s in strings:
                lines.append("  " + s)

with open(outfile, "w", encoding="utf-8") as f:
    f.write("\n".join(lines))
print(f"wrote {len(lines)} lines to {outfile}")
