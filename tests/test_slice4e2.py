"""Unit tests for Slice 4e.2: themed PNG wall frames (light/night), Canvas interior, fit, fallback, history, focus."""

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


def _shield_test_inputs(win: PetBodyWindow) -> None:
    """Block real user keystrokes from leaking into test entry widgets without affecting programmatic calls."""
    blocked = ("<Key>", "<Return>", "<Escape>", "<Prior>", "<Next>", "<KeyRelease>")
    for widget in (getattr(win, "entry", None), getattr(win, "teach_entry", None)):
        if widget is None:
            continue
        for seq in blocked:
            widget.bind(seq, lambda _e: "break")


class TestSlice4e2(unittest.TestCase):
    def test_1_dpi_bucket_rounding_up_and_over_200_cap(self) -> None:
        """Exact matches stay; fractional scales round UP to next larger bucket; >200% caps at 200%."""
        cases = [
            (0.90, 100, 1.0),
            (1.00, 100, 1.0),
            (1.05, 125, 1.25),
            (1.15, 125, 1.25),
            (1.25, 125, 1.25),
            (1.30, 150, 1.5),
            (1.50, 150, 1.5),
            (1.60, 175, 1.75),
            (1.75, 175, 1.75),
            (1.80, 200, 2.0),
            (2.00, 200, 2.0),
            (2.25, 200, 2.0),
            (3.00, 200, 2.0),
        ]
        for scale, exp_bucket, exp_eff in cases:
            bucket, eff = skin_mod.select_dpi_bucket(scale)
            self.assertEqual(bucket, exp_bucket, f"scale={scale}")
            self.assertAlmostEqual(eff, exp_eff, places=4, msg=f"scale={scale}")

    def test_2_all_40_png_assets_both_themes_photoimage_dimensions_and_insets(self) -> None:
        """All 40 PNG frames (light/night x 5 DPIs x 4 modes) load via tk.PhotoImage with exact sizes & insets."""
        frames_dir = app_paths.get_frames_dir()
        for legacy in ("100", "125", "150", "175", "200"):
            self.assertFalse((frames_dir / legacy).exists(), f"legacy dir should be deleted: {legacy}")

        expected_sizes = {
            100: {"compact": (374, 122), "teach": (374, 150), "history": (374, 212), "history_teach": (374, 240)},
            125: {"compact": (468, 152), "teach": (468, 188), "history": (468, 265), "history_teach": (468, 300)},
            150: {"compact": (561, 183), "teach": (561, 225), "history": (561, 318), "history_teach": (561, 360)},
            175: {"compact": (654, 214), "teach": (654, 262), "history": (654, 371), "history_teach": (654, 420)},
            200: {"compact": (748, 244), "teach": (748, 300), "history": (748, 424), "history_teach": (748, 480)},
        }
        root = tk.Tk()
        root.withdraw()
        try:
            loaded_count = 0
            for theme_name in ("light", "night"):
                sk = skin_mod.PngWallSkin(theme=theme_name)
                self.assertEqual(sk.theme_name, theme_name)
                self.assertFalse(sk.used_theme_fallback)
                self.assertEqual(set(sk.theme_colors.keys()), set(skin_mod.REQUIRED_THEME_KEYS) | {"accent"})
                for bucket, modes_map in expected_sizes.items():
                    exp_inset = round(28 * (bucket / 100.0))
                    for mode, (ew, eh) in modes_map.items():
                        info = sk.load_frame(mode, bucket / 100.0, master=root)
                        photo = info["photo"]
                        self.assertIsNotNone(photo, f"missing {theme_name}/{bucket}/{mode}.png")
                        self.assertEqual(info["theme"], theme_name)
                        self.assertEqual((info["win_w"], info["win_h"]), (ew, eh))
                        insets = info["insets"]
                        self.assertEqual((insets.top, insets.right, insets.bottom, insets.left), (exp_inset,) * 4)
                        self.assertEqual(info["inner_w"], ew - 2 * exp_inset)
                        self.assertEqual(info["inner_h"], eh - 2 * exp_inset)
                        self.assertTrue(photo.transparency_get(0, 0), f"{theme_name}/{bucket}/{mode} corner not transparent")
                        self.assertFalse(photo.transparency_get(ew // 2, eh // 2), f"{theme_name}/{bucket}/{mode} center transparent")
                        loaded_count += 1
            self.assertEqual(loaded_count, 40)
        finally:
            root.destroy()

    def test_3_real_widget_fit_all_4_modes_all_dpis_both_themes(self) -> None:
        """No solid input_inner in borderless mode; embedded widgets & Canvas bounds fit all 4 modes x 5 DPIs x 2 themes."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
                    with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=scale):
                        win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                        _shield_test_inputs(win)
                        try:
                            self.assertIsNone(win.input_inner, "borderless mode must NOT cover stone PNG with input_inner")
                            win._chat_history.add("Bạn", "Xin chào Pebble! Hôm nay bạn thấy thế nào?")
                            win._chat_history.add(
                                app_paths.APP_NAME,
                                "Dạ con vui lắm! Hôm nay con học thêm được rất nhiều điều mới mẻ từ bạn đó nha.",
                            )
                            win._refresh_history_view()

                            for theme_name in ("light", "night"):
                                win.set_frame_theme(theme_name, persist=False)

                                # 1) compact
                                win._history_expanded = False
                                win._hide_teach_box()
                                win._show_input_popup()
                                win.root.update()
                                self.assertEqual(win._current_input_mode(), "compact")
                                fit = win.measure_input_content_fit()
                                self.assertTrue(fit["fits"], f"{theme_name}/compact @ {scale}: {fit}")

                                # 2) teach (representative long Vietnamese label)
                                win._open_teach_box("dễ thương là:", mode="word", word="dễ thương")
                                win.root.update()
                                self.assertEqual(win._current_input_mode(), "teach")
                                fit = win.measure_input_content_fit()
                                self.assertTrue(fit["fits"], f"{theme_name}/teach @ {scale}: {fit}")

                                # 3) history_teach (history + teach open simultaneously!)
                                win._open_history_view()
                                win.root.update()
                                self.assertEqual(win._current_input_mode(), "history_teach")
                                fit = win.measure_input_content_fit()
                                self.assertTrue(fit["fits"], f"{theme_name}/history_teach @ {scale}: {fit}")

                                # 4) history only
                                win._hide_teach_box()
                                win.root.update()
                                self.assertEqual(win._current_input_mode(), "history")
                                fit = win.measure_input_content_fit()
                                self.assertTrue(fit["fits"], f"{theme_name}/history @ {scale}: {fit}")
                        finally:
                            win.close()
            finally:
                conn.close()

    def test_4_teach_keeps_history_open_and_exact_photo_window_size(self) -> None:
        """Opening teach while history is expanded switches to history_teach (never closes history)."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    _shield_test_inputs(win)
                    try:
                        win._open_history_view()
                        win.root.update()
                        self.assertTrue(win._history_expanded)
                        self.assertEqual((win._input_w, win._input_h), (374, 212))
                        self.assertTrue(win.history_frame.winfo_ismapped())
                        self.assertFalse(win.teach_frame.winfo_ismapped())

                        win._open_teach_box("Câu đúng:", mode="sai_wrong")
                        win.root.update()
                        self.assertTrue(win._history_expanded)
                        self.assertTrue(win._teach_open)
                        self.assertTrue(win.history_frame.winfo_ismapped())
                        self.assertTrue(win.teach_frame.winfo_ismapped())
                        self.assertEqual((win._input_w, win._input_h), (374, 240))
                        self.assertEqual(
                            (win.input_win.winfo_width(), win.input_win.winfo_height()),
                            (win._input_photo_ref.width(), win._input_photo_ref.height()),
                        )
                    finally:
                        win.close()
            finally:
                conn.close()

    def test_5_theme_switch_live_preserves_text_history_and_saves_config(self) -> None:
        """Right-click menu 'Nền đá đêm' toggles light<->night live, keeping text/history & saving config.json."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            cfg_path.write_text(json.dumps({"allow_window_climb": False}), encoding="utf-8")
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=cfg_path)
                    _shield_test_inputs(win)
                    try:
                        self.assertEqual(win._frame_theme, "light")
                        self.assertFalse(win._night_theme_var.get())

                        # Verify menu checkbutton exists with exact Vietnamese label
                        menu_labels = []
                        end_idx = win.menu.index("end")
                        if end_idx is not None:
                            for idx in range(end_idx + 1):
                                try:
                                    menu_labels.append(win.menu.entrycget(idx, "label"))
                                except tk.TclError:
                                    pass
                        self.assertIn("Nền đá đêm", menu_labels)

                        win._chat_history.add("Bạn", "Tin giữ lại")
                        win._open_history_view()
                        win._open_teach_box("Câu đúng:", mode="sai_wrong")
                        win.entry.insert(0, "chữ đang gõ")
                        win.teach_entry.insert(0, "câu đang dạy")
                        win.root.update()

                        light_colors = json.loads((app_paths.get_frames_dir() / "light" / "theme.json").read_text(encoding="utf-8"))
                        night_colors = json.loads((app_paths.get_frames_dir() / "night" / "theme.json").read_text(encoding="utf-8"))
                        self.assertEqual(win.entry.cget("bg").lower(), light_colors["field"].lower())
                        self.assertEqual(win.entry.cget("fg").lower(), light_colors["text"].lower())

                        # Toggle ON -> night
                        win._night_theme_var.set(True)
                        win._on_toggle_night_theme()
                        win.root.update()
                        self.assertEqual(win._frame_theme, "night")
                        self.assertEqual(win.entry.cget("bg").lower(), night_colors["field"].lower())
                        self.assertEqual(win.entry.cget("fg").lower(), night_colors["text"].lower())
                        self.assertEqual(win.history_canvas.cget("bg").lower(), night_colors["panel"].lower())
                        self.assertEqual(win.entry.get(), "chữ đang gõ")
                        self.assertEqual(win.teach_entry.get(), "câu đang dạy")
                        self.assertIn("Tin giữ lại", [m["text"] for m in win._history_bubble_items])
                        saved = json.loads(cfg_path.read_text(encoding="utf-8"))
                        self.assertEqual(saved["frame_theme"], "night")
                        self.assertFalse(saved["allow_window_climb"])

                        # Toggle OFF -> light
                        win._night_theme_var.set(False)
                        win._on_toggle_night_theme()
                        win.root.update()
                        self.assertEqual(win._frame_theme, "light")
                        self.assertEqual(win.entry.cget("bg").lower(), light_colors["field"].lower())
                        self.assertEqual(win.entry.get(), "chữ đang gõ")
                        self.assertEqual(win.teach_entry.get(), "câu đang dạy")
                        self.assertIn("Tin giữ lại", [m["text"] for m in win._history_bubble_items])
                        saved2 = json.loads(cfg_path.read_text(encoding="utf-8"))
                        self.assertEqual(saved2["frame_theme"], "light")
                        self.assertFalse(saved2["allow_window_climb"])
                    finally:
                        win.close()
            finally:
                conn.close()

    def test_6_theme_fallback_unknown_config_missing_or_corrupt_theme_json(self) -> None:
        """Unknown frame_theme or missing/corrupt theme.json falls back cleanly to light and logs warning."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg_path = tmp_path / "cfg.json"
            cfg_path.write_text(json.dumps({"frame_theme": "neon_purple"}), encoding="utf-8")
            self.assertEqual(skin_mod.load_frame_theme(cfg_path), "light")

            frames_copy = tmp_path / "wall"
            shutil.copytree(app_paths.get_frames_dir(), frames_copy)
            log_path = tmp_path / "pebble.log"

            # 1) Missing night/theme.json -> falls back to light + logs
            night_json = frames_copy / "night" / "theme.json"
            night_json.unlink()
            sk = skin_mod.PngWallSkin(frames_dir=frames_copy, theme="night", log_path=log_path)
            self.assertEqual(sk.theme_name, "light")
            self.assertTrue(sk.used_theme_fallback)
            self.assertTrue(log_path.is_file())
            self.assertIn("missing file", log_path.read_text(encoding="utf-8"))

            # 2) Corrupt JSON in night/theme.json -> falls back to light + logs
            log_path.unlink()
            night_json.write_text("{bad json", encoding="utf-8")
            resolved = sk.set_theme("night")
            self.assertEqual(resolved, "light")
            self.assertTrue(sk.used_theme_fallback)
            self.assertIn("invalid JSON", log_path.read_text(encoding="utf-8"))

            # 3) Invalid hex color in night/theme.json -> falls back to light + logs
            log_path.unlink()
            bad_hex = dict(skin_mod.LIGHT_THEME_DEFAULTS)
            bad_hex["panel"] = "red"
            night_json.write_text(json.dumps(bad_hex), encoding="utf-8")
            resolved = sk.set_theme("night")
            self.assertEqual(resolved, "light")
            self.assertTrue(sk.used_theme_fallback)
            self.assertIn("invalid or missing key", log_path.read_text(encoding="utf-8"))

            # 4) Even light/theme.json missing -> built-in defaults + logs (no crash)
            log_path.unlink()
            (frames_copy / "light" / "theme.json").unlink()
            resolved = sk.set_theme("light")
            self.assertEqual(resolved, "light")
            self.assertTrue(sk.used_theme_fallback)
            self.assertEqual(sk.theme_colors, skin_mod.LIGHT_THEME_DEFAULTS)
            self.assertIn("mặc định nội bộ", log_path.read_text(encoding="utf-8"))

    def test_7_click_outside_empty_only_placeholder_and_focus_return(self) -> None:
        """Placeholder never leaks into entry.get(); click-outside hides ONLY when empty & teach closed."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                _shield_test_inputs(win)
                try:
                    win._show_input_popup()
                    win.root.update()
                    # Empty entry -> placeholder shown, entry.get() stays ""
                    self.assertEqual(win.entry.get(), "")
                    self.assertTrue(win._entry_placeholder.winfo_ismapped())
                    self.assertEqual(win._entry_placeholder.cget("text"), cfg.INPUT_PLACEHOLDER_TEXT)

                    # Non-empty draft -> placeholder hidden & must NOT collapse on focus out
                    win.entry.insert(0, "đang gõ dở")
                    win._sync_entry_placeholder()
                    win.root.update()
                    self.assertFalse(win._entry_placeholder.winfo_ismapped())
                    with mock.patch.object(win.root, "focus_get", return_value=None):
                        win._check_input_focus_out()
                    self.assertTrue(win.input_win.winfo_ismapped())

                    # Empty entry + teach open -> must NOT collapse on focus out
                    win.entry.delete(0, tk.END)
                    win._sync_entry_placeholder()
                    win._open_teach_box("Câu đúng:", mode="sai_wrong")
                    win.root.update()
                    with mock.patch.object(win.root, "focus_get", return_value=None):
                        win._check_input_focus_out()
                    self.assertTrue(win.input_win.winfo_ismapped())

                    # Cancelling teach returns focus to entry
                    win._cancel_teach_box()
                    win.root.update()
                    self.assertIs(win.input_win.focus_lastfor(), win.entry)

                    # Empty entry + focus outside -> collapses cleanly
                    with mock.patch.object(win.root, "focus_get", return_value=None):
                        win._check_input_focus_out()
                    self.assertFalse(win.input_win.winfo_ismapped())

                    # Sending returns focus to entry and restores placeholder
                    win._show_input_popup()
                    win.entry.insert(0, "xin chào")
                    win._on_send()
                    win.root.update()
                    self.assertIs(win.input_win.focus_lastfor(), win.entry)
                    self.assertEqual(win.entry.get(), "")
                    self.assertTrue(win._entry_placeholder.winfo_ismapped())
                finally:
                    win.close()
            finally:
                conn.close()

    def test_8_chat_history_ram_only_and_xem_du_opens_history(self) -> None:
        """ChatHistoryBuffer caps at 50 in RAM only; truncated bubble shows 'Xem đủ' opening history_view."""
        buf = skin_mod.ChatHistoryBuffer(maxlen=50)
        for i in range(60):
            buf.add("Bạn", f"tin {i}")
        entries = buf.entries()
        self.assertEqual(len(entries), 50)
        self.assertEqual(entries[0][1], "tin 10")
        self.assertEqual(entries[-1][1], "tin 59")

        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                _shield_test_inputs(win)
                try:
                    long_msg = "Câu rất dài để kiểm tra nút Xem đủ trên bong bóng. " * 8
                    win._chat_history.add(app_paths.APP_NAME, long_msg)
                    win._show_bubble(long_msg, kind="info", data=None)
                    win.root.update()
                    self.assertTrue(win._bubble_was_truncated)
                    pills = win.bubble_actions.winfo_children()
                    xem_du_btns = [p for p in pills if p.cget("text") == "Xem đủ"]
                    self.assertEqual(len(xem_du_btns), 1)
                    xem_du_btns[0].invoke()
                    win.root.update()
                    self.assertTrue(win._history_expanded)
                    self.assertTrue(win.input_win.winfo_ismapped())
                    self.assertIn(long_msg.strip(), [m["text"] for m in win._history_bubble_items])
                finally:
                    win.close()
            finally:
                conn.close()

    def test_9_input_borderless_false_toolwindow_fallback(self) -> None:
        """config.json input_borderless=false falls back to -toolwindow without PNG frame canvas."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            cfg_path.write_text(json.dumps({"input_borderless": False}), encoding="utf-8")
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                win = PetBodyWindow(eng, is_real_db=False, config_path=cfg_path)
                _shield_test_inputs(win)
                try:
                    self.assertFalse(win._input_borderless)
                    self.assertIsNone(win.input_bg_canvas)
                    self.assertIsNotNone(win.input_inner)
                    win._show_input_popup()
                    win.root.update()
                    self.assertTrue(win.input_win.winfo_ismapped())
                    # Switching theme also works in fallback mode
                    win.set_frame_theme("night", persist=False)
                    win.root.update()
                    self.assertEqual(win._frame_theme, "night")
                    # Fallback mode also has NO native tk.Scrollbar
                    stack = [win.input_win]
                    while stack:
                        w = stack.pop()
                        self.assertNotIsInstance(w, tk.Scrollbar)
                        stack.extend(w.winfo_children())
                finally:
                    win.close()
            finally:
                conn.close()

    def test_10_custom_canvas_scrollbar_visibility_scroll_drag_autoscroll_and_theme(self) -> None:
        """No tk.Scrollbar; idle 4px muted / hover 7px+arrows+track; drag outside; arrows; page click; PageUp/Down; smart scroll."""
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    _shield_test_inputs(win)
                    try:
                        # 1) ZERO native tk.Scrollbar widgets anywhere inside input_win
                        stack = [win.input_win]
                        while stack:
                            w = stack.pop()
                            self.assertNotIsInstance(w, tk.Scrollbar)
                            stack.extend(w.winfo_children())

                        # 2) Short history -> NO scrollbar drawn
                        win._chat_history.add("Bạn", "Chào con!")
                        win._chat_history.add(app_paths.APP_NAME, "Dạ chào bạn!")
                        win._open_history_view()
                        win.root.update()
                        self.assertFalse(win._history_scrollbar_visible)
                        self.assertEqual(win.input_bg_canvas.find_withtag("inp_hist_sb"), ())

                        # 3) Long history -> IDLE state: ONLY 4px muted rounded thumb, NO track, NO arrows, h >= 24px
                        for i in range(18):
                            win._chat_history.add("Bạn", f"Tin dài số {i+1}: hôm nay trời đẹp lắm nha Pebble ơi.")
                        win._refresh_history_view()
                        win.root.update()
                        self.assertTrue(win._history_scrollbar_visible)
                        self.assertFalse(win._hist_sb_expanded)
                        self.assertEqual(win.input_bg_canvas.find_withtag("inp_hist_sb_track"), ())
                        self.assertEqual(win.input_bg_canvas.find_withtag("inp_hist_sb_up"), ())
                        self.assertEqual(win.input_bg_canvas.find_withtag("inp_hist_sb_down"), ())
                        tx0, ty0, tx1, ty1 = win._hist_sb_thumb_rect
                        self.assertAlmostEqual(tx1 - tx0, 4.0, delta=0.5)
                        self.assertGreaterEqual(ty1 - ty0, 24.0)
                        self.assertGreaterEqual(win.history_canvas.yview()[1], 0.99)
                        light_idle = win._chat_skin.palette.scrollbar_thumb
                        self.assertEqual(win._hist_sb_thumb_color.lower(), light_idle.lower())

                        # 4) HOVER state: 7px bolder thumb + track + ▲/▼ arrows
                        win._on_hist_sb_enter()
                        win.root.update()
                        self.assertTrue(win._hist_sb_expanded)
                        self.assertTrue(bool(win.input_bg_canvas.find_withtag("inp_hist_sb_track")))
                        self.assertTrue(bool(win.input_bg_canvas.find_withtag("inp_hist_sb_up")))
                        self.assertTrue(bool(win.input_bg_canvas.find_withtag("inp_hist_sb_down")))
                        hx0, hy0, hx1, hy1 = win._hist_sb_thumb_rect
                        self.assertAlmostEqual(hx1 - hx0, 7.0, delta=0.5)
                        self.assertGreaterEqual(hy1 - hy0, 24.0)
                        light_hover = win._chat_skin.palette.scrollbar_thumb_hover
                        self.assertEqual(win._hist_sb_thumb_color.lower(), light_hover.lower())
                        self.assertNotEqual(light_idle.lower(), light_hover.lower())

                        # 5) Mousewheel scroll up moves yview upward
                        init_first = win.history_canvas.yview()[0]
                        self.assertGreater(init_first, 0.0)
                        win._on_history_mousewheel(SimpleNamespace(delta=360))
                        win.root.update()
                        after_wheel = win.history_canvas.yview()[0]
                        self.assertLess(after_wheel, init_first)

                        # 6) Dragging thumb keeps expanded state even if mouse leaves zone
                        _tx, tr_y0, _tx2, tr_y1 = win._hist_sb_track_rect
                        win._on_hist_sb_press(SimpleNamespace(y=tr_y0 + 10))
                        with mock.patch.object(win, "_is_pointer_in_hist_sb_zone", return_value=False):
                            win._on_hist_sb_leave()
                            win._confirm_hist_sb_leave()
                            self.assertTrue(win._hist_sb_expanded)
                            win._on_hist_sb_drag(SimpleNamespace(y=tr_y1 - 2))
                            win.root.update()
                            self.assertTrue(win._hist_sb_expanded)
                            after_drag = win.history_canvas.yview()[0]
                            self.assertGreater(after_drag, after_wheel)
                            win._on_hist_sb_release()
                        win.root.update()
                        self.assertFalse(win._hist_sb_expanded)

                        # 7) Track click jumps ONE PAGE up (above thumb) and down (below thumb)
                        win.history_canvas.yview_moveto(1.0)
                        win._update_history_scrollbar()
                        win._on_hist_sb_enter()
                        _tx0, ty0, _tx1, ty1 = win._hist_sb_thumb_rect
                        f_before_pgup = win.history_canvas.yview()[0]
                        win._on_hist_sb_track_click(SimpleNamespace(y=max(0.0, ty0 - 6.0)))
                        win.root.update()
                        f_after_pgup = win.history_canvas.yview()[0]
                        self.assertLess(f_after_pgup, f_before_pgup)
                        _tx0, ty0, _tx1, ty1 = win._hist_sb_thumb_rect
                        win._on_hist_sb_track_click(SimpleNamespace(y=ty1 + 6.0))
                        win.root.update()
                        self.assertGreater(win.history_canvas.yview()[0], f_after_pgup)

                        # 8) Arrow press + hold repeats scrolling continuously and stops on release
                        win.history_canvas.yview_moveto(0.5)
                        win._update_history_scrollbar()
                        f_arrow_start = win.history_canvas.yview()[0]
                        win._on_hist_sb_arrow_press(-1)
                        f_arrow_1 = win.history_canvas.yview()[0]
                        self.assertLess(f_arrow_1, f_arrow_start)
                        win._step_hist_arrow_hold()
                        f_arrow_2 = win.history_canvas.yview()[0]
                        self.assertLess(f_arrow_2, f_arrow_1)
                        with mock.patch.object(win, "_is_pointer_in_hist_sb_zone", return_value=True):
                            win._on_hist_sb_arrow_release()
                        self.assertIsNone(win._hist_sb_arrow_hold)
                        win._step_hist_arrow_hold()
                        self.assertAlmostEqual(win.history_canvas.yview()[0], f_arrow_2, places=4)

                        # 9) PageUp / PageDown when focus is in self.entry
                        win.entry.focus_set()
                        win.history_canvas.yview_moveto(1.0)
                        win._update_history_scrollbar()
                        f_end = win.history_canvas.yview()[0]
                        win._on_history_page_key(-1)
                        win.root.update()
                        f_up = win.history_canvas.yview()[0]
                        self.assertLess(f_up, f_end)
                        win._on_history_page_key(1)
                        win.root.update()
                        self.assertGreater(win.history_canvas.yview()[0], f_up)

                        # 10) Smart auto-scroll:
                        # (a) Reading old messages -> incoming message does NOT jump to bottom
                        win.history_canvas.yview_moveto(0.0)
                        win._update_history_scrollbar()
                        win.root.update()
                        saved_top = float(win.history_canvas.canvasy(0))
                        win._chat_history.add(app_paths.APP_NAME, "Tin đến lúc bạn đang đọc tin cũ!")
                        win._refresh_history_view(force_bottom=False)
                        win.root.update()
                        self.assertLess(win.history_canvas.yview()[1], 0.99)
                        self.assertAlmostEqual(float(win.history_canvas.canvasy(0)), saved_top, delta=1.0)

                        # (b) User sends a message via _on_send() -> ALWAYS jumps to bottom
                        win.entry.delete(0, tk.END)
                        win.entry.insert(0, "tin do người dùng vừa gửi")
                        win._on_send()
                        win.root.update()
                        self.assertGreaterEqual(win.history_canvas.yview()[1], 0.99)

                        # (c) Already at bottom -> incoming message stays at bottom
                        win._chat_history.add(app_paths.APP_NAME, "Tin mới khi đang ở đáy!")
                        win._refresh_history_view(force_bottom=False)
                        win.root.update()
                        self.assertGreaterEqual(win.history_canvas.yview()[1], 0.99)

                        # 11) Theme switch recolors both idle & hover scrollbar thumb immediately
                        win._set_hist_sb_hover(False)
                        self.assertEqual(win._hist_sb_thumb_color.lower(), light_idle.lower())
                        win.set_frame_theme("night", persist=False)
                        win.root.update()
                        night_idle = win._chat_skin.palette.scrollbar_thumb
                        night_hover = win._chat_skin.palette.scrollbar_thumb_hover
                        self.assertNotEqual(light_idle.lower(), night_idle.lower())
                        self.assertEqual(win._hist_sb_thumb_color.lower(), night_idle.lower())
                        win._set_hist_sb_hover(True)
                        self.assertEqual(win._hist_sb_thumb_color.lower(), night_hover.lower())
                    finally:
                        win.close()

                # 12) DPI 150% scaling check (zone=18, idle=6, hover=10, min_h >= 36)
                with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.5):
                    win150 = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    _shield_test_inputs(win150)
                    try:
                        for i in range(18):
                            win150._chat_history.add("Bạn", f"Tin 150% số {i+1}: dài đủ để tràn ô lịch sử nha.")
                        win150._open_history_view()
                        win150.root.update()
                        zx0, _zy0, zx1, _zy1 = win150._hist_sb_zone_rect
                        self.assertEqual(zx1 - zx0, 18)
                        tx0, ty0, tx1, ty1 = win150._hist_sb_thumb_rect
                        self.assertAlmostEqual(tx1 - tx0, 6.0, delta=0.6)
                        self.assertGreaterEqual(ty1 - ty0, 36.0)
                        win150._set_hist_sb_hover(True)
                        win150.root.update()
                        hx0, hy0, hx1, hy1 = win150._hist_sb_thumb_rect
                        self.assertAlmostEqual(hx1 - hx0, 10.0, delta=1.0)
                        self.assertGreaterEqual(hy1 - hy0, 36.0)
                    finally:
                        win150.close()
            finally:
                conn.close()

    def test_11_placeholder_click_moves_focus_to_entry(self) -> None:
        """Clicking the placeholder text moves keyboard focus and caret (index 0) into self.entry."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    _shield_test_inputs(win)
                    try:
                        win._show_input_popup()
                        win._open_teach_box("Câu đúng:", mode="sai_wrong")
                        win.root.update()
                        self.assertIs(win.input_win.focus_lastfor(), win.teach_entry)
                        self.assertTrue(win._entry_placeholder.winfo_ismapped())

                        win._entry_placeholder.event_generate("<Button-1>", x=5, y=5)
                        win.root.update()
                        self.assertIs(win.input_win.focus_lastfor(), win.entry)
                        self.assertEqual(win.entry.index(tk.INSERT), 0)
                        self.assertEqual(win.entry.get(), "")
                    finally:
                        win.close()
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
