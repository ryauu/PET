"""Unit tests for Slice 4a.1.1: Pebble proportions, tucked peeking eye, snug 4 legs, and brow bounds."""

from __future__ import annotations

import inspect
import unittest

from core.body_state import BodyState
from mind import expressions
from ui import pet_canvas, pet_geometry as geo
from ui import ui_config as cfg


class _RecorderCanvas:
    def __init__(self, width: int = cfg.PET_CANVAS_WIDTH) -> None:
        self.width = int(width)
        self.items: list[dict[str, object]] = []

    def cget(self, key: str) -> str:
        return str(self.width) if key in ("width", "height") else ""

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


class TestSlice4a11(unittest.TestCase):
    def test_1_all_brows_strictly_inside_body_polygon(self) -> None:
        """Every brow vertex across all SUPPORTED_BROWS stays strictly inside BODY_POLY."""
        for brow in sorted(pet_canvas.SUPPORTED_BROWS):
            pts = pet_canvas._brow_points(brow)
            for u, v in pts:
                self.assertTrue(
                    geo.point_in_polygon(u, v, geo.BODY_POLY),
                    msg=f"Brow {brow!r} point {(u, v)} protrudes outside BODY_POLY",
                )

            # Verify transformed canvas points stay inside transformed BODY_POLY for both facings
            for facing in (-1, 1):
                tf = pet_canvas.compute_posture_transform("upright", phase=1, facing=facing)
                body_c = geo.transform_poly(geo.BODY_POLY, canvas_size=200, facing=facing, tf=tf)
                brow_c = geo.transform_poly(pts, canvas_size=200, facing=facing, tf=tf)
                for px, py in brow_c:
                    self.assertTrue(
                        geo.point_in_polygon(px, py, body_c),
                        msg=f"Transformed brow {brow!r} (facing={facing}) out of body at {(px, py)}",
                    )

        # Also check full expression states including doi/so_set/phan_khich
        for primary in ("doi", "so_set", "phan_khich", "buon", "tui", "to_mo", "hanh_dien", "vui"):
            row = expressions.get_expression(primary)
            pts = pet_canvas._brow_points(str(row["brow"]))
            for u, v in pts:
                self.assertTrue(geo.point_in_polygon(u, v, geo.BODY_POLY), msg=primary)

    def test_2_secondary_eye_tucked_below_crown_and_behind_body(self) -> None:
        """Secondary peeking eye stays in y ~0.10..0.36 below crown, behind body contour."""
        se = geo.SECONDARY_EYE
        oval = geo.make_oval_poly(
            se["cu"],
            se["cv"],
            se["rx"],
            se["ry"],
            steps=24,
            tilt_deg=se["tilt_deg"],
        )
        crown_min_y = min(p[1] for p in geo.BODY_POLY)
        eye_min_y = min(p[1] for p in oval)
        eye_max_y = max(p[1] for p in oval)
        self.assertGreater(eye_min_y, crown_min_y + 0.08)
        self.assertGreaterEqual(eye_min_y, 0.09)
        self.assertLessEqual(eye_max_y, 0.37)

        # Check z-order: secondary eye precedes BODY_POLY
        rec = _RecorderCanvas(200)
        expr = expressions.get_expression("binh_thuong")
        state = BodyState.from_expression_dict(expr)
        pet_canvas.draw_pet(rec, state, phase=1, facing=-1)  # type: ignore[arg-type]
        body_idx = next(
            idx
            for idx, it in enumerate(rec.items)
            if it["kind"] == "polygon"
            and it.get("fill") == cfg.COLOR_BODY_MAIN
            and it.get("outline") == cfg.COLOR_OUTLINE
            and len(it["coords"]) == len(geo.BODY_POLY) * 2  # type: ignore[arg-type]
        )
        white_indices = [
            idx
            for idx, it in enumerate(rec.items)
            if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_EYE_WHITE
        ]
        self.assertEqual(len(white_indices), 2)
        self.assertLess(white_indices[0], body_idx)
        self.assertGreater(white_indices[1], body_idx)

    def test_3_main_eye_pupil_ratio_and_snug_4_legs(self) -> None:
        """Main eye has large (~0.65) pupil; all 4 legs are tall and horizontally contiguous."""
        ratio = geo.MAIN_EYE["pupil_ratio"]
        self.assertGreaterEqual(ratio, 0.63)
        self.assertLessEqual(ratio, 0.68)

        order = ["leg_back_left", "leg_front_left", "leg_front_right", "leg_back_right"]
        boxes: list[tuple[float, float, float, float]] = []
        for name in order:
            poly = geo.LEGS[name]["poly"]
            xs = [p[0] for p in poly]  # type: ignore[union-attr]
            ys = [p[1] for p in poly]  # type: ignore[union-attr]
            boxes.append((min(xs), max(xs), min(ys), max(ys)))

        # Tall enough paws (no tiny dots; far-left leg not detached)
        self.assertGreaterEqual(boxes[0][3] - boxes[0][2], 0.13)
        for i in (1, 2, 3):
            self.assertGreaterEqual(boxes[i][3] - boxes[i][2], 0.20, msg=order[i])
        for i in range(3):
            self.assertGreaterEqual(
                boxes[i][1],
                boxes[i + 1][0],
                msg=f"{order[i]} detached from {order[i + 1]}",
            )

    def test_4_draw_pet_signature_and_bounds_preserved(self) -> None:
        """draw_pet signature stays intact and all expressions remain inside canvas bounds."""
        sig = inspect.signature(pet_canvas.draw_pet)
        self.assertEqual(
            list(sig.parameters.keys()),
            ["canvas", "state", "phase", "facing", "blink", "tilt_offset"],
        )
        rec = _RecorderCanvas(200)
        for primary in expressions.EMOTION_EXPRESSIONS:
            state = BodyState.from_expression_dict(expressions.get_expression(primary))
            for facing in (-1, 1):
                pet_canvas.draw_pet(rec, state, phase=2, facing=facing)  # type: ignore[arg-type]
                for it in rec.items:
                    for x, y in _to_pairs(it["coords"]):  # type: ignore[arg-type]
                        self.assertGreaterEqual(x, 0.0)
                        self.assertLessEqual(x, 200.0)
                        self.assertGreaterEqual(y, 0.0)
                        self.assertLessEqual(y, 200.0)


if __name__ == "__main__":
    unittest.main()
