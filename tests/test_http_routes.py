"""HTTP route contracts for the local phone-remote server.

These tests exercise the real ThreadingHTTPServer / Handler stack over loopback,
while replacing device, update and persistence boundaries. They are meant to
freeze route wiring, status codes and cache headers before Handler is refactored.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
import zipfile
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from app import server as srv
from app.devices.phone_ctl import UiError
from app.runtime import context, runner
from app.webapi import reads as http_reads, writes as http_writes
from app.infra import diagnostics


class Response:
    def __init__(self, status: int, headers: dict[str, str], body: bytes):
        self.status = status
        self.headers = headers
        self.body = body

    def json(self):
        return json.loads(self.body.decode("utf-8"))


class FakeSession:
    """Small session stand-in for control, confirmation and event routes."""

    def __init__(self, serial: str, events=None, run=None):
        self.serial = serial
        self._events = list(events or [])
        self.run = dict(run or {"running": False, "scenario": "", "result": None})
        self.ctrl = {"paused": False, "stop": False}
        self.thread = None
        self.locale_stash = None
        self.confirm_state = {"pending": False, "ok": None}
        self.ask_state = {"pending": False, "ok": None}
        self.confirm_evt = threading.Event()
        self.ask_evt = threading.Event()
        self.emit = Mock()

    def events_after(self, after: int):
        return [event for event in self._events if event.get("id", 0) > after]

    def snapshot(self):
        return {"serial": self.serial, "running": self.run["running"],
                "scenario": self.run.get("scenario", "")}

    def full_run(self):
        return dict(self.run)


class HttpServerCase(unittest.TestCase):
    def setUp(self):
        log_patch = patch.object(srv.app_log, "http")
        log_patch.start()
        self.addCleanup(log_patch.stop)
        self.server = srv.Server((srv.HOST, 0), srv.Handler)
        self.server_thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01},
            name="test-http-server",
            daemon=True,
        )
        self.server_thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.server_thread.join(timeout=2)
        self.assertFalse(self.server_thread.is_alive(), "test server did not stop")

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    def request(self, method: str, path: str, body=None, headers=None) -> Response:
        raw = None
        request_headers = dict(headers or {})
        if isinstance(body, dict):
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            raw = body.encode("utf-8")
        elif body is not None:
            raw = body
        conn = HTTPConnection(srv.HOST, self.port, timeout=5)
        try:
            conn.request(method, path, body=raw, headers=request_headers)
            response = conn.getresponse()
            result = Response(response.status,
                              {key.lower(): value for key, value in response.getheaders()},
                              response.read())
        finally:
            conn.close()
        return result

    def get(self, path: str) -> Response:
        return self.request("GET", path)

    def post(self, path: str, body=None) -> Response:
        return self.request("POST", path, {} if body is None else body)


class GetRouteTests(HttpServerCase):
    def test_server_is_bound_to_loopback_only(self):
        self.assertEqual(srv.HOST, "127.0.0.1")
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_status_and_scenario_catalog_routes(self):
        called: list[str] = []

        def fake_status(handler):
            called.append(handler.path)
            handler._json({"connected": True})

        with patch.object(srv.Handler, "_status", fake_status):
            response = self.get("/api/status")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"connected": True})
        self.assertEqual(called, ["/api/status"])
        with patch.object(context, "_scenarios_json", return_value=[{"id": "demo"}]) as payload:
            response = self.get("/api/scenarios")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"scenarios": [{"id": "demo"}]})
        payload.assert_called_once_with()

    def test_version_contract_and_update_status_route(self):
        with patch.object(srv.runtime_paths, "is_frozen", return_value=True), \
             patch.object(srv.app_version, "VERSION", "9.9.9"), \
             patch.object(http_reads, "_START_VERSION", "9.9.8"), \
             patch.object(srv.updater, "install_root", return_value=Path("D:/phone")):
            response = self.get("/api/version")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {
            "version": "9.9.9",
            "runtime_version": "9.9.8",
            "frozen": True,
            "install_root": str(Path("D:/phone")),
        })
        self.assertEqual(response.headers["content-type"], "application/json; charset=utf-8")
        self.assertEqual(response.headers["cache-control"], "no-store, must-revalidate")
        with patch.object(srv.updater, "snapshot", return_value={"state": "idle"}) as snapshot:
            response = self.get("/api/update/status")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"state": "idle"})
        snapshot.assert_called_once_with()

    def test_update_check_passes_source_query_and_defaults_to_github(self):
        with patch.object(srv.github_update, "check", return_value={"latest": "2.0"}) as check:
            response = self.get("/api/update/check?source=%20gitee%20")
            self.assertEqual(response.status, 200)
            self.assertEqual(response.json(), {"latest": "2.0"})
            check.assert_called_once_with("gitee")
            check.reset_mock()
            response = self.get("/api/update/check")
            self.assertEqual(response.status, 200)
            check.assert_called_once_with("github")

    def test_health_reports_running_scenario_and_uptime(self):
        idle = SimpleNamespace(run={"running": False, "scenario": "old"})
        active = SimpleNamespace(run={"running": True, "scenario": "demo"})
        with patch.object(http_reads, "_START_TIME", 100.0), \
             patch.object(srv.time, "time", return_value=112.5), \
             patch.object(context, "_all_sessions", return_value=[idle, active]), \
             patch.object(context, "_running_serials", return_value=["S1"]) as running:
            response = self.get("/api/health")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {
            "ok": True, "uptime": 12.5, "scenario": "demo", "running": ["S1"],
        })
        running.assert_called_once_with()

    def test_history_and_card_collection_wrappers(self):
        with patch.object(srv.run_history, "list_records", return_value=[{"id": 1}]) as records:
            response = self.get("/api/run-history")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"records": [{"id": 1}]})
        records.assert_called_once_with()
        with patch.object(srv.card_gallery, "list_all", return_value={"demo": "a.png"}), \
             patch.object(srv.card_gallery, "list_by_serial", return_value={"S1": {}}):
            response = self.get("/api/cards")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"cards": {"demo": "a.png"}, "bySerial": {"S1": {}}})

    def test_events_are_filtered_by_serial_and_done_payload_is_removed(self):
        s1 = FakeSession("S1", events=[
            {"id": 1, "t": "log"},
            {"id": 2, "t": "log"},
            {"id": 3, "t": "done", "result": {"large": True}},
        ], run={"running": True, "scenario": "demo", "result": {"large": True}})
        s2 = FakeSession("S2", events=[{"id": 4, "t": "log"}])
        ghost = FakeSession("")
        sessions = {"S1": s1, "S2": s2}
        with patch.object(context, "_session", side_effect=lambda serial: sessions[serial]), \
             patch.object(context, "_all_sessions", return_value=[s1, s2, ghost]), \
             patch.object(context, "_peek_session", side_effect=lambda serial: sessions.get(serial)), \
             patch.object(context, "_selected", "S2"):
            response = self.get("/api/events?after=1&serial=%20S1%20")
        self.assertEqual(response.status, 200)
        data = response.json()
        self.assertEqual(data["events"], [{"id": 2, "t": "log"}, {"id": 3, "t": "done"}])
        self.assertEqual(data["run"]["scenario"], "demo")
        self.assertEqual(set(data["runs"]), {"S1", "S2"})
        self.assertEqual(data["runs"]["S1"], {"serial": "S1", "running": True, "scenario": "demo"})

    def test_events_without_serial_use_selected_session_and_invalid_after_starts_at_zero(self):
        s1 = FakeSession("S1", events=[{"id": 0, "t": "skipped"}, {"id": 1, "t": "kept"}])
        s2 = FakeSession("S2", events=[{"id": 5, "t": "selected"}],
                         run={"running": False, "scenario": "selected", "result": None})
        sessions = {"S1": s1, "S2": s2}
        with patch.object(context, "_all_sessions", return_value=[s1, s2]), \
             patch.object(context, "_peek_session", side_effect=lambda serial: sessions.get(serial)), \
             patch.object(context, "_selected", "S2"):
            response = self.get("/api/events?after=not-a-number")
        self.assertEqual(response.status, 200)
        data = response.json()
        self.assertEqual(data["events"], [{"id": 1, "t": "kept"}, {"id": 5, "t": "selected"}])
        self.assertEqual(data["run"]["scenario"], "selected")

    def test_screenshot_returns_png_and_retries_once_after_transient_failure(self):
        dev = Mock()
        dev.screenshot_png.side_effect = [RuntimeError("transient"), b"PNGDATA"]
        with patch.object(context, "_resolve_serial", return_value="S1"), \
             patch.object(context, "get_device", return_value=dev) as get_device, \
             patch.object(srv.time, "sleep") as sleep:
            response = self.get("/api/screenshot?serial=%20S1%20")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, b"PNGDATA")
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["cache-control"], "no-store, must-revalidate")
        self.assertEqual(get_device.call_args_list, [call("S1"), call("S1")])
        sleep.assert_called_once_with(0.4)
        self.assertEqual(dev.screenshot_png.call_count, 2)

    def test_screenshot_reports_last_error_after_two_failures(self):
        dev = Mock()
        dev.screenshot_png.side_effect = [RuntimeError("first"), RuntimeError("last")]
        with patch.object(context, "_resolve_serial", return_value=""), \
             patch.object(context, "get_device", return_value=dev), \
             patch.object(srv.time, "sleep") as sleep:
            response = self.get("/api/screenshot")
        self.assertEqual(response.status, 500)
        self.assertEqual(response.json(), {"error": "last"})
        sleep.assert_called_once_with(0.4)
        self.assertEqual(dev.screenshot_png.call_count, 2)

    def test_get_exception_is_encoded_as_json_500(self):
        with patch.object(srv.github_update, "check", side_effect=RuntimeError("boom")), \
             patch.object(srv.app_log, "exception") as logged, \
             patch.object(srv.traceback, "print_exc"):
            response = self.get("/api/update/check")
        self.assertEqual(response.status, 500)
        self.assertEqual(response.json(), {"error": "RuntimeError: boom"})
        logged.assert_called_once_with("GET /api/update/check")


class StaticAndCardImageTests(HttpServerCase):
    def setUp(self):
        super().setUp()
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.web = Path(self.tempdir.name)
        (self.web / "assets").mkdir()
        (self.web / "cards").mkdir()
        (self.web / "index.html").write_bytes(b"<h1>index</h1>")
        (self.web / "assets" / "app.js").write_bytes(b"console.log(1)")
        (self.web / "cards" / "plain.png").write_bytes(b"plain-png")
        (self.web / "cards" / "sample.png").write_bytes(b"sample-png")
        self.secret = self.web.parent / "outside-secret.txt"
        self.secret.write_bytes(b"do-not-leak")
        self.addCleanup(lambda: self.secret.unlink(missing_ok=True))
        web_patch = patch.object(http_reads, "WEB", self.web)
        web_patch.start()
        self.addCleanup(web_patch.stop)

    def test_index_js_and_card_static_assets(self):
        for path, body, mime in [
            ("/", b"<h1>index</h1>", "text/html; charset=utf-8"),
            ("/index.html", b"<h1>index</h1>", "text/html; charset=utf-8"),
            ("/assets/app.js", b"console.log(1)", "text/javascript; charset=utf-8"),
            ("/cards/plain.png", b"plain-png", "image/png"),
        ]:
            with self.subTest(path=path):
                response = self.get(path)
                self.assertEqual(response.status, 200)
                self.assertEqual(response.body, body)
                self.assertEqual(response.headers["content-type"], mime)
                self.assertEqual(response.headers["cache-control"], "no-store, must-revalidate")

    def test_static_thumbnail_uses_immutable_webp_and_falls_back_to_original(self):
        with patch.object(srv.card_thumbs, "thumb", return_value=(b"webp-bytes", "etag")) as thumb:
            response = self.get("/cards/sample.png?w=64")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, b"webp-bytes")
        self.assertEqual(response.headers["content-type"], "image/webp")
        self.assertEqual(response.headers["cache-control"], "public, max-age=31536000, immutable")
        thumb.assert_called_once_with(self.web / "cards" / "sample.png", 64)
        with patch.object(srv.card_thumbs, "thumb", return_value=None) as thumb:
            response = self.get("/cards/plain.png?w=64")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, b"plain-png")
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["cache-control"], "no-store, must-revalidate")
        thumb.assert_called_once_with(self.web / "cards" / "plain.png", 64)

    def test_unknown_missing_and_traversal_paths_do_not_leak_files(self):
        response = self.get("/missing.png")
        self.assertEqual(response.status, 404)
        self.assertEqual(response.json(), {"error": "not found"})
        response = self.get("/../outside-secret.txt")
        self.assertEqual(response.status, 404)
        self.assertNotIn(b"do-not-leak", response.body)

    def test_card_thumbnail_clamps_width_and_caches_result(self):
        with patch.object(srv.card_gallery, "find_png", return_value=Path("C:/fake/shot.png")) as find_png, \
             patch.object(srv.card_thumbs, "thumb", return_value=(b"thumb-webp", "etag")) as thumb:
            response = self.get("/api/cards/demo.png?serial=%20S1%20&w=5000&ts=999")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, b"thumb-webp")
        self.assertEqual(response.headers["content-type"], "image/webp")
        self.assertEqual(response.headers["cache-control"], "public, max-age=31536000, immutable")
        find_png.assert_called_once_with("demo", serial="S1")
        thumb.assert_called_once_with(Path("C:/fake/shot.png"), 512)

    def test_card_non_numeric_width_uses_default_width(self):
        with patch.object(srv.card_gallery, "find_png", return_value=Path("C:/fake/shot.png")), \
             patch.object(srv.card_thumbs, "thumb", return_value=(b"thumb-webp", "etag")) as thumb:
            response = self.get("/api/cards/demo.png?w=oops")
        self.assertEqual(response.status, 200)
        thumb.assert_called_once_with(Path("C:/fake/shot.png"), 96)

    def test_card_raw_png_is_not_cached(self):
        with patch.object(srv.card_gallery, "read_png", return_value=b"PNGDATA") as read_png:
            response = self.get("/api/cards/demo?serial=S1&ts=123")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, b"PNGDATA")
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["cache-control"], "no-store, must-revalidate")
        read_png.assert_called_once_with("demo", serial="S1")

    def test_missing_card_and_bad_id_errors(self):
        with patch.object(srv.card_gallery, "find_png", return_value=None), \
             patch.object(srv.card_thumbs, "thumb", return_value=None), \
             patch.object(srv.card_gallery, "read_png", return_value=None):
            response = self.get("/api/cards/missing.png?w=96")
        self.assertEqual(response.status, 404)
        self.assertEqual(response.json(), {"error": "not found"})
        response = self.get("/api/cards/bad...png")
        self.assertEqual(response.status, 400)
        self.assertEqual(response.json(), {"error": "bad id"})
        response = self.get("/api/cards/")
        self.assertEqual(response.status, 400)
        self.assertEqual(response.json(), {"error": "bad id"})


class DiagnosticsRouteTests(HttpServerCase):
    def _save_bundle(self, tmp: str) -> tuple[str, bytes]:
        raw_serial = "HTTP-DIAG-SERIAL-ABC123456"
        run = {"serial": raw_serial, "scenario": "greeting", "running": False,
               "started_at": 1700000000.0, "finished_at": 1700000003.0,
               "result": {"ok": True}, "error": None}
        events = [{"id": 1, "t": "log", "serial": raw_serial,
                   "msg": "diagnostic marker token=tok_http_secret_123"},
                  {"id": 2, "t": "done", "serial": raw_serial, "ok": True}]
        with patch.dict(os.environ, {"PHONE_REMOTE_STATE": tmp}):
            path = diagnostics.save_run_bundle(
                run, scenario={"id": "greeting", "title": "早安", "group": "重要日"},
                params={"wait_sec": 5, "token": "tok_param_secret_456"}, events=events,
                serial=raw_serial, app_version="1.7.12", created_at=1700000100.0,
            )
        self.assertIsNotNone(path)
        self.assertEqual(path.parent, Path(tmp) / "diagnostics")
        return path.stem, path.read_bytes()

    def test_bundle_download_returns_exact_zip_bytes_and_attachment_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle_id, raw = self._save_bundle(tmp)
            with patch.dict(os.environ, {"PHONE_REMOTE_STATE": tmp}):
                # Query strings do not affect lookup; only the validated id picks the bundle.
                response = self.get(f"/api/diagnostics/{bundle_id}.zip?download=1")
                missing = self.get("/api/diagnostics/" + "0" * 16 + ".zip")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.body, raw)
        self.assertEqual(response.headers["content-type"], "application/zip")
        self.assertEqual(response.headers["cache-control"], "no-store, must-revalidate")
        self.assertEqual(response.headers["content-disposition"],
                         f'attachment; filename="phone-remote-diag-{bundle_id}.zip"')
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(int(response.headers["content-length"]), len(raw))
        with zipfile.ZipFile(io.BytesIO(response.body)) as zf:
            self.assertIsNone(zf.testzip())
            self.assertEqual(zf.namelist(), ["manifest.json", "run.json", "events.jsonl", "README.txt"])
            manifest = json.loads(zf.read("manifest.json"))
            run_body = zf.read("run.json")
            event_body = zf.read("events.jsonl")
            readme_body = zf.read("README.txt")
        self.assertEqual(manifest["id"], bundle_id)
        self.assertEqual(manifest["outcome"], {"status": "completed", "ok": True})
        hashes = {item["name"]: (item["bytes"], item["sha256"]) for item in manifest["files"]}
        self.assertEqual(manifest["kind"], "phone-remote-run-diagnostics")
        self.assertEqual(set(hashes), {"run.json", "events.jsonl", "README.txt"})
        for name, body in (("run.json", run_body), ("events.jsonl", event_body), ("README.txt", readme_body)):
            self.assertEqual(hashes[name], (len(body), hashlib.sha256(body).hexdigest()))
        for forbidden in (b"HTTP-DIAG-SERIAL-ABC123456", b"tok_http_secret_123", b"tok_param_secret_456"):
            self.assertNotIn(forbidden, raw)
        # The missing-id request in the same temp state must stay a JSON 404.
        self.assertEqual(missing.status, 404)
        self.assertEqual(missing.json(), {"error": "诊断包不存在"})

    def test_invalid_or_missing_bundle_names_return_json_404_without_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle_id, raw = self._save_bundle(tmp)
            invalid_suffixes = ["", "/extra", ".png", ".ZIP", ".zip.tmp"]
            paths = [f"/api/diagnostics/{bundle_id}{suffix}" for suffix in invalid_suffixes]
            paths += [
                "/api/diagnostics/",
                f"/api/diagnostics/{bundle_id.upper()}.zip",
                f"/api/diagnostics/{bundle_id[:-1]}.zip",
                f"/api/diagnostics/{bundle_id}.zip.bak",
                f"/api/diagnostics/../{bundle_id}.zip",
                f"/api/diagnostics/%2e%2e/{bundle_id}.zip",
                f"/api/diagnostics/..%5C{bundle_id}.zip",
                "/api/diagnostics/" + "a" * 16 + ".zip",
            ]
            with patch.dict(os.environ, {"PHONE_REMOTE_STATE": tmp}):
                for path in paths:
                    with self.subTest(path=path):
                        response = self.get(path)
                        self.assertEqual(response.status, 404)
                        self.assertEqual(response.json(), {"error": "诊断包不存在"})
                        self.assertEqual(response.headers["content-type"], "application/json; charset=utf-8")
                        self.assertEqual(response.headers["cache-control"], "no-store, must-revalidate")
                        self.assertNotIn("content-disposition", response.headers)
                        self.assertNotEqual(response.body, raw)
                        self.assertFalse(response.body.startswith(b"PK\x03\x04"))
        # A valid-shaped id with no file in state is also 404, never a static fallthrough.
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"PHONE_REMOTE_STATE": tmp}):
            response = self.get("/api/diagnostics/0123456789abcdef.zip")
            self.assertEqual(response.status, 404)
            self.assertEqual(response.json(), {"error": "诊断包不存在"})


class PostRouteTests(HttpServerCase):
    def test_run_history_merge_success_value_error_and_global_guard(self):
        with patch.object(srv.run_history, "merge", return_value=[{"id": 1}]) as merge:
            response = self.post("/api/run-history", {"records": [{"id": 1}]})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"records": [{"id": 1}]})
        merge.assert_called_once_with([{"id": 1}])
        with patch.object(srv.run_history, "merge", side_effect=ValueError("bad records")):
            response = self.post("/api/run-history", {"records": "invalid"})
        self.assertEqual(response.status, 400)
        self.assertEqual(response.json(), {"error": "bad records"})
        with patch.object(srv.run_history, "merge", side_effect=RuntimeError("boom")) as merge, \
             patch.object(srv.app_log, "exception") as logged, \
             patch.object(srv.traceback, "print_exc"):
            response = self.post("/api/run-history", {"records": []})
        self.assertEqual(response.status, 500)
        self.assertEqual(response.json(), {"error": "RuntimeError: boom"})
        logged.assert_called_once_with("POST /api/run-history")
        self.assertEqual(merge.call_count, 1)

    def test_post_invalid_json_is_treated_as_empty_object(self):
        with patch.object(srv.run_history, "merge", return_value=[]) as merge:
            response = self.post("/api/run-history", b"{not-json")
        self.assertEqual(response.status, 200)
        merge.assert_called_once_with(None)

    def test_unknown_post_route_returns_json_404(self):
        response = self.post("/api/no-such-route", {})
        self.assertEqual(response.status, 404)
        self.assertEqual(response.json(), {"error": "not found"})

    def test_pause_resume_stop_mutate_session_and_emit_event(self):
        cases = [
            ("pause", False, True, False),
            ("resume", True, False, False),
            ("stop", True, False, True),
        ]
        for action, initial_paused, paused, stop in cases:
            with self.subTest(action=action):
                session = FakeSession("S1", run={"running": True, "scenario": "demo"})
                session.ctrl["paused"] = initial_paused
                with patch.object(context, "_resolve_serial", side_effect=lambda value: value) as resolve, \
                     patch.object(context, "_session", return_value=session) as get_session:
                    response = self.post(f"/api/scenario/{action}?serial=S2",
                                         {"serial": " S1 "})
                self.assertEqual(response.status, 200)
                self.assertEqual(response.json(), {"ok": True, "paused": paused, "serial": "S1"})
                self.assertEqual(session.ctrl["paused"], paused)
                self.assertEqual(session.ctrl["stop"], stop)
                session.emit.assert_called_once_with({"t": action, "no": 0})
                resolve.assert_called_once_with("S1")
                get_session.assert_called_once_with("S1")

    def test_control_actions_reject_idle_session_without_emitting(self):
        for action in ("pause", "resume", "stop"):
            with self.subTest(action=action):
                session = FakeSession("S1")
                with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
                     patch.object(context, "_session", return_value=session):
                    response = self.post(f"/api/scenario/{action}", {"serial": "S1"})
                self.assertEqual(response.status, 400)
                self.assertEqual(response.json(), {"error": "当前没有运行中的任务"})
                session.emit.assert_not_called()

    def test_confirm_and_ask_answers_update_state_and_wake_events(self):
        for action, state_name, event_name in [
            ("confirm", "confirm_state", "confirm_evt"),
            ("ask", "ask_state", "ask_evt"),
        ]:
            with self.subTest(action=action):
                session = FakeSession("S1")
                getattr(session, state_name)["pending"] = True
                with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
                     patch.object(context, "_session", return_value=session):
                    response = self.post(f"/api/scenario/{action}", {"serial": "S1", "ok": 0})
                self.assertEqual(response.status, 200)
                self.assertEqual(response.json(), {"ok": True, "serial": "S1"})
                self.assertIs(getattr(session, state_name)["ok"], False)
                self.assertTrue(getattr(session, event_name).is_set())

    def test_confirm_and_ask_validate_missing_ok_and_no_pending_prompt(self):
        for action, state_name in [("confirm", "confirm_state"), ("ask", "ask_state")]:
            with self.subTest(action=action):
                session = FakeSession("S1")
                with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
                     patch.object(context, "_session", return_value=session):
                    response = self.post(f"/api/scenario/{action}", {"serial": "S1"})
                    self.assertEqual(response.status, 400)
                    self.assertIn("缺少 ok 字段", response.json()["error"])
                    response = self.post(f"/api/scenario/{action}", {"serial": "S1", "ok": True})
                    self.assertEqual(response.status, 400)
                    self.assertIn("当前没有等待中的", response.json()["error"])
                self.assertFalse((getattr(session, state_name)["pending"]))

    def test_confirm_without_serial_targets_pending_session(self):
        session = FakeSession("S2")
        session.confirm_state["pending"] = True
        with patch.object(context, "_serial_pending", return_value="S2") as pending, \
             patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
             patch.object(context, "_session", return_value=session):
            response = self.post("/api/scenario/confirm", {"ok": False})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"ok": True, "serial": "S2"})
        pending.assert_called_once_with("confirm")
        self.assertIs(session.confirm_state["ok"], False)
        self.assertTrue(session.confirm_evt.is_set())

    def test_set_device_accepts_available_rejects_conflict_and_unknown(self):
        devices = ([("S1", "device"), ("S2", "device")], {"BAD": ["sn"]})
        original_selected = context._selected
        with patch.object(context, "_adb_devs", return_value=[]), \
             patch.object(context, "_split_devices", return_value=devices), \
             patch.object(context, "_sn_warning", return_value="conflict warning"), \
             patch.object(context, "_err_name", side_effect=lambda value: value or "unspecified"), \
             patch.object(context, "_selected", "OLD") as selected:
            response = self.post("/api/device", {"serial": " S1 "})
            self.assertEqual(response.status, 200)
            self.assertEqual(response.json(), {"selected": "S1", "devices": ["S1", "S2"]})
            self.assertEqual(context._selected, "S1")
            response = self.post("/api/device", {"serial": "BAD"})
            self.assertEqual(response.status, 409)
            self.assertEqual(response.json(), {"error": "conflict warning"})
            self.assertEqual(context._selected, "S1")
            response = self.post("/api/device", {"serial": "S9"})
            self.assertEqual(response.status, 400)
            self.assertIn("S9 不在可用列表中", response.json()["error"])
            self.assertIn("S1、S2", response.json()["error"])
        self.assertEqual(context._selected, original_selected)

    def test_restore_time_and_locale_success_paths(self):
        session = FakeSession("S1")
        session.locale_stash = "en"
        device = object()
        with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
             patch.object(context, "_session", return_value=session), \
             patch.object(context, "get_device", return_value=device) as get_device, \
             patch.object(srv.fast_clock, "restore_auto_time", return_value={"auto_time": 1}) as restore_time:
            response = self.post("/api/device/restore-time", {"serial": "S1"})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"serial": "S1", "auto_time": 1})
        get_device.assert_called_once_with("S1")
        restore_time.assert_called_once_with(device)
        with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
             patch.object(context, "_session", return_value=session), \
             patch.object(context, "get_device", return_value=device), \
             patch.object(srv.locale_switch, "restore_locale", return_value={"target": "zh-CN"}) as restore_locale:
            response = self.post("/api/device/restore-locale", {"serial": "S1", "target": " zh-CN "})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"serial": "S1", "target": "zh-CN"})
        restore_locale.assert_called_once_with(device, "zh-CN")
        self.assertIsNone(session.locale_stash)

    def test_restore_endpoints_reject_running_and_wrap_failures(self):
        running = FakeSession("S1", run={"running": True, "scenario": "demo"})
        for endpoint in ("/api/device/restore-time", "/api/device/restore-locale"):
            with self.subTest(endpoint=endpoint):
                with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
                     patch.object(context, "_session", return_value=running), \
                     patch.object(context, "get_device") as get_device:
                    response = self.post(endpoint, {"serial": "S1"})
                self.assertEqual(response.status, 409)
                self.assertIn("场景运行中", response.json()["error"])
                get_device.assert_not_called()
        idle = FakeSession("S1")
        with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
             patch.object(context, "_session", return_value=idle), \
             patch.object(context, "get_device", side_effect=UiError("no device")):
            response = self.post("/api/device/restore-time", {"serial": "S1"})
        self.assertEqual(response.status, 400)
        self.assertEqual(response.json(), {"error": "no device"})
        with patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
             patch.object(context, "_session", return_value=idle), \
             patch.object(context, "get_device", return_value=object()), \
             patch.object(srv.locale_switch, "restore_locale", side_effect=RuntimeError("boom")):
            response = self.post("/api/device/restore-locale", {"serial": "S1"})
        self.assertEqual(response.status, 500)
        self.assertEqual(response.json(), {"error": "恢复失败：RuntimeError: boom"})

    def test_start_scenario_starts_background_run_without_serial_in_params(self):
        scenario = {"id": "demo"}
        session = FakeSession("S1", run={
            "running": False, "result": None, "error": None,
            "started_at": None, "finished_at": None, "scenario": "",
        })
        with patch.dict(srv.SCENARIOS_BY_ID, {"demo": scenario}, clear=False), \
             patch.object(context, "_resolve_serial", side_effect=lambda value: value or "S1"), \
             patch.object(context, "_split_devices", return_value=([("S1", "device")], set())), \
             patch.object(context, "_adb_devs", return_value=[]), \
             patch.object(context, "_session", return_value=session), \
             patch.object(srv.updater, "snapshot", return_value={"state": "idle"}), \
             patch.object(context, "_allowed_params", return_value={"wait_sec": 5}) as allowed, \
             patch.object(runner, "_run_scenario") as run:
            response = self.post("/api/scenario/demo", {"serial": " S1 ", "wait_sec": 5})
            self.assertEqual(response.status, 200)
            self.assertEqual(response.json(), {
                "started": True, "scenario": "demo", "params": {"wait_sec": 5}, "serial": "S1",
            })
            allowed.assert_called_once_with(scenario, {"wait_sec": 5})
            self.assertTrue(session.run["running"])
            self.assertIsNotNone(session.thread)
            session.thread.join(timeout=2)
            run.assert_called_once_with("S1", "demo", {"wait_sec": 5})

    def test_start_rejects_unknown_scenario_and_unsafe_state(self):
        response = self.post("/api/scenario/no_such", {})
        self.assertEqual(response.status, 404)
        self.assertEqual(response.json(), {"error": "未知场景 'no_such'"})
        scenario = {"id": "demo"}
        session = FakeSession("S1")
        with patch.dict(srv.SCENARIOS_BY_ID, {"demo": scenario}, clear=False), \
             patch.object(context, "_resolve_serial", return_value="S1"), \
             patch.object(context, "_split_devices", return_value=([("S1", "device")], set())), \
             patch.object(context, "_adb_devs", return_value=[]), \
             patch.object(context, "_session", return_value=session), \
             patch.object(srv.updater, "snapshot", return_value={"state": "applying"}):
            response = self.post("/api/scenario/demo", {})
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json(), {"error": "正在安装更新，请完成后再运行场景"})
        session.run["running"] = True
        with patch.dict(srv.SCENARIOS_BY_ID, {"demo": scenario}, clear=False), \
             patch.object(context, "_resolve_serial", return_value="S1"), \
             patch.object(context, "_split_devices", return_value=([("S1", "device")], set())), \
             patch.object(context, "_adb_devs", return_value=[]), \
             patch.object(context, "_session", return_value=session), \
             patch.object(srv.updater, "snapshot", return_value={"state": "idle"}):
            response = self.post("/api/scenario/demo", {})
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json(), {"error": "已有任务在运行"})

    def test_start_rejects_serial_conflict_before_touching_session(self):
        scenario = {"id": "demo"}
        with patch.dict(srv.SCENARIOS_BY_ID, {"demo": scenario}, clear=False), \
             patch.object(context, "_resolve_serial", return_value="S1"), \
             patch.object(context, "_split_devices", return_value=([], {"S1": ["sn"]})), \
             patch.object(context, "_adb_devs", return_value=[]), \
             patch.object(context, "_sn_warning", return_value="conflict warning"), \
             patch.object(context, "_session") as get_session:
            response = self.post("/api/scenario/demo", {})
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json(), {"error": "conflict warning"})
        get_session.assert_not_called()

    def test_start_bad_params_rolls_back_running_flag(self):
        scenario = {"id": "demo"}
        session = FakeSession("S1", run={
            "running": False, "result": None, "error": None,
            "started_at": None, "finished_at": None, "scenario": "",
        })
        with patch.dict(srv.SCENARIOS_BY_ID, {"demo": scenario}, clear=False), \
             patch.object(context, "_resolve_serial", return_value="S1"), \
             patch.object(context, "_split_devices", return_value=([("S1", "device")], set())), \
             patch.object(context, "_adb_devs", return_value=[]), \
             patch.object(context, "_session", return_value=session), \
             patch.object(srv.updater, "snapshot", return_value={"state": "idle"}), \
             patch.object(srv.time, "time", return_value=123.0), \
             patch.object(context, "_allowed_params", side_effect=UiError("bad param")), \
             patch.object(runner, "_run_scenario") as run:
            response = self.post("/api/scenario/demo", {})
        self.assertEqual(response.status, 400)
        self.assertEqual(response.json(), {"error": "bad param"})
        self.assertFalse(session.run["running"])
        self.assertEqual(session.run["error"], "bad param")
        self.assertEqual(session.run["finished_at"], 123.0)
        self.assertIsNone(session.thread)
        run.assert_not_called()

    def test_update_download_and_apply_reserve_and_start_background_thread(self):
        for endpoint, payload, source in [
            ("/api/update/download", {"source": " gitee "}, "gitee"),
            ("/api/update/apply", {}, "github"),
        ]:
            with self.subTest(endpoint=endpoint):
                thread_cls = Mock()
                with patch.object(srv.github_update, "reserve", return_value=None) as reserve, \
                     patch.object(srv.github_update, "download") as download, \
                     patch.object(http_writes, "threading", SimpleNamespace(Thread=thread_cls)):
                    response = self.post(endpoint, payload)
                self.assertEqual(response.status, 200)
                self.assertEqual(response.json(), {"ok": True, "started": True})
                reserve.assert_called_once_with(source)
                thread_cls.assert_called_once_with(
                    target=download, args=(source,), name="update-downloader", daemon=True,
                )
                thread_cls.return_value.start.assert_called_once_with()

    def test_update_download_rejection_does_not_start_thread(self):
        thread_cls = Mock()
        with patch.object(srv.github_update, "reserve", return_value="update already running"), \
             patch.object(http_writes, "threading", SimpleNamespace(Thread=thread_cls)):
            response = self.post("/api/update/download", {"source": "github"})
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json(), {"error": "update already running"})
        thread_cls.assert_not_called()

    def test_update_prepare_requires_downloaded_state_then_marks_applying(self):
        thread_cls = Mock()
        with patch.object(srv.updater, "snapshot", return_value={"state": "idle"}), \
             patch.object(srv.updater, "_set") as set_state, \
             patch.object(http_writes, "threading", SimpleNamespace(Thread=thread_cls)):
            response = self.post("/api/update/prepare", {})
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json(), {"error": "请先下载更新"})
        set_state.assert_not_called()
        thread_cls.assert_not_called()
        with patch.object(srv.updater, "snapshot", return_value={"state": "downloaded"}), \
             patch.object(srv.updater, "_set") as set_state, \
             patch.object(srv.github_update, "prepare_install") as prepare, \
             patch.object(http_writes, "threading", SimpleNamespace(Thread=thread_cls)):
            response = self.post("/api/update/prepare", {})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"ok": True, "started": True})
        set_state.assert_called_once_with(state="applying", detail="正在校验安装包…")
        thread_cls.assert_called_once_with(
            target=prepare, name="github-preparer", daemon=True,
        )
        thread_cls.return_value.start.assert_called_once_with()

    def test_update_restart_guards_running_scenario_and_rejection(self):
        active = FakeSession("S1", run={"running": True, "scenario": "demo"})
        with patch.object(context, "_all_sessions", return_value=[active]), \
             patch.object(srv.github_update, "restart") as restart:
            response = self.post("/api/update/restart", {})
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json(), {"error": "有场景正在运行，请结束后再重启"})
        restart.assert_not_called()
        idle = FakeSession("S1")
        with patch.object(context, "_all_sessions", return_value=[idle]), \
             patch.object(srv.github_update, "restart", return_value="cannot restart") as restart:
            response = self.post("/api/update/restart", {})
        self.assertEqual(response.status, 409)
        self.assertEqual(response.json(), {"error": "cannot restart"})
        restart.assert_called_once_with()
        with patch.object(context, "_all_sessions", return_value=[idle]), \
             patch.object(srv.github_update, "restart", return_value=None):
            response = self.post("/api/update/restart", {})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"ok": True, "started": True})

    def test_scrcpy_missing_device_launch_and_launch_failure(self):
        with patch.object(context, "_find_scrcpy", return_value=None):
            response = self.post("/api/scrcpy", {})
        self.assertEqual(response.status, 404)
        self.assertIn("未找到 scrcpy.exe", response.json()["error"])
        exe = "C:/tools/scrcpy.exe"
        with patch.object(context, "_find_scrcpy", return_value=exe), \
             patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
             patch.object(context, "get_device", return_value=SimpleNamespace(serial="S1")), \
             patch.object(srv.subprocess, "Popen", return_value=Mock()) as popen:
            response = self.post("/api/scrcpy", {"serial": "S1"})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.json(), {"launched": exe})
        popen.assert_called_once_with(
            [exe, "-s", "S1"], creationflags=srv.subprocess.CREATE_NEW_CONSOLE,
        )
        with patch.object(context, "_find_scrcpy", return_value=exe), \
             patch.object(context, "_resolve_serial", side_effect=lambda value: value), \
             patch.object(context, "get_device", return_value=SimpleNamespace(serial="S1")), \
             patch.object(srv.subprocess, "Popen", side_effect=OSError("cannot launch")):
            response = self.post("/api/scrcpy", {"serial": "S1"})
        self.assertEqual(response.status, 500)
        self.assertEqual(response.json(), {"error": "cannot launch"})


if __name__ == "__main__":
    unittest.main()
