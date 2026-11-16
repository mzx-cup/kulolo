"""一次性：把规则号映射到 intent_id。"""
from __future__ import annotations

import json
import re
from pathlib import Path

raw = Path(r"D:\代码\phone-remote\_tmp_rules.txt").read_text(encoding="utf-8", errors="replace")

# 文件里每个规则是一段 JSON，按 {"intent_id" 起始切块
blocks = re.split(r'(?=\{\s*"intent_id")', raw)
want = {"10023", "10044", "10043", "10042", "10102", "10056", "10057", "10059", "10062"}
for b in blocks:
    m = re.search(r'"rule_id"\s*:\s*"(\d+)"', b)
    i = re.search(r'"intent_id"\s*:\s*"([^"]+)"', b)
    if not m:
        continue
    rid = m.group(1)
    if rid in want:
        print(f"{rid:<8} {i.group(1) if i else '?'}")
