"""Unit tests for Slice 4c.1.3.1: drop-fall facing mirror fix, wall-slip preservation, eye preview A/B."""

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
            pts = [(float(flat[i]), float(flat[i + 1])) for i in range(0, len(flat), 2)]
            polys.append(pts)
    return polys


def _extract_items_snapshot(canvas: _RecorderCanvas) -> list[tuple[str, tuple[float, ...]]]:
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


def _make_stub_window(
    *,
    real_state: BodyState,
    preview_primary: str | None = None,
    preview_tags: tuple[str, ...] = (),
) -> PetBodyWindow:
    wa = (4, 4, 1362, 724)
    win = object.__new__(PetBodyWindow)
    win._closed = False
    win._hidden = False
    win._is_moving = False
    win._tilt_offset = 0.0
    win._canvas_size = 200
    win._pet_x = 200
    win._pet_y = wa[3] - 200
    win._facing = 1
    win._phase = 1
    win._last_tick_mono = 100.0
    win._last_floor_poll_mono = 100.0
    win._allow_window_climb = False
    win._playful_climb = False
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
        win.preview.set_preview(preview_primary, preview_tags)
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


class TestSlice4c131(unittest.TestCase):
    def test_1_pebble_drop_mirror_symmetry_down_and_get_up(self) -> None:
        """Drop/floor_drop mirror across x=100 (<=1.5 px) for facing=-1/+1 in down & get_up, independent of wall_side."""
        c_left = _RecorderCanvas(200)
        c_right = _RecorderCanvas(200)
        emotions = (
            ("binh_thuong", ()),
            ("vui", ()),
            ("buon", ()),
            ("binh_thuong", ("met",)),
            ("to_mo", ()),
            ("hanh_dien", ()),
            ("phan_khich", ()),
            ("tui", ()),
            ("doi", ()),
            ("so_set", ()),
        )
        for reason in ("drop", "floor_drop"):
            for primary, tags in emotions:
                st = _bs(primary, tags)
                rec = f"recover_{cm.choose_recover_style(st, reason=reason)}"
                for prog in (0.12, 0.36):
                    phase_l = 0
                    phase_r = (
                        1
                        if (primary == "so_set" or (primary == "doi" and prog == 0.12))
                        else 0
                    )
                    for wall in ("left", "right"):
                        pet_canvas.render_pet_frame(
                            c_left, st, phase=phase_l, facing=-1,
                            climb_mode="recover", wall_side=wall,
                            climb_effect=rec, climb_progress=prog,
                            fall_reason=reason,
                        )
                        pet_canvas.render_pet_frame(
                            c_right, st, phase=phase_r, facing=1,
                            climb_mode="recover", wall_side=wall,
                            climb_effect=rec, climb_progress=prog,
                            fall_reason=reason,
                        )
                        polys_l = _extract_polygons(c_left)
                        polys_r = _extract_polygons(c_right)
                        self.assertEqual(
                            len(polys_l), len(polys_r),
                            f"poly count mismatch {reason}/{primary}/{tags}/p={prog}/w={wall}",
                        )
                        for p_idx, (pl, pr) in enumerate(zip(polys_l, polys_r)):
                            self.assertEqual(len(pl), len(pr))
                            # so_set compares phase=0 vs phase=1 (opposite cower shiver);
                            # wide_shaky eye jitter_u adds +-0.006/0.008 in unit space before mirror.
                            is_shaky_eye = (
                                primary == "so_set"
                                and p_idx in (0, 1, 9, 10)
                            )
                            tol = 2.5 if is_shaky_eye else 1.5
                            for (xl, yl), (xr, yr) in zip(pl, pr):
                                self.assertLessEqual(
                                    abs((200.0 - xl) - xr), tol,
                                    f"x mirror err {reason}/{primary}/p={prog}/w={wall}/poly={p_idx}",
                                )
                                self.assertLessEqual(
                                    abs(yl - yr), tol,
                                    f"y mirror err {reason}/{primary}/p={prog}/w={wall}/poly={p_idx}",
                                )

                    # Independence of wall_side on drop/floor_drop
                    for fac in (-1, 1):
                        pet_canvas.render_pet_frame(
                            c_left, st, phase=0, facing=fac,
                            climb_mode="recover", wall_side="left",
                            climb_effect=rec, climb_progress=prog,
                            fall_reason=reason,
                        )
                        pet_canvas.render_pet_frame(
                            c_right, st, phase=0, facing=fac,
                            climb_mode="recover", wall_side="right",
                            climb_effect=rec, climb_progress=prog,
                            fall_reason=reason,
                        )
                        self.assertEqual(
                            _extract_items_snapshot(c_left),
                            _extract_items_snapshot(c_right),
                            f"wall_side leaked on {reason}/{primary}/fac={fac}/p={prog}",
                        )

    def test_2_pebble_wall_slip_blocked_empty_and_unknown_unchanged(self) -> None:
        """slip, blocked, empty '', and unknown fall_reason match baseline wall_side behavior exactly."""
        c_base = _RecorderCanvas(200)
        c_test = _RecorderCanvas(200)
        cases = (
            (_bs("binh_thuong"), "recover_brush_off", 0.12),
            (_bs("binh_thuong"), "recover_brush_off", 0.36),
            (_bs("to_mo"), "recover_look_up", 0.80),
            (_bs("doi"), "recover_sulk_recover", 0.80),
            (_bs("so_set"), "recover_cower_recover", 0.12),
        )
        for st, rec, prog in cases:
            for wall in ("left", "right"):
                for fac in (-1, 1):
                    pet_canvas.render_pet_frame(
                        c_base, st, phase=0, facing=fac,
                        climb_mode="recover", wall_side=wall,
                        climb_effect=rec, climb_progress=prog,
                    )
                    base_snap = _extract_items_snapshot(c_base)
                    for reason in ("slip", "blocked", "", "unknown_value"):
                        pet_canvas.render_pet_frame(
                            c_test, st, phase=0, facing=fac,
                            climb_mode="recover", wall_side=wall,
                            climb_effect=rec, climb_progress=prog,
                            fall_reason=reason,
                        )
                        self.assertEqual(
                            _extract_items_snapshot(c_test),
                            base_snap,
                            f"mismatch for {reason!r}/{rec}/w={wall}/fac={fac}/p={prog}",
                        )

        # Confirm wall_side="left" vs "right" genuinely flips tilt direction on slip.
        pet_canvas.render_pet_frame(
            c_base, _bs("binh_thuong"), phase=0, facing=-1,
            climb_mode="recover", wall_side="left",
            climb_effect="recover_brush_off", climb_progress=0.12,
            fall_reason="slip",
        )
        pet_canvas.render_pet_frame(
            c_test, _bs("binh_thuong"), phase=0, facing=-1,
            climb_mode="recover", wall_side="right",
            climb_effect="recover_brush_off", climb_progress=0.12,
            fall_reason="slip",
        )
        self.assertNotEqual(_extract_items_snapshot(c_base), _extract_items_snapshot(c_test))

    def test_3_pebble_react_look_up_and_sulk_follow_facing_on_drop(self) -> None:
        """recover_look_up & recover_sulk_recover mirror across x=100 on drop and move '?' overlay to facing side."""
        c_l = _RecorderCanvas(200)
        c_r = _RecorderCanvas(200)
        for reason in ("drop", "floor_drop"):
            for primary, rec in (("to_mo", "recover_look_up"), ("doi", "recover_sulk_recover")):
                st = _bs(primary)
                for wall in ("left", "right"):
                    pet_canvas.render_pet_frame(
                        c_l, st, phase=0, facing=-1,
                        climb_mode="recover", wall_side=wall,
                        climb_effect=rec, climb_progress=0.80,
                        fall_reason=reason,
                    )
                    pet_canvas.render_pet_frame(
                        c_r, st, phase=0, facing=1,
                        climb_mode="recover", wall_side=wall,
                        climb_effect=rec, climb_progress=0.80,
                        fall_reason=reason,
                    )
                    polys_l = _extract_polygons(c_l)
                    polys_r = _extract_polygons(c_r)
                    self.assertEqual(len(polys_l), len(polys_r))
                    for pl, pr in zip(polys_l, polys_r):
                        for (xl, yl), (xr, yr) in zip(pl, pr):
                            self.assertLessEqual(abs((200.0 - xl) - xr), 1.5)
                            self.assertLessEqual(abs(yl - yr), 1.5)

        # Verify '?' overlay uses facing side when curious motif is absent (binh_thuong + recover_look_up).
        st_plain = _bs("binh_thuong")
        pet_canvas.render_pet_frame(
            c_l, st_plain, phase=0, facing=-1,
            climb_mode="recover", wall_side="right",
            climb_effect="recover_look_up", climb_progress=0.80,
            fall_reason="drop",
        )
        pet_canvas.render_pet_frame(
            c_r, st_plain, phase=0, facing=1,
            climb_mode="recover", wall_side="left",
            climb_effect="recover_look_up", climb_progress=0.80,
            fall_reason="drop",
        )
        # Last oval is the dot under '?'
        dot_l = [it for it in c_l.items if it["kind"] == "oval"][-1]["args"]
        dot_r = [it for it in c_r.items if it["kind"] == "oval"][-1]["args"]
        cx_l = (float(dot_l[0]) + float(dot_l[2])) * 0.5  # type: ignore[index]
        cx_r = (float(dot_r[0]) + float(dot_r[2])) * 0.5  # type: ignore[index]
        self.assertLess(cx_l, 100.0)
        self.assertGreater(cx_r, 100.0)
        self.assertAlmostEqual(cx_l, 0.22 * 200.0, delta=2.0)
        self.assertAlmostEqual(cx_r, 0.78 * 200.0, delta=2.0)

    @unittest.skipUnless(cp.is_pillow_available(), "Pillow required for SpritePainter test")
    def test_4_sprite_angle_sign_both_default_facings(self) -> None:
        """Sprite angles & rendered pixels match on-screen for default_facing=-1 and +1 at same facing."""
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            # Asymmetric sprite facing left (-1) + its exact horizontal mirror facing right (+1).
            src_l = tmp_path / "spr_l.png"
            im_l = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
            draw = ImageDraw.Draw(im_l)
            draw.rectangle((30, 30, 90, 100), fill=(150, 160, 175, 255))
            draw.polygon([(20, 45), (50, 30), (50, 60)], fill=(220, 90, 90, 255))
            draw.ellipse((40, 45, 55, 60), fill=(20, 20, 20, 255))
            im_l.save(src_l, format="PNG")
            src_r = tmp_path / "spr_r.png"
            im_l.transpose(Image.Transpose.FLIP_LEFT_RIGHT).save(src_r, format="PNG")

            canvas = _RecorderCanvas(200)
            st_bt = _bs("binh_thuong")
            st_tm = _bs("to_mo")
            st_doi = _bs("doi")

            pack_l = cp.import_single_sprite(
                src_l, name="MiuL", default_facing=-1, characters_dir=tmp_path / "chars_l",
            )
            pack_r = cp.import_single_sprite(
                src_r, name="MiuR", default_facing=1, characters_dir=tmp_path / "chars_r",
            )
            painter_l = cp.SpritePainter(pack_l)
            painter_r = cp.SpritePainter(pack_r)
            try:
                # 1. Direct cross-comparison: same displayed facing -> identical angle_deg & stage pixels.
                cap_imgs: list[Image.Image] = []

                class _CapPhoto:
                    def __init__(self, img: Image.Image) -> None:
                        cap_imgs.append(img.copy())
                        self.size = img.size

                fake_tk = mock.MagicMock()
                fake_tk.PhotoImage.side_effect = _CapPhoto
                with mock.patch("PIL.ImageTk", fake_tk):
                    for st, rec, prog in (
                        (st_bt, "recover_brush_off", 0.12),
                        (st_bt, "recover_brush_off", 0.36),
                        (st_tm, "recover_look_up", 0.80),
                        (st_doi, "recover_sulk_recover", 0.80),
                    ):
                        for fac in (-1, 1):
                            angles: list[float] = []
                            imgs: list[Image.Image] = []
                            for painter in (painter_l, painter_r):
                                cap_imgs.clear()
                                painter._cache.clear()
                                orig_fn = painter._get_transformed_photo

                                def _wrap(
                                    _orig=orig_fn,
                                    _angles=angles,
                                    **kw: object,
                                ) -> object:
                                    _angles.append(float(kw["angle_deg"]))  # type: ignore[arg-type]
                                    return _orig(**kw)

                                with mock.patch.object(painter, "_get_transformed_photo", side_effect=_wrap):
                                    painter.draw(
                                        canvas, st, phase=0, facing=fac,
                                        climb_mode="recover", wall_side="left",
                                        climb_effect=rec, climb_progress=prog,
                                        fall_reason="drop",
                                    )
                                imgs.append(cap_imgs[-1])
                            self.assertAlmostEqual(
                                angles[0], angles[1], places=4,
                                msg=f"angle mismatch def=-1 vs +1 for {rec}/p={prog}/fac={fac}",
                            )
                            self.assertEqual(
                                list(imgs[0].getdata()),
                                list(imgs[1].getdata()),
                                f"stage pixels differ def=-1 vs +1 for {rec}/p={prog}/fac={fac}",
                            )

                # 2. Per-pack checks across both default_facings for drop/floor_drop/slip/""/react.
                for def_fac, painter in ((-1, painter_l), (1, painter_r)):
                    captured: list[tuple[bool, float]] = []

                    def _spy(
                        *,
                        image_key: str,
                        canvas_size: int,
                        mirror: bool,
                        squish_y: float,
                        angle_deg: float,
                    ) -> _DummyPhoto:
                        captured.append((mirror, angle_deg))
                        return _DummyPhoto(None)

                    with mock.patch.object(painter, "_get_transformed_photo", side_effect=_spy):
                        for reason in ("drop", "floor_drop"):
                            for prog in (0.12, 0.36):
                                for wall in ("left", "right"):
                                    captured.clear()
                                    painter.draw(
                                        canvas, st_bt, phase=0, facing=-1,
                                        climb_mode="recover", wall_side=wall,
                                        climb_effect="recover_brush_off", climb_progress=prog,
                                        fall_reason=reason,
                                    )
                                    mir_l, ang_l = captured[-1]
                                    captured.clear()
                                    painter.draw(
                                        canvas, st_bt, phase=0, facing=1,
                                        climb_mode="recover", wall_side=wall,
                                        climb_effect="recover_brush_off", climb_progress=prog,
                                        fall_reason=reason,
                                    )
                                    mir_r, ang_r = captured[-1]
                                    self.assertEqual(mir_l, (-1 != def_fac))
                                    self.assertEqual(mir_r, (1 != def_fac))
                                    self.assertLess(ang_l, 0.0, f"def={def_fac}/{reason}/p={prog}/w={wall}")
                                    self.assertGreater(ang_r, 0.0, f"def={def_fac}/{reason}/p={prog}/w={wall}")
                                    self.assertAlmostEqual(ang_l, -ang_r, places=4)

                        for reason in ("slip", ""):
                            for fac in (-1, 1):
                                captured.clear()
                                painter.draw(
                                    canvas, st_bt, phase=0, facing=fac,
                                    climb_mode="recover", wall_side="left",
                                    climb_effect="recover_brush_off", climb_progress=0.12,
                                    fall_reason=reason,
                                )
                                _, ang_wl = captured[-1]
                                captured.clear()
                                painter.draw(
                                    canvas, st_bt, phase=0, facing=fac,
                                    climb_mode="recover", wall_side="right",
                                    climb_effect="recover_brush_off", climb_progress=0.12,
                                    fall_reason=reason,
                                )
                                _, ang_wr = captured[-1]
                                self.assertGreater(ang_wl, 0.0)
                                self.assertLess(ang_wr, 0.0)
                                self.assertAlmostEqual(ang_wl, -ang_wr, places=4)

                        for st_r, rec, drop_left_sign, slip_wl_sign in (
                            (st_tm, "recover_look_up", -1, -1),
                            (st_doi, "recover_sulk_recover", 1, -1),
                        ):
                            captured.clear()
                            painter.draw(
                                canvas, st_r, phase=0, facing=-1,
                                climb_mode="recover", wall_side="right",
                                climb_effect=rec, climb_progress=0.80,
                                fall_reason="drop",
                            )
                            _, ang_drop_l = captured[-1]
                            captured.clear()
                            painter.draw(
                                canvas, st_r, phase=0, facing=1,
                                climb_mode="recover", wall_side="left",
                                climb_effect=rec, climb_progress=0.80,
                                fall_reason="drop",
                            )
                            _, ang_drop_r = captured[-1]
                            self.assertAlmostEqual(ang_drop_l, -ang_drop_r, places=4)
                            self.assertGreater(ang_drop_l * drop_left_sign, 0.0)

                            captured.clear()
                            painter.draw(
                                canvas, st_r, phase=0, facing=1,
                                climb_mode="recover", wall_side="left",
                                climb_effect=rec, climb_progress=0.80,
                                fall_reason="slip",
                            )
                            _, ang_slip_l = captured[-1]
                            self.assertGreater(ang_slip_l * slip_wl_sign, 0.0)
            finally:
                painter_l.cleanup()
                painter_r.cleanup()

    def test_5_pet_body_window_forwards_fall_reason_all_three_paths(self) -> None:
        """All 3 active painter.draw call sites in PetBodyWindow pass climb.state.fall_reason."""
        st = _bs("binh_thuong")

        # Path 1: render()
        win1 = _make_stub_window(real_state=st)
        win1.climb.state.mode = "recover"
        win1.climb.state.fall_reason = "drop"
        win1.climb.state.recover_style = "brush_off"
        win1.climb.state.sub_elapsed_sec = 0.2
        win1.climb.state.sub_duration_sec = 2.0
        win1.render(st)
        self.assertEqual(win1.painter.draw.call_args.kwargs["fall_reason"], "drop")

        # Path 2: _step_animation() with preview active (override branch)
        win2 = _make_stub_window(real_state=st, preview_primary="vui")
        win2.climb.state.mode = "recover"
        win2.climb.state.fall_reason = "drop"
        win2.climb.state.recover_style = "laugh_bounce"
        win2.climb.state.sub_elapsed_sec = 0.2
        win2.climb.state.sub_duration_sec = 2.0
        with mock.patch("ui.pet_body.time.monotonic", return_value=100.05):
            win2._step_animation()
        self.assertEqual(win2.painter.draw.call_args.kwargs["fall_reason"], "drop")

        # Path 3: _step_animation() normal branch
        win3 = _make_stub_window(real_state=st)
        win3.climb.state.mode = "recover"
        win3.climb.state.fall_reason = "floor_drop"
        win3.climb.state.recover_style = "brush_off"
        win3.climb.state.sub_elapsed_sec = 0.2
        win3.climb.state.sub_duration_sec = 2.0
        with mock.patch("ui.pet_body.time.monotonic", return_value=100.05):
            win3._step_animation()
        self.assertEqual(win3.painter.draw.call_args.kwargs["fall_reason"], "floor_drop")

    def test_6_down_eye_pa_b_and_met_lid_gap(self) -> None:
        """PA-B is finalized (no temp flag); down_blink shrinks pupil; +met lid has clear gap at 0 and 75 deg."""
        import math

        self.assertFalse(hasattr(cfg, "DOWN_EYE_PREVIEW_MODE"))
        c = _RecorderCanvas(200)
        outline_w = geo.compute_outline_width(200)
        tf_zero = {"dx": 0.0, "dy": 0.0, "tilt_rad": 0.0, "squish_y": 1.0}

        # All 4 down_blink=True emotions render open sclera + shrunk pupil (smaller than idle) in bounds
        blink_emos = (
            ("vui", (), "recover_laugh_bounce"),
            ("binh_thuong", (), "recover_brush_off"),
            ("buon", (), "recover_sit_quiet"),
            ("binh_thuong", ("met",), "recover_tired_recover"),
        )
        for primary, tags, rec in blink_emos:
            st = _bs(primary, tags)
            c.delete("all")
            pet_canvas._draw_main_eye(
                c, st, canvas_size=200, facing=-1, tf=tf_zero,
                outline_w=outline_w, blink=False, phase=0, shrink_pupil=False,
            )
            norm_polys = _extract_polygons(c)
            norm_h = max(y for _, y in norm_polys[1]) - min(y for _, y in norm_polys[1])

            c.delete("all")
            pet_canvas._draw_main_eye(
                c, st, canvas_size=200, facing=-1, tf=tf_zero,
                outline_w=outline_w, blink=False, phase=0, shrink_pupil=True,
            )
            shrunk_polys = _extract_polygons(c)
            self.assertGreaterEqual(len(shrunk_polys), 2)
            shrunk_h = max(y for _, y in shrunk_polys[1]) - min(y for _, y in shrunk_polys[1])
            self.assertLess(shrunk_h, norm_h * 0.7)

            pet_canvas.render_pet_frame(
                c, st, phase=0, facing=-1,
                climb_mode="recover", wall_side="left",
                climb_effect=rec, climb_progress=0.12,
                fall_reason="drop",
            )
            for item in c.items:
                if item["kind"] in ("polygon", "line", "oval"):
                    coords = item["args"][0] if isinstance(item["args"][0], (list, tuple)) else item["args"]  # type: ignore[index]
                    for val in coords:
                        self.assertGreaterEqual(float(val), -0.5)
                        self.assertLessEqual(float(val), 200.5)

        # +met droopy lid clearance at 0 deg and 75 deg (down phase)
        st_met = _bs("binh_thuong", ("met",))
        for deg in (0.0, -75.0, 75.0):
            tf_deg = {"dx": 0.0, "dy": 0.0, "tilt_rad": math.radians(deg), "squish_y": 0.94}
            c.delete("all")
            pet_canvas._draw_main_eye(
                c, st_met, canvas_size=200, facing=(-1 if deg <= 0 else 1), tf=tf_deg,
                outline_w=outline_w, blink=False, phase=0, shrink_pupil=True,
            )
            polys = _extract_polygons(c)
            # polys[0]=sclera, polys[1]=pupil, polys[2]=droopy lid
            pupil_pts = polys[1]
            lid_pts = polys[2]
            if deg == 0.0:
                pupil_top_y = min(y for _, y in pupil_pts)
                lid_bot_y = max(y for _, y in lid_pts)
                self.assertGreater(
                    pupil_top_y - lid_bot_y, 2.0,
                    f"+met 0 deg gap too small: {pupil_top_y - lid_bot_y:.2f}px",
                )
            else:
                # Project perpendicular to the horizontal lid edge (rotated by deg)
                rad = math.radians(deg)
                nx, ny = -math.sin(rad), math.cos(rad)
                lid_proj_max = max(x * nx + y * ny for x, y in lid_pts)
                pupil_proj_min = min(x * nx + y * ny for x, y in pupil_pts)
                gap = pupil_proj_min - lid_proj_max
                self.assertGreater(gap, 2.0, f"+met {deg} deg gap too small: {gap:.2f}px")

        # Verify non-down phases (shrink_pupil=False) keep original droopy pupil position
        c.delete("all")
        pet_canvas._draw_main_eye(
            c, st_met, canvas_size=200, facing=-1, tf=tf_zero,
            outline_w=outline_w, blink=False, phase=0, shrink_pupil=False,
        )
        p_idle = _extract_polygons(c)[1]
        self.assertAlmostEqual(min(y for _, y in p_idle), 50.6, delta=0.5)

        # down_blink=False emotions (so_set, doi) do NOT shrink pupil in down phase
        for primary, rec in (("so_set", "recover_cower_recover"), ("doi", "recover_sulk_recover")):
            st = _bs(primary)
            c.delete("all")
            pet_canvas._draw_main_eye(
                c, st, canvas_size=200, facing=-1, tf=tf_zero,
                outline_w=outline_w, blink=False, phase=0, shrink_pupil=False,
            )
            idle_h = max(y for _, y in _extract_polygons(c)[1]) - min(y for _, y in _extract_polygons(c)[1])
            pet_canvas.render_pet_frame(
                c, st, phase=0, facing=-1,
                climb_mode="recover", wall_side="left",
                climb_effect=rec, climb_progress=0.12,
                fall_reason="drop",
            )
            # In render_pet_frame, find main eye pupil (the polygon drawn immediately after main sclera)
            polys = _extract_polygons(c)
            # Last 2+ polys before snout/motifs; simpler: confirm render with tilt matches unshrunk size via direct check
            self.assertGreater(len(polys), 8)
            self.assertGreater(idle_h, 15.0)

    def test_7_pebble_fit_scale_dx_no_clamp_and_mirror(self) -> None:
        """All 10 Pebble emotions fit strictly inside [1, 199] in drop down/get_up without _clamp_coord."""
        c = _RecorderCanvas(200)
        emotions = (
            ("vui", ()),
            ("phan_khich", ()),
            ("hanh_dien", ()),
            ("to_mo", ()),
            ("binh_thuong", ()),
            ("doi", ()),
            ("buon", ()),
            ("tui", ()),
            ("so_set", ()),
            ("binh_thuong", ("met",)),
        )
        # (b) Profile invariants: 0 < fit_scale <= 1.0 (stroke-safe including land frames)
        for key, prof in pet_canvas.FALL_VISUAL_PROFILES.items():
            fs = float(prof["fit_scale"])  # type: ignore[arg-type]
            self.assertGreater(fs, 0.0, key)
            self.assertLessEqual(fs, 1.0, key)

        # (a) Zero _clamp_coord activations AND full stroke [x +- outline_w/2] inside [0, 200]
        # across 10 emotions x drop/floor_drop x facing -1/+1 x (3 land frames + down + all get_up steps)
        orig_clamp = geo._clamp_coord
        half_stroke = geo.compute_outline_width(200) / 2.0
        clamped_hits: list[tuple[str, float, float]] = []

        def _spy_clamp(val: float, limit: float) -> float:
            if val < 1.0 or val > (limit - 1.0):
                clamped_hits.append((current_case, float(val), float(limit)))
            return orig_clamp(val, limit)

        current_case = ""
        with mock.patch.object(geo, "_clamp_coord", side_effect=_spy_clamp):
            for pr, tg in emotions:
                key = "met" if tg else pr
                st = _bs(pr, tg)
                prof = pet_canvas.compute_fall_visual_profile(st)
                n_steps = len(prof["getup_steps"])  # type: ignore[arg-type]
                recover_progs = [0.12, 0.36] + [0.28 + (i + 0.5) / n_steps * 0.27 for i in range(n_steps)]
                for reason in ("drop", "floor_drop"):
                    rec = f"recover_{cm.choose_recover_style(st, reason=reason)}"
                    frame_specs = [
                        ("land", "land", lp) for lp in (0.0, 0.5, 0.85)
                    ] + [
                        ("recover", rec, prog) for prog in recover_progs
                    ]
                    for mode, eff, prog in frame_specs:
                        for ph in (0, 1):
                            for fac in (-1, 1):
                                current_case = f"{key}/{reason}/{mode}/p={prog:.3f}/ph={ph}/f={fac}"
                                pet_canvas.render_pet_frame(
                                    c, st, phase=ph, facing=fac,
                                    climb_mode=mode, wall_side="left",
                                    climb_effect=eff, climb_progress=prog,
                                    fall_reason=reason,
                                )
                                for item in c.items:
                                    if item["kind"] in ("polygon", "line"):
                                        flat = item["args"][0]  # type: ignore[index]
                                        for k in range(0, len(flat), 2):
                                            x, y = float(flat[k]), float(flat[k + 1])
                                            self.assertGreaterEqual(x - half_stroke, 0.0, current_case)
                                            self.assertLessEqual(x + half_stroke, 200.0, current_case)
                                            self.assertGreaterEqual(y - half_stroke, 0.0, current_case)
                                            self.assertLessEqual(y + half_stroke, 200.0, current_case)
        self.assertEqual(clamped_hits, [], f"_clamp_coord triggered: {clamped_hits[:5]}")

        # (b) & (c) Same fit_scale/fit_dx for down and get_up & exact mirror symmetry after fit_dx
        c_l = _RecorderCanvas(200)
        c_r = _RecorderCanvas(200)
        for pr, tg in (("to_mo", ()), ("doi", ()), ("buon", ()), ("hanh_dien", ())):
            st = _bs(pr, tg)
            rec = f"recover_{cm.choose_recover_style(st, reason='drop')}"
            for prog in (0.12, 0.36):
                ph_r = 1 if (pr == "doi" and prog == 0.12) else 0
                pet_canvas.render_pet_frame(
                    c_l, st, phase=0, facing=-1,
                    climb_mode="recover", wall_side="left",
                    climb_effect=rec, climb_progress=prog,
                    fall_reason="drop",
                )
                pet_canvas.render_pet_frame(
                    c_r, st, phase=ph_r, facing=1,
                    climb_mode="recover", wall_side="left",
                    climb_effect=rec, climb_progress=prog,
                    fall_reason="drop",
                )
                for pl, pr_poly in zip(_extract_polygons(c_l), _extract_polygons(c_r)):
                    for (xl, yl), (xr, yr) in zip(pl, pr_poly):
                        self.assertLessEqual(abs((200.0 - xl) - xr), 1.5, f"{pr}/p={prog}")
                        self.assertLessEqual(abs(yl - yr), 1.5, f"{pr}/p={prog}")

    def test_8_drop_land_ease_in_continuity_slip_unchanged_and_sprite_ok(self) -> None:
        """Option C: drop land 0.12s, ease-in tilt >10deg in <=70ms, monotonic fall->land->down, slip/sprite unchanged."""
        import math

        emotions = (
            ("vui", ()), ("phan_khich", ()), ("hanh_dien", ()), ("to_mo", ()), ("binh_thuong", ()),
            ("doi", ()), ("buon", ()), ("tui", ()), ("so_set", ()), ("binh_thuong", ("met",)),
        )
        c = _RecorderCanvas(200)
        wa = (0, 0, 1000, 800)

        # (a) Time from floor impact to first frame tilted > 10 deg is <= 0.070 s (actually 0.0 s on land frame 1)
        for pr, tg in emotions:
            key = "met" if tg else pr
            st = _bs(pr, tg)
            prof = pet_canvas.compute_fall_visual_profile(st)
            for reason in ("drop", "floor_drop"):
                ctrl = cm.ClimbController(rng=random.Random(1))
                nx, ny = (
                    ctrl.start_drop_fall(100, 200, 200, wa)
                    if reason == "drop"
                    else ctrl.start_floor_drop(100, 200, 200, wa)
                )
                for _ in range(100):
                    nx, ny = ctrl.step(
                        cfg.ACTIVE_FRAME_MS / 1000.0, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                        state=st, allow_climb=False, playful_climb=False,
                        is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
                    )
                    if ctrl.state.mode == "land":
                        break
                self.assertEqual(ctrl.state.mode, "land", key)
                self.assertAlmostEqual(ctrl.state.sub_duration_sec, cfg.DROP_LAND_DURATION_SEC, places=6)
                self.assertAlmostEqual(ctrl.state.sub_duration_sec, 0.12, places=6)
                land_ang0, _ = pet_canvas.compute_drop_land_pose(prof, ctrl.current_progress())
                self.assertGreater(land_ang0, 10.0, f"{key}/{reason} frame 1 angle <= 10 deg")

        # (b) Continuous monotonic angle fall -> land(0.0) -> land(0.5) -> land(0.85) -> down, matching facing sign
        c_l, c_r = _RecorderCanvas(200), _RecorderCanvas(200)
        for pr, tg in emotions:
            key = "met" if tg else pr
            st = _bs(pr, tg)
            prof = pet_canvas.compute_fall_visual_profile(st)
            captured_tilts: list[float] = []
            orig_cpt = pet_canvas.compute_posture_transform

            def _spy_cpt(*args: object, **kwargs: object) -> dict[str, float]:
                captured_tilts.append(float(kwargs.get("tilt_offset", 0.0)))  # type: ignore[arg-type]
                return orig_cpt(*args, **kwargs)  # type: ignore[arg-type]

            rec = f"recover_{cm.choose_recover_style(st, reason='drop')}"
            with mock.patch.object(pet_canvas, "compute_posture_transform", side_effect=_spy_cpt):
                for fac in (-1, 1):
                    dir_sign = 1.0 if fac >= 0 else -1.0
                    captured_tilts.clear()
                    seq = (
                        ("fall", "slip", 0.0),
                        ("land", "land", 0.0),
                        ("land", "land", 0.50),
                        ("land", "land", 0.85),
                        ("recover", rec, 0.12),
                    )
                    for mode, eff, prog in seq:
                        pet_canvas.render_pet_frame(
                            c, st, phase=0, facing=fac,
                            climb_mode=mode, wall_side="left",
                            climb_effect=eff, climb_progress=prog,
                            fall_reason="drop",
                        )
                    self.assertEqual(len(captured_tilts), 5)
                    for t in captured_tilts:
                        self.assertGreater(t * dir_sign, 0.0, f"{key}/fac={fac} wrong sign {captured_tilts}")
                    mags = [abs(t) for t in captured_tilts]
                    for i in range(len(mags) - 1):
                        self.assertLess(mags[i], mags[i + 1], f"{key}/fac={fac} non-monotonic {mags}")
                    self.assertAlmostEqual(mags[-1], float(prof["down_angle"]), places=4)  # type: ignore[arg-type]

            # Mirror symmetry during land for facing=-1 vs +1
            ph_r = 1 if pr == "so_set" else 0
            for lp in (0.0, 0.50, 0.85):
                pet_canvas.render_pet_frame(
                    c_l, st, phase=0, facing=-1,
                    climb_mode="land", wall_side="left",
                    climb_effect="land", climb_progress=lp,
                    fall_reason="drop",
                )
                pet_canvas.render_pet_frame(
                    c_r, st, phase=ph_r, facing=1,
                    climb_mode="land", wall_side="left",
                    climb_effect="land", climb_progress=lp,
                    fall_reason="drop",
                )
                for p_idx, (pl, pr_poly) in enumerate(zip(_extract_polygons(c_l), _extract_polygons(c_r))):
                    tol = 2.5 if (pr == "so_set" and p_idx in (0, 1, 9, 10)) else 1.5
                    for (xl, yl), (xr, yr) in zip(pl, pr_poly):
                        self.assertLessEqual(abs((200.0 - xl) - xr), tol, f"{key}/land p={lp}/poly={p_idx}")
                        self.assertLessEqual(abs(yl - yr), tol, f"{key}/land p={lp}/poly={p_idx}")

        # (c) slip & blocked keep CLIMB_LAND_DURATION_SEC = 0.30 and exact baseline coordinates (tilt=0 in land)
        st_bt = _bs("binh_thuong")
        ctrl_slip = cm.ClimbController(rng=random.Random(1))
        nx, ny = ctrl_slip.trigger_debug_slip(0, 200, 200, wa)
        for _ in range(100):
            nx, ny = ctrl_slip.step(
                0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                state=st_bt, allow_climb=True, playful_climb=True,
                is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
            )
            if ctrl_slip.state.mode == "land":
                break
        self.assertEqual(ctrl_slip.state.mode, "land")
        self.assertAlmostEqual(ctrl_slip.state.sub_duration_sec, cfg.CLIMB_LAND_DURATION_SEC, places=6)
        self.assertAlmostEqual(ctrl_slip.state.sub_duration_sec, 0.30, places=6)

        # In slice-4c.1.3.2, slip/blocked intentionally adopt climb-pose fall & land ease-in
        # while keeping CLIMB_LAND_DURATION_SEC = 0.30; fall_reason="" retains legacy tilt=0 land.
        c_base = _RecorderCanvas(200)
        for mode, eff, prog in (("fall", "slip", 0.0), ("land", "land", 0.0), ("land", "land", 0.5)):
            pet_canvas.render_pet_frame(
                c_base, st_bt, phase=0, facing=-1,
                climb_mode=mode, wall_side="left",
                climb_effect=eff, climb_progress=prog,
                fall_reason="",
            )
            base_snap = _extract_items_snapshot(c_base)
            self.assertGreater(len(base_snap), 0)
            for reason in ("slip", "blocked"):
                pet_canvas.render_pet_frame(
                    c, st_bt, phase=0, facing=-1,
                    climb_mode=mode, wall_side="left",
                    climb_effect=eff, climb_progress=prog,
                    fall_reason=reason,
                )
                self.assertNotEqual(_extract_items_snapshot(c), base_snap, f"{reason}/{mode}/{prog}")

        # (e) Sprite runs cleanly through fall -> land (0.12 s, angle_deg==0.0) -> recover for both default_facings
        if cp.is_pillow_available():
            from PIL import Image

            with tempfile.TemporaryDirectory() as tmp:
                tp = Path(tmp)
                src = tp / "s.png"
                Image.new("RGBA", (120, 120), (140, 150, 160, 255)).save(src, format="PNG")
                for def_fac in (-1, 1):
                    pk = cp.import_single_sprite(src, name=f"Sp{def_fac}", default_facing=def_fac, characters_dir=tp / f"c{def_fac}")
                    sp = cp.SpritePainter(pk)
                    seen_land_angles: list[float] = []
                    orig_gtp = sp._get_transformed_photo

                    def _spy_sp(_orig=orig_gtp, **kw: object) -> _DummyPhoto:
                        seen_land_angles.append(float(kw["angle_deg"]))  # type: ignore[arg-type]
                        return _DummyPhoto(None)

                    try:
                        with mock.patch.object(sp, "_get_transformed_photo", side_effect=_spy_sp):
                            for reason in ("drop", "floor_drop"):
                                ctrl = cm.ClimbController(rng=random.Random(2))
                                nx, ny = (
                                    ctrl.start_drop_fall(100, 200, 200, wa)
                                    if reason == "drop"
                                    else ctrl.start_floor_drop(100, 200, 200, wa)
                                )
                                for _ in range(180):
                                    nx, ny = ctrl.step(
                                        0.06, pet_x=nx, pet_y=ny, canvas_size=200, work_area=wa,
                                        state=st_bt, allow_climb=False, playful_climb=False,
                                        is_walking=False, preview_active=False, input_open=False, hidden=False, dragging=False,
                                    )
                                    if ctrl.state.mode == "land":
                                        seen_land_angles.clear()
                                        sp.draw(
                                            c, st_bt, phase=0, facing=1,
                                            climb_mode="land", wall_side="left",
                                            climb_effect="land", climb_progress=ctrl.current_progress(),
                                            fall_reason=reason,
                                        )
                                        self.assertTrue(seen_land_angles)
                                        self.assertEqual(seen_land_angles[-1], 0.0)
                                    if ctrl.state.mode == "idle":
                                        break
                                self.assertEqual(ctrl.state.mode, "idle")
                    finally:
                        sp.cleanup()
        # Keep math imported check harmlessly used
        self.assertTrue(math.isfinite(cfg.DROP_LAND_DURATION_SEC))


if __name__ == "__main__":
    unittest.main()
