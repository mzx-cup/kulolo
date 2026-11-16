import re
import sys

t = open(sys.argv[1], encoding="utf-8", errors="replace").read()
seen = []
for m in re.finditer(r'text="([^"]{1,60})"', t):
    v = m.group(1).strip()
    if v and v not in seen:
        seen.append(v)
for v in seen[:40]:
    print(v)
