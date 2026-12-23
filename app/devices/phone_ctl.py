"""设备控制层：adbutils + uiautomator dump + input 命令。

不用 uiautomator2：它自带的 com.wetest.uia2.stub 在 Android 17(SDK37) 上
UiDevice.getDisplaySizeDp() 会抛 ApplicationSharedMemory not initialized。
这里直接解析平台 uiautomator dump 的 XML，零设备侧依赖。

性能要点（实测，Windows + adb over USB）：
    echo 1                        ~80ms
    dumpsys window|grep focus     ~170ms
    input tap / keyevent          ~140ms
    uiautomator dump /dev/tty     ~2400ms   <-- 唯一的大头（设备侧 JVM 启动）
所以提速的关键不是把每次 dump 变快（做不到），而是**少 dump**：
先花 0.17s 轮询廉价的活动/焦点信号，再 dump 一次拿控件树。
"""
from __future__ import annotations

import os
import re
import stat
import tempfile
import threading
import sys
import time
from dataclasses import dataclass

import adbutils

import app.domain.locale_kit as locale_kit

# 读设备列表专用 client（与 main.py 的 _ADB_CLIENT 同理，但不能共用 —— phone_ctl
# 不 import main，否则循环依赖）。两处坑：
#   1) adbutils 全局那个 `adb` 的 socket_timeout 是 None，adb server 卡住时会挂死；
#   2) `device_list()` 逐台往返 get_state()，且 iter_device() 里写死
#      `if info.state != "device": continue` —— offline/unauthorized 会被整条丢掉，
#      而且任意一台抛 AdbError 就整张表空。
# `AdbClient.list()` 一条 `host:devices` 拿全表（含 offline），一次往返。
_ADB_CLIENT = adbutils.AdbClient(socket_timeout=3.0)


def list_devices() -> list[tuple[str, str]]:
    """[(serial, state)]，state 可能是 device / offline / unauthorized。"""
    try:
        return [(d.serial, d.state) for d in _ADB_CLIENT.list()]
    except Exception:  # noqa: BLE001
        return []


# 滚轮（NumberPicker）闭环参数。实测一次 700px 滑动约等于 +11 格 => ≈64px/格。
WHEEL_PX_PER_UNIT = 64
WHEEL_MAX_UNITS = 10   # 单次最多滑 10 格，再大就有惯性过冲
WHEEL_SETTLE = 0.3

_NODE_RE = re.compile(r"<node\b[^>]*>")
_ATTR_RE = re.compile(r'([\w:-]+)="([^"]*)"')
_BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")

# 控件树里的文案是 **XML 转义后**的：卡片里的换行写成 `&#10;`。
# 实测音乐卡英文版是 `Music for &#10;You`、中文版是 `为你推荐&#10;专属音乐`。
# 不反转义的话，按文案子串匹配时中间夹着这五个字符，`Music for you`
# 永远命中不了（中文能中只是因为关键词「专属音乐」落在换行之后）。
_XML_ENTITY_RE = re.compile(r"&(?:#(\d+)|#[xX]([0-9a-fA-F]+)|(amp|lt|gt|quot|apos));")
_ENTITY_NAMES = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}
# 只反转义这两个属性：class / bounds / resource-id 里不会有实体，
# 不动它们可以少一分误伤。
_UNESCAPE_KEYS = ("text", "content-desc")


def xml_unescape(text: str) -> str:
    """把 dump 出来的属性值反转义成真实文本（`&#10;` → 换行、`&amp;` → `&`）。

    只认 XML 规范里的那五种命名实体和数字实体（十进制 / 十六进制），
    其它形如 `&foo;` 的内容原样保留 —— 免得把用户文案里的普通 `&` 改坏。
    """
    if "&" not in text:
        return text

    def _sub(m: "re.Match") -> str:
        if m.group(3):
            return _ENTITY_NAMES[m.group(3)]
        code = int(m.group(1)) if m.group(1) else int(m.group(2), 16)
        if not 0 <= code <= 0x10FFFF:
            return m.group(0)
        return chr(code)

    return _XML_ENTITY_RE.sub(_sub, text)


def _node_from_attrs(pairs) -> Node:
    """用属性对建节点，顺手把 text / content-desc 反转义。"""
    attrs = dict(pairs)
    for key in _UNESCAPE_KEYS:
        raw = attrs.get(key)
        if raw:
            attrs[key] = xml_unescape(raw)
    return Node(attrs)


# adb 传输层掉线的特征。只有这类错误才值得「等设备回来再重试」；
# 其它 AdbError（比如 Unknown command、命令本身写错）重试也没用，直接抛。
#
# Windows 上最常见的是 ConnectionResetError: [WinError 10054] 远程主机强迫关闭了一个现有的连接。
# （usbipd / adb server 抖一下就来一条）。它的类名是连写的 ConnectionReset，
# 报错文本又可能是中文，所以下面既认带空格的英文，也认 WinError 1005x 和那句中文。
# 早先漏了这几条，这个异常被当成「命令本身写错了」直接上抛、一次都不重试，
# 上层于是把一次 USB 抖动读成了「这台机器没有直投通道」。
_TRANSPORT_DOWN_RE = re.compile(
    r"device '[^']*' not found|device offline|device still connecting|"
    r"no devices/emulators found|connection ?(?:reset|refused|closed|aborted)|"
    r"error: closed|broken pipe|EOF|timed? ?out|TimeoutError|AdbTimeout|socket|"
    r"forcibly closed|远程主机强迫关闭|远程主机强制关闭|WinError 1005[0-9]",
    re.I,
)


def is_transport_down(text: str) -> bool:
    """这段报错是不是「adb 传输层掉线」（值得等设备回来重试），而不是命令写错。

    给 card_inject 这类调用方用：它必须区分「设备答了『没有这个服务』」和
    「这次根本没问着设备」—— 混为一谈就会把一次 USB 抖动报成缺包。
    """
    return bool(_TRANSPORT_DOWN_RE.search(str(text or "")))

KEY_BACK = 4
KEY_HOME = 3
KEY_POWER = 26
KEY_WAKEUP = 224
KEY_ESC = 111

# 桌面（launcher）包名与「首页」特征。
# 为什么不能用 page_indicator：XOS 的 page_indicator 每一页都存在且 content-desc
# 恒为「主屏幕」，它只表示「桌面页指示器」，不表示当前停在第几页。
# 也不能靠 dumpsys：TrCellLayout 各页的坐标在所有页上完全一致，TrWorkSpace
# 里没有 scrollX / mCurrentPage 可读。唯一可靠的信号是首页专属控件是否存在：
# 时钟 widget（tc_time / tc_date）、温度（tv_temperature）、「智慧建议」标题。
LAUNCHER_PKG = "com.transsion.launcher3"
ATOMIC_PKG = "com.transsion.atomicbrain"
ATOMIC_CORE_PKG = "com.transsion.atomiccore"
HOME_PAGE_RIDS = ("tc_time", "tc_date", "tv_temperature")
# 首页「智慧建议」标题在三种系统语言下文案完全不同：中文 `智慧建议`、
# 英文 `AI Suggestions`（真机实测就是这个词，早期写的 `Smart suggestions` 是猜的）、
# 阿拉伯语 `AI اقتراحات`。这里全部收进来，作为 rid 之外的第二判据
# （rid 已足够，文本只是兜底）。**比较时统一转小写**，否则「AI Suggestions」
# 与「AI suggestions」对不上，英文机就会误判「不在桌面首页」。
HOME_PAGE_TEXTS = ("智慧建议", "Smart suggestions", "Smart Suggestions",
                   "AI suggestions", "AI Suggestions", "AI اقتراحات",
                   "اقتراحات ذكية")


def parse_wheel_value(rid: str, desc: str) -> int:
    """把滚轮 content-desc 解析成数值，兼容数字 / 英/中/阿月份。

    部分设备的日期滚轮把月份显示成 "Oct" 而非 "10"，阿拉伯语下是
    `نوفمبر`、日号还可能是阿拉伯-印度数字 `١٦`，直接搜 \\d 会抛
    「content-desc 无数字」。这里统一交给 locale_kit 归一化后再解析。
    """
    norm = locale_kit.to_ascii_digits(desc)
    m = re.search(r"-?\d+", norm)
    if "month" in rid or "月" in desc:
        idx = locale_kit.month_index_in(norm)
        if idx is not None:
            return idx
    if m:
        return int(m.group(0))
    raise UiError(f"滚轮 {rid} 的 content-desc 无数字：{desc!r}")


class ScenarioStopped(BaseException):
    """场景取消必须穿过设备重试和识别流程里的 except Exception。"""


class UiError(RuntimeError):
    pass


class DailyQuotaFull(UiError):
    """目标卡片本轮已被设备的自然日限额拦截。"""


@dataclass
class Node:
    attrs: dict

    @property
    def text(self) -> str:
        return self.attrs.get("text", "")

    @property
    def desc(self) -> str:
        return self.attrs.get("content-desc", "")

    @property
    def rid(self) -> str:
        return self.attrs.get("resource-id", "")

    @property
    def short_id(self) -> str:
        return self.rid.split("/")[-1]

    @property
    def cls(self) -> str:
        return self.attrs.get("class", "")

    @property
    def pkg(self) -> str:
        return self.attrs.get("package", "")

    @property
    def clickable(self) -> bool:
        return self.attrs.get("clickable") == "true"

    @property
    def bounds(self) -> tuple[int, int, int, int]:
        m = _BOUNDS_RE.match(self.attrs.get("bounds", ""))
        if not m:
            return (0, 0, 0, 0)
        return tuple(int(v) for v in m.groups())

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return ((x1 + x2) // 2, (y1 + y2) // 2)

    def __str__(self) -> str:
        return f"<{self.cls.split('.')[-1]} text={self.text!r} desc={self.desc!r} rid={self.short_id!r} center={self.center}>"


def _match(node: Node, text=None, desc=None, rid=None, cls=None,
           text_contains=None, desc_contains=None, rid_contains=None, clickable=None):
    if text is not None and node.text != text:
        return False
    if desc is not None and node.desc != desc:
        return False
    if cls is not None and node.cls != cls and node.cls.split(".")[-1] != cls:
        return False
    if clickable is not None and node.clickable != clickable:
        return False
    if rid is not None:
        if node.rid != rid and node.short_id != rid:
            return False
    if text_contains is not None and text_contains not in node.text:
        return False
    if desc_contains is not None and desc_contains not in node.desc:
        return False
    if rid_contains is not None and rid_contains not in node.rid:
        return False
    return True


class Device:
    def __init__(self, serial: str | None = None, log=None):
        self.log = log or (lambda msg: None)
        if serial is None:
            devs = list_devices()
            found = [s for s, st in devs if st == "device"]
            if not found:
                # 有设备但没一台能用的（offline / 未授权）：这是「插着但没进来」，
                # 跟「根本没插」是两件事，分开报，否则用户会去拔插 USB 线。
                if devs:
                    first, st = devs[0]
                    raise UiError(
                        f"设备 {first} 状态异常（{st}）：请在手机上点击「允许 USB 调试」，"
                        "稍候会自动重连。"
                    )
                raise UiError(
                    "未检测到设备。请确认：USB 已连接、已开启 USB 调试、"
                    "并在手机弹窗中点了「允许」。"
                )
            serial = found[0]
        self.d = adbutils.adb.device(serial=serial)
        self.serial = serial
        self._stayon_changed = False
        self._size: tuple[int, int] | None = None
        self._model: str | None = None
        # 运行期由 main._run_scenario 挂上 sess.ctrl：「暂停/结束」在等待循环
        # 和每个动作前实时生效（见 _ctl_gate）。平时为 None，状态探测不受影响。
        self.control: dict | None = None
        # 有些 XOS 版本 `uiautomator dump /dev/tty` 会写出 XML 但不退出，
        # 一旦探到就置 True，本次运行后续都走落盘式 dump。
        self._dump_file_mode = False
        # dump 熔断：这台机器（LK7k / Android 17）的 uiautomator 一旦坏掉就是
        # 持续坏掉 —— 每次尝试要白等 4~6 秒，连着试还会把 adbd 打崩（实测
        # 连续 3~4 次 dump 后整机从 adb 掉线）。所以连续失败就短路一段时间，
        # 让上层"再试几次"变成"立刻放弃、走 logcat / 固定坐标兜底"。
        self._dump_fail_streak = 0
        self._dump_fail_until = 0.0
        self._dump_cooldown = 25.0
        # 刚插上/刚换机时 transport 可能还没注册好，先确认一次再开工，
        # 否则第一步就报 `device 'xxx' not found`。
        self._call(lambda: self.d.shell("echo ok"))

    # ---------- 基础 ----------
    def _scenario_control(self):
        ctl = self.control
        # 状态探测共享 Device，不参与场景的暂停和取消。允许 finally 恢复设备。
        if (not ctl or ctl.get("owner", threading.get_ident()) != threading.get_ident()
                or isinstance(sys.exception(), ScenarioStopped)):
            return None
        return ctl

    def _ctl_gate(self) -> float:
        """场景级「暂停 / 结束」的落地点：等待循环每轮、每个动作前都过一次。

        为什么不在 _call() 里统一拦：运行期间 /api/status 的电量、焦点、截图
        探测和场景共用同一个 Device 句柄，在 _call 拦会把状态轮询一起堵死。
        等待循环和动作（tap/key/swipe）只有场景流程会走，拦在这里刚刚好。

        stop  → 抛 ScenarioStopped("用户结束场景")，和 Runner.check() 同一条退出路径；
        paused → 在这里堵住（0.3s 一查），恢复后返回这次堵住的秒数，调用方
        加回自己的 deadline —— 否则暂停一分钟，等待窗口就白白超时了。
        """
        ctl = self._scenario_control()
        if not ctl:
            return 0.0
        if ctl.get("stop"):
            raise ScenarioStopped("用户结束场景")
        paused = 0.0
        while ctl.get("paused"):
            if ctl.get("stop"):
                raise ScenarioStopped("用户结束场景")
            time.sleep(0.3)
            paused += 0.3
        if ctl.get("stop"):
            raise ScenarioStopped("用户结束场景")
        return paused

    def _ctl_sleep(self, sec: float) -> float:
        """分段睡觉：暂停时冻住（不再消耗秒数），结束立刻抛出。

        返回这段睡觉期间因暂停堵住的秒数（调用方加回 deadline；不关心就忽略）。
        """
        left = max(0.0, sec)
        paused = 0.0
        while left > 0:
            paused += self._ctl_gate()
            step = min(0.3, left)
            time.sleep(step)
            left -= step
        return paused

    def _wait_transport(self, timeout: float = 20.0) -> None:
        """等设备重新注册回 adb server，回来后重建 adbutils 句柄。

        USB 抖一下 / adb server 刚被重启时，transport 会短暂消失，这时任何
        adb 命令都会报 `device 'xxx' not found`。整条流程动辄几十步，
        中途抖一次就整场报废太脆，所以这里等它回来。
        """
        deadline = time.time() + timeout
        while True:
            deadline += self._ctl_gate()
            try:
                # 用 state 字段判断，不再逐台 get_state()：一次往返、且列表里
                # 有别的半死设备时不会把这一台也带成「看不见」。
                for serial, state in list_devices():
                    if serial == self.serial and state == "device":
                        self.d = adbutils.adb.device(serial=self.serial)
                        return
            except Exception:
                pass
            if time.time() >= deadline:
                raise UiError(
                    f"设备 {self.serial} 掉线了，等了 {timeout:.0f} 秒还没回来。"
                    "请检查 USB 线是否插稳、手机有没有弹出「允许 USB 调试」。"
                )
            deadline += self._ctl_sleep(0.5)

    def _call(self, fn):
        """跑一次 adb 操作 fn()（无参闭包，内部自己取 self.d）。

        遇到传输层错误就等设备回来再试，最多 3 次；3 次都失败才抛 UiError，
        把最后一次的原始报错带上，方便定位是掉线还是命令本身有问题。
        """
        last = None
        for attempt in range(3):
            try:
                return fn()
            except Exception as exc:  # noqa: BLE001 —— 只挑传输层错误重试
                if not _TRANSPORT_DOWN_RE.search(str(exc)):
                    raise
                last = exc
                self.log(f"[warn] adb 暂时连不上 {self.serial}（{exc}），等它回来…")
                self._wait_transport()
        raise UiError(f"adb 与设备 {self.serial} 通信失败（重试 3 次）：{last}")

    def shell(self, cmd: str) -> str:
        # adbutils 默认会无限等待设备端退出。每次重试前检查本轮取消。
        def execute():
            ctl = self._scenario_control()
            if ctl and ctl.get("stop"):
                raise ScenarioStopped("用户结束场景")
            return self.d.shell(cmd, timeout=15.0) if ctl else self.d.shell(cmd)
        return self._call(execute)

    def _call_bounded(self, fn, timeout: float, what: str):
        """在守护线程里跑一次 adb 操作，最多等 timeout 秒。

        adbutils 的 sync 通道（sync.stat / pull_file）内部用
        open_transport(timeout=None)，设备侧一句卡住的命令会让调用线程
        永远阻塞；场景线程一旦卡在这里，前端就永远停在「运行中」。
        超时后线程留在后台自然结束，调用方拿到 UiError 继续走。
        """
        box: dict = {}

        def worker() -> None:
            try:
                box["value"] = self._call(fn)
            except BaseException as exc:  # noqa: BLE001
                box["error"] = exc

        t = threading.Thread(target=worker, name="adb-op", daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive():
            raise UiError(f"截图失败：{what}超时（{timeout:.0f} 秒）")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def shell_timeout(self, cmd: str, timeout: float = 8.0) -> str | None:
        """跑一条 shell 命令，超时就返回 None（**不重试、不抛传输层错误**）。

        `uiautomator dump /dev/tty` 在某些 XOS 版本上会「XML 已经写出来了但进程
        不退出」，`adb shell` 就一直挂着。`_call()` 会把这种超时当成掉线重试
        三次再抛错，那是错的 —— 这里单独开一条不重试的路径，让它能被快速判掉。
        """
        try:
            return self.d.shell(cmd, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 —— 超时/关闭都算「没拿到结果」
            if type(exc).__name__ == "AdbTimeout" or "timeout" in str(exc).lower():
                return None
            if _TRANSPORT_DOWN_RE.search(str(exc)):
                return None
            raise

    def probe(self, cmd: str, timeout: float | None = None) -> str:
        """探针命令：给了 timeout 就走不重试的短通道，超时当空结果。

        状态接口（/api/status）每 3~5 秒要问一遍焦点窗口、锁屏、电量、系统版本。
        这些命令原本走 `shell()` → `_call()`：传输层一抖就重试三次、每次还等
        `_wait_transport(20s)`，而 socket 超时是 adbutils 默认的 600 秒 —— 插两台
        时只要有一台半死，整条状态轮询就挂死，页面永远停在「正在重新检测设备…」。
        传 timeout 即可换成长话短说：到点返回空串，调用方按「未知」处理。
        """
        if timeout is None:
            return self.shell(cmd)
        return self.shell_timeout(cmd, timeout=timeout) or ""

    def _dump_via_file(self, timeout: float = 4.0,
                       rounds: int = 1) -> list[Node]:
        """落盘式 dump：`uiautomator dump <file>` 写文件，再从文件读回控件树。

        用于 `/dev/tty` 会挂死的设备（实测 X6766 / Android 17：XML 已经写出来了，
        但 `uiautomator` 进程自己不退出，`adb shell` 就一直挂着）。

        实测结论（不要随便改成后台子 shell）：
        * `(uiautomator dump f &)` 经 adbutils 下去**根本不会启动** —— 外层 shell
          一退出，子进程就被带走了，文件永远不出来；
        * 直接前台跑 + 短超时是对的：文件 1~1.6 秒就写完整了，超时只是
          「进程没退」，不影响文件内容，之后 `pkill -9` 收尾即可。
        * 超时设 1.2 秒，单次 dump ≈ 2.2 秒。
        * **上一轮遗留的 uiautomator 进程会占着无障碍服务**，新起的那个拿不到
          桥接就一个字节都不写（实测报 `could not get idle state.`）——所以每次
          开跑前先 pkill 并等 0.4 秒，拿不到内容再重试一次。
        """
        remote = "/data/local/tmp/_dsh_dump.xml"
        # ⚠ 旧实现是 `for _ in range(2)` + `deadline = time.time() + 5.0`，
        # 一轮失败要白等 6~7 秒，两轮 13~14 秒；上层 _dump_retry 再乘 8 次
        # = 100 多秒，日志里刷屏的正是这一句。现在改成**单轮 + 2.5 秒轮询**，
        # 失败就交给熔断（见 dump()）立刻短路，不再原地重来。
        for _ in range(rounds):
            # 先清掉上一轮可能还卡着的 uiautomator，否则新的那个拿不到桥接
            self.shell("pkill -9 -f uiautomator >/dev/null 2>&1")
            self.shell(f"rm -f {remote}")
            self._ctl_sleep(0.3)
            # 前台跑，超时是我们故意设的：文件基本已经写好了，只是进程不退
            self.shell_timeout(f"uiautomator dump {remote}", timeout=timeout)

            # 轮询到 XML 收尾标签出现为止（实测好机器 1~1.6 秒就写完整）
            deadline = time.time() + 2.5
            xml = ""
            while time.time() < deadline:
                deadline += self._ctl_gate()
                size = (self.shell(f"stat -c %s {remote} 2>/dev/null") or "").strip()
                if size.isdigit() and int(size) > 200:
                    xml = self.shell(f"cat {remote}")
                    if "</hierarchy>" in xml:
                        break
                deadline += self._ctl_sleep(0.25)
            self.shell(f"rm -f {remote}; pkill -9 -f uiautomator >/dev/null 2>&1")

            end = xml.find("</hierarchy>")
            if end != -1:
                self._dump_fail_streak = 0
                return [_node_from_attrs(_ATTR_RE.findall(m.group(0)))
                        for m in _NODE_RE.finditer(xml[: end + 12])]
        # 失败：累计次数，够两次就把 dump 短路一段时间。
        # 只在"刚好进入冷却"时打一行，不再每次失败都刷屏。
        self._dump_fail_streak += 1
        if self._dump_fail_streak >= 2 and time.time() >= self._dump_fail_until:
            self._dump_fail_until = time.time() + self._dump_cooldown
            self.log(f"[info] 控件树连续 {self._dump_fail_streak} 次读不到，"
                     f"暂停 dump {self._dump_cooldown:.0f}s（改走 logcat / 固定坐标兜底）")
        return []

    def dump(self, retries: int = 3) -> list[Node]:
        """读控件树。

        `uiautomator dump` 在界面持续刷新时会报 `could not get idle state.`
        （实测：时钟 App 的闹钟列表，倒计时文字每秒都在变），旧实现直接
        抛「控件树为空」。这里改成重试 + `--compressed` 兜底：压缩模式
        不等窗口 idle，能拿到树（只是少了部分无用节点）。

        另外有些 XOS 版本（实测 X6766 / Android 17）上 `uiautomator dump
        /dev/tty` 会**写出 XML 但不退出**，`adb shell` 一直挂着 —— 所以
        第一次带超时探一下，超时就整体切到落盘式 dump。

        **熔断（2026-11-30）**：实测 LK7k / Android 17 上 dump 一旦坏掉就是
        持续坏掉，单次白等 4~6 秒，连续 3~4 次还会把 adbd 打崩、整机从 adb
        掉线（复现 2 次）。所以连续失败 2 次后 `_dump_cooldown`（25s）内
        直接抛 UiError，让调用方立刻走 logcat / 固定坐标的兜底路径，
        而不是在 `_dump_retry` 里把 8 次重试跑满。
        """
        # 熔断：刚失败过就立刻放弃。上层常见的写法是"再试几次"，
        # 在这台机器上每次都要白等 4~6 秒，而且连续 dump 会把 adbd 打崩。
        if time.time() < self._dump_fail_until:
            raise UiError("控件树读取已熔断（连续失败，本段时间内不再尝试 dump）")

        if self._dump_file_mode:
            nodes = self._dump_via_file()
            if nodes:
                return nodes
            raise UiError("控件树为空（落盘式 dump 也没拿到内容），请确认屏幕已亮。")

        last = ""
        # 单次 dump 的总预算：重试不能把时间堆起来（3 次 × 4s = 12s 太贵）。
        budget_end = time.time() + 6.0
        for attempt in range(1, retries + 1):
            if attempt > 1 and time.time() >= budget_end:
                break
            flag = "" if attempt == 1 else " --compressed"
            raw = self.shell_timeout(f"uiautomator dump{flag} /dev/tty", timeout=4.0)
            if raw is None:
                # 挂住了：这台机器不能用 /dev/tty 模式，改落盘
                self.log("[info] uiautomator dump /dev/tty 不返回，"
                         "改用落盘式 dump（本次运行后续都走落盘）")
                self._dump_file_mode = True
                self.shell("pkill -f uiautomator >/dev/null 2>&1")
                nodes = self._dump_via_file()
                if nodes:
                    return nodes
                last = "落盘式 dump 也没拿到内容"
                self._ctl_sleep(0.3)
                continue
            end = raw.find("</hierarchy>")
            xml = raw[: end + len("</hierarchy>")] if end != -1 else raw
            nodes = []
            for m in _NODE_RE.finditer(xml):
                nodes.append(_node_from_attrs(_ATTR_RE.findall(m.group(0))))
            if nodes:
                self._dump_fail_streak = 0
                return nodes
            last = raw[:200]
            self._ctl_sleep(0.3)
        self._dump_fail_streak += 1
        raise UiError("控件树为空，dump 可能失败。原始输出前 200 字符：" + repr(last))

    def clear_atomic_services(self):
        """清空原子服务缓存 + 桌面数据，重试卡片前调用。

        launcher3 也要清：智慧建议卡片区是桌面的一部分，上一轮的卡片状态、
        停留页、卡片被划走的位置都在 launcher 的 SharedPreferences 里，
        不清的话重试时经常「新卡片被旧状态挡住」。
        """
        self._ctl_gate()
        for pkg in (LAUNCHER_PKG, ATOMIC_PKG, ATOMIC_CORE_PKG):
            self.shell(f"pm clear {pkg}")
            self.log(f"[info] 已清空 {pkg}")

    def restart_launcher(self):
        """重启桌面进程，不动任何数据 —— 重试时唯一安全的「刷新桌面」手段。

        三档清理的实测毒性排序（LK7k，2026-11/12）：
          * `pm clear com.transsion.atomiccore` —— **最毒**。清完
            `getImportantCardConfig` 的 cardsCount 从 5 变 0，之后 8 轮
            灭屏/亮屏 + 150 秒都没恢复，只能整机重启。
          * `pm clear com.transsion.launcher3` —— **同样有毒**。清完智慧建议
            小部件退化成 2x2 的 `app_icon_*` 图标格（布局和小部件绑定关系
            一起被删），之后既没有卡片文案也没有 app 图标名，任何探针都
            认不到卡，也只有重启手机才恢复。
          * `am force-stop` + 回桌面 —— 保留 SharedPreferences 里的小部件
            布局与绑定，只让进程重建视图。实测重启后小部件形态不变，
            不会掉进图标格。

        所以「重试前刷新一下桌面」只能用这一档。
        """
        self._ctl_gate()
        self.shell(f"am force-stop {LAUNCHER_PKG}")
        time.sleep(1.0)
        self.key(3)                      # HOME：把桌面拉回前台重新 inflate
        self.log(f"[info] 已重启 {LAUNCHER_PKG}（保留小部件布局，不清数据）")

    def clear_launcher_only(self):
        """清桌面数据 —— **会删掉智慧建议小部件的布局**，只在必要时用。

        实测（LK7k，2026-12）：`pm clear com.transsion.launcher3` 之后
        智慧建议小部件退化成 2x2 的 `app_icon_*` 图标格，卡片文案与图标名
        全为空，只能重启手机恢复。重试场景请用 `restart_launcher()`。
        """
        self._ctl_gate()
        self.shell(f"pm clear {LAUNCHER_PKG}")
        self.log(f"[info] 已清空 {LAUNCHER_PKG}（只清桌面）")

    def key(self, keycode: int) -> None:
        self._ctl_gate()
        self.shell(f"input keyevent {keycode}")

    def tap(self, x: int, y: int) -> None:
        self._ctl_gate()
        self.shell(f"input tap {int(x)} {int(y)}")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, ms: int = 300) -> None:
        self._ctl_gate()
        self.shell(f"input swipe {int(x1)} {int(y1)} {int(x2)} {int(y2)} {int(ms)}")

    def input_text(self, text: str) -> None:
        self._ctl_gate()
        if not re.fullmatch(r"[A-Za-z0-9@._%+=:,-]*", text):
            raise UiError(
                f"input text 只支持 ASCII 字母数字和少量符号，收到 {text!r}。"
                "中文需要先在手机上装 ADBKeyboard。"
            )
        # 白名单已排除空格、引号、$、`、\ 等，双引号包裹即可安全传给 adb shell
        self.shell(f'input text "{text}"')

    def focus(self, timeout: float | None = None) -> str:
        """当前焦点窗口（约 0.17s）。比 dump 便宜 14 倍，用来轮询界面切换。"""
        out = self.probe("dumpsys window | grep mCurrentFocus", timeout)
        m = re.findall(r"u0 ([\w.$/]+)", out)
        return m[-1] if m else out.strip()

    def wait_focus(self, needle: str, timeout: float = 15.0,
                   interval: float = 0.25) -> str:
        """廉价等待：轮询焦点窗口直到出现关键词（切 Activity / 开页面时用）。"""
        deadline = time.time() + timeout
        last = ""
        while True:
            deadline += self._ctl_gate()
            last = self.focus()
            if needle.lower() in last.lower():
                return last
            if time.time() >= deadline:
                raise UiError(f"等待窗口 {needle!r} 超时({timeout}s)，当前 {last!r}")
            deadline += self._ctl_sleep(interval)

    def keyguard_showing(self, timeout: float | None = None) -> bool:
        return self.locked(timeout)

    def locked(self, timeout: float | None = None) -> bool:
        """锁屏判定：系统标志为准，焦点窗口兜底。

        个别无锁屏密码的设备（平板常见）上滑解锁后 isKeyguardShowing 标志
        不翻转，只信标志会误报「仍锁定」；此时若焦点已离开锁屏窗口
        （回到桌面/应用），判定为已解锁。

        注意：指纹/上滑锁屏的焦点常见是 NotificationShade 或 StatusBar，
        不能把这些窗口误判成「已解锁」，否则 wm dismiss-keyguard 失败时
        不会再回退上滑。
        """
        focus, kg = self.window_info(timeout)
        if not kg:
            return False
        if not focus:
            return True
        f = focus.lower()
        if "keyguard" in f or "notificationshade" in f or "statusbar" in f:
            return True
        return False

    def window_info(self, timeout: float | None = None) -> tuple[str, bool]:
        """一次 dumpsys 同时拿到焦点窗口和锁屏状态，省掉一次 adb 往返。

        解锁轮询里每次都要问锁屏，和焦点查询合并后每次省 ~0.17s。
        """
        out = self.probe('dumpsys window | grep -E "mCurrentFocus|isKeyguardShowing"', timeout)
        m = re.findall(r"u0 ([\w.$/]+)", out)
        focus = m[-1] if m else out.strip()
        return focus, "isKeyguardShowing=true" in out

    def screen_on(self) -> bool:
        return "mWakefulness=Awake" in self.shell("dumpsys power | grep mWakefulness=")

    def screenshot_png(self) -> bytes:
        # 有些机型有多个 display，adb exec-out 的 screencap 会把
        # "Multiple displays..." 警告混进字节流，adbutils 直接解码会失败。
        # 先落到设备文件再 pull，警告只走 stderr，不会污染 PNG。
        #
        # 远端文件名带唯一后缀：手动刷新 / 自动刷新 / 场景识别可能并发截图，
        # 共用一个远端文件会互相删掉对方正在 pull 的文件。
        # 并且必须用 pull_file 而不是 pull：adbutils 的 pull() 先 stat 远端，
        # 文件不存在时会误判成目录走 pull_dir()，对已存在的本地临时文件
        # os.makedirs(exist_ok=False) → 报 [WinError 183]「当文件已存在时，
        # 无法创建该文件」。pull_file 只走文件通道，从根上避开那个分支。
        import uuid as _uuid

        remote = f"/sdcard/.dsh_screen_{os.getpid()}_{_uuid.uuid4().hex[:8]}.png"
        local = ""
        try:
            out = self.shell_timeout(f"screencap -p {remote}", timeout=20.0)
            if out is None:
                raise UiError("截图失败：screencap 超时（20 秒）")
            info = self._call_bounded(
                lambda: self.d.sync.stat(remote), 15.0, "读取截图文件")
            if info.mode & stat.S_IFREG == 0:
                raise UiError("截图失败：screencap 没有生成图片文件")
            fd, local = tempfile.mkstemp(suffix=".png")
            os.close(fd)
            self._call_bounded(
                lambda: self.d.sync.pull_file(remote, local), 30.0, "拉取截图")
            with open(local, "rb") as fh:
                data = fh.read()
            if not data.startswith(b"\x89PNG"):
                raise UiError("截图失败：screencap 没有返回有效 PNG")
            return data
        finally:
            if local:
                try:
                    os.unlink(local)
                except OSError:
                    pass
            try:
                self.shell_timeout(f"rm -f {remote}", timeout=5.0)
            except Exception:
                pass

    def screen_size(self, timeout: float | None = None) -> tuple[int, int]:
        """缓存：整条流程会反复问，每次都是一次 adb 往返。

        读不到（探针超时/transport 半死）时**不写缓存**，直接回 (0, 0)：
        状态轮询马上就要重问一次，把一次抖动记成「屏幕 0x0」会让界面
        一直显示错的尺寸，直到进程重启。
        """
        if self._size is None:
            out = self.probe("wm size", timeout)
            m = re.search(r"(\d+)x(\d+)", out)
            if not m:
                return (0, 0)
            self._size = (int(m.group(1)), int(m.group(2)))
        return self._size

    def model(self, timeout: float | None = None) -> str:
        """原始 ro.product.model。传音机上是占位名 XYZ，界面上请用 main._device_* 的显示名。"""
        if self._model is None:
            out = self.probe("getprop ro.product.model", timeout).strip()
            if not out:
                # 读不到（超时/半死）不写缓存，免得把一次抖动记成永久未知
                return "unknown"
            self._model = out
        return self._model

    def battery_level(self, timeout: float | None = None) -> int:
        """当前电量百分比（0~100）。

        用 `dumpsys battery` 的 `level:` 行 —— 它读的是 BatteryManager
        的当前读数，场景里 `dumpsys battery set level N` 之后这里也会
        跟着变（这正是我们想要的：界面上显示的就是「手机以为」的电量）。
        读不到就返回 -1，前端据此隐藏电量徽标。"""
        try:
            out = self.probe("dumpsys battery", timeout)
        except Exception:
            return -1
        m = re.search(r"^\s*level:\s*(\d+)", out, re.MULTILINE)
        return int(m.group(1)) if m else -1

    def battery_status(self, timeout: float | None = None) -> str:
        """充电状态文字：charging / discharging / full / not-charging / unknown。"""
        try:
            out = self.probe("dumpsys battery", timeout)
        except Exception:
            return ""
        m = re.search(r"^\s*status:\s*(\d+)", out, re.MULTILINE)
        if not m:
            return ""
        return {
            1: "unknown", 2: "charging", 3: "discharging",
            4: "not-charging", 5: "full",
        }.get(int(m.group(1)), "")

    def android_version(self, timeout: float | None = None) -> str:
        """系统版本，形如 `Android 14`。

        版本号走 ro.build.version.release；厂商 ROM（如 XOS）再带一个
        ro.build.version.tr 之类的增量号，拿不到就不带。"""
        try:
            rel = self.probe("getprop ro.build.version.release", timeout).strip()
        except Exception:
            rel = ""
        if not rel:
            return ""
        # 有些 ROM 会返回 "14"、有些返回 "14.0.0"，统一成短形态
        rel = re.sub(r"\.0+$", "", rel)
        return f"Android {rel}"

    def stayon(self, on: bool) -> None:
        self.shell(f"svc power stayon {'usb' if on else 'false'}")
        self._stayon_changed = True

    # ---------- 桌面首页 ----------
    def launcher_visible(self) -> bool:
        """廉价判断（一次 dumpsys，约 0.17s）：焦点窗口是不是桌面。"""
        return LAUNCHER_PKG in self.focus().lower()

    def at_launcher_home(self, nodes: list[Node] | None = None) -> bool:
        """是不是停在桌面「首页」（有智慧建议卡片区的那一页）。

        桌面有好几页，page_indicator 每页都在、content-desc 恒为「主屏幕」，
        区分不了；只有首页才挂着时钟 widget（tc_time / tc_date /
        tv_temperature）和「智慧建议」标题。所以按这些控件判断。

        先做 0.17s 的焦点判断，不在桌面上就直接 False，省掉 2.4s 的 dump。
        """
        if not self.launcher_visible():
            return False
        if nodes is None:
            try:
                nodes = self.dump()
            except UiError:
                # 控件树读不到（LK7k 上 dump 常年失效）时退回焦点判定：
                # 刚按过 HOME、焦点已经在桌面，就当它是首页，别把收口卡死。
                # 误判的代价只是"没回到首页也要继续确认"，比抛异常好。
                return True
        rid_tail = {(n.rid or "").split("/")[-1] for n in nodes}
        if any(t in rid_tail for t in HOME_PAGE_RIDS):
            return True
        labels = {(value or "").strip().lower()
                  for n in nodes for value in (n.text, n.desc)}
        return any(t.lower() in labels for t in HOME_PAGE_TEXTS)

    def goto_launcher_home(self, max_presses: int = 3,
                           settle: float = 0.8) -> bool:
        """回到桌面首页，返回是否成功。

        按一次 HOME 系统就会从任意分页跳回首页，所以通常一次就够；
        多按几次是为了兜住「HOME 被动画/弹窗吞掉」的情况。每次都重新判定，
        避免在已经回到首页时还多按（多按会把页面上的卡片划走）。
        """
        for i in range(max_presses):
            self.key(KEY_HOME)
            self._ctl_sleep(settle if i == 0 else 0.5)
            if self.at_launcher_home():
                return True
        return False

    # ---------- 控件树 ----------
    def find_all(self, nodes=None, **kw) -> list[Node]:
        nodes = self.dump() if nodes is None else nodes
        return [n for n in nodes if _match(n, **kw)]

    def find_opt(self, nodes=None, **kw):
        r = self.find_all(nodes=nodes, **kw)
        return r[0] if r else None

    def find(self, nodes=None, **kw) -> Node:
        n = self.find_opt(nodes=nodes, **kw)
        if n is None:
            raise UiError(f"未找到控件 {kw}。当前界面：{self.focus()}")
        return n

    # ---------- 等待（核心提速点：一次 dump 拿树，settle 内命中就只 dump 一次） ----------
    def wait_nodes(self, timeout: float = 10.0, settle: float = 0.0, **kw) -> list[Node]:
        """等某个控件出现，并把命中的那次整棵控件树返回，供后续 find 复用。

        settle 是"先干等一段动画时间再 dump"：界面切换通常在 1s 内完成，
        这样一次 dump 就命中，而不是 dump 失败后再等一次（每次 dump 2.4s）。
        """
        if settle:
            self._ctl_sleep(settle)
        deadline = time.time() + timeout
        while True:
            deadline += self._ctl_gate()
            try:
                nodes = self.dump()
            except UiError:
                nodes = []
            if nodes and self.find_opt(nodes=nodes, **kw) is not None:
                return nodes
            if time.time() >= deadline:
                raise UiError(f"等待控件超时({timeout}s) {kw}。当前界面：{self.focus()}")

    def wait_node(self, timeout: float = 10.0, settle: float = 0.9, **kw) -> Node:
        nodes = self.wait_nodes(timeout=timeout, settle=settle, **kw)
        return self.find_opt(nodes=nodes, **kw)

    def wait_gone(self, timeout: float = 8.0, settle: float = 0.3, **kw) -> None:
        """等控件消失（对话框关闭），按 dump 轮询。"""
        if settle:
            self._ctl_sleep(settle)
        deadline = time.time() + timeout
        while True:
            deadline += self._ctl_gate()
            if self.find_opt(**kw) is None:
                return
            if time.time() >= deadline:
                raise UiError(f"等待控件消失超时({timeout}s) {kw}")
            deadline += self._ctl_sleep(0.4)

    # ---------- 动作 ----------
    def tap_node(self, node: Node, settle: float = 0.4) -> None:
        x, y = node.center
        self.log(f"tap ({x},{y}) {node}")
        self.tap(x, y)
        self._ctl_sleep(settle)

    def tap_by(self, settle: float = 0.5, **kw) -> Node:
        n = self.find(**kw)
        self.tap_node(n, settle)
        return n

    # ---------- 滚轮 ----------
    def wheel_values(self, *rids: str, nodes: list[Node] | None = None
                     ) -> tuple[list[Node], dict[str, int]]:
        """一次 dump 读出多个滚轮的当前值。

        逐个读时每个滚轮每轮都要 dump 一次（各 2.4s）；合并成每轮只 dump 一次，
        日期 + 时间两组滚轮能省掉一大半 dump。nodes 可传入已抓好的控件树，
        让首次读取复用调用方的 wait_nodes，省下第一轮 dump。
        """
        if nodes is None:
            nodes = self.dump()
        values: dict[str, int] = {}
        for rid in rids:
            n = self.find(nodes=nodes, rid=rid)
            values[rid] = parse_wheel_value(rid, n.desc)
        return nodes, values

    def set_wheels(self, targets: dict[str, int], max_rounds: int = 8,
                   nodes: list[Node] | None = None) -> list[Node]:
        """闭环批量设定多个滚轮：每轮只 dump 一次读取全部当前值，再逐列滑动到位。

        返回最后一次 dump 的控件树——此时滚轮已收敛，页面标题也是新值，
        调用方可直接复用，不必再补一次 dump。
        """
        for _ in range(max_rounds):
            nodes, cur = self.wheel_values(*targets, nodes=nodes)
            todo = {rid: t - cur[rid] for rid, t in targets.items() if t != cur[rid]}
            if not todo:
                return nodes
            for rid, delta in todo.items():
                units = max(-WHEEL_MAX_UNITS, min(WHEEL_MAX_UNITS, delta))
                cx, cy = self.find(nodes=nodes, rid=rid).center
                # 上滑(终点 y 更小) = 数值增大
                self.swipe(cx, cy, cx, cy - units * WHEEL_PX_PER_UNIT, 250)
                self.log(f"滚轮 {rid}: {cur[rid]} -> {targets[rid]} (滑 {units} 格)")
            self._ctl_sleep(WHEEL_SETTLE)
            nodes = None   # 滚轮已动，下一轮必须重新 dump
        _, cur = self.wheel_values(*targets)
        raise UiError(f"滚轮无法收敛：目标 {targets}，当前 {cur}")
