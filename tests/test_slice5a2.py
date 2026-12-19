"""Unit tests for Slice 5a.2: frozen engine=None debug guard and Pebble.spec validation."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from ui.debug_panel import DebugPreviewController
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


class TestSlice5a2(unittest.TestCase):
    def test_1_frozen_blocks_debug_even_when_engine_is_none(self) -> None:
        """When frozen without PET_DEV=1, debug triggers stay blocked even if engine is None."""
        win = object.__new__(PetBodyWindow)
        win.engine = None  # type: ignore[assignment]
        win._closed = False
        win._hidden = False
        win._allow_window_climb = True
        win._drop_fall = True
        win.preview = DebugPreviewController()
        win.debug_panel = None

        env_no_dev = {k: v for k, v in os.environ.items() if k != "PET_DEV"}
        with (
            mock.patch.object(sys, "frozen", True, create=True),
            mock.patch.object(sys, "_MEIPASS", str(PROJECT_DIR), create=True),
            mock.patch.dict(os.environ, env_no_dev, clear=True),
        ):
            self.assertFalse(win._is_debug_action_allowed())
            self.assertEqual(win.trigger_debug_drop(), "Chế độ debug đang tắt.")
            self.assertEqual(win.trigger_debug_slip(), "Chế độ debug đang tắt.")
            self.assertEqual(win.trigger_debug_climb(), "Chế độ debug đang tắt.")
            self.assertEqual(win.toggle_debug_floor(), "Chế độ debug đang tắt.")
            win._open_debug_panel()
            self.assertIsNone(win.debug_panel)

        # In non-frozen dev mode, legacy stub windows without engine remain usable.
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertTrue(win._is_debug_action_allowed())

    def test_2_pebble_spec_contains_required_datas_hiddenimports_and_windowed(self) -> None:
        """Pebble.spec configures one-folder windowed build with schema, migrations, and Pillow."""
        spec_path = PROJECT_DIR / "Pebble.spec"
        self.assertTrue(spec_path.exists(), "Pebble.spec missing")
        src = spec_path.read_text(encoding="utf-8")
        for needle in (
            'name="Pebble"',
            "console=False",
            "exclude_binaries=True",
            '("storage/schema.sql", "storage")',
            '("storage/migrations/*.sql", "storage/migrations")',
            '"PIL.Image"',
            '"PIL.ImageTk"',
            '"PIL._tkinter_finder"',
            '"PIL.PngImagePlugin"',
            '"sqlite3"',
            '"tkinter"',
            'excludes=["tests", "tools", "numpy"]',
        ):
            self.assertIn(needle, src, f"Missing in Pebble.spec: {needle}")
        self.assertNotIn("mind.db", src)
        self.assertNotIn("design/", src)
        self.assertNotIn("characters/", src)


if __name__ == "__main__":
    unittest.main()
