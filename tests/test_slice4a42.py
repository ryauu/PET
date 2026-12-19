"""Unit tests for Slice 4a.4.2: +canh_giac tense/pupil, phan_khich dark smile, hanh_dien eye parity."""

from __future__ import annotations

import unittest

from core.body_state import BodyState
from mind import expressions
from ui import pet_canvas
from ui import pet_geometry as geo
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


def _bbox_size(flat: list[float]) -> tuple[float, float]:
    pts = _to_pairs(flat)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (max(xs) - min(xs), max(ys) - min(ys))


def _main_eye_items(rec: _RecorderCanvas) -> tuple[dict[str, object], dict[str, object], int]:
    sclera_entries = [
        (idx, it)
        for idx, it in enumerate(rec.items)
        if it["kind"] == "polygon"
        and it.get("fill") == cfg.COLOR_EYE_WHITE
        and it.get("outline") == cfg.COLOR_OUTLINE
    ]
    pupils = [
        it for it in rec.items if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_EYE_PUPIL
    ]
    return sclera_entries[1][1], pupils[1], sclera_entries[1][0]


class TestSlice4a42(unittest.TestCase):
    def test_1_canh_giac_tense_posture_and_pupil_shrink_without_eye_lines(self) -> None:
        """+canh_giac uses visible tense transform, shrinks main pupil ~10%, and adds zero eye lines."""
        tf_neutral = pet_canvas.compute_posture_transform("upright", phase=1, facing=-1)
        tf_tense = pet_canvas.compute_posture_transform("tense", phase=1, facing=-1)
        self.assertEqual(tf_tense["squish_y"], 0.94)
        self.assertGreater(tf_tense["tail_dv"], 0.0)
        self.assertGreater(abs(tf_tense["tilt_rad"]), 0.08)
        self.assertNotEqual(tf_tense, tf_neutral)

        rec = _RecorderCanvas(200)
        neutral_state = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        pet_canvas.draw_pet(rec, neutral_state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
        s_neu, p_neu, _ = _main_eye_items(rec)
        r_neu = _bbox_size(p_neu["coords"])[0] / _bbox_size(s_neu["coords"])[0]  # type: ignore[arg-type]

        tense_state = BodyState.from_expression_dict(
            expressions.get_expression("binh_thuong", ("canh_giac",))
        )
        pet_canvas.draw_pet(rec, tense_state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
        s_tense, p_tense, main_sclera_idx = _main_eye_items(rec)
        r_tense = _bbox_size(p_tense["coords"])[0] / _bbox_size(s_tense["coords"])[0]  # type: ignore[arg-type]

        ratio = r_tense / r_neu
        self.assertGreaterEqual(ratio, 0.85)
        self.assertLessEqual(ratio, 0.95)

        main_eye_pts = _to_pairs(s_tense["coords"])  # type: ignore[arg-type]
        for it in rec.items[main_sclera_idx + 1 :]:
            if it["kind"] != "line":
                continue
            for px, py in _to_pairs(it["coords"]):  # type: ignore[arg-type]
                self.assertFalse(geo.point_in_polygon(px, py, main_eye_pts))

    def test_2_phan_khich_big_grin_is_wide_y_mouth_without_extra_mouth(self) -> None:
        """phan_khich deforms the Y-mouth itself into a wide 7-point smile with zero white/extra mouth."""
        rec = _RecorderCanvas(200)
        vui_state = BodyState.from_expression_dict(expressions.get_expression("vui"))
        pet_canvas.draw_pet(rec, vui_state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
        vui_lines = [it for it in rec.items if it["kind"] == "line"]
        vui_smile = next(ln for ln in vui_lines if len(ln["coords"]) == 10)  # type: ignore[arg-type]
        vui_span = _bbox_size(vui_smile["coords"])[0]  # type: ignore[arg-type]

        pk_state = BodyState.from_expression_dict(expressions.get_expression("phan_khich"))
        pet_canvas.draw_pet(rec, pk_state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
        white_outlined = [
            it
            for it in rec.items
            if it["kind"] == "polygon"
            and it.get("fill") == cfg.COLOR_EYE_WHITE
            and it.get("outline") == cfg.COLOR_OUTLINE
        ]
        # Only secondary eye sclera + main eye sclera; no white snout mouth polygon.
        self.assertEqual(len(white_outlined), 2)

        lines = [it for it in rec.items if it["kind"] == "line"]
        # Only one mouth branch line (unique 7-point / 14-coord big_grin Y branches).
        grin_lines = [ln for ln in lines if len(ln["coords"]) == 14]  # type: ignore[arg-type]
        self.assertEqual(len(grin_lines), 1)
        self.assertEqual(len([ln for ln in lines if len(ln["coords"]) == 10]), 0)  # type: ignore[arg-type]
        self.assertEqual(grin_lines[0].get("fill"), cfg.COLOR_OUTLINE)
        self.assertGreater(_bbox_size(grin_lines[0]["coords"])[0], vui_span)  # type: ignore[arg-type]

    def test_3_hanh_dien_main_eye_matches_vui_size_differs_by_sparkles(self) -> None:
        """hanh_dien main sclera and pupil match vui dimensions within 1px; sparkles distinguish them."""
        rec = _RecorderCanvas(200)
        stats: dict[str, dict[str, float]] = {}
        for primary in ("vui", "hanh_dien"):
            state = BodyState.from_expression_dict(expressions.get_expression(primary))
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
            sclera, pupil, _ = _main_eye_items(rec)
            sw, sh = _bbox_size(sclera["coords"])  # type: ignore[arg-type]
            pw, ph = _bbox_size(pupil["coords"])  # type: ignore[arg-type]
            highlights = [
                it
                for it in rec.items
                if it["kind"] == "polygon"
                and it.get("outline") == ""
                and it.get("fill") in (cfg.COLOR_EYE_WHITE, cfg.COLOR_SPARKLE)
            ]
            stats[primary] = {"sw": sw, "sh": sh, "pw": pw, "ph": ph, "hl": float(len(highlights))}

        for dim in ("sw", "sh", "pw", "ph"):
            self.assertLessEqual(
                abs(stats["hanh_dien"][dim] - stats["vui"][dim]),
                1.0,
                msg=f"hanh_dien vs vui mismatch on {dim}: {stats}",
            )
        self.assertEqual(stats["vui"]["hl"], 1.0)
        self.assertEqual(stats["hanh_dien"]["hl"], 4.0)

    def test_4_all_13_states_bounds_and_no_eye_line_overlap(self) -> None:
        """All 13 sheet states stay strictly within 0..200 bounds with no non-eyelid lines in main eye."""
        cases: list[tuple[str, list[str]]] = [(p, []) for p in sorted(expressions.EMOTION_EXPRESSIONS.keys())]
        for tag in sorted(expressions.EMOTION_TAG_OVERLAYS.keys()):
            cases.append(("binh_thuong", [tag]))

        rec = _RecorderCanvas(200)
        for primary, tags in cases:
            state = BodyState.from_expression_dict(expressions.get_expression(primary, tags))
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
            for it in rec.items:
                for px, py in _to_pairs(it["coords"]):  # type: ignore[arg-type]
                    self.assertGreaterEqual(px, 0.0, msg=f"x < 0 for {primary} {tags}")
                    self.assertLessEqual(px, 200.0, msg=f"x > 200 for {primary} {tags}")
                    self.assertGreaterEqual(py, 0.0, msg=f"y < 0 for {primary} {tags}")
                    self.assertLessEqual(py, 200.0, msg=f"y > 200 for {primary} {tags}")

            sclera, _pupil, main_sclera_idx = _main_eye_items(rec)
            main_eye_pts = _to_pairs(sclera["coords"])  # type: ignore[arg-type]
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
