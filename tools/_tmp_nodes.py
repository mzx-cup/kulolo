"""Dump uiautomator XML nodes as text | rid | bounds."""
import re
import sys

path = sys.argv[1]
t = open(path, encoding="utf-8", errors="replace").read()
for m in re.finditer(r"<node[^>]*?>", t):
    s = m.group(0)
    rid = re.search(r'resource-id="([^"]*)"', s)
    txt = re.search(r'text="([^"]*)"', s)
    desc = re.search(r'content-desc="([^"]*)"', s)
    b = re.search(r'bounds="([^"]*)"', s)
    clickable = 'clickable="true"' in s
    label = (txt.group(1) if txt else "") or (desc.group(1) if desc else "")
    r = (rid.group(1) if rid else "-").split("/")[-1]
    if label or clickable:
        print(f"{r:32s} | {label[:40]:40s} | {b.group(1) if b else ''} | {'CLICK' if clickable else ''}")
