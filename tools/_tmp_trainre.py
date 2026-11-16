"""Test the brain's 12306 train regexes against a candidate SMS body."""
from __future__ import annotations

import re

BODY = ("【12306】莓兔冻购票成功，10月25日G3357次06车11C二等座，"
        "重庆北站18:40开往成都东站。铁警提示与详情: s.12306.cn/s/y/CFshrT")

# Kotlin/Java named groups -> Python named groups
PATS = [
    r'.*?(?:【12306】|12306(?:行程提醒|信息提醒)|(?:s\.)?12306\.cn).*?'
    r'(?<departdate>\d{1,2}月\d{1,2}日?).*?(?<trainno>[GDCZTKYL]\d{1,4})次?'
    r'(?:.*?(?<seat>\d{1,2}车\d{1,3}[A-F]?号?)(?:\([^)]+\))?)?.*?'
    r'(?<departure>[\u4e00-\u9fa5]{2,10}(?:南|西|北|东)?)\s*-?\s*'
    r'(?<arrival>[\u4e00-\u9fa5]{2,10}(?:南|西|北|东)?)[，,]\s*'
    r'(?<departtime>\d{1,2}:\d{2}(?::\d{2})?)(?:开)?',
    r'.*?(?:【12306】|12306(?:行程提醒|信息提醒)|(?:s\.)?12306\.cn)[\s\S]*?'
    r'(?<departdate>\d{1,2}月\d{1,2}日?)[\s\S]*?(?<trainno>[GDCZTKYL]\d{1,4})次?'
    r'(?:[\s\S]*?(?<seat>\d{1,2}车\d{1,3}[A-F]?号?)(?:\([^)]+\))?[\s\S]*?)?'
    r'[\s\S]*?(?<departure>[\u4e00-\u9fa5]{2,10}(?:南|西|北|东)?)站?(?:（)?'
    r'(?<departtime>\d{1,2}:\d{2}(?::\d{2})?)(?:开)?(?:）)?'
    r'(?:[\s\S]*?(?:至|到|往)[\s\S]*?'
    r'(?<arrival>[\u4e00-\u9fa5]{2,10}(?:南|西|北|东)?)站)?',
]


def to_py(pat: str) -> str:
    return re.sub(r"\(\?<([A-Za-z_]\w*)>", r"(?P<\1>", pat)


for i, p in enumerate(PATS, 1):
    try:
        rx = re.compile(to_py(p))
    except re.error as exc:
        print(i, "compile error", exc)
        continue
    m = rx.search(BODY)
    print(f"--- pattern {i}: {'HIT' if m else 'miss'}")
    if m:
        print({k: v for k, v in m.groupdict().items() if v})
