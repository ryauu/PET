"""Unit tests for Slice 4a.1.2: Pebble secondary eye outer pupil & visible cheek arc in vui."""

from __future__ import annotations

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


class TestSlice4a12(unittest.TestCase):
    def test_1_secondary_eye_visible_outside_left_cheek_in_binh_thuong_and_vui(self) -> None:
        """Secondary eye peeks visibly left of BODY_POLY in both binh_thuong and vui."""
        rec = _RecorderCanvas(200)
        for primary in ("binh_thuong", "vui"):
            state = BodyState.from_expression_dict(expressions.get_expression(primary))
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]

            body_idx = next(
                idx
                for idx, it in enumerate(rec.items)
                if it["kind"] == "polygon"
                and it.get("fill") == cfg.COLOR_BODY_MAIN
                and len(it["coords"]) == len(geo.BODY_POLY) * 2  # type: ignore[arg-type]
            )
            body_pts = _to_pairs(rec.items[body_idx]["coords"])  # type: ignore[arg-type]
            # Secondary eye items appear before body_idx
            eye2_pts = []
            for idx in range(body_idx):
                it = rec.items[idx]
                if it.get("fill") in (cfg.COLOR_EYE_WHITE, cfg.COLOR_BODY_MAIN, cfg.COLOR_OUTLINE):
                    eye2_pts.extend(_to_pairs(it["coords"]))  # type: ignore[arg-type]
            outside_pts = [pt for pt in eye2_pts if not geo.point_in_polygon(pt[0], pt[1], body_pts)]
            self.assertGreater(
                len(outside_pts),
                0,
                msg=f"Secondary eye completely hidden behind body in {primary}",
            )

    def test_2_secondary_eye_pupil_shifted_outer_left(self) -> None:
        """Secondary eye pupil hugs outer-left rim leaving sclera crescent against body edge."""
        self.assertLess(geo.SECONDARY_EYE["pupil_du"], -0.015)
        self.assertGreaterEqual(geo.SECONDARY_EYE["cv"] - geo.SECONDARY_EYE["ry"], 0.08)


if __name__ == "__main__":
    unittest.main()
