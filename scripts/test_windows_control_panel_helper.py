#!/usr/bin/env python3
"""Unit tests for the Windows VM Control Center helper module."""
import io
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows-control-panel"))
import helper


class HelperTests(unittest.TestCase):
    def test_safe_filename(self):
        self.assertEqual(helper.safe_filename("my file (1).zip"), "my file (1).zip")
        for value in ("../secret", "bad/name", "bad\\name", "", ".", "x" * 101, "name;rm"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                helper.safe_filename(value)

    def test_content_length_bounds(self):
        self.assertEqual(helper.content_length({"Content-Length": "5"}, 10), 5)
        self.assertEqual(helper.content_length({"Content-Length": "0"}, 10, allow_empty=True), 0)
        for headers in ({}, {"Content-Length": "-1"}, {"Content-Length": "11"}, {"Content-Length": "oops"}):
            with self.subTest(headers=headers), self.assertRaises(ValueError):
                helper.content_length(headers, 10)

    def test_json_requires_object_and_is_bounded(self):
        self.assertEqual(helper.read_json(io.BytesIO(b'{"ok":true}'), 11), {"ok": True})
        with self.assertRaises(ValueError):
            helper.read_json(io.BytesIO(b"[1]"), 3)
        with self.assertRaises(ValueError):
            helper.read_json(io.BytesIO(b'{"ok":true}'), 100, 10)

    def test_event_history_is_bounded(self):
        events = []
        for number in range(150):
            helper.record_event(events, {"number": number})
        self.assertEqual(len(events), 100)
        self.assertEqual(helper.event_snapshot(events)[0]["number"], 50)

    def test_guest_telemetry_validation_and_schema_normalization(self):
        payload = {
            "cpu_percent": 21.5, "ram_total": 1000, "ram_free": 400,
            "uptime_seconds": 120, "computer": "WIN10",
            "disks": [{"device": "C:", "size": 5000, "free": 2000}],
        }
        clean = helper.validate_guest_payload(payload)
        self.assertEqual(clean["disks"][0], {"name": "C:", "total_bytes": 5000, "free_bytes": 2000})
        for bad in (
            {**payload, "cpu_percent": 101},
            {**payload, "ram_free": 1001},
            {**payload, "ram_total": True},
            {**payload, "disks": [{"device": "C:", "size": 2, "free": 3}]},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                helper.validate_guest_payload(bad)

    def test_guest_state_freshness(self):
        state = {"updated": 0, "data": {}}
        helper.set_guest_state({"cpu_percent": 1}, state, 100)
        # Freeze the clock so this test checks freshness, not the real Unix time.
        with patch.object(helper.time, "time", return_value=105):
            data, age = helper.guest_snapshot(state, freshness_seconds=10)
            self.assertEqual(data, {"cpu_percent": 1})
            self.assertEqual(age, 5)

        with patch.object(helper.time, "time", return_value=120):
            data, age = helper.guest_snapshot(state, freshness_seconds=10)
            self.assertIsNone(data)
            self.assertEqual(age, 20)

    def test_human_bytes(self):
        self.assertEqual(helper.human_bytes(1024), "1.0 KiB")
        self.assertEqual(helper.human_bytes(0), "0 B")


if __name__ == "__main__":
    unittest.main()
