"""Diagnostics bundles: sanitization, manifest integrity, retention and lookup."""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from app.infra import diagnostics as diag


def sample_run(**overrides):
    run = {
        "serial": "RAW-SERIAL-9f8e7d6c5b4a",
        "scenario": "greeting",
        "running": False,
        "started_at": 1700000000.0,
        "finished_at": 1700000004.25,
        "result": {"ok": True, "summary": "done"},
        "error": None,
    }
    run.update(overrides)
    return run


class SanitizeTests(unittest.TestCase):
    def test_text_scrubs_personal_and_credential_material(self):
        raw = (
            r"C:\Users\Alice\notes.txt /home/alice/notes.txt "
            "alice@example.com https://example.com/a?token=abc#frag "
            "password=supersecret123 验证码 482913 aa:bb:cc:dd:ee:ff "
            "13800138000 12345678901234567890 +86 138 0013 8000 "
            "opaque-token-1234 127.0.0.1 10.2.3.4"
        )
        out = diag.sanitize_text(raw)
        for forbidden in ("Alice", "alice", "example.com/a?token",
                          "abc", "#frag", "supersecret123", "482913",
                          "aa:bb:cc:dd:ee:ff", "13800138000", "0013 8000",
                          "12345678901234567890", "opaque-token-1234", "10.2.3.4"):
            self.assertNotIn(forbidden, out)
        self.assertIn("127.0.0.1", out)
        self.assertIn("[redacted:code]", out)
        self.assertIn("[redacted:email]", out)
        self.assertIn("[redacted:phone]", out)
        self.assertIn("[redacted:mac]", out)
        self.assertIn("[redacted:number]", out)
        self.assertIn("[redacted:id]", out)
        self.assertNotIn("Alice", out.replace("[redacted]", ""))
        self.assertIn(r"C:\Users\[redacted]\notes.txt", out)
        self.assertIn("/home/[redacted]/notes.txt", out)

    def test_text_is_bounded(self):
        out = diag.sanitize_text("a" * (diag.MAX_TEXT + 500))
        self.assertTrue(out.endswith("…[truncated]"))
        self.assertEqual(len(out), diag.MAX_TEXT + len("…[truncated]"))

    def test_structured_fields_drop_binary_and_mask_sensitive_keys(self):
        raw = {
            "serial": "RAW-DEVICE-ABCDEF012345",
            "password": "hunter2",
            "nested": {"access_token": "tok_987654321", "safe": "call 13800138000",
                       "serialNumber": "ignored-not-a-serial-key"},
            "png_b64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAAB",
            "image": {"bytes": "not-a-real-image"},
            "payload": b"\x89PNG\r\n\x1a\nsecret-bytes",
            "score": float("nan"),
            "items": list(range(diag.MAX_ITEMS + 5)),
            "deep": {"a": {"b": {"c": {"d": {"e": {"f": {"g": {"h": {"i": 1}}}}}}}}},
        }
        out = diag.sanitize(raw)
        dumped = json.dumps(out, ensure_ascii=False)
        for forbidden in ("RAW-DEVICE", "hunter2", "tok_987654321", "13800138000",
                          "iVBORw0KGgo", "not-a-real-image", "secret-bytes"):
            self.assertNotIn(forbidden, dumped)
        self.assertTrue(out["serial"].startswith("fp:"))
        self.assertEqual(out["password"], "[redacted]")
        self.assertEqual(out["nested"]["access_token"], "[redacted]")
        self.assertNotIn("png_b64", out)
        self.assertNotIn("image", out)
        self.assertTrue(out["payload"].startswith("[omitted:binary"))
        self.assertEqual(out["score"], "nan")
        self.assertEqual(len(out["items"]), diag.MAX_ITEMS + 1)
        self.assertEqual(out["items"][-1], "[truncated:5 items]")
        self.assertEqual(out["deep"]["a"]["b"]["c"]["d"]["e"]["f"]["g"], "[truncated:depth]")

    def test_cycles_are_omitted_without_rejecting_shared_references(self):
        cyclic = {}
        cyclic["self"] = cyclic
        shared = {"ok": True}
        out = diag.sanitize({"cycle": cyclic, "left": shared, "right": shared})
        self.assertEqual(out["cycle"]["self"], "[omitted:cycle]")
        self.assertEqual(out["left"], {"ok": True})
        self.assertEqual(out["right"], {"ok": True})


class BundleTests(unittest.TestCase):
    def test_incomplete_runs_produce_no_bundle(self):
        self.assertIsNone(diag.render_bundle(sample_run(running=True)))
        self.assertIsNone(diag.render_bundle(sample_run(started_at=None)))
        self.assertIsNone(diag.render_bundle(sample_run(finished_at=None)))
        self.assertIsNone(diag.render_bundle(sample_run(result=None, error=None)))
        self.assertIsNone(diag.render_bundle(sample_run(result={}, error="")))
        self.assertIsNone(diag.render_bundle("not a run"))

    def test_render_manifest_hashes_and_redaction(self):
        serial = "RAW-SERIAL-9f8e7d6c5b4a"
        run = sample_run(serial=serial, result={"ok": True, "serial": serial,
                                                 "png_b64": "AARBINARY", "token": "tok_secret_123"})
        events = [
            {"id": 11, "t": "log", "msg": "hello " + serial, "serial": serial,
             "png_b64": "AARBINARY"},
            {"id": 12, "t": "progress", "msg": "token=supersecret123 13800138000",
             "serial": serial},
        ]
        created = 1700000100.0
        rid, blob = diag.render_bundle(
            run, scenario={"id": "greeting", "title": "早安", "group": "重要日"},
            params={"wait_sec": 5, "note": "device " + serial}, events=events,
            trace="Traceback: RuntimeError: failed token=supersecret123", serial=serial,
            app_version="1.7.12", created_at=created,
        )
        self.assertEqual(rid, diag.run_id_for(serial, run["started_at"]))
        self.assertTrue(diag.valid_bundle_id(rid))
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            self.assertEqual(zf.namelist(), ["manifest.json", "run.json", "events.jsonl", "error.txt", "README.txt"])
            contents = {name: zf.read(name) for name in zf.namelist()}
            self.assertIsNone(zf.testzip())
        text = b"\n".join(contents.values()).decode("utf-8")
        for forbidden in (serial, "AARBINARY", "tok_secret_123", "supersecret123", "13800138000"):
            self.assertNotIn(forbidden, text)
        self.assertIn("人工检查", contents["README.txt"].decode("utf-8"))
        manifest = json.loads(contents["manifest.json"])
        self.assertEqual(manifest["kind"], "phone-remote-run-diagnostics")
        self.assertEqual(manifest["id"], rid)
        self.assertEqual(manifest["appVersion"], "1.7.12")
        self.assertEqual(manifest["scenario"], {"id": "greeting", "title": "早安", "group": "重要日"})
        self.assertEqual(manifest["outcome"], {"status": "completed", "ok": True})
        self.assertEqual(manifest["events"], {"total": 2, "included": 2, "omitted": 0})
        self.assertEqual(manifest["run"]["serialFingerprint"], diag.serial_fingerprint(serial))
        self.assertEqual(manifest["run"]["durationSec"], 4.25)
        self.assertNotIn(serial, contents["run.json"].decode("utf-8"))
        safe_run = json.loads(contents["run.json"])
        self.assertEqual(safe_run["diagnosticId"], rid)
        self.assertEqual(safe_run["params"]["wait_sec"], 5)
        self.assertNotIn("tok_secret_123", contents["run.json"].decode("utf-8"))
        self.assertNotIn("AARBINARY", contents["run.json"].decode("utf-8"))
        saved_events = [json.loads(line) for line in contents["events.jsonl"].decode("utf-8").splitlines()]
        self.assertEqual([e["id"] for e in saved_events], [11, 12])
        self.assertNotIn("png_b64", saved_events[0])
        self.assertNotIn(serial, contents["error.txt"].decode("utf-8"))
        for item in manifest["files"]:
            data = contents[item["name"]]
            self.assertEqual(item["bytes"], len(data))
            self.assertEqual(item["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual({item["name"] for item in manifest["files"]}, set(contents) - {"manifest.json"})

    def test_outcomes_and_optional_error_file(self):
        for run, expected in (
            (sample_run(), ("completed", True)),
            (sample_run(result={"ok": False}), ("failed", False)),
            (sample_run(result={"ok": True, "confirmed_ok": False}), ("failed", False)),
            (sample_run(result=None, error="RuntimeError: boom"), ("failed", False)),
        ):
            rid, blob = diag.render_bundle(run, serial=run["serial"], created_at=1700000100.0)
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                manifest = json.loads(zf.read("manifest.json"))
                self.assertEqual((manifest["outcome"]["status"], manifest["outcome"]["ok"]), expected)
                self.assertEqual("error.txt" in zf.namelist(), False)

    def test_event_tail_is_bounded(self):
        with patch.object(diag, "MAX_EVENTS", 3):
            rid, blob = diag.render_bundle(
                sample_run(), serial="S", created_at=1700000100.0,
                events=[{"id": i, "t": "log", "msg": str(i)} for i in range(1, 6)],
            )
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            manifest = json.loads(zf.read("manifest.json"))
            saved = [json.loads(line) for line in zf.read("events.jsonl").decode().splitlines()]
        self.assertEqual(manifest["events"], {"total": 5, "included": 3, "omitted": 2})
        self.assertEqual([e["id"] for e in saved], [3, 4, 5])


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"PHONE_REMOTE_STATE": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)

    def save(self, started, created):
        path = diag.save_run_bundle(sample_run(started_at=float(started), finished_at=float(started) + 1),
                                    serial="STORAGE-SERIAL-1234", app_version="1.7.12", created_at=float(created))
        self.assertIsNotNone(path)
        return path

    def test_save_read_lookup_and_atomic_temp_cleanup(self):
        path = self.save(1700000000, 1700000001)
        self.assertEqual(path.parent, Path(self.tmp.name) / "diagnostics")
        self.assertEqual(diag.bundle_path(path.stem), path)
        self.assertEqual(diag.read_bundle(path.stem), path.read_bytes())
        self.assertEqual(list(path.parent.glob("*.tmp")), [])
        for bad in (None, "", "../" + path.stem, path.stem.upper(), path.stem[:-1], path.stem + "0", "not-a-bundle"):
            self.assertIsNone(diag.bundle_path(bad))
            self.assertIsNone(diag.read_bundle(bad))
        self.assertIsNone(diag.read_bundle("0" * 16))

    def test_only_newest_own_bundles_are_retained(self):
        with patch.object(diag, "KEEP_BUNDLES", 3):
            paths = []
            for i in range(5):
                path = self.save(1700000000 + i, 1700000100 + i)
                os.utime(path, (1700000100 + i, 1700000100 + i))
                paths.append(path)
        remaining = {p.name for p in (Path(self.tmp.name) / "diagnostics").glob("*.zip")}
        self.assertEqual(remaining, {p.name for p in paths[-3:]})

    def test_incomplete_or_failing_bundle_never_leaves_temp_or_partial_file(self):
        self.assertIsNone(diag.save_run_bundle(sample_run(running=True), serial="S"))
        self.assertFalse((Path(self.tmp.name) / "diagnostics").exists())
        with patch.object(diag, "render_bundle", side_effect=RuntimeError("render failed")):
            with self.assertRaises(RuntimeError):
                diag.save_run_bundle(sample_run(), serial="S")
        self.assertFalse((Path(self.tmp.name) / "diagnostics").exists())


if __name__ == "__main__":
    unittest.main()
