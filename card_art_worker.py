"""把 NumPy/OpenBLAS 的首次加载和裁切隔离到短生命周期进程。

Windows 加载原生库时可能卡住其他线程的启动，包括 HTTP 接收循环。
父进程只通过匿名管道传递截图，不落盘，也不加载数值库。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

TIMEOUT = 15


def crop(png: bytes, box, sid: str) -> bytes:
    import scenario_visha_music

    if sid == "visha_music_suggest":
        return scenario_visha_music.cutout_card(png, box)

    cmd = [sys.executable]
    if not getattr(sys, "frozen", False):
        cmd.append(str(Path(__file__).resolve()))
    cmd.extend(["--card-art-worker", *map(str, box)])
    try:
        result = subprocess.run(
            cmd, input=png, capture_output=True, timeout=TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env={**os.environ, "OPENBLAS_NUM_THREADS": "1"},
        )
        if result.returncode or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError(f"exit={result.returncode}, {result.stderr[-500:]!r}")
        return result.stdout
    except (OSError, subprocess.TimeoutExpired, RuntimeError) as exc:
        import app_log
        app_log.warn("卡片裁切进程异常，改用 Pillow 按框裁切", scenario=sid, error=str(exc))
        return scenario_visha_music.cutout_card(png, box)


def run() -> None:
    from tools import make_card_art

    box = tuple(map(int, sys.argv[2:]))
    sys.stdout.buffer.write(make_card_art.cutout_png(sys.stdin.buffer.read(), box=box))


if __name__ == "__main__":
    run()
