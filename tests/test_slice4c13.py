"""Unit tests for Slice 4c.1.3: drag-drop falling, 10-emotion down/get_up/react, Q1 glide, edge cases."""

from __future__ import annotations

import inspect
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.body_state import BodyState
from core.engine import Engine
from mind import expressions
from storage import db, queries
from ui import character_painter as cp
from ui import climb_motion as cm
from ui import pet_canvas
from ui import ui_config as cfg
from ui.debug_panel import DebugPreviewController
from ui.pet_body import PetBodyWindow


class _RecorderCanvas:
    def __init__(self, width: int = 200) -> None:
        self.width = int(width)
        self.items: list[dict[str, object]] = []

    def cget(self, key: str) -> str:
        return str(self.width) if key in ("width", "height") else ""

    def delete(self, _tag: str) -> None:
        self.items.clear()

    def create_polygon(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "polygon", "args": args, **kwargs})
        return len(self.items)

    def create_line(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "line", "args": args, **kwargs})
        return len(self.items)

    def create_oval(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "oval", "args": args, **kwargs})
        return len(self.items)

    def create_image(self, *args: object, **kwargs: object) -> int:
        self.items.append({"kind": "image", "args": args, **kwargs})
        return len(self.items)


class _DummyPhoto:
    def __init__(self, img: object) -> None:
        self.size = getattr(img, "size", (200, 200))


def _make_stub_window(
    *,
    real_state: BodyState,
    work_area: tuple[int, int, int, int] = (4, 4, 1362, 724),
    preview_primary: str | None = None,
    preview_tags: tuple[str, ...] = (),
    allow_climb: bool = False,
    playful_climb: bool = False,
    drop_fall: bool = True,
) -> PetBodyWindow:
    win = object.__new__(PetBodyWindow)
    win._closed = False
    win._hidden = False
    win._is_moving = False
    win._tilt_offset = 0.0
    win._canvas_size = 200
    win._pet_x = 200
    win._pet_y = work_area[3] - 200
    win._allow_window_climb = allow_climb
    win._playful_climb = playful_climb
    win._drop_fall = drop_fall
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
    win._toggle_input_popup = mock.MagicMock()  # type: ignore[method-assign]
    win.restore_win = mock.MagicMock()
    win.painter = mock.MagicMock()
    win.debug_panel = None
    win.character_dialog = None
    win.on_close = None
    win._anim_timer_id = None
    win._bubble_timer_id = None
    win.render = mock.MagicMock()  # type: ignore[method-assign]
    return win


class TestSlice4c13(unittest.TestCase):
    def test_1_drop_fall_flag_independence_and_q1_gentle_glide(self) -> None:
        """drop_fall persists independently of allow_window_climb; False glides gently without tumbling."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(
                json.dumps({"db_path": "storage/mind.db", "allow_window_climb": False, "playful_climb": False}),
                encoding="utf-8",
            )
            self.assertTrue(cm.load_drop_fall(cfg_path))
            cm.save_drop_fall(False, cfg_path)
            self.assertFalse(cm.load_drop_fall(cfg_path))
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["allow_window_climb"], False)
            self.assertEqual(raw["playful_climb"], False)
            self.assertEqual(raw["drop_fall"], False)

        # Q1: drop_fall=False glides smoothly down to floor with NO fall/land/recover, preserving cooldown.
        happy = BodyState.from_expression_dict(expressions.get_expression("vui"))
        win = _make_stub_window(real_state=happy, allow_climb=False, playful_climb=False, drop_fall=False)
        win.climb.state.idle_cooldown_left_sec = 42.0
        win._pet_y = 200
        win._drag_origin = (200, 200, 200, 200)
        win._drag_moved = True
        win._on_left_release(mock.MagicMock())
        self.assertEqual(win.climb.state.mode, "glide")
        self.assertEqual(win.climb.current_effect(), "")

        nx, ny = win._pet_x, win._pet_y
        for _ in range(100):
            nx, ny = win.climb.step(
                0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=win._work_area(),
                state=happy, allow_climb=False, playful_climb=False,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            if win.climb.state.mode == "idle":
                break
        self.assertEqual(win.climb.state.mode, "idle")
        self.assertEqual(ny, win._work_area()[3] - 200)
        self.assertAlmostEqual(win.climb.state.idle_cooldown_left_sec, 42.0, places=6)

    def test_2_drop_physics_frame_counts_and_dynamic_mid_fall_floor_change(self) -> None:
        """Drop uses DROP_FALL_* (~1s full work_area) and recomputes floor_y dynamically every tick."""
        st = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        wa = (4, 4, 1362, 724)  # floor_y = 524, max drop = 520 px
        ctrl = cm.ClimbController(rng=random.Random(2))
        nx, ny = ctrl.start_drop_fall(100, 4, 200, wa)
        frames = 0
        while ctrl.state.mode == "fall":
            nx, ny = ctrl.step(
                cfg.ACTIVE_FRAME_MS / 1000.0, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                state=st, allow_climb=False, playful_climb=False,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            frames += 1
        self.assertEqual(ctrl.state.mode, "land")
        self.assertGreaterEqual(frames, 12)
        self.assertLessEqual(frames, 22)

        # Mid-fall floor rise stops pet cleanly on the raised floor immediately.
        ctrl.cancel_for_drag()
        nx, ny = ctrl.start_drop_fall(100, 100, 200, wa)
        wa_raised = (4, 4, 1362, 350)  # floor_y = 150
        for _ in range(5):
            nx, ny = ctrl.step(
                0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa_raised,
                state=st, allow_climb=False, playful_climb=False,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            if ctrl.state.mode == "land":
                break
        self.assertEqual(ctrl.state.mode, "land")
        self.assertEqual(ny, 150)

    def test_3_all_ten_emotions_profiles_durations_react_min_and_cooldown_reset(self) -> None:
        """All 10 emotions have distinct Pebble fall faces, negative recovers longer, react>=0.8s, cooldown resets."""
        expected = {
            "vui": ("happy_arc", "smile", "laugh_bounce", 2.0),
            "phan_khich": ("sparkle_wide", "big_grin", "laugh_bounce", 2.0),
            "hanh_dien": ("confident_smile", "pout", "brush_off", 2.0),
            "to_mo": ("wide_tilt", "small_o", "look_up", 2.0),
            "binh_thuong": ("wide_shaky", "small_o", "brush_off", 2.0),
            "doi": ("glare_side", "pout", "sulk_recover", 2.6),
            "buon": ("downcast", "frown", "sit_quiet", 2.8),
            "tui": ("teary", "frown_small", "sit_quiet", 2.8),
            "so_set": ("wide_shaky", "tremble", "cower_recover", 3.0),
            "met": ("droopy", "soft_sigh", "tired_recover", 3.2),
        }
        seen_faces: set[tuple[str, str]] = set()
        react_ratio = 1.0 - cfg.DROP_DOWN_RATIO - cfg.DROP_GETUP_RATIO
        for key, (exp_eyes, exp_mouth, exp_style, exp_dur) in expected.items():
            st = (
                BodyState.from_expression_dict(expressions.get_expression("binh_thuong", ("met",)))
                if key == "met"
                else BodyState.from_expression_dict(expressions.get_expression(key))
            )
            prof = pet_canvas.compute_fall_visual_profile(st)
            self.assertEqual((prof["eyes"], prof["mouth"]), (exp_eyes, exp_mouth))
            seen_faces.add((exp_eyes, exp_mouth))
            self.assertEqual(cm.choose_recover_style(st, reason="drop"), exp_style)
            self.assertAlmostEqual(cm.get_recover_duration(st, reason="drop"), exp_dur, places=6)
            self.assertGreaterEqual(exp_dur * react_ratio, 0.8)

            # Run full drop -> land -> recover (down/get_up/react) -> idle & confirm cooldown reset to max (72s).
            ctrl = cm.ClimbController(rng=random.Random(1))
            ctrl.state.idle_cooldown_left_sec = 5.0
            nx, ny = ctrl.start_drop_fall(100, 200, 200, (0, 0, 1000, 800))
            subphases: set[str] = set()
            for _ in range(180):
                nx, ny = ctrl.step(
                    0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=(0, 0, 1000, 800),
                    state=st, allow_climb=False, playful_climb=False,
                    is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
                )
                if ctrl.state.mode == "recover":
                    sp, _ = cm.get_recover_subphase(ctrl.current_progress())
                    subphases.add(sp)
                if ctrl.state.mode == "idle":
                    break
            self.assertEqual(ctrl.state.mode, "idle")
            self.assertEqual(subphases, {"down", "get_up", "react"})
            self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, 72.0, places=6)

        self.assertEqual(len(seen_faces), 10)
        # fall_reason == "blocked" preserves 4c.1.1 rule.
        st_doi = BodyState.from_expression_dict(expressions.get_expression("doi"))
        self.assertIsNone(cm.choose_recover_style(st_doi, reason="blocked"))

    def test_4_drag_drop_edge_cases_walking_click_low_height_repeated_subphase_drag_cancel_and_popups(self) -> None:
        """Covers walk drop, click-not-drop, <40px snap, repeated drop, drag cancel in down/get_up/react, popups."""
        wa = (4, 4, 1362, 724)  # floor_y = 524
        st = BodyState.from_expression_dict(expressions.get_expression("vui"))

        # (a) Click without drag (moved=False) toggles input popup, NOT drop
        win = _make_stub_window(real_state=st, work_area=wa)
        win._pet_y = 200
        win._drag_origin = (200, 200, 200, 200)
        win._drag_moved = False
        win._on_left_release(mock.MagicMock())
        win._toggle_input_popup.assert_called_once()
        self.assertEqual(win.climb.state.mode, "idle")

        # (b) Drop while walking stops walking and starts drop fall
        win._is_moving = True
        win._drag_moved = True
        win._on_left_release(mock.MagicMock())
        self.assertFalse(win._is_moving)
        self.assertEqual(win.climb.state.mode, "fall")
        self.assertEqual(win.climb.state.fall_reason, "drop")

        # (c) Drop below DROP_FALL_MIN_HEIGHT_PX (40) snaps gently, no fall
        win.climb.cancel_for_drag()
        win._pet_y = 524 - (cfg.DROP_FALL_MIN_HEIGHT_PX - 5)
        win._drag_moved = True
        win._on_left_release(mock.MagicMock())
        self.assertEqual(win.climb.state.mode, "idle")
        self.assertEqual(win._pet_y, 524)

        # (d) Repeated drag-drop restarts cleanly
        win._pet_y = 220
        win._drag_moved = True
        win._on_left_release(mock.MagicMock())
        self.assertEqual(win.climb.state.mode, "fall")
        win._pet_y = 180
        win._drag_moved = True
        win._on_left_release(mock.MagicMock())
        self.assertEqual(win.climb.state.mode, "fall")
        self.assertEqual(win.climb.state.fall_speed, 0.0)

        # (e) Drag cancels immediately inside EVERY recover subphase (down, get_up, react)
        for prog in (0.10, 0.40, 0.80):
            win.climb.state.mode = "recover"
            win.climb.state.fall_reason = "drop"
            win.climb.state.sub_duration_sec = 2.0
            win.climb.state.sub_elapsed_sec = prog * 2.0
            win.climb.step(
                0.06, pet_x=200, pet_y=524, canvas_size=200, work_area=wa,
                state=st, allow_climb=False, playful_climb=False,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=True,
            )
            self.assertEqual(win.climb.state.mode, "idle")
            self.assertFalse(win.climb.state.debug_forced)

        # (f) Bubble & input stay open and reposition when dropping
        win.bubble_win.winfo_ismapped.return_value = True
        win.bubble_win.winfo_width.return_value = 180
        win.bubble_win.winfo_height.return_value = 60
        win.input_win.winfo_ismapped.return_value = True
        win._pet_y = 200
        win._drag_moved = True
        win._on_left_release(mock.MagicMock())
        win.bubble_win.geometry.assert_called()
        win.input_win.geometry.assert_called()

    def test_5_debug_drop_button_all_emotions_preview_and_five_reset_points(self) -> None:
        """trigger_debug_drop works in ALL 10 emotions through preview_active; debug_forced resets at 5 points."""
        wa = (4, 4, 1362, 724)
        for primary, tags in (
            ("vui", ()), ("phan_khich", ()), ("hanh_dien", ()), ("to_mo", ()), ("binh_thuong", ()),
            ("doi", ()), ("buon", ()), ("tui", ()), ("so_set", ()), ("binh_thuong", ("met",)),
        ):
            st = BodyState.from_expression_dict(expressions.get_expression(primary, tags))
            win = _make_stub_window(real_state=st, work_area=wa, preview_primary=primary, preview_tags=tags, allow_climb=False, playful_climb=False, drop_fall=True)
            self.assertIsNone(win.trigger_debug_drop())
            self.assertEqual(win.climb.state.mode, "fall")
            self.assertEqual(win.climb.state.fall_reason, "drop")
            self.assertTrue(win.climb.state.debug_forced)
            self.assertGreaterEqual((wa[3] - 200) - win._pet_y, cfg.DROP_DEBUG_HEIGHT_PX - 1)

        # Disabled drop_fall returns clear reason string
        st_vui = BodyState.from_expression_dict(expressions.get_expression("vui"))
        win_off = _make_stub_window(real_state=st_vui, work_area=wa, drop_fall=False)
        self.assertEqual(win_off.trigger_debug_drop(), "Đã tắt Cho phép té khi thả.")

        # 5 reset points for debug_forced: idle, drag, hide, toggle drop_fall off, close
        for action in ("idle", "drag", "hide", "toggle_off", "close"):
            w = _make_stub_window(real_state=st_vui, work_area=wa, preview_primary="vui", drop_fall=True)
            self.assertIsNone(w.trigger_debug_drop())
            self.assertTrue(w.climb.state.debug_forced)
            if action == "idle":
                nx, ny = w._pet_x, w._pet_y
                for _ in range(180):
                    nx, ny = w.climb.step(
                        0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                        state=st_vui, allow_climb=False, playful_climb=False,
                        is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
                    )
                    if w.climb.state.mode == "idle":
                        break
                self.assertEqual(w.climb.state.mode, "idle")
            elif action == "drag":
                w.climb.cancel_for_drag()
            elif action == "hide":
                w.hide_pet()
            elif action == "toggle_off":
                w._drop_fall_var = mock.MagicMock()
                w._drop_fall_var.get.return_value = False
                w._on_toggle_drop_fall()
            elif action == "close":
                w.close()
            self.assertFalse(w.climb.state.debug_forced, f"debug_forced not reset on {action}")
            self.assertEqual(w.climb.state.debug_slip_after_sec, 0.0)

    @unittest.skipUnless(cp.is_pillow_available(), "Pillow required for SpritePainter bounds test")
    def test_6_zero_db_side_effects_and_bounds_for_pebble_and_sprite_across_all_ten_emotions(self) -> None:
        """All 10 emotions render cleanly within 0..200 for Pebble & Sprite; zero DB/diary writes; 6-param draw_pet."""
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            conn = db.connect(tmp_path / "test.db")
            db.init_schema(conn)
            try:
                engine = Engine(conn)
                before_s = dict(queries.get_stress_row(conn)) if queries.get_stress_row(conn) else None
                before_p = dict(queries.get_positive_emotions_row(conn)) if queries.get_positive_emotions_row(conn) else None
                before_d = queries.get_diary_event_count(conn)
                st = engine.get_body_state()
                ctrl = cm.ClimbController(rng=random.Random(1))
                nx, ny = ctrl.start_drop_fall(100, 200, 200, (0, 0, 1000, 800))
                for _ in range(180):
                    nx, ny = ctrl.step(
                        0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=(0, 0, 1000, 800),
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

            canvas = _RecorderCanvas(200)
            pebble = cp.PebblePainter()
            src = tmp_path / "s.png"
            Image.new("RGBA", (120, 120), (140, 150, 160, 255)).save(src, format="PNG")
            pack = cp.import_single_sprite(src, name="Miu", characters_dir=tmp_path / "chars")
            sprite = cp.SpritePainter(pack)
            emos = (
                ("vui", ()), ("phan_khich", ()), ("hanh_dien", ()), ("to_mo", ()), ("binh_thuong", ()),
                ("doi", ()), ("buon", ()), ("tui", ()), ("so_set", ()), ("binh_thuong", ("met",)),
            )
            try:
                fake_tk = mock.MagicMock()
                fake_tk.PhotoImage.side_effect = _DummyPhoto
                with mock.patch("PIL.ImageTk", fake_tk):
                    for painter in (pebble, sprite):
                        for primary, tags in emos:
                            st_i = BodyState.from_expression_dict(expressions.get_expression(primary, tags))
                            rec = f"recover_{cm.choose_recover_style(st_i, reason='drop')}"
                            for mode, eff, prog in (
                                ("fall", "slip", 0.0),
                                ("land", "land", 0.2),
                                ("recover", rec, 0.12),
                                ("recover", rec, 0.40),
                                ("recover", rec, 0.75),
                            ):
                                painter.draw(
                                    canvas, st_i, phase=0, facing=-1,
                                    climb_mode=mode, wall_side="left",
                                    climb_effect=eff, climb_progress=prog,
                                )
                                for item in canvas.items:
                                    if item["kind"] in ("polygon", "line", "oval"):
                                        coords: list[float] = []
                                        for v in item["args"]:  # type: ignore[union-attr]
                                            if isinstance(v, (list, tuple)):
                                                coords.extend(float(x) for x in v)
                                            else:
                                                coords.append(float(v))
                                        for val in coords:
                                            self.assertGreaterEqual(val, -0.5, f"{type(painter).__name__}/{primary}/{eff} < 0")
                                            self.assertLessEqual(val, 200.5, f"{type(painter).__name__}/{primary}/{eff} > 200")
            finally:
                sprite.cleanup()

        sig = list(inspect.signature(pet_canvas.draw_pet).parameters.keys())
        self.assertEqual(sig, ["canvas", "state", "phase", "facing", "blink", "tilt_offset"])


if __name__ == "__main__":
    unittest.main()
