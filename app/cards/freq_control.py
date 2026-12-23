"""频控兜底：把「这张卡这个周期已经触发过」变成可自动绕过的动作。

为什么需要这个模块
------------------
卡片的频控有两层，都不是报错，而是「静默不出卡」：

* **能力层**（TACS 规则里的 ability）：`22` 每天次数上限（DayCount）、
  `43` 冷却窗口、`21` 间隔天数。命中就在 logcat 里留一行
  `TAB.RuleManager: isRuleMatch AND not match:sb=22, ruleId=10007`，
  然后什么都不发。
* **曝光窗口**：同一张卡在一个周期里只投一次（重要日卡的
  `P:852000.0 / exposureDuration=3600000`），再次触发要等下一个周期。

对使用者来说这两层的表现完全一样：一键运行跑完了，桌面没卡。
以前的处理是「报失败，问要不要下个月再试」——把判断和等待都推给用户。
这里改成三条自动动作：

1. **判定原因**（`classify_failure`）：从 logcat 的 `sb=` 能力号、
   锁屏文案、桌面小部件当前内容反推「为什么没出」。
2. **顺延目标时间**（`advance`）：把**设备日期**整体推过一个频控周期。
   为什么推设备日期就够了：所有场景都是拿 `device_date(dev)` 现算目标日
   （`today + offset_days`），并把自己种的事件挪到那个日期上。把今天推走
   一天/一个月，它算出来的目标日、种进去的事件日期、设的系统时间会一起走，
   不需要改任何场景的签名。
3. **重试策略分级**（`RETRY_LADDER`）：从便宜到贵依次尝试，绝不为了重试
   去 `pm clear atomiccore`。

为什么绝不清 atomiccore
-----------------------
实测（LK7k，2026-11-25）：`pm clear com.transsion.atomiccore` 之后，
`TAB.CardDataManager getImportantCardConfig` 返回的 `cardsCount` 从 5 变成 0，
之后连续 8 轮灭屏/亮屏 + 150 秒等待都没恢复，只有整机 reboot 才把
TACS 的卡片配置重新拉回来。也就是说「清缓存重试」在原子服务这一层是
**反效果**：清一次，后面所有卡都出不来。

再补一条实测（LK7k，2026-12）：`pm clear com.transsion.launcher3` **也有毒**，
只是没 atomiccore 那么彻底。清完智慧建议小部件会退化成 2x2 的
`app_icon_0..4` 图标格 —— 布局和小部件的绑定关系一起被删了，之后卡片文案、
图标名全为空，任何探针都认不到卡，同样要重启手机才恢复。而识别循环以前每
90 秒没命中就清一次，一次「一键运行」内部就能连清三轮，把桌面彻底打坏 ——
这正是用户说的「越试越不出卡、还报些奇奇怪怪的错」的真正来源。

所以重试阶梯里：
  * 「刷新桌面」只做 `am force-stop com.transsion.launcher3` + 回桌面 ——
    保留 SharedPreferences 里的小部件布局与绑定，只让进程重建视图，实测
    重启后小部件形态不变，不会掉进图标格；
  * `pm clear launcher3` 降级成 `apply_clear(..., "clear")`，只在用户显式
    要求时走；
  * `pm clear` 三条（含 atomiccore）是 `"deep"` 档，用完必须提示
    「需要重启手机才能恢复投放」。
"""
from __future__ import annotations

import datetime as dt
import re

import app.devices.fast_clock as fast_clock
import app.scenarios.scenario_birthday as scenario_birthday
from app.devices.phone_ctl import Device

# ------------------------------------------------------------------ 周期表 --

#: 场景 id → (单位, 每次顺延量, 最多自动尝试次数)。
#:
#: 单位只有三种，对应三条真实存在的频控：
#:   * `month` —— 重要日 8 卡：产品是「同一个月里同一个重要日只推一次」，
#:     所以顺延一个月正好进入下一个可触发周期；
#:   * `day`   —— 每天 N 次的卡（通用视频/音乐各 2 次、听书 3 次、Boomplay 2 次、
#:     闹钟类「同一天只下发一次」、火车卡「同车次一天一次」）；
#:   * `hour`  —— 纯冷却窗口（Boomplay 2 小时）。
SCENARIO_FREQ: dict[str, tuple[str, int, int]] = {
    # ── 重要日 8 卡（同一个重要日一个月只推一张）──
    "birthday": ("month", 1, 3),
    "greeting": ("month", 1, 3),
    "anniversary": ("month", 1, 3),
    "anniversary_greeting": ("month", 1, 3),
    "exam": ("month", 1, 3),
    "exam_greeting": ("month", 1, 3),
    "show_day": ("month", 1, 3),
    "important_day": ("month", 1, 3),
    # ── 每天 N 次的桌面建议卡 ──
    "video_recent_widget": ("day", 1, 3),
    "music_recent_widget": ("day", 1, 3),
    "ximalaya_audiobook_widget": ("day", 1, 3),
    "boomplay_recent_music": ("hour", 2, 3),
    # Visha 10104：当前设备 DayCountAbility 实测每天 2 次，自动模式满额后顺延一天。
    "visha_music_suggest": ("day", 1, 2),
    # ── 同一天只下发一次的提醒卡 ──
    "wake_alarm_delay": ("day", 1, 2),
    "alarm_early_prompt": ("day", 1, 2),
    "alarm_early_close": ("day", 1, 2),
    "train_first_show": ("day", 1, 2),
    "train_change": ("day", 1, 2),
    # 火车检票口两张：同车次一天一次。它们是**纯直投**卡（TPK intent 直接投
    # pageId，不读设备日期、不算目标日），所以顺延日期是安全的 —— 以前漏登记，
    # 导致这两张既没有「第几次触发」下拉、也不会自动重试。
    "train_gate": ("day", 1, 2),
    "train_gate_change": ("day", 1, 2),
    "smart_traffic": ("day", 1, 2),
    "courier_parcel": ("day", 1, 2),
    "flight_reminder": ("day", 1, 2),
    "personal_knowledge": ("day", 1, 2),
    "worship_mode": ("day", 7, 2),   # ability 21 是 7 天间隔
    # PhoneMaster 低存储「图片压缩 / 视频压缩」卡：按存储水位触发，和日期无关。
    # 同档位 3 天 / 7 天各发一次，顺延一天既能避开闸门也不会让目标漂移。
    "storage_saving_img": ("day", 7, 2),
    "storage_saving_video": ("day", 7, 2),
}

#: 没有登记的卡片一律不自动重试 —— 不知道它的周期就推时间，比不推更糟：
#: 断电/停电/航班/火车这些卡的目标日是事件本身决定的（「3 天后停电」），
#: 把设备日期推走一天，场景算出来的日期也跟着漂，等于换了一个测试用例。
#: 所以只有明确登记过频控的卡才进这条链路。
NO_AUTO_RETRY = frozenset()

#: 节日卡不做自动重试 —— 它们靠联网拉节日数据、且库里每个节日只有一条，
#: 顺延日期会直接落到下一个节日窗口外面，越推越不对。
NO_RETRY_PREFIX = ("festival_",)


def freq_of(scenario_id: str) -> tuple[str, int, int] | None:
    """这个场景的 (单位, 顺延量, 最多尝试次数)；None 表示不该自动重试。"""
    sid = str(scenario_id or "")
    if not sid:
        return None
    if sid.startswith(NO_RETRY_PREFIX) or sid in NO_AUTO_RETRY:
        return None
    return SCENARIO_FREQ.get(sid)


def unit_label(unit: str, step: int) -> str:
    """给日志/前端看的顺延文案。"""
    if unit == "month":
        return f"{step} 个月"
    if unit == "hour":
        return f"{step} 小时"
    return f"{step} 天"


# ---------------------------------------------------------------- 时间顺延 --

_CLOCK_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})")


def _read_clock(dev: Device) -> tuple[dt.date, int, int] | None:
    raw = dev.shell("date '+%Y-%m-%d %H:%M:%S'").strip()
    m = _CLOCK_RE.match(raw)
    if not m:
        return None
    return (dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))),
            int(m.group(4)), int(m.group(5)))


def advance(dev: Device, unit: str, steps: int, log=None) -> bool:
    """把**设备当前时间**整体顺延 `steps` 个频控周期，成功返回 True。

    只动「现在几号几点」，不动任何场景参数 —— 场景接下来自己会用新的
    `device_date(dev)` 算目标日、挪事件、设系统时间，于是整条链路一起
    进入下一个周期。时辰保持不变（仍是当前时刻），因为重要日卡的 9:30 /
    10:30 是场景拿到日期后自己设的，这里擅自改时辰反而会破坏窗口判定。
    """
    cur = _read_clock(dev)
    if cur is None:
        if log:
            log("读不到设备时间，无法顺延（跳过时间推进）")
        return False
    day, hh, mm = cur
    if unit == "month":
        new_day = scenario_birthday._shift_months(day, int(steps))
        new_hh, new_mm = hh, mm
    elif unit == "hour":
        base = dt.datetime(day.year, day.month, day.day, hh, mm) + dt.timedelta(
            hours=int(steps))
        new_day, new_hh, new_mm = base.date(), base.hour, base.minute
    else:
        new_day = day + dt.timedelta(days=int(steps))
        new_hh, new_mm = hh, mm

    if fast_clock.set_datetime(dev, new_day, new_hh, new_mm, log=log):
        if log:
            log(f"设备时间顺延：{day} {hh:02d}:{mm:02d} → "
                f"{new_day} {new_hh:02d}:{new_mm:02d}")
        return True
    # 直设失败不致命：场景自己还会走一遍设置页兜底
    if log:
        log(f"直设时间失败，交给场景自己把时间设到目标日"
            f"（期望 {new_day} {new_hh:02d}:{new_mm:02d}）")
    return False


# ---------------------------------------------------------------- 原因判定 --

#: TACS 规则里出现过的能力号 → (代码, 人话)。只收「和频控/等待有关」的那几个，
#: 其它能力号（App 没装、国家不对…）属于配置问题，重试也修不好。
_ABILITY_HINTS: dict[str, tuple[str, str]] = {
    "21": ("freq_interval", "距上次出卡没满最小间隔（能力 21；音乐卡是 2 小时，\n其它规则可能是 N 天 —— 具体值看日志里的 type=HOUR/DAY）"),
    "22": ("freq_quota", "这个周期的次数已经用满（能力 22 每天有上限）"),
    "43": ("freq_cooldown", "还在冷却窗口里（能力 43 冷却未过）"),
    "52": ("freq_quota", "次数已用满（能力 52 是同类计数）"),
}

#: 早安卡（AITIPS_MORNING）的文案指纹。实测 LK7k 中文桌面是
#: 「早上好 / 今天加油！ / 新闻晨报」—— 不是「早安」，所以两种都要收。
#: 匹配一律转小写比较（见 classify_failure），这里中英文混排也无所谓。
_MORNING_HINTS = ("早安", "早上好", "今天加油", "新闻晨报",
                  "good morning", "morning briefings",
                  "صباح الخير", "اقتراحات صباحية")


def _target_label(keywords) -> str:
    """把场景的 card_keywords 折成一句人话里的卡名。

    card_keywords 的顺序就是优先级（README §4：具体的放前面），第一个即
    这张卡最典型的叫法。拿不到就退回「目标卡」—— 这句只是解释给用户看
    的，绝不能因为缺关键词抛错。
    """
    for k in (keywords or ()):
        k = str(k).strip()
        if k:
            return k if k.endswith("卡") else f"{k}卡"
    return "目标卡"


IMPORTANT_RULES = {
    "anniversary": 10045, "anniversary_greeting": 10046,
    "birthday": 10047, "greeting": 10048, "exam": 10049,
    "exam_greeting": 10050, "show_day": 10051, "important_day": 10052,
}


def _recent_rule_blockers(dev: Device, seconds: int = 150, rule_id=None) -> list[str]:
    """最近 `seconds` 秒里，规则判定「不匹配」时卡住的能力号。

    只看 `TAB.RuleManager: isRuleMatch AND not match:sb=22,...` 这一种行；
    拿不到 logcat（权限/缓冲区被冲掉）就返回空列表，不抛错 —— 原因判定是
    锦上添花，不能因为它把整轮流程弄挂。
    """
    try:
        cmd = ("logcat -d -s TAB.RuleManager:I" if rule_id in IMPORTANT_RULES.values() or rule_id in (10106, 10115)
               else "logcat -d -t 600")
        out = dev.shell_timeout(cmd, timeout=20) or ""
    except Exception:  # noqa: BLE001
        return []
    try:
        stamp = dev.shell("date '+%m-%d %H:%M:%S'").strip()
        now = dt.datetime.strptime(stamp, "%m-%d %H:%M:%S")
    except Exception:  # noqa: BLE001
        now = None
    found: list[str] = []
    for line in reversed((out or "").splitlines()):
        if rule_id is not None:
            if not re.search(rf"\bruleId={re.escape(str(rule_id))}\b", line):
                continue
            if "sendIntent" in line:
                break
        if "not match:sb=" not in line:
            continue
        if now is not None:
            m = re.match(r"(?:\d{4}-)?(\d\d-\d\d \d\d:\d\d:\d\d)", line)
            if m:
                try:
                    when = dt.datetime.strptime(m.group(1), "%m-%d %H:%M:%S")
                    if not 0 <= (now - when).total_seconds() <= seconds:
                        continue
                except Exception:  # noqa: BLE001
                    pass
        m = re.search(r"not match:sb=([0-9,]+)", line)
        if not m:
            continue
        # 前面的能力已通过，只有最后一项是阻塞原因。
        part = m.group(1).rstrip(",").split(",")[-1]
        if part and part not in found:
            found.append(part)
        if rule_id is not None:
            break
    return found


def classify_failure(dev: Device, keywords, lock_texts=None,
                     morning_texts=None, rule_id=None, blockers=None) -> tuple[str, str]:
    """判定「为什么没出卡」，返回 (代码, 人话)。

    判定顺序按「这个结论能不能驱动补救动作」排：

    1. 规则日志明确点名了频控能力（次数/间隔/冷却）→ 顺延时间才有用；
    2. 桌面小部件里读到别人的卡（早安卡 / 使用引导 / 今日安排）→ 把时辰
       挪到下午才有用 —— 这一条必须先于锁屏判定，否则会被 3 吞掉；
    3. 锁屏出了卡、桌面没渲染（`lock_only`）→ 目前没有可靠的补救动作，
       只能如实告知；
    4. 都不像就归「桌面轮播里没出现这张卡」，并让调用方去顺延时间重试。
    """
    # 「排在它后面」这句话里的主语必须是调用方真正在等的卡：以前写死成
    # 「重要日卡」，结果图片省存储、节日这类场景失败时也这么说，读起来像
    # 串到了别的场景。交给调用方的 card_keywords 说话。
    label = _target_label(keywords)

    if blockers is None:
        blockers = _recent_rule_blockers(dev, rule_id=rule_id)
    if rule_id in IMPORTANT_RULES.values() and blockers == ["35"]:
        return "important_mismatch", f"重要日规则 {rule_id} 未匹配（能力 35），需核对事件类型、日期及云端卡片配置"
    if rule_id is not None and blockers == ["22"]:
        return "daily_quota", f"规则 {rule_id} 已被当日次数上限拦截"
    for b in blockers:
        if b == "22":
            continue  # 未关联到目标规则，不能据此改日期
        hit = _ABILITY_HINTS.get(b)
        if hit:
            return hit

    # ⚠ 判定顺序：先看「桌面小部件被谁占着」，再看「锁屏出了没渲染」。
    # 这两件事经常同时成立（上午锁屏出了卡、桌面被早安卡占着），而 lock_only
    # 是个无解结论、不会驱动任何补救动作；morning_window / slot_occupied 才
    # 指向可修的动作（把时辰从 9:30 挪到 14:10）。实测重要日卡连跑三次全失败
    # 就是因为这里先返回 lock_only，重试链根本没触发挪时辰那一步。
    if morning_texts:
        joined = " / ".join(str(t) for t in morning_texts)
        _low = joined.lower()
        for h in _MORNING_HINTS:
            if h in _low:
                return ("morning_window",
                        "桌面小部件正被「早安卡」占着（它上午有独占曝光窗口），"
                        f"{label}排在它后面")
        # 小部件里明明有卡，只是不是我们要的那张（使用引导、新闻晨报、系统
        # 更新提示……）。这类失败和早安卡同源：重要日卡排在别人的曝光窗口
        # 后面，推日期不会有用，得把时辰挪到下午才轮得到它。
        return ("slot_occupied",
                f"桌面小部件正被另一张卡占着（「{joined[:40]}」），"
                f"{label}排在它后面没轮到")

    if lock_texts:
        joined = " / ".join(str(t) for t in lock_texts)
        for k in (keywords or ()):
            if k and str(k) in joined:
                return ("lock_only",
                        "锁屏已经出了这张卡，但桌面智慧建议小部件没渲染出来"
                        "（锁屏原子卡片和桌面卡片不是同一套 UI）")

    if blockers:
        return ("rule_blocked",
                f"TACS 规则没放行（卡在能力 {','.join(blockers)}），"
                f"多半也是次数/间隔限制")
    return ("not_rendered",
            "桌面上翻完智慧建议轮播也没出现这张卡（素材还没就绪，"
            "或者这个周期已经触发过一次）")


# ---------------------------------------------------------------- 重试阶梯 --

#: 每次自动重试要做的事，从便宜到贵。元素是 dict：
#:   shift   是否顺延设备时间（默认 True）
#:   clear   怎么刷新桌面：`"none"` / `"launcher"`（重启进程）/
#:           `"clear"`（pm clear launcher3）/ `"deep"`（三条 pm clear）
#:   settle  重试前后等多久（秒），给 launcher 重建视图的时间
#:
#: 默认档一律用 `"launcher"`（只重启进程），**不用 `"clear"`**：后者会把
#: 智慧建议小部件删成 2x2 图标格，之后要重启手机才恢复（见模块开头）。
RETRY_LADDER: list[dict] = [
    {"shift": False, "clear": "none", "settle": 2.0,
     "why": "先不动时间，重新触发一次（灭屏/亮屏/解锁）"},
    {"shift": True, "clear": "launcher", "settle": 4.0,
     "why": "顺延一个频控周期 + 重启桌面刷新小部件"},
    {"shift": True, "clear": "launcher", "settle": 4.0,
     "why": "再顺延一个周期（上一次可能撞上了独占曝光窗口）"},
]


#: 这些原因明确指向「时间/次数」，原地重试必然还是同样的结果 ——
#: 拿着它们还先跑一轮「不动时间只重触发」等于白等 4 分钟。
FREQ_REASONS = frozenset({"freq_interval", "freq_quota", "freq_cooldown",
                          "rule_blocked"})


def rung(index: int) -> dict:
    """取第 `index`（0 起）次重试要用的档位，超出就用最后一档。"""
    if not RETRY_LADDER:
        return {"shift": True, "clear": "launcher", "settle": 3.0,
                "why": "顺延一个周期"}
    return RETRY_LADDER[min(max(0, int(index)), len(RETRY_LADDER) - 1)]


def rung_for(index: int, reason: str = "") -> dict:
    """按「上一次没出卡的原因」挑档位。

    已经判明是频控（次数/间隔/冷却）时，跳掉「不动时间、原地重触发」那一档：
    原因没变，原地再来一次的结果也不会变，只会白烧掉一轮三四分钟。
    其它原因（早上被早安卡占位、锁屏出了桌面没渲染、素材没就绪）仍按原阶梯
    从便宜档往上试 —— 这些确实有可能「再触发一次就好了」。
    """
    r = str(reason or "")
    if r in FREQ_REASONS:
        shifted = [x for x in RETRY_LADDER if x.get("shift")]
        if shifted:
            return shifted[min(max(0, int(index)), len(shifted) - 1)]
    return rung(index)


def apply_clear(dev: Device, mode: str, log=None) -> None:
    """按档位刷新设备状态。

    `mode` 的取值与后果（实测，见模块开头的毒性记录）：

    * `"none"` —— 什么都不做；
    * `"launcher"` —— **只重启桌面进程**（`am force-stop` + HOME）。
      这是重试阶梯的默认档，保留小部件布局，也不碰原子服务；
    * `"clear"` —— `pm clear com.transsion.launcher3`。**会把智慧建议小部件
      删成 2x2 app 图标格**，之后要重启手机才恢复，只留给用户显式要求；
    * `"deep"` —— 三条 pm clear（含 atomiccore）。同样只能靠重启手机恢复。
    """
    if mode == "none":
        return
    try:
        if mode == "deep":
            if log:
                log("深度清理：launcher3 / atomicbrain / atomiccore"
                    "（注意：清完原子服务后卡片可能要重启手机才恢复投放）")
            dev.clear_atomic_services()
        elif mode == "clear":
            if log:
                log("清桌面数据（会删掉智慧建议小部件布局，之后可能要重启手机才恢复）")
            dev.clear_launcher_only()
        else:
            if log:
                log("刷新桌面（重启 launcher3 进程，保留小部件布局，不动原子服务）")
            dev.restart_launcher()
    except Exception as exc:  # noqa: BLE001
        if log:
            log(f"刷新桌面失败（继续重试）：{exc}")
