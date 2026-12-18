"""Tests for Slice 3b.5.2: baseline process RAM measurement via ctypes."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.engine import Engine
from sensors import mem_stats
from storage import db


class TestSlice3b52(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "test.db"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_1_windows_real_memory_reader(self) -> None:
        mem = mem_stats.get_process_memory_mb()
        self.assertIsNotNone(mem)
        assert mem is not None
        self.assertEqual(len(mem), 2)
        rss_mb, peak_mb = mem
        self.assertIsInstance(rss_mb, float)
        self.assertIsInstance(peak_mb, float)
        self.assertGreater(rss_mb, 0.0)
        self.assertLess(rss_mb, 4000.0)
        self.assertGreaterEqual(peak_mb, rss_mb)

    def test_2_debug_true_appends_ram_normal(self) -> None:
        engine = Engine(
            self.conn,
            debug=True,
            memory_reader=lambda: (42.3, 48.7),
        )
        status = engine.format_debug_status()
        self.assertIn("| RAM: 42.3 MB (đỉnh 48.7 MB)", status)
        self.assertNotIn("[CAO]", status)
        self.assertNotIn("[ĐỈNH CAO]", status)
        self.assertNotIn("[VƯỢT CỨNG]", status)

    def test_3_debug_false_does_not_call_reader(self) -> None:
        calls = 0

        def fake_reader() -> tuple[float, float]:
            nonlocal calls
            calls += 1
            return (25.0, 30.0)

        engine = Engine(self.conn, debug=False, memory_reader=fake_reader)
        self.assertEqual(engine.format_debug_status(), "")
        self.assertEqual(calls, 0)

    def test_4_memory_reader_none_or_returns_none_or_raises(self) -> None:
        eng_none = Engine(self.conn, debug=True, memory_reader=None)
        status_none = eng_none.format_debug_status()
        self.assertIn("Năng lượng:", status_none)
        self.assertNotIn("RAM:", status_none)

        eng_null = Engine(self.conn, debug=True, memory_reader=lambda: None)
        status_null = eng_null.format_debug_status()
        self.assertIn("Năng lượng:", status_null)
        self.assertNotIn("RAM:", status_null)

        def boom() -> tuple[float, float]:
            raise RuntimeError("boom")

        eng_err = Engine(self.conn, debug=True, memory_reader=boom)
        status_err = eng_err.format_debug_status()
        self.assertIn("Năng lượng:", status_err)
        self.assertNotIn("RAM:", status_err)

    def test_5_ram_threshold_flags(self) -> None:
        eng_soft = Engine(self.conn, debug=True, memory_reader=lambda: (350.0, 360.0))
        status_soft = eng_soft.format_debug_status()
        self.assertIn("[CAO]", status_soft)
        self.assertNotIn("[ĐỈNH CAO]", status_soft)
        self.assertNotIn("[VƯỢT CỨNG]", status_soft)

        eng_peak_only = Engine(self.conn, debug=True, memory_reader=lambda: (200.0, 380.0))
        status_peak_only = eng_peak_only.format_debug_status()
        self.assertIn("[ĐỈNH CAO]", status_peak_only)
        self.assertNotIn("[CAO]", status_peak_only)
        self.assertNotIn("[VƯỢT CỨNG]", status_peak_only)

        eng_hard_peak = Engine(self.conn, debug=True, memory_reader=lambda: (200.0, 500.0))
        status_hard_peak = eng_hard_peak.format_debug_status()
        self.assertIn("[VƯỢT CỨNG]", status_hard_peak)
        self.assertNotIn("[CAO]", status_hard_peak)

        eng_hard_both = Engine(self.conn, debug=True, memory_reader=lambda: (520.0, 520.0))
        self.assertIn("[VƯỢT CỨNG]", eng_hard_both.format_debug_status())

    def test_6_zero_db_writes_and_latest_schema(self) -> None:
        self.assertEqual(db.get_schema_version(self.conn), db.get_latest_schema_version())
        engine = Engine(
            self.conn,
            debug=True,
            memory_reader=lambda: (33.3, 40.0),
        )
        before = self.conn.total_changes
        status = engine.format_debug_status()
        self.assertIn("RAM: 33.3 MB", status)
        self.assertEqual(self.conn.total_changes, before)

    def test_7_non_windows_safe_and_no_sql_in_sensors(self) -> None:
        mem_path = Path(__file__).resolve().parent.parent / "sensors" / "mem_stats.py"
        src = mem_path.read_text(encoding="utf-8")
        sql_pattern = re.compile(
            r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE\s+TABLE)\b|\.execute\(",
            re.IGNORECASE,
        )
        self.assertIsNone(sql_pattern.search(src))

        with mock.patch.object(mem_stats.os, "name", "posix"):
            self.assertIsNone(mem_stats.get_process_memory_mb())


if __name__ == "__main__":
    unittest.main()
