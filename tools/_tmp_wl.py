"""一次性：检查 10043/10042 的白名单里有没有 QQ 音乐，以及 10044 的 intent 对应哪个渲染服务。"""
from __future__ import annotations

import json
import zipfile

z = zipfile.ZipFile(r"D:\代码\phone-remote\_tmp_brain.apk")


def load(name: str) -> dict:
    return json.loads(z.read(f"assets/rule/{name}").decode("utf-8", "replace"))


for fn in ("AITIPS_MUSIC_HABIT.json", "AITIPS_MUSIC_HEADSET.json", "QQ_MUSIC_HABIT.json"):
    doc = load(fn)
    print(f"\n### {fn} rule_id={doc.get('rule_id')} intent={doc.get('intent_id')}")
    for c in doc.get("rule_constraints") or []:
        ab = c.get("ability")
        if ab in (9, 19):
            vals = c.get("values") or []
            has_qq = [v for v in vals if "qqmusic" in str(v).lower()]
            print(f"  ability {ab}: logic={c.get('logic')} "
                  f"values={len(vals)} 个, 含qqmusic={has_qq}, extra={c.get('extra')}")
