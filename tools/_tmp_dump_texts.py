import re
import sys

path = sys.argv[1]
x = open(path, encoding="utf-8", errors="replace").read()
for m in re.finditer(r'text="([^"]*)"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x):
    t = m.group(1).strip()
    if t:
        print(repr(t[:50]), m.group(2, 3, 4, 5))
