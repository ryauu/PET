"""Unit tests for Slice 5a.2: frozen engine=None debug guard and Pebble.spec validation."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from core import app_paths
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

    def test_3_pebble_spec_bundles_wall_frames_and_frozen_path_resolves(self) -> None:
        """Pebble.spec bundles assets/frames and frozen get_frames_dir() resolves all 142 frame assets."""
        spec_src = (PROJECT_DIR / "Pebble.spec").read_text(encoding="utf-8")
        self.assertIn('("assets/frames", "assets/frames")', spec_src)

        with (
            mock.patch.object(sys, "frozen", True, create=True),
            mock.patch.object(sys, "_MEIPASS", str(PROJECT_DIR), create=True),
        ):
            frames_dir = app_paths.get_frames_dir()
        self.assertEqual(frames_dir, PROJECT_DIR / "assets" / "frames" / "wall")

        for theme in ("light", "night"):
            theme_dir = frames_dir / theme
            self.assertTrue((theme_dir / "theme.json").is_file(), f"Missing {theme}/theme.json")
            pngs = list(theme_dir.rglob("*.png"))
            btn_pngs = [p for p in pngs if p.name.startswith("btn_")]
            frame_pngs = [p for p in pngs if not p.name.startswith("btn_")]
            self.assertEqual(len(frame_pngs), 20, f"{theme}: expected 20 frame PNGs")
            self.assertEqual(len(btn_pngs), 50, f"{theme}: expected 50 button PNGs")

    def test_4_pebble_spec_bundles_settings_frames_and_frozen_path_resolves(self) -> None:
        """Frozen get_settings_frames_dir() resolves all 10 settings.png assets (light/night x 5 DPIs)."""
        spec_src = (PROJECT_DIR / "Pebble.spec").read_text(encoding="utf-8")
        self.assertIn('("assets/frames", "assets/frames")', spec_src)

        with (
            mock.patch.object(sys, "frozen", True, create=True),
            mock.patch.object(sys, "_MEIPASS", str(PROJECT_DIR), create=True),
        ):
            settings_dir = app_paths.get_settings_frames_dir()
        self.assertEqual(settings_dir, PROJECT_DIR / "assets" / "frames" / "settings")

        total = 0
        for theme in ("light", "night"):
            for dpi in (100, 125, 150, 175, 200):
                png_path = settings_dir / theme / str(dpi) / "settings.png"
                self.assertTrue(png_path.is_file(), f"Missing {png_path}")
                total += 1
        self.assertEqual(total, 10)


if __name__ == "__main__":
    unittest.main()
