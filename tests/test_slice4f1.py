"""Unit and GUI tests for Slice 4f.1: stone-themed Settings window, slimmed menu, and walk_taskbar."""

from __future__ import annotations

import json
import re
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from core import app_paths
from core.engine import Engine
from storage import db
from ui import settings_store
from ui import settings_window as sw_mod
from ui import skin as skin_mod
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


class TestSlice4f1(unittest.TestCase):
    def test_1_all_10_settings_pngs_load_transparent_and_exact_sizes(self) -> None:
        """All 10 settings.png assets (light/night x 5 DPIs) load via tk.PhotoImage with crisp transparency."""
        expected = {
            100: (374, 420, 28),
            125: (468, 525, 35),
            150: (561, 630, 42),
            175: (654, 735, 49),
            200: (748, 840, 56),
        }
        root = tk.Tk()
        root.withdraw()
        try:
            count = 0
            for theme in ("light", "night"):
                sk = skin_mod.PngWallSkin(theme=theme)
                for bucket, (ew, eh, exp_in) in expected.items():
                    info = sk.load_settings_frame(bucket / 100.0, master=root)
                    photo = info["photo"]
                    self.assertIsNotNone(photo, f"missing settings/{theme}/{bucket}/settings.png")
                    self.assertEqual((info["win_w"], info["win_h"]), (ew, eh))
                    insets = info["insets"]
                    self.assertEqual((insets.top, insets.right, insets.bottom, insets.left), (exp_in,) * 4)
                    self.assertTrue(photo.transparency_get(0, 0), f"{theme}/{bucket} corner not transparent")
                    self.assertFalse(photo.transparency_get(ew // 2, eh // 2), f"{theme}/{bucket} center transparent")
                    count += 1
            self.assertEqual(count, 10)
        finally:
            root.destroy()

    def test_2_settings_store_preserves_keys_validates_and_falls_back_with_log(self) -> None:
        """save_setting keeps unrelated keys; corrupt JSON or bad types fall back to defaults and log warning."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            log_path = Path(tmp) / "pebble.log"
            cfg_path.write_text(
                json.dumps(
                    {
                        "db_path": "storage/custom.db",
                        "debug": False,
                        "character_pack": "pebble",
                        "custom_user_key": 42,
                        "walk_taskbar": "yes",  # bad type (must be bool)
                        "frame_theme": "rainbow",  # invalid value
                    }
                ),
                encoding="utf-8",
            )
            loaded = settings_store.load_settings(cfg_path, log_path=log_path)
            self.assertTrue(loaded["walk_taskbar"])
            self.assertEqual(loaded["frame_theme"], "light")
            log_txt = log_path.read_text(encoding="utf-8")
            self.assertIn("walk_taskbar", log_txt)
            self.assertIn("frame_theme", log_txt)

            # Save keeps unrelated keys intact
            settings_store.save_setting("walk_taskbar", False, cfg_path, log_path=log_path)
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["db_path"], "storage/custom.db")
            self.assertFalse(raw["debug"])
            self.assertEqual(raw["character_pack"], "pebble")
            self.assertEqual(raw["custom_user_key"], 42)
            self.assertFalse(raw["walk_taskbar"])

            # Corrupt JSON falls back safely and logs warning
            log_path.unlink()
            cfg_path.write_text("{corrupt", encoding="utf-8")
            fb = settings_store.load_settings(cfg_path, log_path=log_path)
            self.assertEqual(fb, settings_store.SETTINGS_DEFAULTS)
            self.assertIn("hỏng JSON", log_path.read_text(encoding="utf-8"))

    def test_3_slimmed_right_click_menu_and_clean_user_facing_labels(self) -> None:
        """Right-click menu has exact 6 main items (+ version, + debug when enabled); zero slice/tech terms."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                for dbg in (False, True):
                    eng = Engine(conn, debug=dbg)
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    try:
                        labels: list[str] = []
                        end_idx = win.menu.index("end")
                        if end_idx is not None:
                            for i in range(end_idx + 1):
                                try:
                                    labels.append(win.menu.entrycget(i, "label"))
                                except tk.TclError:
                                    pass
                        expected = [
                            "Nói chuyện",
                            "Nhật ký",
                            "Nhân vật...",
                            "Cài đặt...",
                            "Ẩn pet",
                        ]
                        if dbg:
                            expected.append("Bảng debug")
                        expected.extend([f"{app_paths.APP_NAME} v{app_paths.APP_VERSION}", "Thoát"])
                        self.assertEqual(labels, expected)
                        for removed in ("Nền đá đêm", "Về Pebble mặc định", "Cho phép leo/treo cửa sổ", "Cho phép té khi thả"):
                            self.assertNotIn(removed, labels)
                    finally:
                        win.close()
            finally:
                conn.close()

        # Verify Settings labels contain zero slice codes or internal keys; Group 3 hidden in 4f.1
        self.assertEqual(sw_mod.SETTINGS_GROUPS, ("DI CHUYỂN & HÀNH VI", "GIAO DIỆN"))
        forbidden_re = re.compile(r"\b(4a|4b|4c|4d|4e|4f|5a|6a|slice|config\.json|walk_taskbar|sắp có|mockup)\b", re.I)
        for spec in sw_mod.SETTINGS_REGISTRY:
            for field in (spec.group, spec.label, spec.description, spec.badge, spec.locked_note):
                self.assertIsNone(forbidden_re.search(field), f"Internal term in Settings UI: {field!r}")
            self.assertNotEqual(spec.key, "autostart_windows")

    def test_4_single_instance_toggle_save_locked_row_theme_sync_and_walk_taskbar(self) -> None:
        """Settings opens 1 instance, toggles live, locks playful_climb when climb off, stops walk when off."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=cfg_path)
                    try:
                        # Single instance
                        win._open_settings_window()
                        first = win.settings_window
                        self.assertIsNotNone(first)
                        win._open_settings_window()
                        self.assertIs(win.settings_window, first)

                        # Toggle walk_taskbar OFF -> saved immediately & stops movement
                        win._is_moving = True
                        win._tilt_offset = 5.0
                        self.assertTrue(first.trigger_row_click("walk_taskbar"))
                        self.assertFalse(win._walk_taskbar)
                        self.assertFalse(win._is_moving)
                        self.assertEqual(win._tilt_offset, 0.0)
                        self.assertFalse(json.loads(cfg_path.read_text(encoding="utf-8"))["walk_taskbar"])

                        # Step animation with walk_taskbar=False never starts walking
                        win._walk_ticks_left = 0
                        win._step_animation()
                        self.assertFalse(win._is_moving)

                        # Locked state: turn off allow_window_climb -> playful_climb becomes locked & ignores clicks
                        self.assertTrue(first.trigger_row_click("allow_window_climb"))
                        self.assertFalse(win._allow_window_climb)
                        self.assertTrue(first.is_row_locked("playful_climb"))
                        self.assertTrue(win._playful_climb)
                        self.assertFalse(first.trigger_row_click("playful_climb"))
                        self.assertTrue(win._playful_climb)  # preserved!

                        # Re-enable allow_window_climb -> unlocks playful_climb with old value intact
                        self.assertTrue(first.trigger_row_click("allow_window_climb"))
                        self.assertFalse(first.is_row_locked("playful_climb"))
                        self.assertTrue(win._playful_climb)

                        # Live theme switch syncs both chat frame & Settings window
                        self.assertTrue(first.trigger_row_click("frame_theme"))
                        win.root.update()
                        self.assertEqual(win._frame_theme, "night")
                        self.assertEqual(first.skin.theme_name, "night")
                        self.assertEqual(json.loads(cfg_path.read_text(encoding="utf-8"))["frame_theme"], "night")

                        # Esc closes cleanly & resets reference
                        first.close()
                        self.assertIsNone(win.settings_window)
                    finally:
                        win.close()
            finally:
                conn.close()

    def test_5_work_area_height_cap_all_dpis_and_identical_scrollbar_visibility(self) -> None:
        """Settings never exceeds 1366x768 work_area at 100..200%; scrollbar only appears on real overflow."""
        wa_1366 = (0, 0, 1366, 728)
        wa_short = (0, 0, 1366, 360)
        root = tk.Tk()
        root.withdraw()
        try:
            for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
                vis_by_theme: dict[str, bool] = {}
                for theme in ("light", "night"):
                    sk = skin_mod.PngWallSkin(theme=theme)
                    sw = sw_mod.SettingsWindow(root, skin=sk, dpi_scale=scale, work_area=wa_1366)
                    try:
                        root.update()
                        self.assertLessEqual(sw.win_h, wa_1366[3] - wa_1366[1], f"{theme}@{scale} exceeded work_area")
                        vis_by_theme[theme] = sw.scrollbar_visible
                        expected_overflow = sw._content_h > sw._viewport_h + 1
                        self.assertEqual(sw.scrollbar_visible, expected_overflow, f"{theme}@{scale}")
                        if not expected_overflow:
                            self.assertEqual(sw.bg_canvas.find_withtag("settings_sb"), ())
                        else:
                            self.assertTrue(bool(sw.bg_canvas.find_withtag("settings_sb")))
                        if scale in (1.0, 1.25, 1.5):
                            self.assertFalse(sw.scrollbar_visible, f"{theme}@{scale} should fit without scrollbar")
                    finally:
                        sw.close()
                self.assertEqual(vis_by_theme["light"], vis_by_theme["night"], f"scrollbar mismatch @ {scale}")

            # Short work_area forces shortening + scrollbar identically on light and night
            for theme in ("light", "night"):
                sk = skin_mod.PngWallSkin(theme=theme)
                sw = sw_mod.SettingsWindow(root, skin=sk, dpi_scale=1.0, work_area=wa_short)
                try:
                    root.update()
                    self.assertLessEqual(sw.win_h, wa_short[3] - wa_short[1])
                    self.assertTrue(sw.scrollbar_visible)
                    self.assertTrue(bool(sw.bg_canvas.find_withtag("settings_sb")))
                    sw._on_page_key(1)
                    self.assertGreater(sw.list_canvas.yview()[0], 0.0)
                finally:
                    sw.close()
        finally:
            root.destroy()

    def test_6_layer_isolation_and_schema_v12_unchanged(self) -> None:
        """settings_store & settings_window contain zero SQL, PIL, or threading; schema remains v12."""
        for rel in ("ui/settings_store.py", "ui/settings_window.py"):
            src = (PROJECT_DIR / rel).read_text(encoding="utf-8")
            for forbidden in ("sqlite3", "SELECT ", "INSERT ", "UPDATE ", "DELETE ", "import PIL", "from PIL", "threading"):
                self.assertNotIn(forbidden, src, f"Forbidden {forbidden!r} in {rel}")
        self.assertEqual(db.get_latest_schema_version(), 12)


if __name__ == "__main__":
    unittest.main()
