# -*- coding: utf-8 -*-
"""Local stand-in for m1.apifoxmock.com, used by the patched WeatherPro test build.

Everything is reverse-proxied to the real Apifox mock, except the hourly and
realtime payloads, whose wcode/wdesc are rewritten from tools/_mock_state.json
so one run can render any of the 18 unusual-weather cards.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "https://m1.apifoxmock.com"
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "_mock_state.json")
# Path segments the patched APK prepends to the upstream URL.  The dex string
# table is sorted, so the replacement baseUrl had to keep the exact byte length
# of the string it replaced (40 bytes) and end in '/'.
MARKERS = ("/aaaaaaaaaaaaaaaa", "/abc")


def load_state() -> dict:
    try:
        with open(STATE, "r", encoding="utf8") as fh:
            return json.load(fh)
    except Exception:
        return {"code": 33, "name": "小雪"}


def _offset(state: dict) -> float:
    """Seconds to add to the host clock so mock timestamps follow the phone.

    The handset's clock is the one the App renders against, and the collector
    shifts it to daytime when the day-theme cards are being captured.  Without
    this the hourly strip (and the card's day/night skin) would disagree with
    the phone's own clock.
    """
    try:
        return float(state.get("offset") or 0)
    except (TypeError, ValueError):
        return 0.0


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%dT%H:%M")


def rewrite_hours(payload: dict, code: str, name: str, clock: float | None = None) -> dict:
    data = payload.get("data") or {}
    hours = data.get("hour") or []
    if not hours:
        return payload
    now = time.time() if clock is None else clock
    # WeatherPro seeds "current hour" from /realtime's timeZ and takes hours[0]
    # as "next hour".  Both stamps therefore have to be live: the mock's stock
    # realtime timeZ is frozen at 18:18, which made every run read as already
    # past and skip the tip with reason=same_as_current.
    base = now + 600
    for i, hour in enumerate(hours):
        if i < 2:
            hour["wcode"] = code
            hour["wdesc"] = name
        hour["time"] = _iso(base + i * 1800)
        hour["timeZ"] = hour["time"]
    sys.stderr.write("hours -> %s now=%s first=%s\n" % (
        [(h["wcode"], h["wdesc"], h["timeZ"]) for h in hours[:2]],
        _iso(now), hours[0]["timeZ"]))
    sys.stderr.flush()
    return payload


def rewrite_realtime(payload: dict, code: str, name: str) -> dict:
    data = payload.get("data")
    targets = []
    if isinstance(data, dict):
        targets.append(data)
        # the mock nests the reading under data.realtime
        for key in ("realtime", "realTime"):
            inner = data.get(key)
            if isinstance(inner, dict):
                targets.append(inner)
    for item in targets:
        if "wcode" in item or "wdesc" in item:
            item["wcode"] = code
            item["wdesc"] = name
    return payload


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))
        sys.stderr.flush()

    def _upstream(self, body: bytes | None) -> tuple[int, bytes, str]:
        # The patched APK's baseUrl is <MARKER>/ ; strip that marker segment so
        # the remainder matches the real Apifox mock layout.
        path = self.path
        for marker in MARKERS:
            if path.startswith(marker):
                path = path[len(marker):] or "/"
                break
        url = UPSTREAM + path
        headers = {"Accept": "application/json", "User-Agent": "WeatherPro/17.0.0.035"}
        req = urllib.request.Request(url, data=body, headers=headers,
                                     method=self.command)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return resp.status, resp.read(), resp.headers.get("Content-Type", "application/json")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read(), exc.headers.get("Content-Type", "application/json")
        except Exception as exc:  # noqa: BLE001
            sys.stderr.write("upstream error %s: %s\n" % (url, exc))
            return 502, b'{"code":"502","msg":"upstream error"}', "application/json"

    def _serve(self, body: bytes | None) -> None:
        status, raw, ctype = self._upstream(body)
        state = load_state()
        code, name = str(state.get("code", 33)), state.get("name", "小雪")
        path = self.path.split("?")[0]
        for marker in MARKERS:
            if path.startswith(marker):
                path = path[len(marker):] or "/"
                break
        path = path or "/"
        try:
            doc = json.loads(raw.decode("utf8"))
        except Exception:
            doc = None
        if isinstance(doc, dict):
            clock = time.time() + _offset(state)
            if path.endswith("/weather/hours"):
                doc = rewrite_hours(doc, code, name, clock)
                raw = json.dumps(doc, ensure_ascii=False).encode("utf8")
            elif path.endswith("/v2/realtime") or path.endswith("/weather/realtime"):
                # Keep wcode/wdesc from the mock (晴) so next-hour differs, but
                # move the observation stamp to "now" so addCurrentInfoToHours
                # does not seed the hourly list with a stale hour.
                realtime = (doc.get("data") or {}).get("realtime")
                if isinstance(realtime, dict):
                    realtime["timeZ"] = _iso(clock)
                    raw = json.dumps(doc, ensure_ascii=False).encode("utf8")
                    sys.stderr.write("realtime timeZ -> %s\n" % realtime["timeZ"])
                    sys.stderr.flush()
            # Deliberately DO NOT rewrite /realtime.  WeatherPro only raises the
            # unusual-weather tip when the next hour differs from the current
            # reading:
            #   WeatherPro_ExtCityModel: nextHourAbnormal skip
            #     reason=same_as_current currentWcode=36 hour0={...} next={...}
            # With the stock Apifox mock realtime is 晴/wcode=1, so every one of
            # the 18 codes differs from "now" and the tip fires.  Rewriting
            # realtime to the same code silently suppresses the card.
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        self._serve(None)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        self._serve(self.rfile.read(length) if length else b"")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8899)
    parser.add_argument("--tls", action="store_true",
                        help="serve HTTPS with the self-signed 127.0.0.1 cert")
    args = parser.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    scheme = "http"
    if args.tls:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(os.path.join(HERE, "_mock_tls_cert.pem"),
                            os.path.join(HERE, "_mock_tls_key.pem"))
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        scheme = "https"
    print("mock server on %s://127.0.0.1:%d/" % (scheme, args.port), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
