"""Offline release-signing contracts: strict verification, metadata, workflow safety."""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.build import release, signing

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "signing"
PFX_VARS = (signing.ENV_PFX_BASE64, signing.ENV_PFX_PATH, signing.ENV_PASSWORD, signing.ENV_TIMESTAMP)


class SigningConfigUnitTests(unittest.TestCase):
    def test_base64_source_preferred_and_whitespace_stripped(self):
        env = {signing.ENV_PFX_BASE64: "  YWJj\nZA== ", signing.ENV_PFX_PATH: "ignored.pfx", signing.ENV_PASSWORD: "pw", signing.ENV_TIMESTAMP: ""}
        pfx_path, pfx_bytes, password, timestamp = signing._config(env)
        self.assertIsNone(pfx_path)
        self.assertEqual(pfx_bytes, b"abcd")
        self.assertEqual(password, "pw")
        self.assertEqual(timestamp, "")

    def test_default_timestamp_used_when_env_absent(self):
        _, _, _, timestamp = signing._config({signing.ENV_PFX_BASE64: "YWJjZA=="})
        self.assertEqual(timestamp, signing.DEFAULT_TIMESTAMP_URL)

    def test_missing_or_invalid_credentials_are_actionable(self):
        self.assertFalse(signing.signing_configured({}))
        with self.assertRaisesRegex(signing.SigningError, "base64"):
            signing._config({signing.ENV_PFX_BASE64: "%%%"})
        with self.assertRaisesRegex(signing.SigningError, "does not point to a file"):
            signing._config({signing.ENV_PFX_PATH: "missing-test.pfx"})
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {}, clear=False):
            for key in PFX_VARS:
                os.environ.pop(key, None)
            artifact = Path(td) / "a.exe"
            artifact.write_bytes(b"MZ")
            self.assertEqual(signing.sign_files([artifact], required=False), [])
            with self.assertRaisesRegex(signing.SigningError, "required"):
                signing.sign_files([artifact], required=True)

    def test_status_policy_is_strict_unless_explicit_local_override(self):
        valid = [{"file": "app.exe", "status": "Valid"}]
        self.assertEqual(signing._check_statuses(valid, allow_self_signed=False), valid)
        untrusted = [{"file": "app.exe", "status": "UnknownError", "message": "untrusted root"}]
        with self.assertRaisesRegex(signing.SigningError, "Authenticode check failed"):
            signing._check_statuses(untrusted, allow_self_signed=False)
        self.assertEqual(signing._check_statuses(untrusted, allow_self_signed=True), untrusted)
        # NotTrusted is an intact cert-chain warning for the explicitly local test mode only.
        self.assertEqual(signing._check_statuses([{"file": "a.exe", "status": "NotTrusted"}], allow_self_signed=True)[0]["status"], "NotTrusted")
        for status in ("NotSigned", "HashMismatch"):
            with self.assertRaises(signing.SigningError):
                signing._check_statuses([{"file": "a.exe", "status": status}], allow_self_signed=True)

    def test_persisted_signer_must_match_requested_certificate(self):
        fake = [{"file": "app.exe", "status": "Valid", "message": "", "thumbprint": "AA", "expectedThumbprint": "BB"}]
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, {signing.ENV_PFX_BASE64: "YWJjZA=="}), mock.patch.object(signing, "_run", return_value=fake):
            artifact = Path(td) / "app.exe"
            artifact.write_bytes(b"MZ")
            with self.assertRaisesRegex(signing.SigningError, "persisted signer mismatch"):
                signing.sign_files([artifact], required=True)


class ReleaseMetadataUnitTests(unittest.TestCase):
    def test_release_metadata_has_checksums_for_setup_and_update_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            setup = root / "phone-remote-setup-v9.9.9.exe"
            setup.write_bytes(b"signed-setup")
            update = root / "phone-remote-update.json"
            update.write_text("{}", encoding="utf-8")
            with mock.patch.object(release, "changelog_notes", return_value="- 测试更新说明"):
                notes, sums = release.write_release_metadata("9.9.9", setup)
            self.assertEqual(notes.name, "release-notes-v9.9.9.md")
            self.assertIn("# 手机遥控台 v9.9.9", notes.read_text(encoding="utf-8"))
            self.assertIn("- 测试更新说明", notes.read_text(encoding="utf-8"))
            lines = sums.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, [
                f"{release.sha256_of(setup)}  {setup.name}",
                f"{release.sha256_of(update)}  phone-remote-update.json",
            ])

    def test_signed_release_signs_host_before_installer_and_verifies_before_manifest(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            build_dir = root / "dist" / "手机遥控台"
            build_dir.mkdir(parents=True)
            backend = build_dir / f"{release.APP_NAME}.exe"
            backend.write_bytes(b"backend-placeholder")
            manifest = build_dir / "_manifest.json"
            manifest.write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
            out = root / "dist" / "release"
            out.mkdir(parents=True)
            stage = root / "dist" / "desktop-fixture" / "app"
            (stage / "backend").mkdir(parents=True)
            (stage / f"{release.APP_NAME}.exe").write_bytes(b"host")
            (stage / "backend" / f"{release.APP_NAME}.exe").write_bytes(b"backend")
            setup = out / "setup_v9.9.9.exe"
            events = []
            def fake_build(sign=False):
                events.append(("build", sign))
            def fake_desktop(reuse_backend=False):
                events.append(("desktop", reuse_backend))
                return stage
            def fake_setup(version, source_dir=None, base=None):
                events.append(("setup", Path(source_dir), version))
                setup.write_bytes(b"installer")
                return setup
            def fake_sign(paths):
                events.append(("sign", [Path(x).name for x in paths]))
            def fake_verify(paths):
                events.append(("verify", len(paths)))
            def fake_prepare(version, target):
                events.append(("prepare", target))
                return target
            with (mock.patch.dict(os.environ, {}, clear=False),
                  mock.patch.object(sys, "argv", ["release.py", "--no-publish", "--sign"]),
                  mock.patch.object(release, "BUILD_DIR", build_dir),
                  mock.patch.object(release, "MANIFEST", manifest),
                  mock.patch.object(release, "read_version", return_value="9.9.9"),
                  mock.patch.object(release, "changelog_notes", return_value="- notes"),
                  mock.patch.object(release, "build", side_effect=fake_build),
                  mock.patch.object(release, "build_desktop", side_effect=fake_desktop),
                  mock.patch.object(release, "build_setup", side_effect=fake_setup),
                  mock.patch.object(release, "_sign_artifacts", side_effect=fake_sign),
                  mock.patch.object(release, "_verify_artifacts", side_effect=fake_verify),
                  mock.patch.object(release, "prepare_github_asset", side_effect=fake_prepare)):
                release.main()
            self.assertEqual(events, [
                ("build", True),
                ("desktop", True),
                ("sign", [f"{release.APP_NAME}.exe"]),
                ("setup", stage, "9.9.9"),
                ("sign", ["setup_v9.9.9.exe"]),
                ("verify", 4),
                ("prepare", setup),
            ])

    def test_skip_build_signed_release_only_verifies_existing_signed_dist(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            build_dir = root / "dist" / "手机遥控台"
            build_dir.mkdir(parents=True)
            backend = build_dir / f"{release.APP_NAME}.exe"
            backend.write_bytes(b"existing-signed-backend")
            manifest = build_dir / "_manifest.json"
            manifest.write_text(json.dumps({"version": "9.9.9"}), encoding="utf-8")
            verify = mock.Mock()
            with (mock.patch.object(sys, "argv", ["release.py", "--no-publish", "--skip-build", "--no-setup", "--sign"]),
                  mock.patch.object(release, "BUILD_DIR", build_dir),
                  mock.patch.object(release, "MANIFEST", manifest),
                  mock.patch.object(release, "read_version", return_value="9.9.9"),
                  mock.patch.object(release, "changelog_notes", return_value="- notes"),
                  mock.patch.object(release, "build") as build,
                  mock.patch.object(release, "_sign_artifacts") as sign,
                  mock.patch.object(release, "_verify_artifacts", verify)):
                release.main()
            build.assert_not_called()
            sign.assert_not_called()
            verify.assert_called_once_with([backend])

    def test_release_workflow_is_tag_driven_and_fails_closed(self):
        root = Path(__file__).resolve().parents[1]
        text = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        for required in (
            "tags:",
            '- "v*.*.*"',
            "contents: write",
            "secrets.PHONE_REMOTE_SIGN_PFX_BASE64",
            "secrets.PHONE_REMOTE_SIGN_PASSWORD",
            "python tools/check.py",
            "npm run test:e2e",
            "python tools/build/release.py --no-publish --sign",
            "python tools/build/signing.py verify $setup $backend $stageHost.FullName",
            "gh release create $tag $setup $manifest $sums --verify-tag --draft",
            "gh release edit $tag --draft=false",
        ):
            self.assertIn(required, text)
        self.assertNotIn("--allow-self-signed", text)
        self.assertNotIn("continue-on-error", text)
        self.assertIn("pyinstaller==", (root / "requirements-build.txt").read_text(encoding="utf-8"))


@unittest.skipUnless(os.name == "nt" and shutil.which("powershell.exe"), "Windows PowerShell Authenticode integration test")
class AuthenticodeIntegrationTests(unittest.TestCase):
    def run_ps(self, script: str, *args: str) -> str:
        env = dict(os.environ)
        env.pop(signing.ENV_PASSWORD, None)
        proc = subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60,
        )
        if proc.returncode != 0:
            self.fail(f"fixture helper failed rc={proc.returncode}: {proc.stderr[-500:]}")
        return proc.stdout.strip()

    def test_roundtrip_base64_and_path_credentials_reject_tampering(self):
        with tempfile.TemporaryDirectory(prefix="pr-sign-test-") as td:
            work = Path(td)
            pfx = work / "ephemeral-test.pfx"
            password = "offline-test-only"
            expected_thumb = self.run_ps(FIXTURES / "make_test_cert.ps1", "-OutPath", str(pfx), "-Password", password).splitlines()[-1].strip().upper()
            self.assertEqual(len(expected_thumb), 40)
            # Include non-ASCII directories to exercise UTF-8 path transport.
            artifact = work / "测试目录" / "未签名样机.exe"
            artifact.parent.mkdir()
            self.run_ps(FIXTURES / "make_test_pe.ps1", "-OutPath", str(artifact))
            original = artifact.read_bytes()
            self.assertTrue(original.startswith(b"MZ"))
            env_b64 = {**os.environ, signing.ENV_PFX_BASE64: base64.b64encode(pfx.read_bytes()).decode("ascii"), signing.ENV_PASSWORD: password, signing.ENV_TIMESTAMP: ""}
            env_b64.pop(signing.ENV_PFX_PATH, None)
            with mock.patch.dict(os.environ, env_b64, clear=True):
                with self.assertRaises(signing.SigningError):
                    signing.verify_files([artifact], allow_self_signed=True)
                signed = signing.sign_files([artifact], required=True, allow_self_signed=True)
                self.assertEqual(signed[0]["status"], "UnknownError")  # intact but self-signed chain is untrusted
                self.assertEqual(signed[0]["thumbprint"].upper(), expected_thumb)
                verified = signing.verify_files([artifact], allow_self_signed=True)
                self.assertEqual(verified[0]["thumbprint"].upper(), expected_thumb)
                with self.assertRaisesRegex(signing.SigningError, "Authenticode check failed"):
                    signing.verify_files([artifact], allow_self_signed=False)
                with self.assertRaisesRegex(signing.SigningError, "Authenticode check failed"):
                    signing.sign_files([artifact], required=True, allow_self_signed=False)
            self.assertGreater(artifact.stat().st_size, len(original))
            # Tamper after signing: both strict and local modes must reject.
            with open(artifact, "ab") as fh:
                fh.write(b"tampered")
            with mock.patch.dict(os.environ, env_b64, clear=True):
                with self.assertRaises(signing.SigningError):
                    signing.verify_files([artifact], allow_self_signed=True)
            # File-path credential source, separate fresh unsigned fixture, no timestamp.
            second = work / "second.exe"
            self.run_ps(FIXTURES / "make_test_pe.ps1", "-OutPath", str(second))
            env_path = {**os.environ, signing.ENV_PFX_PATH: str(pfx), signing.ENV_PASSWORD: password, signing.ENV_TIMESTAMP: ""}
            env_path.pop(signing.ENV_PFX_BASE64, None)
            with mock.patch.dict(os.environ, env_path, clear=True):
                result = signing.sign_files([second], required=True, allow_self_signed=True)
            self.assertEqual(result[0]["thumbprint"].upper(), expected_thumb)


if __name__ == "__main__":
    unittest.main()
