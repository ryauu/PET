"""Unit tests for Slice 4c.1.1.1: debug climb/slip under preview_active, reset guards, block reasons."""

from __future__ import annotations

import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.body_state import BodyState
from core.engine import Engine
from mind import expressions
from storage import db, queries
from ui import climb_motion as cm
from ui import ui_config as cfg
from ui.debug_panel import DebugPreviewController
from ui.pet_body import PetBodyWindow


def _make_stub_window(
    *,
    real_state: BodyState,
    preview_primary: str | None = None,
    preview_tags: tuple[str, ...] = (),
    allow_climb: bool = True,
    playful_climb: bool = True,
) -> PetBodyWindow:
    """Create a lightweight PetBodyWindow instance without opening Tk windows."""
    win = object.__new__(PetBodyWindow)
    win._closed = False
    win._hidden = False
    win._is_moving = False
    win._tilt_offset = 0.0
    win._pet_x = 100
    win._pet_y = 600
    win._canvas_size = 200
    win._allow_window_climb = allow_climb
    win._playful_climb = playful_climb
    win._current_state = real_state
    win.preview = DebugPreviewController()
    if preview_primary is not None:
        win.preview.set_preview(preview_primary, preview_tags)
    win.climb = cm.ClimbController(rng=random.Random(7))
    win._work_area = lambda: (0, 0, 1000, 800)  # type: ignore[method-assign]
    win.root = mock.MagicMock()
    win.bubble_win = mock.MagicMock()
    win.bubble_actions = mock.MagicMock()
    win.bubble_actions.winfo_children.return_value = []
    win.input_win = mock.MagicMock()
    win.teach_frame = mock.MagicMock()
    win._hide_teach_box = mock.MagicMock()  # type: ignore[method-assign]
    win.restore_win = mock.MagicMock()
    win.painter = mock.MagicMock()
    win.debug_panel = None
    win.character_dialog = None
    win.on_close = None
    win._anim_timer_id = None
    win._bubble_timer_id = None
    win.render = mock.MagicMock()  # type: ignore[method-assign]
    return win


class TestSlice4c111(unittest.TestCase):
    def test_1_debug_climb_runs_through_preview_and_skips_cooldown_for_all_positive_states(self) -> None:
        """debug_forced=True climbs through preview_active=True & high cooldown for all 5 positive/neutral states."""
        work_area = (0, 0, 1000, 800)
        for primary in ("vui", "phan_khich", "to_mo", "hanh_dien", "binh_thuong"):
            st = BodyState.from_expression_dict(expressions.get_expression(primary))
            ctrl = cm.ClimbController(rng=random.Random(101))
            ctrl.state.idle_cooldown_left_sec = 999.0
            nx, ny = ctrl.start_climb(20, 600, 200, work_area, debug_forced=True)
            self.assertEqual(ctrl.state.mode, "climb_up")
            self.assertTrue(ctrl.state.debug_forced)
            self.assertEqual(ctrl.state.debug_slip_after_sec, 0.0)

            saw_climb_down = False
            for _ in range(400):
                nx, ny = ctrl.step(
                    0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=work_area,
                    state=st, allow_climb=True, playful_climb=False,
                    is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
                )
                if ctrl.state.mode == "climb_down":
                    saw_climb_down = True
                if ctrl.state.mode == "idle":
                    break
            self.assertTrue(saw_climb_down, f"{primary} never transitioned to climb_down under preview")
            self.assertEqual(ctrl.state.mode, "idle")
            self.assertFalse(ctrl.state.debug_forced)
            self.assertEqual(ctrl.state.debug_slip_after_sec, 0.0)

    def test_2_debug_climb_then_slip_starts_high_climbs_then_slips_lands_and_recovers(self) -> None:
        """start_debug_climb_then_slip climbs from safe height, auto-slips after CLIMB_DEBUG_SLIP_AFTER_SEC, recovers."""
        work_area = (0, 0, 1000, 800)
        floor_y = 600
        min_expected_height = cfg.CLIMB_FALL_MIN_HEIGHT_PX + cfg.CLIMB_DEBUG_SLIP_HEIGHT_PAD_PX
        for primary, expected_style in (
            ("vui", "laugh_bounce"),
            ("phan_khich", "laugh_bounce"),
            ("to_mo", "look_up"),
            ("hanh_dien", "brush_off"),
            ("binh_thuong", "brush_off"),
        ):
            st = BodyState.from_expression_dict(expressions.get_expression(primary))
            ctrl = cm.ClimbController(rng=random.Random(55))
            nx, ny = ctrl.start_debug_climb_then_slip(10, 600, 200, work_area)
            self.assertEqual(ctrl.state.mode, "climb_up")
            self.assertTrue(ctrl.state.debug_forced)
            self.assertAlmostEqual(ctrl.state.debug_slip_after_sec, cfg.CLIMB_DEBUG_SLIP_AFTER_SEC, places=6)
            self.assertGreaterEqual(floor_y - ny, min_expected_height)

            seen_modes = [ctrl.state.mode]
            seen_style = ""
            # Even with playful_climb=False AND preview_active=True, debug slip finishes cleanly.
            for _ in range(200):
                nx, ny = ctrl.step(
                    0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=work_area,
                    state=st, allow_climb=True, playful_climb=False,
                    is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
                )
                if ctrl.state.mode not in seen_modes:
                    seen_modes.append(ctrl.state.mode)
                if ctrl.state.mode == "recover":
                    seen_style = ctrl.state.recover_style
                if ctrl.state.mode == "idle":
                    break
            self.assertIn("climb_up", seen_modes)
            self.assertIn("fall", seen_modes)
            self.assertIn("land", seen_modes)
            self.assertIn("recover", seen_modes)
            self.assertEqual(seen_style, expected_style)
            self.assertEqual(ctrl.state.mode, "idle")
            self.assertFalse(ctrl.state.debug_forced)
            self.assertEqual(ctrl.state.debug_slip_after_sec, 0.0)

    def test_3_all_five_reset_conditions_clear_debug_forced_and_slip_timer(self) -> None:
        """debug_forced & debug_slip_after_sec reset on: idle, drag, hide, allow_climb=False, and close()."""
        work_area = (0, 0, 1000, 800)
        st = BodyState.from_expression_dict(expressions.get_expression("vui"))

        # (1) Returning to idle naturally after climb
        ctrl = cm.ClimbController(rng=random.Random(1))
        nx, ny = ctrl.start_climb(0, 580, 200, work_area, debug_forced=True)
        ctrl.state.active_elapsed_sec = ctrl.state.active_limit_sec
        ctrl.state.mode = "climb_down"
        for _ in range(30):
            nx, ny = ctrl.step(
                0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=work_area,
                state=st, allow_climb=True, playful_climb=False,
                is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
            )
            if ctrl.state.mode == "idle":
                break
        self.assertEqual(ctrl.state.mode, "idle")
        self.assertFalse(ctrl.state.debug_forced)
        self.assertEqual(ctrl.state.debug_slip_after_sec, 0.0)

        # (2) Dragging
        ctrl.start_debug_climb_then_slip(0, 600, 200, work_area)
        ctrl.step(
            0.06, pet_x=0, pet_y=400, canvas_size=200, work_area=work_area,
            state=st, allow_climb=True, playful_climb=True,
            is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=True,
        )
        self.assertEqual(ctrl.state.mode, "idle")
        self.assertFalse(ctrl.state.debug_forced)
        self.assertEqual(ctrl.state.debug_slip_after_sec, 0.0)

        # (3) Hiding (both controller step(hidden=True) and PetBodyWindow.hide_pet())
        ctrl.start_debug_climb_then_slip(0, 600, 200, work_area)
        ctrl.step(
            0.06, pet_x=0, pet_y=400, canvas_size=200, work_area=work_area,
            state=st, allow_climb=True, playful_climb=True,
            is_walking=False, preview_active=True, input_open=False, hidden=True, dragging=False,
        )
        self.assertEqual(ctrl.state.mode, "idle")
        self.assertFalse(ctrl.state.debug_forced)
        self.assertEqual(ctrl.state.debug_slip_after_sec, 0.0)

        win_hide = _make_stub_window(real_state=st, preview_primary="vui")
        self.assertIsNone(win_hide.trigger_debug_slip())
        self.assertTrue(win_hide.climb.state.debug_forced)
        win_hide.hide_pet()
        self.assertEqual(win_hide.climb.state.mode, "idle")
        self.assertFalse(win_hide.climb.state.debug_forced)
        self.assertEqual(win_hide.climb.state.debug_slip_after_sec, 0.0)

        # (4) Disabling allow_window_climb (both controller and PetBodyWindow)
        ctrl.start_debug_climb_then_slip(0, 600, 200, work_area)
        ctrl.step(
            0.06, pet_x=0, pet_y=400, canvas_size=200, work_area=work_area,
            state=st, allow_climb=False, playful_climb=True,
            is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
        )
        self.assertFalse(ctrl.state.debug_forced)
        self.assertEqual(ctrl.state.debug_slip_after_sec, 0.0)
        self.assertEqual(ctrl.state.mode, "idle")

        # (5) Closing window (PetBodyWindow.close())
        win_close = _make_stub_window(real_state=st, preview_primary="vui")
        self.assertIsNone(win_close.trigger_debug_slip())
        self.assertTrue(win_close.climb.state.debug_forced)
        win_close.close()
        self.assertEqual(win_close.climb.state.mode, "idle")
        self.assertFalse(win_close.climb.state.debug_forced)
        self.assertEqual(win_close.climb.state.debug_slip_after_sec, 0.0)

    def test_4_five_negative_states_still_blocked_with_clear_reason_text(self) -> None:
        """All 5 negative states stay blocked using preview.resolve(...) and return explicit reason strings."""
        neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        sad = BodyState.from_expression_dict(expressions.get_expression("buon"))

        for primary, tags in (
            ("binh_thuong", ("met",)),
            ("so_set", ()),
            ("doi", ()),
            ("buon", ()),
            ("tui", ()),
        ):
            win = _make_stub_window(real_state=neutral, preview_primary=primary, preview_tags=tags)
            msg_climb = win.trigger_debug_climb()
            msg_slip = win.trigger_debug_slip()
            self.assertIsInstance(msg_climb, str)
            self.assertTrue(msg_climb)
            self.assertIsInstance(msg_slip, str)
            self.assertTrue(msg_slip)
            self.assertEqual(win.climb.state.mode, "idle")
            self.assertFalse(win.climb.state.debug_forced)

        # Conversely: real DB is 'buon', but preview preset is 'vui' -> debug buttons allowed!
        win_override = _make_stub_window(real_state=sad, preview_primary="vui")
        self.assertIsNone(win_override.trigger_debug_climb())
        self.assertEqual(win_override.climb.state.mode, "climb_up")
        self.assertTrue(win_override.climb.state.debug_forced)

    def test_5_natural_auto_climb_still_frozen_during_preview_and_zero_db_side_effects(self) -> None:
        """Non-debug preview still freezes cooldown and blocks auto-climb; debug climb-then-slip writes 0 DB rows."""
        st_exc = BodyState.from_expression_dict(expressions.get_expression("phan_khich"))
        ctrl = cm.ClimbController(rng=random.Random(19))
        ctrl.state.idle_cooldown_left_sec = 0.5
        ctrl.step(
            5.0, pet_x=10, pet_y=600, canvas_size=200, work_area=(0, 0, 1000, 800),
            state=st_exc, allow_climb=True, playful_climb=True,
            is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
        )
        self.assertEqual(ctrl.state.mode, "idle")
        self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, 0.5, places=6)

        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "test.db")
            db.init_schema(conn)
            try:
                engine = Engine(conn)
                before_stress = dict(queries.get_stress_row(conn)) if queries.get_stress_row(conn) else None
                before_pos = dict(queries.get_positive_emotions_row(conn)) if queries.get_positive_emotions_row(conn) else None
                before_diary = queries.get_diary_event_count(conn)
                st = engine.get_body_state()

                nx, ny = ctrl.start_debug_climb_then_slip(10, 600, 200, (0, 0, 1000, 800))
                for _ in range(200):
                    nx, ny = ctrl.step(
                        0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=(0, 0, 1000, 800),
                        state=st, allow_climb=True, playful_climb=True,
                        is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
                    )
                    if ctrl.state.mode == "idle":
                        break

                after_stress = dict(queries.get_stress_row(conn)) if queries.get_stress_row(conn) else None
                after_pos = dict(queries.get_positive_emotions_row(conn)) if queries.get_positive_emotions_row(conn) else None
                self.assertEqual(after_stress, before_stress)
                self.assertEqual(after_pos, before_pos)
                self.assertEqual(queries.get_diary_event_count(conn), before_diary)
            finally:
                conn.close()

    def test_6_allow_window_climb_false_blocks_debug_buttons_and_reports_reason(self) -> None:
        """allow_window_climb=False blocks both debug buttons with a clear Vietnamese reason string."""
        happy = BodyState.from_expression_dict(expressions.get_expression("vui"))
        win = _make_stub_window(real_state=happy, preview_primary="vui", allow_climb=False)
        msg_climb = win.trigger_debug_climb()
        msg_slip = win.trigger_debug_slip()
        self.assertEqual(msg_climb, "Đã tắt Cho phép leo/treo cửa sổ.")
        self.assertEqual(msg_slip, "Đã tắt Cho phép leo/treo cửa sổ.")
        self.assertEqual(win.climb.state.mode, "idle")
        self.assertFalse(win.climb.state.debug_forced)


if __name__ == "__main__":
    unittest.main()
