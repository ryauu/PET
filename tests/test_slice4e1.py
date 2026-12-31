"""Unit tests for Slice 4e.1: comic speech bubble geometry, truncation, state machine, focus/NOACTIVATE."""

from __future__ import annotations

import math
import os
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import font as tkfont
from unittest import mock

from core import app_paths
from core.engine import CORRECTION_TTL_SECONDS, Engine
from storage import db
from ui import bubble_view
from ui import ui_config as cfg
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


class TestSlice4e1(unittest.TestCase):
    def test_1_polygon_geometry_and_tail_directions(self) -> None:
        """Rounded-rect + tail polygon stays in bounds, flips bottom/top, and tracks pet X."""
        for tail_side in ("bottom", "top"):
            pts, (x0, y0, x1, y1) = bubble_view.build_rounded_rect_tail_polygon(
                220,
                70,
                radius=cfg.BUBBLE_CORNER_RADIUS,
                tail_side=tail_side,
                tail_anchor_x=110.0,
                tail_width=cfg.BUBBLE_TAIL_WIDTH,
                tail_height=cfg.BUBBLE_TAIL_HEIGHT,
                border_pad=3.0,
                corner_steps=cfg.BUBBLE_CORNER_STEPS,
            )
            self.assertEqual(len(pts) % 2, 0)
            xs = pts[0::2]
            ys = pts[1::2]
            total_w = math.ceil(220 + 6.0)
            total_h = math.ceil(70 + cfg.BUBBLE_TAIL_HEIGHT + 6.0)
            self.assertGreaterEqual(min(xs), 0.0)
            self.assertLessEqual(max(xs), float(total_w))
            self.assertGreaterEqual(min(ys), 0.0)
            self.assertLessEqual(max(ys), float(total_h))
            if tail_side == "bottom":
                self.assertAlmostEqual(max(ys), y1 + cfg.BUBBLE_TAIL_HEIGHT, places=1)
                self.assertAlmostEqual(min(ys), y0, places=1)
            else:
                self.assertAlmostEqual(min(ys), y0 - cfg.BUBBLE_TAIL_HEIGHT, places=1)
                self.assertAlmostEqual(max(ys), y1, places=1)

        # Tail side switches cleanly between above-pet and below-pet placements
        side_above, ratio_center = bubble_view.compute_tail_placement(
            pet_x=500, pet_y=400, pet_w=200, pet_h=200, bx=480, by=280, bw=240, bh=90
        )
        self.assertEqual(side_above, "bottom")
        self.assertAlmostEqual(ratio_center, 0.5, places=2)

        side_below, _ = bubble_view.compute_tail_placement(
            pet_x=500, pet_y=20, pet_w=200, pet_h=200, bx=480, by=228, bw=240, bh=90
        )
        self.assertEqual(side_below, "top")

        # Pet near left/right edge shifts tail anchor toward pet and stays clamped in [0.18, 0.82]
        _, ratio_left = bubble_view.compute_tail_placement(
            pet_x=0, pet_y=400, pet_w=200, pet_h=200, bx=180, by=280, bw=240, bh=90
        )
        _, ratio_right = bubble_view.compute_tail_placement(
            pet_x=1000, pet_y=400, pet_w=200, pet_h=200, bx=700, by=280, bw=240, bh=90
        )
        self.assertAlmostEqual(ratio_left, 0.18, places=4)
        self.assertAlmostEqual(ratio_right, 0.82, places=4)

    def test_2_truncate_bubble_text_measure_and_fallback(self) -> None:
        """Truncation works with real Font.measure (unclipped Vietnamese caps) and approx fallback."""
        # Fallback mode (no Tk font)
        short_out, short_trunc = bubble_view.truncate_bubble_text("Xin chào Pebble!")
        self.assertEqual(short_out, "Xin chào Pebble!")
        self.assertFalse(short_trunc)

        long_text = (
            "ẨM THỰC Ở ĐÂY ỔN ÁP QUÁ! Hôm nay con học được rất nhiều điều thú vị "
            "từ bạn về những con mèo, bầu trời xanh và tiếng mưa rơi buổi chiều. "
            "Nếu bạn rảnh thì cứ kể thêm chuyện cho con nghe nữa nhé!"
        )
        fb_out, fb_trunc = bubble_view.truncate_bubble_text(long_text, measure_fn=None)
        self.assertTrue(fb_trunc)
        self.assertTrue(fb_out.endswith("…"))
        self.assertLessEqual(len(fb_out.split("\n")), cfg.BUBBLE_MAX_LINES)
        self.assertLessEqual(len(fb_out), cfg.BUBBLE_MAX_CHARS)

        # Real tkinter.font.Font.measure mode
        root = tk.Tk()
        root.withdraw()
        try:
            fnt = tkfont.Font(root=root, family=cfg.BUBBLE_FONT_FAMILY, size=-cfg.BUBBLE_FONT_BASE_PX)
            meas_out, meas_trunc = bubble_view.truncate_bubble_text(
                "Ẩ Ở Ứ Ế Ổ! " + long_text,
                max_lines=cfg.BUBBLE_MAX_LINES,
                max_chars=cfg.BUBBLE_MAX_CHARS,
                max_width_px=cfg.BUBBLE_MAX_WIDTH,
                measure_fn=fnt.measure,
            )
            self.assertTrue(meas_trunc)
            self.assertTrue(meas_out.endswith("…"))
            lines = meas_out.split("\n")
            self.assertLessEqual(len(lines), cfg.BUBBLE_MAX_LINES)
            self.assertLessEqual(len(meas_out), cfg.BUBBLE_MAX_CHARS)
            for ln in lines:
                self.assertLessEqual(fnt.measure(ln), cfg.BUBBLE_MAX_WIDTH)

            # Verify padding cushion fits uppercase Vietnamese stacked diacritics
            ascent = int(fnt.metrics("ascent"))
            linespace = int(fnt.metrics("linespace"))
            self.assertGreater(linespace, 0)
            self.assertGreaterEqual(cfg.BUBBLE_PAD_Y, 10)
            self.assertGreaterEqual(ascent + cfg.BUBBLE_PAD_Y, cfg.BUBBLE_FONT_BASE_PX)
        finally:
            root.destroy()

    def test_3_duration_formula_and_action_hold_30s(self) -> None:
        """Duration scales linearly with floor 4s/ceiling 12s; action hold is 30s while engine TTL stays 60s."""
        self.assertEqual(bubble_view.compute_bubble_duration_ms("hi", has_actions=False), 4000)
        self.assertEqual(
            bubble_view.compute_bubble_duration_ms("a" * 80, has_actions=False),
            3500 + 55 * 80,
        )
        self.assertEqual(bubble_view.compute_bubble_duration_ms("a" * 500, has_actions=False), 12000)

        hold_n, fade_n = bubble_view.compute_hold_and_fade_ms("a" * 80, has_actions=False)
        self.assertEqual(fade_n, 1000)
        self.assertEqual(hold_n + fade_n, 3500 + 55 * 80)

        # Q3: action bubbles hold 30s before 1s fade; engine CORRECTION_TTL_SECONDS remains 60.0s
        hold_a, fade_a = bubble_view.compute_hold_and_fade_ms("ok", has_actions=True)
        self.assertEqual(hold_a, 30000)
        self.assertEqual(fade_a, 1000)
        self.assertEqual(CORRECTION_TTL_SECONDS, 60.0)

    def test_4_bubble_state_controller_injected_clock(self) -> None:
        """BubbleStateController runs deterministically on injected clock with Q5 click rules."""
        now = [100.0]
        ctrl = bubble_view.BubbleStateController(clock=lambda: now[0])
        self.assertEqual(ctrl.state, "hidden")

        # Show normal bubble -> hold -> fade -> hidden
        hold_ms = ctrl.show("Xin chào", has_actions=False)
        self.assertEqual(ctrl.state, "shown")
        self.assertEqual(ctrl.alpha, 1.0)
        self.assertFalse(ctrl.show_close_x)
        self.assertEqual(hold_ms, bubble_view.compute_bubble_duration_ms("Xin chào", has_actions=False) - 1000)

        self.assertTrue(ctrl.begin_fade())
        self.assertEqual(ctrl.state, "fading")
        now[0] += 0.5  # halfway through 1s fade
        alpha_mid, done = ctrl.step_fade()
        self.assertFalse(done)
        self.assertAlmostEqual(alpha_mid, 0.5, places=3)

        # Hover during fade restores alpha=1.0 and shows ×
        self.assertTrue(ctrl.on_hover_enter())
        self.assertEqual(ctrl.state, "hover_hold")
        self.assertEqual(ctrl.alpha, 1.0)
        self.assertTrue(ctrl.show_close_x)

        # Leave restarts hold countdown from scratch
        now[0] += 5.0
        restarted_hold = ctrl.on_hover_leave()
        self.assertEqual(restarted_hold, hold_ms)
        self.assertEqual(ctrl.state, "shown")
        self.assertFalse(ctrl.show_close_x)

        # Complete fade
        self.assertTrue(ctrl.begin_fade())
        now[0] += 1.0
        alpha_end, done_end = ctrl.step_fade()
        self.assertTrue(done_end)
        self.assertEqual(alpha_end, 0.0)
        self.assertEqual(ctrl.state, "hidden")

        # Replace active/fading bubble cleanly
        ctrl.show("Tin cũ", has_actions=False)
        ctrl.begin_fade()
        now[0] += 0.7
        ctrl.step_fade()
        ctrl.show("Tin mới", has_actions=False)
        self.assertEqual(ctrl.state, "shown")
        self.assertEqual(ctrl.alpha, 1.0)

        # Q5: normal bubble closes on body click OR ×
        self.assertTrue(ctrl.on_body_click())
        self.assertEqual(ctrl.state, "hidden")

        ctrl.show("Tin thường 2", has_actions=False)
        self.assertTrue(ctrl.on_close_click())
        self.assertEqual(ctrl.state, "hidden")

        # Q5: action bubble ignores body click, closes ONLY on ×
        hold_act = ctrl.show("Câu trả lời", has_actions=True)
        self.assertEqual(hold_act, 30000)
        self.assertFalse(ctrl.on_body_click())
        self.assertEqual(ctrl.state, "shown")
        self.assertTrue(ctrl.on_close_click())
        self.assertEqual(ctrl.state, "hidden")

    def test_5_real_tk_bubble_no_focus_steal_and_noactivate(self) -> None:
        """Real PetBodyWindow bubble keeps Entry focus, sets WS_EX_NOACTIVATE, avoids input_win."""
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.init_schema(conn)
            eng = Engine(conn, debug=False)
            win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
            try:
                win._show_input_popup()
                win.root.update()
                self.assertIs(win.root.focus_get(), win.entry)

                for kind, data in (
                    ("info", None),
                    ("chat_reply", None),
                    ("chat_unknown", None),
                    ("ask_word", "mèo"),
                    ("rule_reaction", None),
                ):
                    win._show_bubble("Ẩ Ở Ứ Ế Ổ! Câu thử nghiệm giữ focus.", kind=kind, data=data)
                    win.root.update()
                    self.assertIs(win.root.focus_get(), win.entry, f"focus stolen on kind={kind}")
                    self.assertEqual(win.bubble_canvas.cget("bg"), cfg.TRANSPARENT_KEY)
                    self.assertEqual(win.bubble_actions.cget("bg"), cfg.COLOR_BUBBLE_BG)
                    self.assertAlmostEqual(float(win.bubble_win.wm_attributes("-alpha")), 1.0, places=2)

                    # Verify non-overlap with input_win when both mapped
                    inp_rect = win._get_input_outer_rect()
                    if inp_rect is not None:
                        bx = win.bubble_win.winfo_x()
                        by = win.bubble_win.winfo_y()
                        bw = win._bubble_w
                        bh = win._bubble_h
                        ax1, ay1, ax2, ay2 = inp_rect
                        overlaps = (bx < ax2) and ((bx + bw) > ax1) and (by < ay2) and ((by + bh) > ay1)
                        self.assertFalse(overlaps, f"bubble overlaps input_win on kind={kind}")

                if os.name == "nt":
                    self.assertTrue(bubble_view.has_noactivate_style(win.bubble_win))

                # Action buttons stay inside the cream body polygon bounds (never on TRANSPARENT_KEY)
                win._show_bubble("Từ này là gì ạ?", kind="ask_word", data="hoa")
                win.root.update()
                self.assertEqual(len(win.bubble_actions.winfo_children()), 3)
                for btn in win.bubble_actions.winfo_children():
                    self.assertEqual(btn.cget("bg"), cfg.BUBBLE_PILL_BG)

                # Truncation flag recorded for 4e.2
                win._show_bubble("rất dài " * 40, kind="info", data=None)
                win.root.update()
                self.assertTrue(win._bubble_was_truncated)
                self.assertTrue(win._bubble_display_text.endswith("…"))
            finally:
                win.close()
                conn.close()

    def test_6_left_drag_calls_reposition_popups(self) -> None:
        """Condition h: _on_left_drag delegates popup positioning to _reposition_popups()."""
        win = object.__new__(PetBodyWindow)
        win._drag_origin = (100, 100, 500, 500)
        win._drag_moved = False
        win._is_moving = True
        win._tilt_offset = 5.0
        win._canvas_size = 200
        win._pet_x = 500
        win._pet_y = 500
        win.climb = mock.MagicMock()
        win.root = mock.MagicMock()
        win._work_area = lambda: (0, 0, 1366, 728)  # type: ignore[method-assign]
        win._reposition_popups = mock.MagicMock()  # type: ignore[method-assign]

        evt = mock.MagicMock()
        evt.x_root = 130
        evt.y_root = 120
        win._on_left_drag(evt)
        self.assertTrue(win._drag_moved)
        win._reposition_popups.assert_called_once()

    def test_7_no_debug_or_preview_leak_in_production_ui(self) -> None:
        """Condition i: no preview/debug hooks added in ui/bubble_view.py; APP_VERSION follows semver."""
        self.assertRegex(app_paths.APP_VERSION, r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")
        bv_src = (PROJECT_DIR / "ui" / "bubble_view.py").read_text(encoding="utf-8")
        self.assertNotIn("focus_force", bv_src)
        self.assertNotIn("capture_preview", bv_src)
        self.assertNotIn("debug_panel", bv_src)


if __name__ == "__main__":
    unittest.main()
