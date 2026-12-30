"""Unit tests for Slice 4c.1.3.2: Option A Pebble wall-slip/blocked climb-pose continuity."""

from __future__ import annotations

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
from ui import pet_geometry as geo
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


def _bs(primary: str, tags: tuple[str, ...] = ()) -> BodyState:
    return BodyState.from_expression_dict(expressions.get_expression(primary, tags))


def _extract_polygons(canvas: _RecorderCanvas) -> list[list[tuple[float, float]]]:
    polys: list[list[tuple[float, float]]] = []
    for item in canvas.items:
        if item["kind"] == "polygon":
            flat = item["args"][0]  # type: ignore[index]
            polys.append([(float(flat[i]), float(flat[i + 1])) for i in range(0, len(flat), 2)])
    return polys


def _extract_snapshot(canvas: _RecorderCanvas) -> list[tuple[str, tuple[float, ...]]]:
    snap: list[tuple[str, tuple[float, ...]]] = []
    for item in canvas.items:
        kind = str(item["kind"])
        if kind in ("polygon", "line", "oval"):
            coords: list[float] = []
            for v in item["args"]:  # type: ignore[union-attr]
                if isinstance(v, (list, tuple)):
                    coords.extend(float(x) for x in v)
                else:
                    coords.append(float(v))
            snap.append((kind, tuple(round(c, 4) for c in coords)))
    return snap


def _make_stub_window(*, real_state: BodyState, preview_primary: str | None = None) -> PetBodyWindow:
    wa = (4, 4, 1362, 724)
    win = object.__new__(PetBodyWindow)
    win._closed = False
    win._hidden = False
    win._is_moving = False
    win._tilt_offset = 0.0
    win._canvas_size = 200
    win._pet_x = 4
    win._pet_y = wa[3] - 200
    win._facing = 1
    win._phase = 1
    win._last_tick_mono = 100.0
    win._last_floor_poll_mono = 100.0
    win._allow_window_climb = True
    win._playful_climb = True
    win._drop_fall = True
    win._debug_floor_override = False
    win._deferred_floor_change = False
    win._drag_origin = None
    win._drag_moved = False
    win._walk_ticks_left = 10
    win._rng = random.Random(7)
    win._current_state = real_state
    win.preview = DebugPreviewController()
    if preview_primary is not None:
        win.preview.set_preview(preview_primary, ())
    win.climb = cm.ClimbController(rng=random.Random(7))
    win.floor_tracker = cm.FloorTracker(wa)
    win.engine = mock.MagicMock()
    win.engine.get_body_state.return_value = real_state
    win.root = mock.MagicMock()
    win.root.winfo_screenwidth.return_value = 1366
    win.root.winfo_screenheight.return_value = 768
    win.canvas = mock.MagicMock()
    win.bubble_win = mock.MagicMock()
    win.bubble_win.winfo_ismapped.return_value = False
    win.bubble_actions = mock.MagicMock()
    win.bubble_actions.winfo_children.return_value = []
    win.input_win = mock.MagicMock()
    win.input_win.winfo_ismapped.return_value = False
    win.teach_frame = mock.MagicMock()
    win.restore_win = mock.MagicMock()
    win.painter = mock.MagicMock()
    win.debug_panel = None
    win.character_dialog = None
    win.on_close = None
    win._anim_timer_id = None
    win._bubble_timer_id = None
    win._reschedule_tick = mock.MagicMock()  # type: ignore[method-assign]
    win._schedule_tick = mock.MagicMock()  # type: ignore[method-assign]
    win._raw_work_area = mock.MagicMock(return_value=wa)  # type: ignore[method-assign]
    win._work_area = mock.MagicMock(return_value=wa)  # type: ignore[method-assign]
    win._reposition_popups = mock.MagicMock()  # type: ignore[method-assign]
    return win


CLIMBABLE_AND_BLOCKED = ("vui", "phan_khich", "hanh_dien", "to_mo", "binh_thuong", "buon", "tui")


class TestSlice4c132(unittest.TestCase):
    def test_1_slip_fall_keeps_90deg_and_head_direction_from_climb_up_and_down(self) -> None:
        """Slip/blocked fall preserves +-90 deg (+-2 wobble) and head facing of climb_up/climb_down."""
        # Verify ClimbController captures slip_from_mode cleanly
        for start_mode in ("climb_up", "climb_down"):
            for reason in ("slip", "blocked"):
                ctrl = cm.ClimbController(rng=random.Random(1))
                ctrl.state.mode = start_mode
                ctrl.state.wall_side = "right"
                ctrl.start_fall(reason=reason)
                self.assertEqual(ctrl.state.mode, "fall")
                self.assertEqual(ctrl.state.fall_reason, reason)
                self.assertEqual(ctrl.state.slip_from_mode, start_mode)
                ctrl.cancel_for_drag()
                self.assertEqual(ctrl.state.slip_from_mode, "")

        # trigger_debug_slip from idle defaults to climb_up
        ctrl = cm.ClimbController(rng=random.Random(1))
        ctrl.trigger_debug_slip(10, 400, 200, (0, 0, 1000, 800))
        self.assertEqual(ctrl.state.slip_from_mode, "climb_up")

        # Rendered fall tilt stays +-90 +- 2 deg and preserves climb facing
        c = _RecorderCanvas(200)
        st = _bs("binh_thuong")
        orig_cpt = pet_canvas.compute_posture_transform
        seen: list[tuple[float, int]] = []

        def _spy_cpt(*args: object, **kwargs: object) -> dict[str, float]:
            seen.append((float(kwargs.get("tilt_offset", 0.0)), int(kwargs.get("facing", 0))))  # type: ignore[arg-type]
            return orig_cpt(*args, **kwargs)  # type: ignore[arg-type]

        with mock.patch.object(pet_canvas, "compute_posture_transform", side_effect=_spy_cpt):
            for from_mode in ("climb_up", "climb_down"):
                for wall in ("left", "right"):
                    exp_rot, exp_fac = cm.compute_climb_pose(from_mode, wall)
                    for reason in ("slip", "blocked"):
                        for ph in (0, 2, 4):
                            seen.clear()
                            pet_canvas.render_pet_frame(
                                c, st, phase=ph, facing=-exp_fac,  # opposite caller facing must be ignored
                                climb_mode="fall", wall_side=wall,
                                climb_effect="slip", climb_progress=0.0,
                                fall_reason=reason, slip_from_mode=from_mode,
                            )
                            tilt, fac = seen[-1]
                            self.assertEqual(fac, exp_fac)
                            self.assertLessEqual(abs(tilt - exp_rot), 2.0 + 1e-6)
                            self.assertGreater(abs(tilt), 87.9)

    def test_2_slip_land_monotonic_90_to_down_angle_and_030s_duration(self) -> None:
        """Slip/blocked land keeps CLIMB_LAND_DURATION_SEC=0.30, eases +-90 -> +-down_angle monotonically."""
        wa = (0, 0, 1000, 800)
        st = _bs("binh_thuong")
        ctrl = cm.ClimbController(rng=random.Random(1))
        ctrl.state.mode = "climb_up"
        ctrl.state.wall_side = "left"
        ctrl.start_fall(reason="slip")
        nx, ny = 0, 200
        for _ in range(100):
            nx, ny = ctrl.step(
                0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                state=st, allow_climb=True, playful_climb=True,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            if ctrl.state.mode == "land":
                break
        self.assertEqual(ctrl.state.mode, "land")
        self.assertAlmostEqual(ctrl.state.sub_duration_sec, cfg.CLIMB_LAND_DURATION_SEC, places=6)
        self.assertAlmostEqual(ctrl.state.sub_duration_sec, 0.30, places=6)

        c = _RecorderCanvas(200)
        orig_cpt = pet_canvas.compute_posture_transform
        seen_tilts: list[float] = []

        def _spy_cpt(*args: object, **kwargs: object) -> dict[str, float]:
            seen_tilts.append(float(kwargs.get("tilt_offset", 0.0)))  # type: ignore[arg-type]
            return orig_cpt(*args, **kwargs)  # type: ignore[arg-type]

        with mock.patch.object(pet_canvas, "compute_posture_transform", side_effect=_spy_cpt):
            for pr in CLIMBABLE_AND_BLOCKED:
                st_p = _bs(pr)
                prof = pet_canvas.compute_fall_visual_profile(st_p)
                da = float(prof["down_angle"])  # type: ignore[arg-type]
                rec = f"recover_{cm.choose_recover_style(st_p, reason='slip')}"
                # Squish eases 0.80 -> 0.90
                a0, sq0 = pet_canvas.compute_slip_land_pose(prof, 0.0)
                a1, sq1 = pet_canvas.compute_slip_land_pose(prof, 1.0)
                self.assertAlmostEqual(a0, 90.0, places=6)
                self.assertAlmostEqual(a1, da, places=6)
                self.assertAlmostEqual(sq0, 0.80, places=6)
                self.assertAlmostEqual(sq1, 0.90, places=6)

                for wall, wsign in (("left", 1.0), ("right", -1.0)):
                    seen_tilts.clear()
                    for mode, eff, prog in (
                        ("land", "land", 0.0),
                        ("land", "land", 0.25),
                        ("land", "land", 0.50),
                        ("land", "land", 0.75),
                        ("recover", rec, 0.12),
                    ):
                        pet_canvas.render_pet_frame(
                            c, st_p, phase=0, facing=-1,
                            climb_mode=mode, wall_side=wall,
                            climb_effect=eff, climb_progress=prog,
                            fall_reason="slip", slip_from_mode="climb_up",
                        )
                    for t in seen_tilts:
                        self.assertGreater(t * wsign, 0.0)
                    mags = [abs(t) for t in seen_tilts]
                    for i in range(len(mags) - 1):
                        self.assertGreater(mags[i], mags[i + 1], f"{pr}/{wall} non-monotonic {mags}")
                    self.assertAlmostEqual(mags[0], 90.0, places=4)
                    self.assertAlmostEqual(mags[-1], da, places=4)

    def test_3_left_right_wall_mirror_symmetry_full_chain(self) -> None:
        """wall_side left and right mirror across x=100 (<=1.5 px) across climb -> fall -> land -> down -> get_up -> react."""
        c_l, c_r = _RecorderCanvas(200), _RecorderCanvas(200)
        for pr in ("binh_thuong", "vui", "to_mo", "phan_khich", "hanh_dien", "buon", "tui"):
            st = _bs(pr)
            rec = f"recover_{cm.choose_recover_style(st, reason='slip')}"
            for from_mode in ("climb_up", "climb_down"):
                specs = (
                    (from_mode, "", 0.0),
                    ("fall", "slip", 0.0),
                    ("land", "land", 0.0),
                    ("land", "land", 0.50),
                    ("land", "land", 0.85),
                    ("recover", rec, 0.12),
                    ("recover", rec, 0.36),
                    ("recover", rec, 0.80),
                )
                for mode, eff, prog in specs:
                    pet_canvas.render_pet_frame(
                        c_l, st, phase=0, facing=-1,
                        climb_mode=mode, wall_side="left",
                        climb_effect=eff, climb_progress=prog,
                        fall_reason=("slip" if mode != from_mode else ""),
                        slip_from_mode=(from_mode if mode != from_mode else ""),
                    )
                    pet_canvas.render_pet_frame(
                        c_r, st, phase=0, facing=1,
                        climb_mode=mode, wall_side="right",
                        climb_effect=eff, climb_progress=prog,
                        fall_reason=("slip" if mode != from_mode else ""),
                        slip_from_mode=(from_mode if mode != from_mode else ""),
                    )
                    polys_l = _extract_polygons(c_l)
                    polys_r = _extract_polygons(c_r)
                    self.assertEqual(len(polys_l), len(polys_r))
                    for p_idx, (pl, pr_poly) in enumerate(zip(polys_l, polys_r)):
                        for (xl, yl), (xr, yr) in zip(pl, pr_poly):
                            self.assertLessEqual(
                                abs((200.0 - xl) - xr), 1.5,
                                f"x mirror {pr}/{from_mode}/{mode}/{prog}/poly={p_idx}",
                            )
                            self.assertLessEqual(
                                abs(yl - yr), 1.5,
                                f"y mirror {pr}/{from_mode}/{mode}/{prog}/poly={p_idx}",
                            )

    def test_4_stroke_bbox_inside_0_200_and_zero_clamp_hits(self) -> None:
        """All 7 emotions x 2 walls x 2 sources stay inside [0, 200] including outline_w/2 with 0 clamp hits."""
        c = _RecorderCanvas(200)
        half_w = geo.compute_outline_width(200) / 2.0
        orig_clamp = geo._clamp_coord
        hits: list[tuple[str, float, float]] = []

        def _spy_clamp(val: float, limit: float) -> float:
            if val < 1.0 or val > (limit - 1.0):
                hits.append((cur, float(val), float(limit)))
            return orig_clamp(val, limit)

        cur = ""
        with mock.patch.object(geo, "_clamp_coord", side_effect=_spy_clamp):
            for pr in CLIMBABLE_AND_BLOCKED:
                st = _bs(pr)
                prof = pet_canvas.compute_fall_visual_profile(st)
                steps = prof["getup_steps"]  # type: ignore[assignment]
                rec_progs = [0.12, 0.36, 0.80] + [0.28 + (i + 0.5) / len(steps) * 0.27 for i in range(len(steps))]
                for reason in ("slip", "blocked"):
                    rec_style = cm.choose_recover_style(st, reason=reason)
                    for from_mode in ("climb_up", "climb_down"):
                        specs: list[tuple[str, str, float]] = [
                            ("fall", "slip", 0.0),
                        ] + [("land", "land", lp) for lp in (0.0, 0.25, 0.50, 0.75, 1.0)]
                        if rec_style is not None:
                            specs.extend(("recover", f"recover_{rec_style}", rp) for rp in rec_progs)
                        for wall in ("left", "right"):
                            for ph in (0, 1, 2, 5):
                                for mode, eff, prog in specs:
                                    cur = f"{pr}/{reason}/{from_mode}/{wall}/{mode}/{prog:.2f}/ph={ph}"
                                    pet_canvas.render_pet_frame(
                                        c, st, phase=ph, facing=-1,
                                        climb_mode=mode, wall_side=wall,
                                        climb_effect=eff, climb_progress=prog,
                                        fall_reason=reason, slip_from_mode=from_mode,
                                    )
                                    for item in c.items:
                                        if item["kind"] in ("polygon", "line") and isinstance(item["args"][0], (list, tuple)):  # type: ignore[index]
                                            flat = item["args"][0]  # type: ignore[index]
                                            for k in range(0, len(flat), 2):
                                                x, y = float(flat[k]), float(flat[k + 1])
                                                self.assertGreaterEqual(x - half_w, 0.0, cur)
                                                self.assertLessEqual(x + half_w, 200.0, cur)
                                                self.assertGreaterEqual(y - half_w, 0.0, cur)
                                                self.assertLessEqual(y + half_w, 200.0, cur)
        self.assertEqual(hits, [], f"_clamp_coord triggered: {hits[:5]}")

    def test_5_facing_consistency_full_chain_and_pet_body_window_idle_sync(self) -> None:
        """eff_facing stays constant across climb->fall->land->down->get_up->react and syncs into self._facing on idle."""
        c = _RecorderCanvas(200)
        orig_cpt = pet_canvas.compute_posture_transform
        seen_facs: list[int] = []

        def _spy_cpt(*args: object, **kwargs: object) -> dict[str, float]:
            seen_facs.append(int(kwargs.get("facing", 0)))  # type: ignore[arg-type]
            return orig_cpt(*args, **kwargs)  # type: ignore[arg-type]

        with mock.patch.object(pet_canvas, "compute_posture_transform", side_effect=_spy_cpt):
            for pr in CLIMBABLE_AND_BLOCKED:
                st = _bs(pr)
                rec = f"recover_{cm.choose_recover_style(st, reason='slip')}"
                for from_mode in ("climb_up", "climb_down"):
                    for wall in ("left", "right"):
                        _, exp_fac = cm.compute_climb_pose(from_mode, wall)
                        seen_facs.clear()
                        for mode, eff, prog in (
                            (from_mode, "", 0.0),
                            ("fall", "slip", 0.0),
                            ("land", "land", 0.0),
                            ("land", "land", 0.50),
                            ("recover", rec, 0.12),
                            ("recover", rec, 0.36),
                            ("recover", rec, 0.80),
                        ):
                            pet_canvas.render_pet_frame(
                                c, st, phase=0, facing=-exp_fac,
                                climb_mode=mode, wall_side=wall,
                                climb_effect=eff, climb_progress=prog,
                                fall_reason=("slip" if mode != from_mode else ""),
                                slip_from_mode=(from_mode if mode != from_mode else ""),
                            )
                        self.assertEqual(set(seen_facs), {exp_fac}, f"{pr}/{from_mode}/{wall}: {seen_facs}")

        # (5b) PetBodyWindow forwards slip_from_mode on all 3 paths and syncs self._facing on recover -> idle
        st_bt = _bs("binh_thuong")
        win_r = _make_stub_window(real_state=st_bt)
        win_r.climb.state.mode = "fall"
        win_r.climb.state.fall_reason = "slip"
        win_r.climb.state.slip_from_mode = "climb_down"
        win_r.render(st_bt)
        self.assertEqual(win_r.painter.draw.call_args.kwargs["slip_from_mode"], "climb_down")

        for use_preview in (False, True):
            for from_mode in ("climb_up", "climb_down"):
                for wall in ("left", "right"):
                    _, exp_fac = cm.compute_climb_pose(from_mode, wall)
                    win = _make_stub_window(
                        real_state=st_bt,
                        preview_primary=("vui" if use_preview else None),
                    )
                    win._facing = -exp_fac  # intentionally opposite before recovery ends
                    win.climb.state.mode = "recover"
                    win.climb.state.wall_side = wall
                    win.climb.state.fall_reason = "slip"
                    win.climb.state.slip_from_mode = from_mode
                    win.climb.state.recover_style = "brush_off"
                    win.climb.state.debug_forced = use_preview
                    win.climb.state.sub_elapsed_sec = 1.95
                    win.climb.state.sub_duration_sec = 2.0
                    with mock.patch("ui.pet_body.time.monotonic", return_value=100.10):
                        win._step_animation()
                    self.assertEqual(win.climb.state.mode, "idle")
                    self.assertEqual(win._facing, exp_fac, f"prev={use_preview}/{from_mode}/{wall}")
                    self.assertEqual(win.painter.draw.call_args.kwargs["facing"], exp_fac)
                    self.assertIn("slip_from_mode", win.painter.draw.call_args.kwargs)

    def test_6_drop_floor_drop_and_sprite_unchanged(self) -> None:
        """drop/floor_drop 0.12s ease-in & bbox untouched; Sprite renders identically regardless of slip_from_mode."""
        c = _RecorderCanvas(200)
        st_bt = _bs("binh_thuong")
        wa = (0, 0, 1000, 800)
        ctrl = cm.ClimbController(rng=random.Random(1))
        nx, ny = ctrl.start_drop_fall(100, 200, 200, wa)
        self.assertEqual(ctrl.state.slip_from_mode, "")
        for _ in range(50):
            nx, ny = ctrl.step(
                0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                state=st_bt, allow_climb=False, playful_climb=False,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            if ctrl.state.mode == "land":
                break
        self.assertAlmostEqual(ctrl.state.sub_duration_sec, cfg.DROP_LAND_DURATION_SEC, places=6)

        # drop/floor_drop ignore slip_from_mode completely
        for reason in ("drop", "floor_drop"):
            pet_canvas.render_pet_frame(
                c, st_bt, phase=0, facing=-1,
                climb_mode="land", wall_side="right",
                climb_effect="land", climb_progress=0.5,
                fall_reason=reason, slip_from_mode="",
            )
            base_snap = _extract_snapshot(c)
            for sfm in ("climb_up", "climb_down"):
                pet_canvas.render_pet_frame(
                    c, st_bt, phase=0, facing=-1,
                    climb_mode="land", wall_side="right",
                    climb_effect="land", climb_progress=0.5,
                    fall_reason=reason, slip_from_mode=sfm,
                )
                self.assertEqual(_extract_snapshot(c), base_snap)

        # Sprite ignores slip_from_mode completely
        if cp.is_pillow_available():
            from PIL import Image

            with tempfile.TemporaryDirectory() as tmp:
                tp = Path(tmp)
                src = tp / "s.png"
                Image.new("RGBA", (120, 120), (140, 150, 160, 255)).save(src, format="PNG")
                pk = cp.import_single_sprite(src, name="Miu", characters_dir=tp / "chars")
                sp = cp.SpritePainter(pk)
                captured_args: list[tuple[bool, float]] = []

                def _spy(*, image_key: str, canvas_size: int, mirror: bool, squish_y: float, angle_deg: float) -> _DummyPhoto:
                    captured_args.append((mirror, angle_deg))
                    return _DummyPhoto(None)

                try:
                    with mock.patch.object(sp, "_get_transformed_photo", side_effect=_spy):
                        for mode, eff, prog in (("fall", "slip", 0.0), ("land", "land", 0.5), ("recover", "recover_brush_off", 0.12)):
                            captured_args.clear()
                            sp.draw(
                                c, st_bt, phase=0, facing=-1,
                                climb_mode=mode, wall_side="left",
                                climb_effect=eff, climb_progress=prog,
                                fall_reason="slip", slip_from_mode="",
                            )
                            base = captured_args[-1]
                            for sfm in ("climb_up", "climb_down"):
                                captured_args.clear()
                                sp.draw(
                                    c, st_bt, phase=0, facing=-1,
                                    climb_mode=mode, wall_side="left",
                                    climb_effect=eff, climb_progress=prog,
                                    fall_reason="slip", slip_from_mode=sfm,
                                )
                                self.assertEqual(captured_args[-1], base)
                finally:
                    sp.cleanup()

    def test_7_debug_slip_down_trigger_and_frozen_guard(self) -> None:
        """trigger_debug_slip_down starts climb_down high on edge, auto-slips with slip_from_mode='climb_down', blocked when frozen."""
        st_bt = _bs("binh_thuong")
        wa = (4, 4, 1362, 724)
        floor_y = wa[3] - 200
        min_height = cfg.CLIMB_FALL_MIN_HEIGHT_PX + cfg.CLIMB_DEBUG_SLIP_HEIGHT_PAD_PX

        # (a) Left & right edges under preview_active=True
        for start_x, exp_wall in ((40, "left"), (1200, "right")):
            win = _make_stub_window(real_state=st_bt, preview_primary="vui")
            win._pet_x = start_x
            win.render = mock.MagicMock()  # type: ignore[method-assign]
            win.engine.debug = True
            res = win.trigger_debug_slip_down()
            self.assertIsNone(res)
            self.assertEqual(win.climb.state.mode, "climb_down")
            self.assertEqual(win.climb.state.wall_side, exp_wall)
            self.assertTrue(win.climb.state.debug_forced)
            self.assertAlmostEqual(win.climb.state.debug_slip_after_sec, cfg.CLIMB_DEBUG_SLIP_AFTER_SEC, places=6)
            self.assertGreaterEqual(floor_y - win._pet_y, min_height)

            seen_modes: set[str] = set()
            saw_slip_from: str | None = None
            nx, ny = win._pet_x, win._pet_y
            st_vui = _bs("vui")
            for _ in range(180):
                nx, ny = win.climb.step(
                    0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                    state=st_vui, allow_climb=True, playful_climb=True,
                    is_walking=False, preview_active=True, input_open=False, hidden=False, dragging=False,
                )
                seen_modes.add(win.climb.state.mode)
                if win.climb.state.mode == "fall" and saw_slip_from is None:
                    saw_slip_from = win.climb.state.slip_from_mode
                    self.assertEqual(win.climb.state.fall_reason, "slip")
                if win.climb.state.mode == "idle":
                    break
            self.assertEqual(saw_slip_from, "climb_down")
            self.assertTrue({"fall", "land", "recover", "idle"}.issubset(seen_modes))
            self.assertFalse(win.climb.state.debug_forced)
            self.assertEqual(win.climb.state.debug_slip_after_sec, 0.0)

        # Reset behavior on drag / hide / allow_window_climb=False + blocked negative emotion
        win_blk = _make_stub_window(real_state=st_bt, preview_primary="doi")
        win_blk.engine.debug = True
        msg_blk = win_blk.trigger_debug_slip_down()
        self.assertIsNotNone(msg_blk)
        self.assertEqual(win_blk.climb.state.mode, "idle")

        for reset_kind in ("drag", "hide", "allow_off"):
            win_r = _make_stub_window(real_state=st_bt, preview_primary="vui")
            win_r.engine.debug = True
            win_r.render = mock.MagicMock()  # type: ignore[method-assign]
            self.assertIsNone(win_r.trigger_debug_slip_down())
            win_r.climb.step(
                0.06, pet_x=win_r._pet_x, pet_y=win_r._pet_y, canvas_size=200, work_area=wa,
                state=_bs("vui"),
                allow_climb=(reset_kind != "allow_off"),
                playful_climb=True,
                is_walking=False,
                preview_active=True,
                input_open=False,
                hidden=(reset_kind == "hide"),
                dragging=(reset_kind == "drag"),
            )
            self.assertFalse(win_r.climb.state.debug_forced, reset_kind)
            self.assertEqual(win_r.climb.state.debug_slip_after_sec, 0.0, reset_kind)

        # (b) Guarded when frozen (no dev override) or engine.debug=False
        win_fz = _make_stub_window(real_state=st_bt)
        win_fz.engine.debug = True
        with mock.patch("core.app_paths.is_frozen", return_value=True), mock.patch(
            "core.app_paths.is_dev_override_enabled", return_value=False
        ):
            msg_fz = win_fz.trigger_debug_slip_down()
        self.assertEqual(msg_fz, "Chế độ debug đang tắt.")
        self.assertEqual(win_fz.climb.state.mode, "idle")

        win_nd = _make_stub_window(real_state=st_bt)
        win_nd.engine.debug = False
        self.assertEqual(win_nd.trigger_debug_slip_down(), "Chế độ debug đang tắt.")
        self.assertEqual(win_nd.climb.state.mode, "idle")


if __name__ == "__main__":
    unittest.main()
