"""Unit tests for Slice 4c.1: screen-edge climb_up / climb_down / fall (no EnumWindows)."""

from __future__ import annotations

import ast
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.body_state import BodyState
from mind import expressions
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


class TestSlice4c1(unittest.TestCase):
    def test_1_climb_pose_angles_and_facing_for_up_down_left_right(self) -> None:
        """All 4 (mode, wall_side) tuples map feet to wall and head up/down; idle returns default."""
        self.assertEqual(cm.compute_climb_pose("climb_up", "left"), (90.0, -1))
        self.assertEqual(cm.compute_climb_pose("climb_down", "left"), (90.0, 1))
        self.assertEqual(cm.compute_climb_pose("climb_up", "right"), (-90.0, 1))
        self.assertEqual(cm.compute_climb_pose("climb_down", "right"), (-90.0, -1))
        self.assertEqual(cm.compute_climb_pose("idle", "left"), (0.0, -1))
        self.assertEqual(cm.compute_climb_pose("idle", "right"), (0.0, -1))
        neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        self.assertEqual(
            pet_canvas.select_frame_interval_ms(neutral, False, climb_mode="climb_up"),
            cfg.ACTIVE_FRAME_MS,
        )
        self.assertEqual(
            pet_canvas.select_frame_interval_ms(neutral, False, climb_mode="idle"),
            cfg.IDLE_FRAME_MS,
        )

    def test_2_cooldown_counts_only_when_idle_and_blocked_when_tired_so_set_doi(self) -> None:
        """Cooldown ticks down only when idle & eligible; blocked states pause/fall cleanly."""
        neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        tired = BodyState.from_expression_dict(expressions.get_expression("binh_thuong", ["met"]))
        scared = BodyState.from_expression_dict(expressions.get_expression("so_set"))
        sulking = BodyState.from_expression_dict(expressions.get_expression("doi"))
        work_area = (0, 0, 1000, 800)

        ctrl = cm.ClimbController(rng=random.Random(7))
        start_cd = ctrl.state.idle_cooldown_left_sec
        lo_cd, hi_cd = (
            cfg.CLIMB_COOLDOWN_BASE_SEC * (1.0 - cfg.CLIMB_COOLDOWN_JITTER),
            cfg.CLIMB_COOLDOWN_BASE_SEC * (1.0 + cfg.CLIMB_COOLDOWN_JITTER),
        )
        self.assertGreaterEqual(start_cd, lo_cd)
        self.assertLessEqual(start_cd, hi_cd)

        # Every non-eligible condition must freeze cooldown.
        for kw in (
            {"state": neutral, "allow_climb": False, "is_walking": False, "preview_active": False, "input_open": False, "hidden": False},
            {"state": neutral, "allow_climb": True, "is_walking": True, "preview_active": False, "input_open": False, "hidden": False},
            {"state": neutral, "allow_climb": True, "is_walking": False, "preview_active": True, "input_open": False, "hidden": False},
            {"state": neutral, "allow_climb": True, "is_walking": False, "preview_active": False, "input_open": True, "hidden": False},
            {"state": neutral, "allow_climb": True, "is_walking": False, "preview_active": False, "input_open": False, "hidden": True},
            {"state": tired, "allow_climb": True, "is_walking": False, "preview_active": False, "input_open": False, "hidden": False},
            {"state": scared, "allow_climb": True, "is_walking": False, "preview_active": False, "input_open": False, "hidden": False},
            {"state": sulking, "allow_climb": True, "is_walking": False, "preview_active": False, "input_open": False, "hidden": False},
        ):
            ctrl.step(10.0, pet_x=10, pet_y=600, canvas_size=200, work_area=work_area, dragging=False, **kw)
            self.assertAlmostEqual(ctrl.state.idle_cooldown_left_sec, start_cd, places=6)
            self.assertEqual(ctrl.state.mode, "idle")

        # Pure idle counts down and triggers climb_up on left wall (closest to x=10).
        ctrl.state.idle_cooldown_left_sec = 1.0
        nx, ny = ctrl.step(
            1.5,
            pet_x=10,
            pet_y=600,
            canvas_size=200,
            work_area=work_area,
            state=neutral,
            allow_climb=True,
            is_walking=False,
            preview_active=False,
            input_open=False,
            hidden=False,
            dragging=False,
        )
        self.assertEqual(ctrl.state.mode, "climb_up")
        self.assertEqual(ctrl.state.wall_side, "left")
        self.assertEqual(nx, 0)
        self.assertEqual(ny, 600)

        # Climb up transitions to climb_down when hitting top edge or > 55% elapsed duration.
        ctrl.step(
            ctrl.state.active_limit_sec * 0.6,
            pet_x=nx,
            pet_y=ny,
            canvas_size=200,
            work_area=work_area,
            state=neutral,
            allow_climb=True,
            is_walking=False,
            preview_active=False,
            input_open=False,
            hidden=False,
            dragging=False,
        )
        self.assertEqual(ctrl.state.mode, "climb_down")

        # Blocking state or disabling allow_climb while climbing transitions immediately to fall.
        ctrl.step(
            0.06,
            pet_x=0,
            pet_y=300,
            canvas_size=200,
            work_area=work_area,
            state=scared,
            allow_climb=True,
            is_walking=False,
            preview_active=False,
            input_open=False,
            hidden=False,
            dragging=False,
        )
        self.assertEqual(ctrl.state.mode, "fall")

    def test_3_drag_cancels_climb_immediately_and_config_toggle_persists(self) -> None:
        """Dragging cancels climb back to idle with refreshed cooldown; config toggle preserves other keys."""
        neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        ctrl = cm.ClimbController(rng=random.Random(11))
        ctrl.start_climb(900, 400, 200, (0, 0, 1200, 800))
        self.assertEqual(ctrl.state.mode, "climb_up")
        self.assertEqual(ctrl.state.wall_side, "right")

        nx, ny = ctrl.step(
            0.06,
            pet_x=900,
            pet_y=350,
            canvas_size=200,
            work_area=(0, 0, 1200, 800),
            state=neutral,
            allow_climb=True,
            is_walking=False,
            preview_active=False,
            input_open=False,
            hidden=False,
            dragging=True,
        )
        self.assertEqual((nx, ny), (900, 350))
        self.assertEqual(ctrl.state.mode, "idle")
        lo_cd, hi_cd = (
            cfg.CLIMB_COOLDOWN_BASE_SEC * (1.0 - cfg.CLIMB_COOLDOWN_JITTER),
            cfg.CLIMB_COOLDOWN_BASE_SEC * (1.0 + cfg.CLIMB_COOLDOWN_JITTER),
        )
        self.assertGreaterEqual(ctrl.state.idle_cooldown_left_sec, lo_cd)
        self.assertLessEqual(ctrl.state.idle_cooldown_left_sec, hi_cd)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(json.dumps({"db_path": "storage/mind.db", "debug": False}), encoding="utf-8")
            self.assertTrue(cm.load_allow_window_climb(cfg_path))
            cm.save_allow_window_climb(False, cfg_path)
            self.assertFalse(cm.load_allow_window_climb(cfg_path))
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(raw["db_path"], "storage/mind.db")
            self.assertEqual(raw["debug"], False)
            self.assertEqual(raw["allow_window_climb"], False)

    @unittest.skipUnless(cp.is_pillow_available(), "Pillow required for SpritePainter prebuild test")
    def test_4_pebble_and_sprite_climb_within_bounds_and_nearest_prebuild_23_angles(self) -> None:
        """Pebble climb frames stay in canvas bounds; SpritePainter prebuilds 23 NEAREST angles without eviction."""
        from PIL import Image

        neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        canvas = _RecorderCanvas(200)
        for mode in ("climb_up", "climb_down"):
            for wall in ("left", "right"):
                for stride in range(4):
                    phase = stride * cfg.WALK_FRAMES_PER_PHASE
                    pet_canvas.render_pet_frame(
                        canvas,
                        neutral,
                        phase=phase,
                        climb_mode=mode,
                        wall_side=wall,
                    )
                    self.assertGreater(len(canvas.items), 0)
                    for item in canvas.items:
                        kind = item["kind"]
                        if kind in ("polygon", "line", "oval"):
                            coords: list[float] = []
                            for v in item["args"]:  # type: ignore[union-attr]
                                if isinstance(v, (list, tuple)):
                                    coords.extend(float(x) for x in v)
                                else:
                                    coords.append(float(v))
                            for val in coords:
                                self.assertGreaterEqual(val, 0.0, f"{mode}/{wall}/p{stride} clipped < 0")
                                self.assertLessEqual(val, 200.0, f"{mode}/{wall}/p{stride} clipped > 200")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "sample.png"
            img = Image.new("RGBA", (120, 120), (140, 150, 160, 255))
            img.save(src, format="PNG")
            pack = cp.import_single_sprite(src, name="Miu", characters_dir=tmp_path / "characters")
            painter = cp.SpritePainter(pack, cache_size=8)
            try:
                fake_tk = mock.MagicMock()
                fake_tk.PhotoImage.side_effect = _DummyPhoto
                rotate_calls: list[object] = []
                orig_rotate = Image.Image.rotate

                def _spy_rotate(self_img: Image.Image, angle: float, resample: int = 0, **kwargs: object) -> Image.Image:
                    rotate_calls.append(resample)
                    return orig_rotate(self_img, angle, resample=resample, **kwargs)

                with (
                    mock.patch("PIL.ImageTk", fake_tk),
                    mock.patch.object(Image.Image, "rotate", _spy_rotate),
                ):
                    count = painter.prebuild_rotation_cache(200)
                self.assertEqual(count, 23)
                self.assertEqual(len(painter._cache), 23)
                self.assertGreaterEqual(painter._cache_size, 23)
                self.assertTrue(rotate_calls)
                self.assertTrue(all(r == Image.Resampling.NEAREST for r in rotate_calls))
            finally:
                painter.cleanup()

    def test_5_no_enumwindows_in_4c1_and_no_sql_outside_storage(self) -> None:
        """4c.1 must not introduce EnumWindows/sensors.window_edges, tkinter, or SQL in ui/climb_motion.py."""
        src = (PROJECT_DIR / "ui" / "climb_motion.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        identifiers: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    identifiers.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    identifiers.add(node.module)
                for alias in node.names:
                    identifiers.add(alias.name)
            elif isinstance(node, ast.Name):
                identifiers.add(node.id)
            elif isinstance(node, ast.Attribute):
                identifiers.add(node.attr)
        for forbidden in ("EnumWindows", "ctypes", "tkinter", "sqlite3", "execute"):
            self.assertNotIn(forbidden, identifiers)
        self.assertNotIn("SELECT ", src.upper())
        self.assertFalse((PROJECT_DIR / "sensors" / "window_edges.py").exists())


if __name__ == "__main__":
    unittest.main()
