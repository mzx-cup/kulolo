"""应用版本号：唯一权威来源。

为什么单独一个文件
--------------------------------------------------
版本号同时被三处用到：`/api/version`（前端「检查更新」对比）、
`build_exe.py`（写进 `_manifest.json`）、`release.py`（生成安装包名）。
以前哪都没有，改版时全靠手写，很容易出现「exe 里写 1.7.2、
安装包叫 1.7.3」这种对不上的情况。

升级时只改这里一行；`release.py` 会把它和 CHANGELOG 的标题核对一遍，
对不上就拒绝打包。

预发布后缀（`1.7.3beta`）
--------------------------------------------------
`beta` 这类后缀只影响**同数字段之间**的排序：`1.7.3beta < 1.7.3`。
这样发一个 beta 给同事试，等他装好之后正式版 1.7.3 发布时，beta 版本的
机器仍然能收到更新；否则两者数字段相等会被判成「已是最新」，卡在 beta 上。
不同数字段之间照常比大小（`1.7.4beta > 1.7.3`）。
"""
from __future__ import annotations

VERSION = "1.7.3beta"


def _parse(v: str) -> tuple[tuple[int, ...], bool]:
    """拆成 (数字段元组, 是否预发布)。

    "1.7.3beta" → ((1, 7, 3), True)；"1.7.3" → ((1, 7, 3), False)。
    只认开头的数字段，遇到第一个非数字就停；后面只要还有字符，就算预发布。
    脏数据一律当 ((0,), False)，避免比较时抛异常把「检查更新」接口带崩。
    """
    s = str(v).strip()
    out: list[int] = []
    i = 0
    n = len(s)
    while i < n:
        start = i
        while i < n and s[i].isdigit():
            i += 1
        if i == start:
            break
        out.append(int(s[start:i]))
        if i < n and s[i] == ".":
            i += 1
            continue
        break
    nums = tuple(out) or (0,)
    # 数字段吃完之后还剩东西（例如 "beta"）＝预发布
    prerelease = s[i:].strip() not in ("", ".", "-", "_")
    return nums, prerelease


def version_tuple(v: str) -> tuple[int, ...]:
    """把 "1.7.2" 变成 (1, 7, 2)，用于比较新旧（只看数字部分）。"""
    return _parse(v)[0]


def numeric_version(v: str = VERSION) -> str:
    """给安装包用的纯数字版本（"1.7.3beta" → "1.7.3.0"）。

    Inno Setup 的 VersionInfoVersion 只认 `x.x.x.x` 数字，带 `beta` 直接
    编译报错。exe 右键属性里也只能显示数字，所以这里补到四段。
    """
    nums = list(_parse(v)[0])[:4]
    nums += [0] * (4 - len(nums))
    return ".".join(str(n) for n in nums)


def is_newer(candidate: str, current: str = VERSION) -> bool:
    """candidate 是否比 current 新。

    先比数字段（缺的补 0，`1.8 == 1.8.0`）；数字段相同时**正式版比预发布新**：
    `1.7.3 > 1.7.3beta`，而 `1.7.3beta` 自己不比 `1.7.3beta` 新（幂等）。
    """
    a, a_pre = _parse(candidate)
    b, b_pre = _parse(current)
    n = max(len(a), len(b))
    a += (0,) * (n - len(a))
    b += (0,) * (n - len(b))
    if a != b:
        return a > b
    return b_pre and not a_pre
