"""One-command quality gate shared by developers, AI agents and CI.

Usage (from any directory):
    python tools/check.py              # backend + frontend gate
    python tools/check.py --backend    # offline tests + entry smoke only
    python tools/check.py --web        # frontend typecheck + unit tests only

The script only reads source/tests and runs local commands; it never touches
a running desktop instance, a real phone or web build output.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web-src"


def _npm_command() -> str:
    if os.name == "nt":
        return shutil.which("npm.cmd") or shutil.which("npm") or "npm.cmd"
    return shutil.which("npm") or "npm"


def _run(label: str, command: list[str], cwd: Path) -> bool:
    print(f"\n== {label} ==", flush=True)
    print("$ " + subprocess.list2cmdline(command), flush=True)
    return subprocess.run(command, cwd=str(cwd)).returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="phone-remote quality gate")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--backend", action="store_true", help="offline Python tests + entry smoke only")
    group.add_argument("--web", action="store_true", help="frontend typecheck + unit tests only")
    args = parser.parse_args(argv)

    steps: list[tuple[str, list[str], Path]] = []
    if not args.web:
        steps.append(("Backend offline tests", [sys.executable, str(ROOT / "tests" / "run_offline.py")], ROOT))
        steps.append(("Entry smoke", [sys.executable, str(ROOT / "main.py"), "--version"], ROOT))
    if not args.backend:
        if not (WEB / "node_modules").is_dir():
            print("web-src/node_modules is missing. Run: cd web-src && npm ci", file=sys.stderr)
            return 2
        npm = _npm_command()
        if shutil.which(npm) is None and os.name != "nt":
            print("npm was not found in PATH", file=sys.stderr)
            return 2
        steps.append(("Frontend typecheck + unit tests", [npm, "run", "check"], WEB))

    for label, command, cwd in steps:
        if not _run(label, command, cwd):
            print(f"\nFAILED: {label}", file=sys.stderr)
            return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
