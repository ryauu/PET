"""Unit tests for Slice 4a.4.1: disable brow strokes, keep fixed inverted-Y, open eyes + sparkles for vui/hanh_dien."""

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


def _bbox_width(flat: list[float]) -> float:
    xs = [float(flat[i]) for i in range(0, len(flat), 2)]
    return max(xs) - min(xs)


class TestSlice4a41(unittest.TestCase):
    def test_1_brow_strokes_disabled_across_all_supported_brows(self) -> None:
        """All 10 brow values remain valid in data, but _draw_brow emits zero strokes."""
        self.assertEqual(len(pet_canvas.SUPPORTED_BROWS), 10)
        rec = _RecorderCanvas(200)
        base = BodyState(
            expression="binh_thuong",
            eyes="normal",
            mouth="neutral",
            posture="upright",
            brow="neutral",
            aura="none",
        )
        pet_canvas.draw_pet(rec, base, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
        baseline_items = list(rec.items)

        for brow in sorted(pet_canvas.SUPPORTED_BROWS):
            state = BodyState(
                expression="binh_thuong",
                eyes="normal",
                mouth="neutral",
                posture="upright",
                brow=brow,
                aura="none",
            )
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
            self.assertEqual(
                rec.items,
                baseline_items,
                msg=f"Brow {brow!r} unexpectedly drew extra canvas items",
            )

    def test_2_fixed_inverted_y_always_drawn_across_all_mouths(self) -> None:
        """Every mouth variant keeps the fixed inverted-Y snout line; emotional mouths sit cleanly below it."""
        rec = _RecorderCanvas(200)
        tf = pet_canvas.compute_posture_transform("upright", phase=1, facing=-1)
        sn = geo.SNOUT
        mu = float(sn["mouth_u"])  # type: ignore[arg-type]
        mv = float(sn["mouth_v"])  # type: ignore[arg-type]
        philtrum: list[tuple[float, float]] = sn["philtrum"]  # type: ignore[assignment]
        top_u, top_v = philtrum[-1]
        expected_y_pts = geo.transform_poly(
            [(mu - 0.028, mv + 0.008), (top_u, top_v), (mu + 0.020, mv + 0.014)],
            canvas_size=200,
            facing=-1,
            tf=tf,
        )
        expected_y_coords = geo.flatten_pts(expected_y_pts)
        y_bottom = max(pt[1] for pt in expected_y_pts)

        for mouth in sorted(pet_canvas.SUPPORTED_MOUTHS):
            state = BodyState(
                expression="binh_thuong",
                eyes="normal",
                mouth=mouth,
                posture="upright",
                brow="neutral",
                aura="none",
            )
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
            lines = [it for it in rec.items if it["kind"] == "line"]
            self.assertIn(
                expected_y_coords,
                [ln["coords"] for ln in lines],
                msg=f"Fixed inverted-Y missing for mouth={mouth!r}",
            )

            if mouth in ("smile", "proud_smile", "frown", "frown_small", "pout", "tremble"):
                mouth_line = lines[-1]
                ys = [pt[1] for pt in _to_pairs(mouth_line["coords"])]  # type: ignore[arg-type]
                self.assertGreater(
                    min(ys),
                    y_bottom + 2.0,
                    msg=f"Emotional mouth {mouth!r} overlapped inverted-Y",
                )
            elif mouth == "big_grin":
                grin_polys = [
                    it
                    for it in rec.items
                    if it["kind"] == "polygon"
                    and it.get("fill") == cfg.COLOR_EYE_WHITE
                    and len(it["coords"]) == 12  # type: ignore[arg-type]
                ]
                self.assertEqual(len(grin_polys), 1, msg="big_grin 6-point white polygon altered")

    def test_3_vui_and_hanh_dien_open_eyes_and_distinct_sparkles(self) -> None:
        """Phương án B: vui & hanh_dien draw open eyes; hanh_dien has more sparkles than vui."""
        rec = _RecorderCanvas(200)
        results: dict[str, dict[str, int]] = {}
        for primary in ("vui", "hanh_dien"):
            state = BodyState.from_expression_dict(expressions.get_expression(primary))
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]

            pupils = [
                it for it in rec.items if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_EYE_PUPIL
            ]
            # secondary pupil [0] + main pupil [1] + snout nose [2] = 3
            self.assertEqual(len(pupils), 3, msg=f"{primary} did not render both eyes open + nose")

            scleras = [
                it
                for it in rec.items
                if it["kind"] == "polygon"
                and it.get("fill") == cfg.COLOR_EYE_WHITE
                and it.get("outline") == cfg.COLOR_OUTLINE
            ]
            self.assertEqual(len(scleras), 2, msg=f"{primary} missing sclera polygons")
            ratio = _bbox_width(pupils[1]["coords"]) / _bbox_width(scleras[1]["coords"])  # type: ignore[arg-type]
            self.assertGreaterEqual(ratio, 0.62)

            highlights = [
                it
                for it in rec.items
                if it["kind"] == "polygon"
                and it.get("outline") == ""
                and it.get("fill") in (cfg.COLOR_EYE_WHITE, cfg.COLOR_SPARKLE)
            ]
            results[primary] = {"highlights": len(highlights)}

        self.assertEqual(results["vui"]["highlights"], 1)
        self.assertGreater(results["hanh_dien"]["highlights"], results["vui"]["highlights"])
        self.assertEqual(results["hanh_dien"]["highlights"], 4)

    def test_4_no_stray_lines_inside_main_eye_across_13_sheet_states(self) -> None:
        """Across all 9 primaries + 4 tags, zero non-eyelid line points fall inside the main eye."""
        cases: list[tuple[str, list[str]]] = [(p, []) for p in sorted(expressions.EMOTION_EXPRESSIONS.keys())]
        for tag in sorted(expressions.EMOTION_TAG_OVERLAYS.keys()):
            cases.append(("binh_thuong", [tag]))

        rec = _RecorderCanvas(200)
        for primary, tags in cases:
            state = BodyState.from_expression_dict(expressions.get_expression(primary, tags))
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]

            sclera_indices = [
                idx
                for idx, it in enumerate(rec.items)
                if it["kind"] == "polygon"
                and it.get("fill") == cfg.COLOR_EYE_WHITE
                and it.get("outline") == cfg.COLOR_OUTLINE
            ]
            # sclera_indices[0] = secondary eye sclera, sclera_indices[1] = main eye sclera
            main_sclera_idx = sclera_indices[1]
            main_eye_pts = _to_pairs(rec.items[main_sclera_idx]["coords"])  # type: ignore[arg-type]
            cx = sum(p[0] for p in main_eye_pts) / len(main_eye_pts)
            cy = sum(p[1] for p in main_eye_pts) / len(main_eye_pts)
            inner_eye = [(cx + (px - cx) * 0.94, cy + (py - cy) * 0.94) for px, py in main_eye_pts]

            for it in rec.items[main_sclera_idx + 1 :]:
                if it["kind"] != "line":
                    continue
                for px, py in _to_pairs(it["coords"]):  # type: ignore[arg-type]
                    self.assertFalse(
                        geo.point_in_polygon(px, py, inner_eye),
                        msg=f"Line vertex {(px, py)} inside main eye for {primary} {tags}",
                    )


if __name__ == "__main__":
    unittest.main()
