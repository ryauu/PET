"""Unit and GUI tests for Slice 4f.6: 4-size pet selector, live resize, Q-S1/Q-S2/Q-S3."""

from __future__ import annotations

import json
import re
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from core.body_state import BodyState
from core.engine import Engine
from storage import db
from ui import character_painter as cp
from ui import pet_canvas, pet_geometry
from ui import settings_store
from ui import settings_window as sw_mod
from ui import skin as skin_mod
from ui import ui_config as cfg
from ui.pet_body import PetBodyWindow


def _measure_body_center(canvas: tk.Canvas) -> tuple[float, float]:
    """Return centroid of the largest polygon (BODY_POLY) on a real Tk canvas."""
    best_area = -1.0
    best_cx, best_cy = 0.0, 0.0
    for iid in canvas.find_all():
        if canvas.type(iid) != "polygon":
            continue
        coords = canvas.coords(iid)
        if len(coords) < 12:
            continue
        xs = coords[0::2]
        ys = coords[1::2]
        area = (max(xs) - min(xs)) * (max(ys) - min(ys))
        if area > best_area:
            best_area = area
            best_cx = (min(xs) + max(xs)) / 2.0
            best_cy = (min(ys) + max(ys)) / 2.0
    return best_cx, best_cy


def _rects_overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return not (a[2] <= b[0] or a[0] >= b[2] or a[3] <= b[1] or a[1] >= b[3])


class TestSlice4f6(unittest.TestCase):
    def test_1_settings_store_pet_size_default_validate_fallback_and_persist(self) -> None:
        """pet_size defaults to 'medium', validates all 4 presets, preserves keys, and logs bad values."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            log_path = Path(tmp) / "pebble.log"
            self.assertEqual(settings_store.load_pet_size(cfg_path, log_path=log_path), "medium")

            cfg_path.write_text(
                json.dumps({"db_path": "storage/custom.db", "debug": False, "custom_key": "keep"}),
                encoding="utf-8",
            )
            for key in ("tiny", "small", "medium", "large"):
                saved = settings_store.save_pet_size(key, cfg_path, log_path=log_path)
                self.assertEqual(saved, key)
                self.assertEqual(settings_store.load_pet_size(cfg_path, log_path=log_path), key)
                raw = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertEqual(raw["db_path"], "storage/custom.db")
                self.assertFalse(raw["debug"])
                self.assertEqual(raw["custom_key"], "keep")

            # Invalid value falls back to 'medium' and logs warning
            cfg_path.write_text(json.dumps({"pet_size": "giant"}), encoding="utf-8")
            self.assertEqual(settings_store.load_pet_size(cfg_path, log_path=log_path), "medium")
            self.assertIn("pet_size", log_path.read_text(encoding="utf-8"))

    def test_2_canvas_sizes_all_4_presets_and_5_dpis_and_tiny_outline_eye_visibility(self) -> None:
        """All 4 presets x 5 DPIs stay <= 400 px; Pebble at 'tiny' (100 px) keeps clear outline & eyes."""
        expected = {
            "tiny": (100, 125, 150, 175, 200),
            "small": (120, 150, 180, 210, 240),
            "medium": (150, 188, 225, 262, 300),
            "large": (200, 250, 300, 350, 400),
        }
        dpis = (1.0, 1.25, 1.5, 1.75, 2.0)
        for key, exp_row in expected.items():
            sc = cfg.PET_SIZE_SCALES[key]
            for dpi, exp_px in zip(dpis, exp_row):
                got = pet_geometry.compute_canvas_size(sc, dpi)
                self.assertEqual(got, exp_px, f"{key}@{dpi}")
                self.assertLessEqual(got, cfg.CHARACTER_MAX_IMPORT_DIM)

        # Verify 'tiny' (100x100 @ 100% DPI) renders visible bold outline and eyes strictly inside bounds
        self.assertGreaterEqual(pet_geometry.compute_outline_width(100), 2)
        root = tk.Tk()
        root.withdraw()
        try:
            cv = tk.Canvas(root, width=100, height=100, bg=cfg.TRANSPARENT_KEY)
            st = BodyState(
                primary="binh_thuong",
                expression="neutral",
                eyes="round",
                mouth="neutral",
                posture="upright",
                brow="none",
                aura="none",
            )
            pet_canvas.render_pet_frame(cv, st, phase=0, facing=-1, blink=False, tilt_offset=0.0)
            white_polys = 0
            pupil_polys = 0
            for iid in cv.find_all():
                ctype = cv.type(iid)
                coords = cv.coords(iid)
                self.assertTrue(all(0.0 <= c <= 100.0 for c in coords), f"out of 100x100 bounds: {coords}")
                if ctype in ("polygon", "oval"):
                    fill = str(cv.itemcget(iid, "fill")).lower()
                    if fill == cfg.COLOR_EYE_WHITE.lower():
                        white_polys += 1
                    elif fill == cfg.COLOR_EYE_PUPIL.lower():
                        pupil_polys += 1
            self.assertGreaterEqual(white_polys, 2, "both eye whites must be drawn at tiny 100px")
            self.assertGreaterEqual(pupil_polys, 2, "both pupils must be drawn at tiny 100px")
        finally:
            root.destroy()

    def test_3_qs1_linear_motion_amplitude_no_scale_squared_at_06_and_200dpi(self) -> None:
        """Q-S1: Pebble recover/shake displacement scales linearly with canvas_size/200 (not scale^2)."""
        root = tk.Tk()
        root.withdraw()
        try:
            st_laugh = BodyState(
                primary="phan_khich",
                expression="excited",
                eyes="sparkle_wide",
                mouth="big_grin",
                posture="upright",
                brow="none",
                aura="none",
            )
            hop_dy: dict[int, float] = {}
            for sz in (120, 200, 400):
                cv = tk.Canvas(root, width=sz, height=sz, bg=cfg.TRANSPARENT_KEY)
                pet_canvas.render_pet_frame(
                    cv, st_laugh, phase=0, facing=-1, blink=False, tilt_offset=0.0,
                    climb_effect="", climb_progress=0.0,
                )
                _, base_cy = _measure_body_center(cv)
                cv.delete("all")
                # recover_progress=0.60 -> react subphase beat=0 (peak hop)
                pet_canvas.render_pet_frame(
                    cv, st_laugh, phase=0, facing=-1, blink=False, tilt_offset=0.0,
                    climb_effect="recover_laugh_bounce", climb_progress=0.56, fall_reason="drop",
                )
                _, hop_cy = _measure_body_center(cv)
                hop_dy[sz] = base_cy - hop_cy

            self.assertGreater(hop_dy[200], 5.0)
            ratio_06 = hop_dy[120] / hop_dy[200]
            ratio_20 = hop_dy[400] / hop_dy[200]
            # Linear scaling: ~0.6 (NOT 0.36) and ~2.0 (NOT 4.0)
            self.assertAlmostEqual(ratio_06, 0.6, delta=0.10, msg=f"hop_dy={hop_dy}")
            self.assertAlmostEqual(ratio_20, 2.0, delta=0.12, msg=f"hop_dy={hop_dy}")

            # Verify horizontal shake in fall_shake (so_set profile has fall_shake=True) scales linearly
            st_shaky = BodyState(
                primary="so_set",
                expression="scared",
                eyes="wide_shaky",
                mouth="tremble",
                posture="cower",
                brow="none",
                aura="none",
            )
            shake_dx: dict[int, float] = {}
            for sz in (120, 200, 400):
                cv = tk.Canvas(root, width=sz, height=sz, bg=cfg.TRANSPARENT_KEY)
                pet_canvas.render_pet_frame(
                    cv, st_shaky, phase=0, facing=-1, blink=False, tilt_offset=0.0,
                    climb_effect="slip", climb_progress=0.5, fall_reason="drop",
                )
                cx0, _ = _measure_body_center(cv)
                cv.delete("all")
                pet_canvas.render_pet_frame(
                    cv, st_shaky, phase=1, facing=-1, blink=False, tilt_offset=0.0,
                    climb_effect="slip", climb_progress=0.5, fall_reason="drop",
                )
                cx1, _ = _measure_body_center(cv)
                shake_dx[sz] = abs(cx1 - cx0)

            self.assertGreater(shake_dx[200], 4.0)
            self.assertAlmostEqual(shake_dx[120] / shake_dx[200], 0.6, delta=0.12, msg=f"shake_dx={shake_dx}")
            self.assertAlmostEqual(shake_dx[400] / shake_dx[200], 2.0, delta=0.15, msg=f"shake_dx={shake_dx}")
        finally:
            root.destroy()

    def test_4_qs2_sprite_motion_scales_hop_shaky_and_climb_step(self) -> None:
        """Q-S2: sprite hop, wide_shaky shake, and climb offset scale linearly; WALK_STEP_PX unchanged."""
        self.assertEqual(cfg.WALK_STEP_PX, 3)
        self.assertEqual(cfg.CLIMB_STEP_UP_PX, 2)
        self.assertEqual(cfg.CLIMB_STEP_DOWN_PX, 3)
        self.assertEqual(cfg.DROP_FALL_ACCEL_PX, 4.5)
        self.assertEqual(cfg.PET_DRAG_THRESHOLD_PX, 4)

        st_walk = BodyState(
            primary="binh_thuong",
            expression="neutral",
            eyes="round",
            mouth="neutral",
            posture="upright",
            brow="none",
            aura="none",
        )
        hop_base = abs(float(cp.compute_sprite_motion(
            st_walk, phase=0, facing=-1, tilt_offset=0.0, is_moving=True, canvas_size=200
        )["dy"]))
        hop_tiny = abs(float(cp.compute_sprite_motion(
            st_walk, phase=0, facing=-1, tilt_offset=0.0, is_moving=True, canvas_size=100
        )["dy"]))
        hop_small = abs(float(cp.compute_sprite_motion(
            st_walk, phase=0, facing=-1, tilt_offset=0.0, is_moving=True, canvas_size=120
        )["dy"]))
        hop_200 = abs(float(cp.compute_sprite_motion(
            st_walk, phase=0, facing=-1, tilt_offset=0.0, is_moving=True, canvas_size=400
        )["dy"]))
        self.assertAlmostEqual(hop_tiny / hop_base, 0.5, places=3)
        self.assertAlmostEqual(hop_small / hop_base, 0.6, places=3)
        self.assertAlmostEqual(hop_200 / hop_base, 2.0, places=3)

        st_shaky = BodyState(
            primary="so_set",
            expression="scared",
            eyes="wide_shaky",
            mouth="tremble",
            posture="cower",
            brow="none",
            aura="none",
        )
        sh_base = abs(float(cp.compute_sprite_motion(
            st_shaky, phase=0, facing=-1, tilt_offset=0.0, is_moving=False, canvas_size=200
        )["dx"]))
        sh_tiny = abs(float(cp.compute_sprite_motion(
            st_shaky, phase=0, facing=-1, tilt_offset=0.0, is_moving=False, canvas_size=100
        )["dx"]))
        sh_200 = abs(float(cp.compute_sprite_motion(
            st_shaky, phase=0, facing=-1, tilt_offset=0.0, is_moving=False, canvas_size=400
        )["dx"]))
        self.assertAlmostEqual(sh_tiny / sh_base, 0.5, places=3)
        self.assertAlmostEqual(sh_200 / sh_base, 2.0, places=3)

        # Verify SpritePainter climb_up offset scales with canvas_size / 200
        try:
            Image, _ = cp._load_pillow()
        except Exception:
            self.skipTest("Pillow not available")
        with tempfile.TemporaryDirectory() as tmp:
            img_p = Path(tmp) / "s.png"
            Image.new("RGBA", (64, 64), (100, 150, 200, 255)).save(img_p)
            pack = cp.CharacterPack(
                pack_id="test_s",
                name="Test",
                root_dir=Path(tmp),
                default_facing=-1,
                anchor_feet=(0.5, 0.96),
                anchor_mouth=(0.5, 0.45),
                allow_overlay_effects=False,
                images={"binh_thuong": img_p.name},
            )
            painter = cp.SpritePainter(pack)
            root = tk.Tk()
            root.withdraw()
            try:
                dy_off: dict[int, float] = {}
                for sz in (100, 200, 400):
                    cv = tk.Canvas(root, width=sz, height=sz, bg=cfg.TRANSPARENT_KEY)
                    painter.draw(cv, st_walk, phase=0, facing=-1, climb_mode="climb_up", wall_side="left")
                    img_items = [i for i in cv.find_all() if cv.type(i) == "image"]
                    self.assertEqual(len(img_items), 1)
                    _ix, iy = cv.coords(img_items[0])
                    dy_off[sz] = (sz * 0.5) - iy
                self.assertAlmostEqual(dy_off[100], 1.0, delta=0.05)
                self.assertAlmostEqual(dy_off[200], 2.0, delta=0.05)
                self.assertAlmostEqual(dy_off[400], 4.0, delta=0.05)
                # Confirm clear_cache empties both caches
                self.assertTrue(bool(painter._cache))
                self.assertTrue(bool(painter._fitted_cache))
                painter.clear_cache()
                self.assertEqual(len(painter._cache), 0)
                self.assertEqual(len(painter._fitted_cache), 0)
            finally:
                root.destroy()

    def test_5_live_resize_flush_taskbar_drag_popups_climb_fall_and_sprite_cache_clear(self) -> None:
        """Default is 'medium' flush on taskbar; live resize anchors floor/wall, clears cache, keeps popups clear."""
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "cfg.json"
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                wa = (0, 0, 1366, 728)
                with (
                    mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0),
                    mock.patch("sensors.screen_workarea.get_work_area", return_value=wa),
                    mock.patch("sensors.screen_workarea.get_effective_work_area", return_value=wa),
                ):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=cfg_path)
                    try:
                        eff_wa = win._work_area()
                        # Default = medium (150 px), flush on taskbar (Q-S3)
                        self.assertEqual(win._pet_size, "medium")
                        self.assertEqual(win._canvas_size, 150)
                        self.assertEqual(win._pet_y, eff_wa[3] - 150)

                        # Spy on clear_cache
                        called = []
                        orig_painter = win.painter
                        orig_painter.clear_cache = lambda: called.append(True)  # type: ignore[attr-defined]

                        # Live resize across all 4 sizes keeps bottom flush on taskbar
                        for key, exp_px in (("tiny", 100), ("large", 200), ("small", 120), ("tiny", 100)):
                            win.set_pet_size(key, persist=True)
                            self.assertEqual(win._canvas_size, exp_px)
                            self.assertEqual(int(float(win.canvas.cget("width"))), exp_px)
                            self.assertEqual(win._pet_y + exp_px, eff_wa[3], f"{key} must stay flush on taskbar")
                            self.assertEqual(json.loads(cfg_path.read_text(encoding="utf-8"))["pet_size"], key)
                        self.assertEqual(len(called), 4)

                        # At 'tiny' (100 px): drag up and release -> drops cleanly to taskbar without floating
                        win._pet_y = eff_wa[3] - 280
                        win._drag_moved = True
                        win._dragging = True
                        win._on_left_release(type("E", (), {})())  # type: ignore[arg-type]
                        for _ in range(80):
                            if win.climb.state.mode == "idle":
                                break
                            nx, ny = win.climb.step(
                                0.06,
                                pet_x=win._pet_x,
                                pet_y=win._pet_y,
                                canvas_size=win._canvas_size,
                                work_area=eff_wa,
                                state=win._current_state,
                                allow_climb=True,
                                playful_climb=True,
                                is_walking=False,
                                preview_active=False,
                                input_open=False,
                                hidden=False,
                                dragging=False,
                            )
                            win._pet_x, win._pet_y = nx, ny
                        self.assertEqual(win._pet_y, eff_wa[3] - 100)

                        # At 'tiny' (100 px): bubble & chat popup do not cover pet rect
                        win._show_input_popup()
                        win._show_bubble("Chào bạn! Pebble tí hon nè.", "info", None)
                        win.root.update()
                        pet_rect = (win._pet_x, win._pet_y, win._pet_x + 100, win._pet_y + 100)
                        if win.input_win.winfo_ismapped():
                            ix, iy = win.input_win.winfo_x(), win.input_win.winfo_y()
                            in_rect = (ix, iy, ix + win.input_win.winfo_width(), iy + win.input_win.winfo_height())
                            self.assertFalse(_rects_overlap(pet_rect, in_rect), f"input {in_rect} covers pet {pet_rect}")
                        if win.bubble_win.winfo_ismapped():
                            bx, by = win.bubble_win.winfo_x(), win.bubble_win.winfo_y()
                            b_rect = (bx, by, bx + win._bubble_w, by + win._bubble_h)
                            self.assertFalse(_rects_overlap(pet_rect, b_rect), f"bubble {b_rect} covers pet {pet_rect}")

                        # Wall-climb resize keeps pet flush on left/right walls
                        win._pet_x, win._pet_y = eff_wa[0], 300
                        win.climb.state.mode = "climb_up"
                        win.climb.state.wall_side = "left"
                        win.set_pet_size("large", persist=False)
                        self.assertEqual(win._canvas_size, 200)
                        self.assertEqual(win._pet_x, eff_wa[0])
                        win.climb.state.wall_side = "right"
                        win._pet_x = eff_wa[2] - 200
                        win.set_pet_size("tiny", persist=False)
                        self.assertEqual(win._pet_x, eff_wa[2] - 100)
                    finally:
                        win.close()
            finally:
                conn.close()

    def test_6_settings_4_buttons_no_numbers_no_clipping_across_all_dpis(self) -> None:
        """Settings shows 'Tí hon | Nhỏ | Vừa | Lớn' with zero digits and no clipping at DPI 100..200%."""
        wa_1366 = (0, 0, 1366, 728)
        root = tk.Tk()
        root.withdraw()
        try:
            for theme in ("light", "night"):
                for scale in (1.0, 1.25, 1.5, 1.75, 2.0):
                    chosen: list[str] = []
                    sk = skin_mod.PngWallSkin(theme=theme)
                    sw = sw_mod.SettingsWindow(
                        root,
                        skin=sk,
                        dpi_scale=scale,
                        work_area=wa_1366,
                        pet_size="medium",
                        on_pet_size_change=chosen.append,
                    )
                    try:
                        root.update()
                        cv = sw.list_canvas
                        labels = [
                            cv.itemcget(iid, "text")
                            for iid in cv.find_withtag("settings_pet_size_opt")
                            if cv.type(iid) == "text"
                        ]
                        self.assertEqual(labels, ["Tí hon", "Nhỏ", "Vừa", "Lớn"])
                        for lbl in labels:
                            self.assertIsNone(re.search(r"\d", lbl), f"Digit found in button label: {lbl!r}")

                        bar_bb = cv.bbox("settings_pet_size_bar")
                        self.assertIsNotNone(bar_bb)
                        self.assertGreaterEqual(bar_bb[0], 0)
                        self.assertLessEqual(bar_bb[2], sw._viewport_w, f"{theme}@{scale} bar overflows viewport")

                        # Every label bbox fits strictly inside its segment rect
                        for opt_key, _opt_lbl in sw_mod.PET_SIZE_OPTIONS:
                            sx0, sy0, sx1, sy1 = sw._pet_size_rects[opt_key]
                            txt_items = [
                                i for i in cv.find_withtag(f"pet_size_{opt_key}")
                                if cv.type(i) == "text"
                            ]
                            self.assertEqual(len(txt_items), 1)
                            tbb = cv.bbox(txt_items[0])
                            self.assertIsNotNone(tbb)
                            self.assertGreaterEqual(tbb[0], sx0, f"{theme}@{scale} {opt_key} left clip: {tbb} vs {(sx0, sx1)}")
                            self.assertLessEqual(tbb[2], sx1, f"{theme}@{scale} {opt_key} right clip: {tbb} vs {(sx0, sx1)}")

                        # Clicking each inactive segment triggers callback with exact key
                        if scale == 1.0 and theme == "light":
                            for opt_key in ("tiny", "small", "large", "medium"):
                                sx0, sy0, sx1, sy1 = sw._pet_size_rects[opt_key]
                                ev = type("E", (), {"x": (sx0 + sx1) // 2, "y": int(round((sy0 + sy1) / 2 - cv.canvasy(0)))})()
                                sw._on_list_click(ev)  # type: ignore[arg-type]
                            self.assertEqual(chosen, ["tiny", "small", "large", "medium"])
                    finally:
                        sw.close()
            self.assertEqual(db.get_latest_schema_version(), 12)
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
