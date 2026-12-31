"""Unit and UI tests for Slice 4e.2.1: chat bubbles on stone, pebble PNG buttons, #f2b03c accent, copy menu."""

from __future__ import annotations

import json
import shutil
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from core import app_paths
from core.engine import Engine
from storage import db
from ui import skin as skin_mod
from ui import ui_config as cfg
from ui.pet_body import PetBodyWindow


class TestSlice4e21(unittest.TestCase):
    def test_1_all_100_button_pngs_and_accent_in_both_themes(self) -> None:
        """All 100 button PNGs load via tk.PhotoImage with exact 100% sizes (+2px shadow) and accent=#f2b03c."""
        expected_100 = {
            "send": (29, 31),
            "save": (40, 25),
            "cancel": (39, 25),
            "history": (74, 23),
            "close": (21, 23),
        }
        root = tk.Tk()
        root.withdraw()
        try:
            loaded = 0
            for theme_name in ("light", "night"):
                sk = skin_mod.PngWallSkin(theme=theme_name)
                self.assertEqual(sk.theme_colors["accent"].lower(), "#f2b03c")
                self.assertEqual(sk.palette.accent.lower(), "#f2b03c")
                for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
                    for btn_name in skin_mod.BUTTON_NAMES:
                        norm, hov = sk.load_button_pair(btn_name, scale, master=root)
                        self.assertIsNotNone(norm, f"{theme_name}/{scale}/{btn_name}")
                        self.assertIsNotNone(hov, f"{theme_name}/{scale}/{btn_name}_hover")
                        loaded += 2
                        if scale == 1.0:
                            ew, eh = expected_100[btn_name]
                            self.assertEqual((norm.width(), norm.height()), (ew, eh), f"{theme_name}/{btn_name}")
                            self.assertEqual((hov.width(), hov.height()), (ew, eh), f"{theme_name}/{btn_name}_hover")
            self.assertEqual(loaded, 100)
        finally:
            root.destroy()

    def test_2_missing_accent_defaults_to_amber_without_fallback(self) -> None:
        """theme.json missing optional 'accent' defaults to #f2b03c without falling back to light."""
        with tempfile.TemporaryDirectory() as tmp:
            frames_copy = Path(tmp) / "wall"
            shutil.copytree(app_paths.get_frames_dir(), frames_copy)
            night_json = frames_copy / "night" / "theme.json"
            data = json.loads(night_json.read_text(encoding="utf-8"))
            data.pop("accent", None)
            night_json.write_text(json.dumps(data), encoding="utf-8")

            log_path = Path(tmp) / "pebble.log"
            sk = skin_mod.PngWallSkin(frames_dir=frames_copy, theme="night", log_path=log_path)
            self.assertEqual(sk.theme_name, "night")
            self.assertFalse(sk.used_theme_fallback)
            self.assertEqual(sk.palette.accent.lower(), cfg.FRAME_ACCENT_DEFAULT.lower())

    def test_3_matrix_4_modes_5_dpis_2_themes_no_history_text_header_unchanged(self) -> None:
        """4 modes x 5 DPIs x 2 themes fit cleanly, keep exact wall size & top header, no history_text/Scrollbar."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
                    with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=scale):
                        win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                        try:
                            self.assertFalse(hasattr(win, "history_text"))
                            stack = [win.input_win]
                            while stack:
                                w = stack.pop()
                                self.assertNotIsInstance(w, tk.Scrollbar)
                                stack.extend(w.winfo_children())

                            win._chat_history.add("Bạn", "Hôm nay Pebble vui không?")
                            win._chat_history.add(app_paths.APP_NAME, "Dạ vui lắm! Con học thêm được nhiều từ mới nha.")

                            for theme_name in ("light", "night"):
                                win.set_frame_theme(theme_name, persist=False)
                                baseline_hist_rect = None
                                baseline_close_rect = None
                                for mode in ("compact", "teach", "history", "history_teach"):
                                    win._history_expanded = mode in ("history", "history_teach")
                                    if mode in ("teach", "history_teach"):
                                        win._open_teach_box("Câu đúng:", mode="sai_wrong")
                                    else:
                                        win._hide_teach_box()
                                        win._show_input_popup()
                                    win.root.update()
                                    self.assertEqual(win._current_input_mode(), mode)
                                    fit = win.measure_input_content_fit()
                                    self.assertTrue(fit["fits"], f"{theme_name}/{mode}@{scale}: {fit}")
                                    self.assertEqual(
                                        (win.input_win.winfo_width(), win.input_win.winfo_height()),
                                        (win._input_photo_ref.width(), win._input_photo_ref.height()),
                                    )
                                    h_rect = win._input_btn_rects["history"]
                                    c_rect = win._input_btn_rects["close"]
                                    if baseline_hist_rect is None:
                                        baseline_hist_rect = h_rect
                                        baseline_close_rect = c_rect
                                    else:
                                        self.assertEqual(h_rect, baseline_hist_rect)
                                        self.assertEqual(c_rect, baseline_close_rect)
                        finally:
                            win.close()
            finally:
                conn.close()

    def test_4_chat_bubbles_alignment_colors_no_prefix_and_copy_menu(self) -> None:
        """User right #f2b03c, Pebble left neutral, no 'Bạn:'/'Pebble:', wraps long text, right-click Sao chép."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    try:
                        long_reply = "Dạ vui lắm! Con học thêm được nhiều từ mới và giữ lịch sử chỉ trong RAM thôi nha bạn ơi."
                        win._chat_history.add("Bạn", "Hôm nay vui không?")
                        win._chat_history.add(app_paths.APP_NAME, long_reply)
                        win._open_history_view()
                        win.root.update()

                        items = win._history_bubble_items
                        self.assertEqual(len(items), 2)
                        user_b, pet_b = items[0], items[1]
                        self.assertTrue(user_b["is_user"])
                        self.assertFalse(pet_b["is_user"])
                        self.assertEqual(user_b["bg"].lower(), "#f2b03c")
                        self.assertGreater(user_b["x1"], pet_b["x1"])
                        self.assertLess(pet_b["x0"], user_b["x0"])

                        # Ensure Canvas text items NEVER contain 'Bạn:' or 'Pebble:' prefixes
                        texts = [
                            win.history_canvas.itemcget(cid, "text")
                            for cid in win.history_canvas.find_all()
                            if win.history_canvas.type(cid) == "text"
                        ]
                        self.assertEqual(len(texts), 2)
                        for txt in texts:
                            self.assertNotIn("Bạn:", txt)
                            self.assertNotIn("Pebble:", txt)
                        # Long reply wrapped into multiple lines inside bubble width
                        self.assertIn("\n", texts[1])

                        # Right-click copy menu copies raw text (no prefix!)
                        win._copy_history_message(pet_b["text"])
                        self.assertEqual(win.root.clipboard_get(), long_reply)

                        # Right-click menu has label "Sao chép"
                        with mock.patch.object(tk.Menu, "tk_popup", return_value=None):
                            win._show_bubble_copy_menu(type("E", (), {"x_root": 100, "y_root": 100})(), user_b["text"])
                            self.assertEqual(win._hist_copy_menu.entrycget(0, "label"), "Sao chép")
                    finally:
                        win.close()
            finally:
                conn.close()

    def test_5_confirmed_pair_still_hides_dung_sai_in_4e21(self) -> None:
        """4e.1.2 rule preserved: confirmed reply pair shows zero 'Đúng / Sai rồi' buttons."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                eng.handle("lô")
                eng.handle("/sai Dạ lô bạn")
                win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                try:
                    win._show_input_popup()
                    win.entry.insert(0, "lô")
                    win._on_send()
                    win.root.update()
                    self.assertEqual(win.bubble_actions.winfo_children(), [])
                    self.assertFalse(win._bubble_has_actions)
                finally:
                    win.close()
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
