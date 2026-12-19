"""Unit tests for Slice 4c.1.2: dynamic floor (taskbar / auto-hide / F11 fullscreen), anti-flicker, debug toggle."""

from __future__ import annotations

import ast
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.body_state import BodyState
from core.engine import Engine
from mind import expressions
from sensors import screen_workarea as sw
from storage import db, queries
from ui import climb_motion as cm
from ui import ui_config as cfg
from ui.debug_panel import DebugPreviewController
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


def _make_stub_window(
    *,
    real_state: BodyState,
    work_area: tuple[int, int, int, int] = (0, 0, 1366, 728),
    preview_primary: str | None = None,
    preview_tags: tuple[str, ...] = (),
    allow_climb: bool = True,
    playful_climb: bool = True,
) -> PetBodyWindow:
    win = object.__new__(PetBodyWindow)
    win._closed = False
    win._hidden = False
    win._is_moving = False
    win._tilt_offset = 0.0
    win._canvas_size = 200
    win._pet_x = 100
    win._pet_y = work_area[3] - 200
    win._allow_window_climb = allow_climb
    win._playful_climb = playful_climb
    win._debug_floor_override = False
    win._deferred_floor_change = False
    win._drag_origin = None
    win._drag_moved = False
    win._last_floor_poll_mono = 0.0
    win._current_state = real_state
    win.preview = DebugPreviewController()
    if preview_primary is not None:
        win.preview.set_preview(preview_primary, preview_tags)
    win.climb = cm.ClimbController(rng=random.Random(7))
    win.floor_tracker = cm.FloorTracker(work_area)
    win.root = mock.MagicMock()
    win.root.winfo_screenwidth.return_value = 1366
    win.root.winfo_screenheight.return_value = 768
    win.bubble_win = mock.MagicMock()
    win.bubble_win.winfo_ismapped.return_value = False
    win.bubble_actions = mock.MagicMock()
    win.bubble_actions.winfo_children.return_value = []
    win.input_win = mock.MagicMock()
    win.input_win.winfo_ismapped.return_value = False
    win.input_win.winfo_reqheight.return_value = 76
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


class TestSlice4c12(unittest.TestCase):
    def test_1_static_privacy_and_64bit_ctypes_declarations_in_screen_workarea(self) -> None:
        """sensors/screen_workarea.py uses geometry-only APIs with explicit 64-bit argtypes/restype."""
        src = (PROJECT_DIR / "sensors" / "screen_workarea.py").read_text(encoding="utf-8")
        forbidden_tokens = (
            "GetWindowText",
            "GetWindowThreadProcessId",
            "SetWindowsHookEx",
            "GetAsyncKeyState",
            "BitBlt",
            "PrintWindow",
            "ImageGrab",
            "OpenProcess",
            "EnumProcesses",
            "GetModuleFileName",
            "SELECT ",
            ".execute(",
        )
        for token in forbidden_tokens:
            self.assertNotIn(token, src, f"Forbidden token found in screen_workarea.py: {token}")

        # Verify every Win32 user32 attribute called has explicit argtypes and restype set.
        tree = ast.parse(src)
        assigned_argtypes: set[str] = set()
        assigned_restype: set[str] = set()
        called_user32: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if (
                        isinstance(tgt, ast.Attribute)
                        and isinstance(tgt.value, ast.Attribute)
                        and isinstance(tgt.value.value, ast.Name)
                        and tgt.value.value.id == "user32"
                    ):
                        if tgt.attr == "argtypes":
                            assigned_argtypes.add(tgt.value.attr)
                        elif tgt.attr == "restype":
                            assigned_restype.add(tgt.value.attr)
            elif isinstance(node, ast.Call):
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "user32"
                ):
                    called_user32.add(func.attr)

        self.assertTrue(called_user32)
        for fn in called_user32:
            self.assertIn(fn, assigned_argtypes, f"user32.{fn} missing argtypes")
            self.assertIn(fn, assigned_restype, f"user32.{fn} missing restype")

    def test_2_effective_work_area_taskbar_autohide_f11_other_monitor_and_error_fallback(self) -> None:
        """resolve_effective_work_area handles taskbar, auto-hide, F11, and SPI fallback on error."""
        mon = (0, 0, 1366, 768)
        work_bar = (0, 0, 1366, 728)
        work_auto = (0, 0, 1366, 768)

        # Normal taskbar vs auto-hide taskbar vs F11 fullscreen
        self.assertEqual(sw.resolve_effective_work_area(mon, work_bar, fullscreen_active=False), work_bar)
        self.assertEqual(sw.resolve_effective_work_area(mon, work_auto, fullscreen_active=False), work_auto)
        self.assertEqual(sw.resolve_effective_work_area(mon, work_bar, fullscreen_active=True), mon)
        self.assertTrue(sw.is_rect_covering((0, 0, 1366, 768), mon, tolerance_px=2))
        self.assertTrue(sw.is_rect_covering((1, 0, 1365, 767), mon, tolerance_px=2))
        self.assertFalse(sw.is_rect_covering((0, 0, 1366, 728), mon, tolerance_px=2))
        # Secondary monitor fullscreen rect does not cover primary monitor.
        self.assertFalse(sw.is_rect_covering((1366, 0, 3286, 1080), mon, tolerance_px=2))

        # Fallback to SPI get_work_area() when get_primary_monitor_info raises or returns None.
        with (
            mock.patch.object(sw, "get_primary_monitor_info", side_effect=RuntimeError("boom")),
            mock.patch.object(sw, "get_work_area", return_value=work_bar) as spi_mock,
        ):
            self.assertEqual(sw.get_effective_work_area(), work_bar)
            spi_mock.assert_called_once()

        with (
            mock.patch.object(sw, "get_primary_monitor_info", return_value=(mon, work_bar)),
            mock.patch.object(sw, "is_primary_fullscreen_active", side_effect=RuntimeError("boom")),
            mock.patch.object(sw, "get_work_area", return_value=work_bar) as spi_mock,
        ):
            self.assertEqual(sw.get_effective_work_area(), work_bar)
            spi_mock.assert_called_once()

        # Normal fullscreen resolution path returns monitor rect.
        with (
            mock.patch.object(sw, "get_primary_monitor_info", return_value=(mon, work_bar)),
            mock.patch.object(sw, "is_primary_fullscreen_active", return_value=True),
        ):
            self.assertEqual(sw.get_effective_work_area(), mon)

    def test_3_floor_tracker_requires_confirm_polls_and_filters_alttab_flicker(self) -> None:
        """FLOOR_CONFIRM_POLLS=2 ignores 1-poll Alt+Tab flicker and confirms on 2 consecutive samples."""
        wa_a = (4, 4, 1362, 724)
        wa_b = (4, 4, 1362, 764)
        self.assertEqual(cfg.FLOOR_CONFIRM_POLLS, 2)
        tracker = cm.FloorTracker(wa_a)

        # Single-poll flicker A -> B -> A must not trigger any floor change.
        self.assertEqual(tracker.observe(wa_b), (False, wa_a, wa_a))
        self.assertEqual(tracker.observe(wa_a), (False, wa_a, wa_a))
        self.assertEqual(tracker.confirmed_work_area, wa_a)

        # Two consecutive polls A -> B -> B must confirm.
        self.assertEqual(tracker.observe(wa_b), (False, wa_a, wa_a))
        self.assertEqual(tracker.observe(wa_b), (True, wa_a, wa_b))
        self.assertEqual(tracker.confirmed_work_area, wa_b)

        # force_apply updates immediately without waiting for confirm_polls.
        self.assertEqual(tracker.force_apply(wa_a), (True, wa_b, wa_a))
        self.assertEqual(tracker.confirmed_work_area, wa_a)

    def test_4_floor_drop_works_in_all_emotions_including_negatives_and_ignores_climb_flags(self) -> None:
        """start_floor_drop falls/lands/recovers across all emotions even when climb flags are False & preview on."""
        wa_new = (0, 0, 1366, 768)
        expected_recover = {
            "vui": "laugh_bounce",
            "phan_khich": "laugh_bounce",
            "to_mo": "look_up",
            "hanh_dien": "brush_off",
            "binh_thuong": "brush_off",
            "buon": "sit_quiet",
            "tui": "sit_quiet",
            "doi": "sulk_recover",
            "so_set": "cower_recover",
        }
        cases = [(p, (), exp) for p, exp in expected_recover.items()] + [("binh_thuong", ("met",), "tired_recover")]
        for primary, tags, exp_style in cases:
            st = BodyState.from_expression_dict(expressions.get_expression(primary, tags))
            ctrl = cm.ClimbController(rng=random.Random(3))
            nx, ny = ctrl.start_floor_drop(100, 528, 200, wa_new)
            self.assertEqual(ctrl.state.mode, "fall")
            self.assertEqual(ctrl.state.fall_reason, "floor_drop")
            self.assertEqual(ctrl.current_effect(), "slip")

            saw_land = False
            saw_style = None
            for _ in range(120):
                nx, ny = ctrl.step(
                    0.06,
                    pet_x=nx,
                    pet_y=ny,
                    canvas_size=200,
                    work_area=wa_new,
                    state=st,
                    allow_climb=False,
                    playful_climb=False,
                    is_walking=False,
                    preview_active=True,
                    input_open=False,
                    hidden=False,
                    dragging=False,
                )
                if ctrl.state.mode == "land":
                    saw_land = True
                if ctrl.state.mode == "recover":
                    saw_style = ctrl.state.recover_style
                if ctrl.state.mode == "idle":
                    break
            self.assertTrue(saw_land, f"{primary}/{tags} skipped land on floor_drop")
            self.assertEqual(saw_style, exp_style, f"{primary}/{tags} recover mismatch")
            self.assertEqual(ctrl.state.mode, "idle")
            self.assertEqual(ny, 568)

        # Confirm zero DB/diary side effects.
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "test.db")
            db.init_schema(conn)
            try:
                engine = Engine(conn)
                before_s = dict(queries.get_stress_row(conn)) if queries.get_stress_row(conn) else None
                before_p = dict(queries.get_positive_emotions_row(conn)) if queries.get_positive_emotions_row(conn) else None
                before_d = queries.get_diary_event_count(conn)
                st = engine.get_body_state()
                ctrl = cm.ClimbController(rng=random.Random(1))
                nx, ny = ctrl.start_floor_drop(100, 528, 200, wa_new)
                for _ in range(100):
                    nx, ny = ctrl.step(
                        0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa_new,
                        state=st, allow_climb=False, playful_climb=False,
                        is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
                    )
                    if ctrl.state.mode == "idle":
                        break
                self.assertEqual(dict(queries.get_stress_row(conn)) if queries.get_stress_row(conn) else None, before_s)
                self.assertEqual(dict(queries.get_positive_emotions_row(conn)) if queries.get_positive_emotions_row(conn) else None, before_p)
                self.assertEqual(queries.get_diary_event_count(conn), before_d)
            finally:
                conn.close()

    def test_5_floor_change_rules_across_all_pet_modes(self) -> None:
        """Floor changes behave cleanly in idle, walk, climb, popups open, dragging, hidden, and floating."""
        wa_bar = (0, 0, 1366, 728)   # floor_y = 528 (canvas 200)
        wa_full = (0, 0, 1366, 768)  # floor_y = 568 (+40 px drop)
        wa_small = (0, 0, 1366, 740) # floor_y = 540 (+12 px < 20 px)

        # (a) Idle standing: floor drops 40px -> starts floor_drop
        ctrl = cm.ClimbController(rng=random.Random(1))
        nx, ny, mv, df = cm.apply_floor_change(
            ctrl, prev_work_area=wa_bar, new_work_area=wa_full,
            pet_x=100, pet_y=528, canvas_size=200, is_walking=False, dragging=False, hidden=False,
        )
        self.assertEqual((nx, ny, mv, df), (100, 528, False, False))
        self.assertEqual(ctrl.state.mode, "fall")
        self.assertEqual(ctrl.state.fall_reason, "floor_drop")

        # (b) Idle standing: floor rises -> pushes pet up cleanly
        ctrl.cancel_for_drag()
        nx, ny, mv, df = cm.apply_floor_change(
            ctrl, prev_work_area=wa_full, new_work_area=wa_bar,
            pet_x=100, pet_y=568, canvas_size=200, is_walking=True, dragging=False, hidden=False,
        )
        self.assertEqual((nx, ny, mv, df), (100, 528, True, False))
        self.assertEqual(ctrl.state.mode, "idle")

        # (c) Idle standing: tiny drop (< FLOOR_DROP_MIN_PX) -> snaps without falling
        nx, ny, mv, df = cm.apply_floor_change(
            ctrl, prev_work_area=wa_bar, new_work_area=wa_small,
            pet_x=100, pet_y=528, canvas_size=200, is_walking=False, dragging=False, hidden=False,
        )
        self.assertEqual((nx, ny, mv, df), (100, 540, False, False))
        self.assertEqual(ctrl.state.mode, "idle")

        # (d) Floating pet above old floor stays floating (pending 4c.1.3)
        nx, ny, mv, df = cm.apply_floor_change(
            ctrl, prev_work_area=wa_bar, new_work_area=wa_full,
            pet_x=100, pet_y=300, canvas_size=200, is_walking=False, dragging=False, hidden=False,
        )
        self.assertEqual((nx, ny, mv, df), (100, 300, False, False))
        self.assertEqual(ctrl.state.mode, "idle")

        # (e) Walking: floor drop stops walk & starts floor_drop
        nx, ny, mv, df = cm.apply_floor_change(
            ctrl, prev_work_area=wa_bar, new_work_area=wa_full,
            pet_x=200, pet_y=528, canvas_size=200, is_walking=True, dragging=False, hidden=False,
        )
        self.assertFalse(mv)
        self.assertEqual(ctrl.state.mode, "fall")
        self.assertEqual(ctrl.state.fall_reason, "floor_drop")

        # (f) Climbing: cancels climb then handles against new floor
        ctrl.start_climb(0, 300, 200, wa_bar)
        nx, ny, mv, df = cm.apply_floor_change(
            ctrl, prev_work_area=wa_bar, new_work_area=wa_full,
            pet_x=0, pet_y=300, canvas_size=200, is_walking=False, dragging=False, hidden=False,
        )
        self.assertEqual(ctrl.state.mode, "fall")
        self.assertEqual(ctrl.state.fall_reason, "floor_drop")

        # (g) Dragging: defers until release; release pushes up only if below new floor
        happy = BodyState.from_expression_dict(expressions.get_expression("vui"))
        win = _make_stub_window(real_state=happy, work_area=wa_full)
        win._pet_y = 568
        win._drag_origin = (100, 568, 100, 568)
        win._drag_moved = True
        win.floor_tracker.force_apply(wa_bar)
        win._apply_confirmed_floor(wa_full, wa_bar)
        self.assertTrue(win._deferred_floor_change)
        self.assertEqual(win._pet_y, 568)  # still untouched while dragging
        win._on_left_release(mock.MagicMock())
        self.assertFalse(win._deferred_floor_change)
        self.assertEqual(win._pet_y, 528)  # pushed up on release

        # (h) Hidden: cancels motion and snaps silently without starting drop animation
        ctrl.start_climb(0, 528, 200, wa_bar)
        nx, ny, mv, df = cm.apply_floor_change(
            ctrl, prev_work_area=wa_bar, new_work_area=wa_full,
            pet_x=0, pet_y=528, canvas_size=200, is_walking=False, dragging=False, hidden=True,
        )
        self.assertEqual(ctrl.state.mode, "idle")
        self.assertEqual(ny, 568)

        # (i) Bubble / input open: stays open and repositions when floor moves
        win_pop = _make_stub_window(real_state=happy, work_area=wa_full)
        win_pop._pet_y = 568
        win_pop.bubble_win.winfo_ismapped.return_value = True
        win_pop.bubble_win.winfo_width.return_value = 180
        win_pop.bubble_win.winfo_height.return_value = 60
        win_pop.input_win.winfo_ismapped.return_value = True
        win_pop.floor_tracker.force_apply(wa_bar)
        win_pop._apply_confirmed_floor(wa_full, wa_bar)
        self.assertEqual(win_pop._pet_y, 528)
        win_pop.bubble_win.geometry.assert_called()
        win_pop.input_win.geometry.assert_called()

    def test_6_debug_floor_toggle_works_through_preview_positive_negative_and_resets_on_close(self) -> None:
        """Debug floor toggle works under preview_active for positive & negative emotions and resets on close."""
        mon = (0, 0, 1366, 768)
        work_bar = (0, 0, 1366, 728)
        for primary in ("vui", "doi", "buon"):
            st = BodyState.from_expression_dict(expressions.get_expression(primary))
            win = _make_stub_window(real_state=st, work_area=(4, 4, 1362, 724), preview_primary=primary)
            with (
                mock.patch.object(sw, "get_effective_work_area", return_value=work_bar),
                mock.patch.object(sw, "get_primary_monitor_info", return_value=(mon, work_bar)),
            ):
                label_on = win.toggle_debug_floor()
                self.assertTrue(win._debug_floor_override)
                self.assertIn("Mép dưới", label_on)
                self.assertEqual(win.floor_tracker.confirmed_work_area[3], 764)
                self.assertEqual(win.climb.state.mode, "fall")
                self.assertEqual(win.climb.state.fall_reason, "floor_drop")

                # Reset via close() clears override flag cleanly
                win.close()
                self.assertFalse(win._debug_floor_override)
                self.assertEqual(win.climb.state.mode, "idle")


if __name__ == "__main__":
    unittest.main()
