"""Unit tests for Slice 4c.1.1: emotion cooldown, slip probability, land/recover, playful_climb flag."""

from __future__ import annotations

import ast
import inspect
import json
import math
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

PROJECT_DIR = Path(__file__).resolve().parent.parent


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


def _cumulative_slip_prob_10s(state: BodyState, dt: float = 0.06) -> float:
    surv = 1.0
    t = 0.0
    while t + 1e-9 < 10.0:
        t += dt
        p = cm.compute_slip_probability(state, elapsed_sec=t, height_above_floor_px=200, dt_sec=dt)
        surv *= (1.0 - p)
    return 1.0 - surv


class TestSlice4c11(unittest.TestCase):
    def test_1_cooldown_formula_emotion_speeds_mid_switch_and_blocked_states(self) -> None:
        """Cooldown uses BASE*(1±JITTER), scales speed live by emotion, and freezes on 5 blocked states."""
        lo, hi = cm.compute_cooldown_bounds()
        self.assertAlmostEqual(lo, 48.0, places=6)
        self.assertAlmostEqual(hi, 72.0, places=6)

        # Sampled initial cooldowns with fixed RNG always stay inside 48..72 s.
        rng = random.Random(42)
        for _ in range(20):
            ctrl = cm.ClimbController(rng=rng)
            self.assertGreaterEqual(ctrl.state.idle_cooldown_left_sec, lo)
            self.assertLessEqual(ctrl.state.idle_cooldown_left_sec, hi)

        # Verify countdown speed per eligible emotion.
        expected_factors = {
            "phan_khich": 0.5,
            "vui": 0.7,
            "hanh_dien": 0.7,
            "to_mo": 0.8,
            "binh_thuong": 1.0,
        }
        work_area = (0, 0, 1000, 800)
        for primary, factor in expected_factors.items():
            ctrl = cm.ClimbController(rng=random.Random(1))
            ctrl.state.idle_cooldown_left_sec = 50.0
            st = BodyState.from_expression_dict(expressions.get_expression(primary))
            ctrl.step(
                7.0,
                pet_x=100,
                pet_y=600,
                canvas_size=200,
                work_area=work_area,
                state=st,
                allow_climb=True,
                is_walking=False,
                preview_active=False,
                input_open=False,
                hidden=False,
                dragging=False,
            )
            self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, 50.0 - 7.0 / factor, places=6)

        # Switching emotion mid-countdown changes rate immediately without resetting counter.
        ctrl = cm.ClimbController(rng=random.Random(3))
        ctrl.state.idle_cooldown_left_sec = 40.0
        st_norm = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        st_exc = BodyState.from_expression_dict(expressions.get_expression("phan_khich"))
        ctrl.step(5.0, pet_x=100, pet_y=600, canvas_size=200, work_area=work_area, state=st_norm,
                  allow_climb=True, is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False)
        self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, 35.0, places=6)
        ctrl.step(5.0, pet_x=100, pet_y=600, canvas_size=200, work_area=work_area, state=st_exc,
                  allow_climb=True, is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False)
        self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, 25.0, places=6)

        # All 5 blocked states (met, so_set, doi, buon, tui) freeze cooldown completely.
        blocked_states = [
            BodyState.from_expression_dict(expressions.get_expression("binh_thuong", ["met"])),
            BodyState.from_expression_dict(expressions.get_expression("so_set")),
            BodyState.from_expression_dict(expressions.get_expression("doi")),
            BodyState.from_expression_dict(expressions.get_expression("buon")),
            BodyState.from_expression_dict(expressions.get_expression("tui")),
        ]
        for st in blocked_states:
            self.assertTrue(cm.is_climb_blocked(st))
            ctrl.state.idle_cooldown_left_sec = 25.0
            ctrl.step(10.0, pet_x=100, pet_y=600, canvas_size=200, work_area=work_area, state=st,
                      allow_climb=True, is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False)
            self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, 25.0, places=6)
            self.assertEqual(ctrl.state.mode, "idle")

    def test_2_slip_probability_guards_and_10s_rates(self) -> None:
        """No slip before 2.5s, below 80px, or when blocked; 10s rates match analytical formula."""
        st_exc = BodyState.from_expression_dict(expressions.get_expression("phan_khich"))
        st_happy = BodyState.from_expression_dict(expressions.get_expression("vui"))
        st_norm = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        st_tired = BodyState.from_expression_dict(expressions.get_expression("binh_thuong", ["met"]))
        st_sad = BodyState.from_expression_dict(expressions.get_expression("buon"))

        # Hard guards
        self.assertEqual(cm.compute_slip_probability(st_exc, elapsed_sec=2.49, height_above_floor_px=200, dt_sec=0.06), 0.0)
        self.assertEqual(cm.compute_slip_probability(st_exc, elapsed_sec=6.0, height_above_floor_px=79, dt_sec=0.06), 0.0)
        self.assertEqual(cm.compute_slip_probability(st_tired, elapsed_sec=6.0, height_above_floor_px=200, dt_sec=0.06), 0.0)
        self.assertEqual(cm.compute_slip_probability(st_sad, elapsed_sec=6.0, height_above_floor_px=200, dt_sec=0.06), 0.0)

        # Analytical 10s hazard: integral_{2.5}^{10} 0.015 * (1 + 0.08 * (t - 2.5)) dt = 0.14625
        base_hazard = 0.14625
        self.assertAlmostEqual(
            _cumulative_slip_prob_10s(st_exc),
            1.0 - math.exp(-base_hazard * 3.3),
            delta=0.005,
        )
        self.assertAlmostEqual(
            _cumulative_slip_prob_10s(st_happy),
            1.0 - math.exp(-base_hazard * 1.0),
            delta=0.005,
        )
        self.assertAlmostEqual(
            _cumulative_slip_prob_10s(st_norm),
            1.0 - math.exp(-base_hazard * 0.25),
            delta=0.005,
        )
        self.assertEqual(_cumulative_slip_prob_10s(st_tired), 0.0)

    def test_3_playful_climb_flag_and_allow_window_climb_precedence(self) -> None:
        """playful_climb persists cleanly; when False, climbs normally with zero random slips."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(json.dumps({"db_path": "storage/mind.db", "allow_window_climb": True}), encoding="utf-8")
            self.assertTrue(cm.load_playful_climb(cfg_path))
            cm.save_playful_climb(False, cfg_path)
            self.assertFalse(cm.load_playful_climb(cfg_path))
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["db_path"], "storage/mind.db")
            self.assertEqual(raw["allow_window_climb"], True)
            self.assertEqual(raw["playful_climb"], False)

        # With RNG forced to 0.0 (always < p_slip), playful_climb=False never slips.
        class _ZeroRng(random.Random):
            def random(self) -> float:
                return 0.0

        st_exc = BodyState.from_expression_dict(expressions.get_expression("phan_khich"))
        ctrl = cm.ClimbController(rng=_ZeroRng(1))
        ctrl.start_climb(0, 400, 200, (0, 0, 1000, 800))
        ctrl.state.active_limit_sec = 15.0
        ctrl.state.active_elapsed_sec = 5.0
        ctrl.step(
            0.06, pet_x=0, pet_y=300, canvas_size=200, work_area=(0, 0, 1000, 800),
            state=st_exc, allow_climb=True, playful_climb=False,
            is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
        )
        self.assertEqual(ctrl.state.mode, "climb_up")

        # Turning off allow_window_climb cancels active land/recover immediately.
        ctrl.state.mode = "land"
        ctrl.step(
            0.06, pet_x=0, pet_y=600, canvas_size=200, work_area=(0, 0, 1000, 800),
            state=st_exc, allow_climb=False, playful_climb=True,
            is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
        )
        self.assertEqual(ctrl.state.mode, "idle")

    def test_4_fall_land_recover_transitions_sit_quiet_cooldown_and_drag_cancel(self) -> None:
        """Slip -> land -> all 4 recover styles; mid-climb buon enters sit_quiet -> 72s cooldown; drag cancels all."""
        work_area = (0, 0, 1000, 800)
        floor_y = 600
        cases = (
            ("vui", "laugh_bounce", cfg.DROP_RECOVER_DURATIONS["vui"]),
            ("phan_khich", "laugh_bounce", cfg.DROP_RECOVER_DURATIONS["phan_khich"]),
            ("to_mo", "look_up", cfg.DROP_RECOVER_DURATIONS["to_mo"]),
            ("buon", "sit_quiet", cfg.DROP_RECOVER_DURATIONS["buon"]),
            ("tui", "sit_quiet", cfg.DROP_RECOVER_DURATIONS["tui"]),
            ("binh_thuong", "brush_off", cfg.DROP_RECOVER_DURATIONS["binh_thuong"]),
            ("hanh_dien", "brush_off", cfg.DROP_RECOVER_DURATIONS["hanh_dien"]),
        )
        positive_react_sec = cfg.DROP_RECOVER_DURATIONS["vui"] * (
            1.0 - cfg.DROP_DOWN_RATIO - cfg.DROP_GETUP_RATIO
        )
        self.assertGreaterEqual(positive_react_sec, 0.8)
        for primary, expected_style, expected_dur in cases:
            st = BodyState.from_expression_dict(expressions.get_expression(primary))
            ctrl = cm.ClimbController(rng=random.Random(9))
            nx, ny = ctrl.trigger_debug_slip(10, 400, 200, work_area)
            self.assertEqual(ctrl.state.mode, "fall")
            self.assertEqual(ctrl.current_effect(), "slip")
            # Step until hitting floor -> enters land
            for _ in range(40):
                nx, ny = ctrl.step(
                    0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=work_area,
                    state=st, allow_climb=True, playful_climb=True,
                    is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
                )
                if ctrl.state.mode == "land":
                    break
            self.assertEqual(ctrl.state.mode, "land")
            self.assertEqual(ny, floor_y)
            self.assertEqual(ctrl.current_effect(), "land")
            # Finish land -> enters recover with expected style
            ctrl.step(
                cfg.CLIMB_LAND_DURATION_SEC + 0.05, pet_x=nx, pet_y=ny, canvas_size=200, work_area=work_area,
                state=st, allow_climb=True, playful_climb=True,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            self.assertEqual(ctrl.state.mode, "recover")
            self.assertEqual(ctrl.state.recover_style, expected_style)
            self.assertEqual(ctrl.current_effect(), f"recover_{expected_style}")
            # Finish recover -> returns idle; sit_quiet sets full max cooldown (72.0 s)
            ctrl.step(
                expected_dur + 0.05, pet_x=nx, pet_y=ny, canvas_size=200, work_area=work_area,
                state=st, allow_climb=True, playful_climb=True,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            self.assertEqual(ctrl.state.mode, "idle")
            if expected_style == "sit_quiet":
                self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, 72.0, places=6)

        # Mid-climb switch to buon triggers blocked fall -> land -> sit_quiet.
        st_sad = BodyState.from_expression_dict(expressions.get_expression("buon"))
        ctrl = cm.ClimbController(rng=random.Random(12))
        ctrl.start_climb(0, 300, 200, work_area)
        nx, ny = 0, 300
        for _ in range(45):
            nx, ny = ctrl.step(
                0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=work_area,
                state=st_sad, allow_climb=True, playful_climb=True,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            if ctrl.state.mode == "land":
                break
        self.assertEqual(ctrl.state.mode, "land")

        # Drag cancels immediately from fall, land, and recover.
        st_norm = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        for mode in ("fall", "land", "recover"):
            ctrl.state.mode = mode
            ctrl.step(
                0.06, pet_x=0, pet_y=300, canvas_size=200, work_area=work_area,
                state=st_norm, allow_climb=True, playful_climb=True,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=True,
            )
            self.assertEqual(ctrl.state.mode, "idle")

    @unittest.skipUnless(cp.is_pillow_available(), "Pillow required for SpritePainter bounds test")
    def test_5_visual_only_zero_db_side_effects_and_bounds_for_pebble_and_sprite(self) -> None:
        """Slip/land/recover do not mutate DB/diary/emotions; all drawn items stay inside 0..200; no forbidden imports."""
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "test.db"
            conn = db.connect(db_path)
            db.init_schema(conn)
            try:
                engine = Engine(conn)
                def _row_dict(row: object) -> dict[str, object] | None:
                    return dict(row) if row is not None else None  # type: ignore[arg-type]

                before_stress = _row_dict(queries.get_stress_row(conn))
                before_pos = _row_dict(queries.get_positive_emotions_row(conn))
                before_diary = queries.get_diary_event_count(conn)
                st = engine.get_body_state()

                ctrl = cm.ClimbController(rng=random.Random(5))
                nx, ny = ctrl.trigger_debug_slip(10, 400, 200, (0, 0, 1000, 800))
                for _ in range(80):
                    nx, ny = ctrl.step(
                        0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=(0, 0, 1000, 800),
                        state=st, allow_climb=True, playful_climb=True,
                        is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
                    )
                    if ctrl.state.mode == "idle":
                        break

                self.assertEqual(_row_dict(queries.get_stress_row(conn)), before_stress)
                self.assertEqual(_row_dict(queries.get_positive_emotions_row(conn)), before_pos)
                self.assertEqual(queries.get_diary_event_count(conn), before_diary)
            finally:
                conn.close()

            # Check bounds on Pebble & Sprite across all 6 visual effects
            canvas = _RecorderCanvas(200)
            st_n = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
            st_h = BodyState.from_expression_dict(expressions.get_expression("vui"))
            st_c = BodyState.from_expression_dict(expressions.get_expression("to_mo"))
            st_s = BodyState.from_expression_dict(expressions.get_expression("buon"))
            effects = (
                (st_n, "fall", "slip", 0.0, 0),
                (st_n, "fall", "slip", 0.5, 2),
                (st_n, "land", "land", 0.15, 0),
                (st_n, "land", "land", 0.85, 2),
                (st_h, "recover", "recover_laugh_bounce", 0.2, 0),
                (st_c, "recover", "recover_look_up", 0.5, 0),
                (st_s, "recover", "recover_sit_quiet", 0.5, 0),
                (st_n, "recover", "recover_brush_off", 0.5, 1),
            )
            pebble = cp.PebblePainter()
            src = tmp_path / "s.png"
            Image.new("RGBA", (120, 120), (140, 150, 160, 255)).save(src, format="PNG")
            pack = cp.import_single_sprite(src, name="Miu", characters_dir=tmp_path / "chars")
            sprite = cp.SpritePainter(pack)
            try:
                fake_tk = mock.MagicMock()
                fake_tk.PhotoImage.side_effect = _DummyPhoto
                with mock.patch("PIL.ImageTk", fake_tk):
                    for painter in (pebble, sprite):
                        for st_i, mode, eff, prog, ph in effects:
                            painter.draw(
                                canvas,
                                st_i,
                                phase=ph,
                                facing=-1,
                                climb_mode=mode,
                                wall_side="left",
                                climb_effect=eff,
                                climb_progress=prog,
                            )
                            self.assertGreater(len(canvas.items), 0)
                            for item in canvas.items:
                                if item["kind"] in ("polygon", "line", "oval"):
                                    coords: list[float] = []
                                    for v in item["args"]:  # type: ignore[union-attr]
                                        if isinstance(v, (list, tuple)):
                                            coords.extend(float(x) for x in v)
                                        else:
                                            coords.append(float(v))
                                    for val in coords:
                                        self.assertGreaterEqual(val, 0.0, f"{type(painter).__name__}/{eff} < 0")
                                        self.assertLessEqual(val, 200.0, f"{type(painter).__name__}/{eff} > 200")
            finally:
                sprite.cleanup()

        # Verify 6-param draw_pet signature preserved & climb_motion stays pure
        sig = list(inspect.signature(pet_canvas.draw_pet).parameters.keys())
        self.assertEqual(sig, ["canvas", "state", "phase", "facing", "blink", "tilt_offset"])
        src_cm = (PROJECT_DIR / "ui" / "climb_motion.py").read_text(encoding="utf-8")
        tree = ast.parse(src_cm)
        ids: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                ids.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    ids.add(node.module)
                ids.update(a.name for a in node.names)
            elif isinstance(node, ast.Name):
                ids.add(node.id)
            elif isinstance(node, ast.Attribute):
                ids.add(node.attr)
        for forbidden in ("EnumWindows", "ctypes", "tkinter", "sqlite3", "execute"):
            self.assertNotIn(forbidden, ids)
        self.assertNotIn("SELECT ", src_cm.upper())


if __name__ == "__main__":
    unittest.main()
