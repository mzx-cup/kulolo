import datetime as dt
import json
import struct
import unittest
from app.domain.flight_state import decode_trips, checkin_blocker


def vi(n):
    out = bytearray()
    while n > 127:
        out.append((n & 127) | 128); n >>= 7
    out.append(n)
    return bytes(out)


def entry(rows):
    raw = json.dumps(rows).encode()
    value = vi(len(raw)) + raw
    return vi(12) + b"flight_trips" + vi(len(value)) + value


class FlightStateTest(unittest.TestCase):
    def test_last_active_value_wins_and_unused_tail_is_ignored(self):
        data = b"\x00" + entry([{"createdAt": 20}]) + entry([{"createdAt": 10}])
        blob = struct.pack("<I", len(data)) + data + entry([{"createdAt": 999}])
        self.assertEqual(decode_trips(blob), [{"createdAt": 10}])

    def test_later_sms_does_not_replace_first_created_time(self):
        first = dt.datetime(2026, 11, 26, 12, 32, 50, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        record = dict(createdAt=int(first.timestamp()*1000), updatedAt=1, infoT6Clicked=False)
        reason = checkin_blocker(record, dt.datetime(2026, 11, 26, 18, 15), 6)
        self.assertIn("12:32:50", reason)
        self.assertIn("12:15", reason)
        self.assertEqual(checkin_blocker(record, dt.datetime(2026, 11, 26, 19, 15), 6), "")

    def test_clicked_and_closed_are_not_reset(self):
        for record in (dict(closed=True), dict(infoT6Clicked=True)):
            self.assertTrue(checkin_blocker(record, dt.datetime(2026, 11, 26, 18, 15), 6))

