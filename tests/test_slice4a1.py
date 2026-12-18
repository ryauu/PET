"""Unit tests for Slice 4a.1: Pebble normalized anatomy, bounds, hitbox, z-order, and DPI scaling."""

from __future__ import annotations

import inspect
import os
import unittest
from unittest import mock

from core.body_state import BodyState
from mind import expressions
from sensors import screen_workarea
from ui import pet_canvas, pet_geometry
from ui import ui_config as cfg
from ui.debug_panel import build_preview_body_state


class _RecorderCanvas:
    """Minimal mock Canvas recording polygons, lines, and configured size."""

    def __init__(self, width: int = cfg.PET_CANVAS_WIDTH) -> None:
        self.width = int(width)
        self.items: list[dict[str, object]] = []

    def cget(self, key: str) -> str:
        if key == "width":
            return str(self.width)
        if key == "height":
            return str(self.width)
        return ""

    def delete(self, _tag: str) -> None:
        self.items.clear()

    def create_polygon(self, coords: list[float], **kwargs: object) -> int:
        self.items.append({"kind": "polygon", "coords": list(coords), **kwargs})
        return len(self.items)

    def create_line(self, coords: list[float], **kwargs: object) -> int:
        self.items.append({"kind": "line", "coords": list(coords), **kwargs})
        return len(self.items)


def _to_pairs(flat: list[float]) -> list[tuple[float, float]]:
    return [(float(flat[i]), float(flat[i + 1])) for i in range(0, len(flat), 2)]


class TestSlice4a1(unittest.TestCase):
    def test_1_pebble_anatomy_parts_counts_and_palette(self) -> None:
        """Pebble geometry defines 4 legs, 1 thick tail, 2 eyes, 3 seam groups, 4-lobe clover, snout."""
        self.assertEqual(len(pet_geometry.LEGS), 4)
        behind = [k for k, v in pet_geometry.LEGS.items() if v["behind_body"]]
        front = [k for k, v in pet_geometry.LEGS.items() if not v["behind_body"]]
        self.assertEqual(len(behind), 1)
        self.assertEqual(len(front), 3)

        self.assertGreaterEqual(len(pet_geometry.TAIL_POLY), 5)
        self.assertEqual(len(pet_geometry.TAIL_FACET_LINES), 2)
        self.assertIn("cu", pet_geometry.MAIN_EYE)
        self.assertIn("cu", pet_geometry.SECONDARY_EYE)
        self.assertEqual(set(pet_geometry.BODY_SEAMS.keys()), {"cheek", "crown", "flank"})
        self.assertGreaterEqual(len(pet_geometry.FLANK_CLOVER_POLY), 16)
        self.assertIn("nose_u", pet_geometry.SNOUT)

        sig = inspect.signature(pet_canvas.draw_pet)
        self.assertEqual(
            list(sig.parameters.keys()),
            ["canvas", "state", "phase", "facing", "blink", "tilt_offset"],
        )

        rec = _RecorderCanvas(cfg.PET_CANVAS_WIDTH)
        pet_canvas.draw_pet(rec, build_preview_body_state("binh_thuong"), phase=1, facing=-1)  # type: ignore[arg-type]
        light_polys = [
            it
            for it in rec.items
            if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_BODY_LIGHT
        ]
        self.assertEqual(len(light_polys), 4)
        clover_polys = [
            it
            for it in rec.items
            if it["kind"] == "polygon"
            and it.get("fill") == cfg.COLOR_BODY_MAIN
            and it.get("outline") == cfg.COLOR_BODY_LIGHT
        ]
        self.assertEqual(len(clover_polys), 1)

    def test_2_all_expressions_tags_scales_and_facings_stay_within_canvas_bounds(self) -> None:
        """All 9 expressions, 4 overlays, blink, facings, phases, and scales stay inside canvas."""
        tag_sets: list[tuple[str, ...]] = [
            (),
            ("met",),
            ("canh_giac",),
            ("dang_nguoi",),
            ("yen_tam",),
        ]
        for size in (120, 200, 250, 300, 400):
            rec = _RecorderCanvas(size)
            for primary in expressions.EMOTION_EXPRESSIONS:
                for tags in tag_sets:
                    state = build_preview_body_state(primary, tags)
                    for facing in (-1, 1):
                        for blink in (False, True):
                            for phase in (0, 1, 2):
                                pet_canvas.draw_pet(
                                    rec,  # type: ignore[arg-type]
                                    state,
                                    phase=phase,
                                    facing=facing,
                                    blink=blink,
                                )
                                self.assertGreater(len(rec.items), 5)
                                for it in rec.items:
                                    coords = it["coords"]  # type: ignore[index]
                                    for x, y in _to_pairs(coords):  # type: ignore[arg-type]
                                        self.assertGreaterEqual(x, 0.0, msg=f"{primary}/{tags}/{size}")
                                        self.assertLessEqual(x, float(size), msg=f"{primary}/{tags}/{size}")
                                        self.assertGreaterEqual(y, 0.0, msg=f"{primary}/{tags}/{size}")
                                        self.assertLessEqual(y, float(size), msg=f"{primary}/{tags}/{size}")

    def test_3_hitbox_transparency_and_secondary_eye_z_order(self) -> None:
        """No TRANSPARENT_KEY in drawings, corners stay clear, center hits body, eye2 is under body."""
        size = cfg.PET_CANVAS_WIDTH
        rec = _RecorderCanvas(size)

        for primary in expressions.EMOTION_EXPRESSIONS:
            for tags in ((), ("met",), ("yen_tam",)):
                pet_canvas.draw_pet(
                    rec,  # type: ignore[arg-type]
                    build_preview_body_state(primary, tags),
                    phase=1,
                    facing=-1,
                )
                for it in rec.items:
                    self.assertNotEqual(it.get("fill"), cfg.TRANSPARENT_KEY)
                    self.assertNotEqual(it.get("outline"), cfg.TRANSPARENT_KEY)

        # Detailed z-order + corner/center hitbox check on neutral pose
        state = build_preview_body_state("binh_thuong")
        pet_canvas.draw_pet(rec, state, phase=1, facing=-1)  # type: ignore[arg-type]

        # Body polygon is first filled MAIN polygon with COLOR_OUTLINE AFTER tail & eye2
        body_indices = [
            idx
            for idx, it in enumerate(rec.items)
            if it["kind"] == "polygon"
            and it.get("fill") == cfg.COLOR_BODY_MAIN
            and it.get("outline") == cfg.COLOR_OUTLINE
            and len(it["coords"]) == len(pet_geometry.BODY_POLY) * 2  # type: ignore[arg-type]
        ]
        self.assertEqual(len(body_indices), 1)
        body_idx = body_indices[0]

        # Secondary eye white sclera + pupil must appear BEFORE body_idx (drawn behind body outline)
        eye_white_indices = [
            idx
            for idx, it in enumerate(rec.items)
            if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_EYE_WHITE
        ]
        self.assertGreaterEqual(len(eye_white_indices), 2)
        self.assertLess(eye_white_indices[0], body_idx)
        self.assertGreater(eye_white_indices[1], body_idx)

        body_pts = _to_pairs(rec.items[body_idx]["coords"])  # type: ignore[arg-type]
        tf = pet_canvas.compute_posture_transform(state.posture, phase=1, facing=-1)
        center_pt = pet_geometry.unit_to_canvas(0.42, 0.52, canvas_size=size, facing=-1, tf=tf)
        self.assertTrue(pet_geometry.point_in_polygon(center_pt[0], center_pt[1], body_pts))

        hit_polys = [
            _to_pairs(it["coords"])  # type: ignore[arg-type]
            for it in rec.items
            if it["kind"] == "polygon" and it.get("fill") not in ("", cfg.TRANSPARENT_KEY)
        ]
        for corner in ((0.0, 0.0), (size - 1.0, 0.0), (0.0, size - 1.0), (size - 1.0, size - 1.0)):
            for poly in hit_polys:
                self.assertFalse(
                    pet_geometry.point_in_polygon(corner[0], corner[1], poly),
                    msg=f"Corner {corner} unexpectedly covered by drawn polygon",
                )

    def test_4_dpi_single_scaling_and_canvas_size_math(self) -> None:
        """PET_BASE_SIZE=200 scales cleanly once by PET_SCALE * dpi_scale."""
        self.assertEqual(cfg.PET_BASE_SIZE, 200)
        self.assertEqual(cfg.PET_CANVAS_WIDTH, 200)
        self.assertEqual(cfg.PET_CANVAS_HEIGHT, 200)

        self.assertEqual(pet_geometry.compute_canvas_size(1.0, 1.0), 200)
        self.assertEqual(pet_geometry.compute_canvas_size(1.0, 1.25), 250)
        self.assertEqual(pet_geometry.compute_canvas_size(1.0, 1.5), 300)
        self.assertEqual(pet_geometry.compute_canvas_size(0.5, 1.0), 100)
        self.assertEqual(pet_geometry.compute_canvas_size(2.0, 1.0), 400)
        # Safety clamping
        self.assertEqual(pet_geometry.compute_canvas_size(99.0, 1.0), 400)
        self.assertEqual(pet_geometry.compute_canvas_size(0.01, 1.0), 100)

        if os.name == "nt":
            dpi_scale = screen_workarea.get_dpi_scale()
            self.assertGreaterEqual(dpi_scale, 1.0)
            self.assertLessEqual(dpi_scale, 2.5)
        with mock.patch.object(screen_workarea.os, "name", "posix"):
            self.assertEqual(screen_workarea.get_dpi_scale(), 1.0)

    def test_5_static_tail_and_legs_no_continuous_wag_or_stepping(self) -> None:
        """Tail and legs stay rigidly locked across phases; cower vs chest_up uses static tail_dv."""
        tf_a = pet_canvas.compute_posture_transform("upright", phase=0, facing=-1)
        tf_b = pet_canvas.compute_posture_transform("upright", phase=5, facing=-1)
        self.assertEqual(tf_a["tail_dv"], 0.0)
        self.assertEqual(tf_b["tail_dv"], 0.0)

        # Rigid check: tail & leg centroids maintain constant distance to body centroid across phases
        def _centroid(pts: list[tuple[float, float]]) -> tuple[float, float]:
            return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))

        dists: list[tuple[float, float]] = []
        for ph in (0, 2, 5, 7):
            tf = pet_canvas.compute_posture_transform("upright", phase=ph, facing=-1)
            body_c = _centroid(
                pet_geometry.transform_poly(pet_geometry.BODY_POLY, canvas_size=200, facing=-1, tf=tf)
            )
            tail_c = _centroid(
                pet_geometry.transform_poly(pet_geometry.TAIL_POLY, canvas_size=200, facing=-1, tf=tf)
            )
            leg_c = _centroid(
                pet_geometry.transform_poly(
                    pet_geometry.LEGS["leg_front_right"]["poly"],  # type: ignore[arg-type]
                    canvas_size=200,
                    facing=-1,
                    tf=tf,
                )
            )
            dists.append(
                (
                    round(((tail_c[0] - body_c[0]) ** 2 + (tail_c[1] - body_c[1]) ** 2) ** 0.5, 4),
                    round(((leg_c[0] - body_c[0]) ** 2 + (leg_c[1] - body_c[1]) ** 2) ** 0.5, 4),
                )
            )
        self.assertEqual(len(set(dists)), 1)

        tf_cower = pet_canvas.compute_posture_transform("cower", phase=1, facing=-1)
        tf_proud = pet_canvas.compute_posture_transform("chest_up", phase=1, facing=-1)
        self.assertGreater(tf_cower["tail_dv"], 0.0)
        self.assertLess(tf_proud["tail_dv"], 0.0)


if __name__ == "__main__":
    unittest.main()
