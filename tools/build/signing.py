"""Windows Authenticode signing and verification for release artifacts.

Credentials come from the environment (never command-line arguments):

    PHONE_REMOTE_SIGN_PFX_BASE64   base64-encoded PFX/P12 (preferred for CI)
    PHONE_REMOTE_SIGN_PFX          path to a PFX/P12 (local alternative)
    PHONE_REMOTE_SIGN_PASSWORD     PFX password (may be empty for test certs)
    PHONE_REMOTE_SIGN_TIMESTAMP_URL
                                   RFC 3161 URL; default DigiCert. Set to an
                                   empty string to skip timestamping (local
                                   self-signed tests only).

Uses the PowerShell built-in Authenticode signer, so Windows SDK/signtool is
not required. The PFX password is inherited by the child via the environment;
it is never placed in argv, logs, or temporary files. Base64 material is
decoded into a short-lived temp file that is removed in a finally block.

CLI:
    python tools/build/signing.py sign FILE [FILE ...]
    python tools/build/signing.py verify FILE [FILE ...]
Add --allow-self-signed ONLY for a local throwaway certificate integration
test. Release builds verified by CI require the trusted Valid status.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ENV_PFX_BASE64 = "PHONE_REMOTE_SIGN_PFX_BASE64"
ENV_PFX_PATH = "PHONE_REMOTE_SIGN_PFX"
ENV_PASSWORD = "PHONE_REMOTE_SIGN_PASSWORD"
ENV_TIMESTAMP = "PHONE_REMOTE_SIGN_TIMESTAMP_URL"
DEFAULT_TIMESTAMP_URL = "http://timestamp.digicert.com"
PS_SCRIPT = Path(__file__).with_name("windows_authenticode.ps1")


class SigningError(RuntimeError):
    """Signing was requested but could not be completed or verified."""


def signing_configured(env: dict | os._Environ | None = None) -> bool:
    source = os.environ if env is None else env
    return bool((source.get(ENV_PFX_BASE64) or "").strip() or (source.get(ENV_PFX_PATH) or "").strip())


def _config(env: dict | os._Environ | None = None):
    source = os.environ if env is None else env
    encoded = (source.get(ENV_PFX_BASE64) or "").strip()
    pfx_path = None
    pfx_bytes = None
    if encoded:
        compact = "".join(encoded.split())
        try:
            pfx_bytes = base64.b64decode(compact, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise SigningError(f"{ENV_PFX_BASE64} is not valid base64") from exc
        if not pfx_bytes:
            raise SigningError(f"{ENV_PFX_BASE64} decoded to zero bytes")
    else:
        raw = (source.get(ENV_PFX_PATH) or "").strip()
        if not raw:
            raise SigningError(
                "signing credentials missing: set "
                f"{ENV_PFX_BASE64} (+ {ENV_PASSWORD}) or {ENV_PFX_PATH} (+ {ENV_PASSWORD})"
            )
        pfx_path = Path(raw).expanduser()
        if not pfx_path.is_file():
            raise SigningError(f"{ENV_PFX_PATH} does not point to a file: {pfx_path}")
    password = source.get(ENV_PASSWORD)
    if password is None:
        password = ""
    if ENV_TIMESTAMP in source:
        timestamp = source.get(ENV_TIMESTAMP) or ""
    else:
        timestamp = DEFAULT_TIMESTAMP_URL
    return pfx_path, pfx_bytes, password, timestamp


def _powershell() -> str:
    if os.name != "nt":
        raise SigningError("Authenticode signing/verification is only available on Windows")
    exe = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not exe:
        raise SigningError("PowerShell was not found; it provides the built-in Authenticode signer")
    if not PS_SCRIPT.is_file():
        raise SigningError(f"signing helper script is missing: {PS_SCRIPT}")
    return exe


def _normal_paths(paths) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for item in paths:
        p = Path(item).resolve()
        if not p.is_file():
            raise SigningError(f"artifact not found: {p}")
        key = os.path.normcase(str(p))
        if key not in seen:
            seen.add(key)
            result.append(p)
    if not result:
        raise SigningError("no artifact files were given")
    return result


def _run(mode: str, paths: list[Path], *, password: str = "", pfx_path: Path | None = None,
         pfx_bytes: bytes | None = None, timestamp: str = "") -> list[dict]:
    exe = _powershell()
    files = _normal_paths(paths)
    with tempfile.TemporaryDirectory(prefix="phone-remote-sign-") as td:
        work = Path(td)
        temp_pfx = pfx_path
        if pfx_bytes is not None:
            temp_pfx = work / "signing.pfx"
            with open(temp_pfx, "wb") as fh:
                fh.write(pfx_bytes)
        list_file = work / "files.json"
        result_file = work / "result.json"
        list_file.write_text(json.dumps([str(p) for p in files], ensure_ascii=False), encoding="utf-8")
        cmd = [
            exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(PS_SCRIPT), "-Mode", mode,
            "-FilesJson", str(list_file), "-ResultPath", str(result_file),
            "-PfxPath", str(temp_pfx) if temp_pfx is not None else "",
            "-TimestampUrl", timestamp,
        ]
        env = dict(os.environ)
        env[ENV_PASSWORD] = password
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", env=env, timeout=180)
            if proc.returncode != 0:
                detail = "\n".join((proc.stderr or "").splitlines()[-12:] + (proc.stdout or "").splitlines()[-6:])
                raise SigningError(f"PowerShell Authenticode {mode} failed (rc={proc.returncode}):\n{detail}")
            if not result_file.is_file():
                raise SigningError(f"PowerShell Authenticode {mode} returned no results")
            data = json.loads(result_file.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                data = [data]
            if not isinstance(data, list) or len(data) != len(files):
                raise SigningError("PowerShell returned an unexpected result count")
            return data
        except subprocess.TimeoutExpired as exc:
            raise SigningError(f"PowerShell Authenticode {mode} timed out") from exc


def _check_statuses(results: list[dict], *, allow_self_signed: bool) -> list[dict]:
    allowed = {"Valid"}
    if allow_self_signed:
        # Get-AuthenticodeSignature reports UnknownError/NotTrusted for an
        # intact signature whose self-signed chain is not in a trust store.
        allowed.update({"UnknownError", "NotTrusted"})
    bad = [r for r in results if str(r.get("status", "")) not in allowed]
    if bad:
        detail = "; ".join(f"{Path(str(r.get('file', '?'))).name}: {r.get('status')} {r.get('message', '')}".strip() for r in bad)
        raise SigningError(f"Authenticode check failed: {detail}")
    return results


def sign_files(paths, *, required: bool = False, allow_self_signed: bool = False) -> list[dict]:
    """Sign files with SHA-256 + RFC3161 timestamp (unless explicitly disabled).

    If credentials are absent: return [] when optional, or raise when required.
    Status must be Valid unless allow_self_signed is set for a local throwaway
    certificate. Never use allow_self_signed in a release workflow.
    """
    files = _normal_paths(paths)
    if not signing_configured():
        if required:
            raise SigningError(
                "signing was required but no certificate is configured: set "
                f"{ENV_PFX_BASE64} (or {ENV_PFX_PATH}) and {ENV_PASSWORD}"
            )
        return []
    pfx_path, pfx_bytes, password, timestamp = _config()
    results = _run("sign", files, password=password, pfx_path=pfx_path,
                   pfx_bytes=pfx_bytes, timestamp=timestamp)
    # Set-AuthenticodeSignature may report the cert we supplied while an old
    # embedded signature remains effective. Require the persisted signer to
    # match the configured certificate before accepting the result.
    for item in results:
        expected = str(item.get("expectedThumbprint", "")).upper()
        actual = str(item.get("thumbprint", "")).upper()
        if not expected or actual != expected:
            raise SigningError(
                f"persisted signer mismatch for {Path(str(item.get('file', '?'))).name}: "
                f"expected {expected or '?'}, got {actual or '<none>'}"
            )
    return _check_statuses(results, allow_self_signed=allow_self_signed)


def verify_files(paths, *, allow_self_signed: bool = False) -> list[dict]:
    """Strictly verify embedded Authenticode signatures with Get-AuthenticodeSignature."""
    results = _run("verify", list(paths))
    return _check_statuses(results, allow_self_signed=allow_self_signed)


def _print_results(verb: str, results: list[dict]) -> None:
    for item in results:
        thumb = item.get("thumbprint") or "-"
        print(f"[{verb}] {item.get('status')}  {Path(str(item.get('file'))).name}  sha1={thumb}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Windows Authenticode signing and verification")
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("sign", "verify"):
        p = sub.add_parser(name)
        p.add_argument("files", nargs="+")
        p.add_argument("--allow-self-signed", action="store_true",
                       help="local self-signed integration tests only; never for releases")
    args = parser.parse_args(argv)
    try:
        if args.mode == "sign":
            results = sign_files(args.files, required=True, allow_self_signed=args.allow_self_signed)
        else:
            results = verify_files(args.files, allow_self_signed=args.allow_self_signed)
    except SigningError as exc:
        print(f"[signing] error: {exc}", file=sys.stderr, flush=True)
        return 1
    _print_results(args.mode, results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
