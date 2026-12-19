"""Unit tests for Slice 4a.4.3: Y-mouth deformation (no extra mouth/chin) & locked PA-B for +canh_giac."""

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


def _find_nose_idx(rec: _RecorderCanvas) -> int:
    """Return index of the snout nose oval (first COLOR_OUTLINE polygon drawn after main eye sclera)."""
    sclera_indices = [
        idx
        for idx, it in enumerate(rec.items)
        if it["kind"] == "polygon"
        and it.get("fill") == cfg.COLOR_EYE_WHITE
        and it.get("outline") == cfg.COLOR_OUTLINE
    ]
    main_sclera_idx = sclera_indices[1]
    return next(
        idx
        for idx in range(main_sclera_idx + 1, len(rec.items))
        if rec.items[idx]["kind"] == "polygon" and rec.items[idx].get("fill") == cfg.COLOR_OUTLINE
    )


def _snout_items(mouth: str, *, phase: int = 1) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Return (snout_lines, snout_mouth_ovals) drawn immediately inside _draw_snout after nose oval."""
    rec = _RecorderCanvas(200)
    state = BodyState(
        expression="binh_thuong",
        eyes="normal",
        mouth=mouth,
        posture="upright",
        brow="neutral",
        aura="none",
    )
    pet_canvas.draw_pet(rec, state, phase=phase, facing=-1, blink=False)  # type: ignore[arg-type]
    nose_idx = _find_nose_idx(rec)
    tail = rec.items[nose_idx + 1 :]
    lines = [it for it in tail if it["kind"] == "line"]
    ovals = [it for it in tail if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_BODY_DARK]
    return lines, ovals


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


class TestSlice4a43(unittest.TestCase):
    def test_1_fixed_nose_single_mouth_no_chin_across_all_10_mouths(self) -> None:
        """All 10 mouths keep identical nose oval, no chin tick, and strictly 1 Y-mouth (stem + branches/oval)."""
        tf = pet_canvas.compute_posture_transform("upright", phase=1, facing=-1)
        sn = geo.SNOUT
        expected_nose = geo.flatten_pts(
            geo.transform_poly(
                geo.make_oval_poly(
                    float(sn["nose_u"]),  # type: ignore[arg-type]
                    float(sn["nose_v"]),  # type: ignore[arg-type]
                    float(sn["nose_rx"]),  # type: ignore[arg-type]
                    float(sn["nose_ry"]),  # type: ignore[arg-type]
                    steps=14,
                ),
                canvas_size=200,
                facing=-1,
                tf=tf,
            )
        )
        chin_coords = geo.flatten_pts(
            geo.transform_poly(sn["chin"], canvas_size=200, facing=-1, tf=tf)  # type: ignore[arg-type]
        )

        rec = _RecorderCanvas(200)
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
            noses = [
                it
                for it in rec.items
                if it["kind"] == "polygon"
                and it.get("fill") == cfg.COLOR_OUTLINE
                and it["coords"] == expected_nose
            ]
            self.assertEqual(len(noses), 1, msg=f"nose altered for {mouth}")
            self.assertNotIn(chin_coords, [it["coords"] for it in rec.items if it["kind"] == "line"])

            lines, ovals = _snout_items(mouth)
            if mouth in ("small_o", "soft_sigh"):
                self.assertEqual(len(lines), 1, msg=f"{mouth} should draw stem only")
                self.assertEqual(len(ovals), 1, msg=f"{mouth} should draw 1 oval mouth")
            else:
                self.assertEqual(len(lines), 2, msg=f"{mouth} should draw stem + Y branches only")
                self.assertEqual(len(ovals), 0, msg=f"{mouth} should not draw oval mouth")

    def test_2_y_mouth_deformations_distinct_across_groups(self) -> None:
        """Verify curl-up smiles widen, frowns droop below neutral, ovals differ in ratio, tremble jitters."""
        neu_lines, _ = _snout_items("neutral")
        neu_pts = _to_pairs(neu_lines[1]["coords"])  # type: ignore[arg-type]
        neu_w = _bbox_size(neu_lines[1]["coords"])[0]  # type: ignore[arg-type]
        neu_tip_y = min(neu_pts[0][1], neu_pts[-1][1])
        neu_low_y = max(neu_pts[0][1], neu_pts[-1][1])

        smile_lines, _ = _snout_items("smile")
        proud_lines, _ = _snout_items("proud_smile")
        grin_lines, _ = _snout_items("big_grin")
        smile_pts = _to_pairs(smile_lines[1]["coords"])  # type: ignore[arg-type]
        proud_pts = _to_pairs(proud_lines[1]["coords"])  # type: ignore[arg-type]
        grin_pts = _to_pairs(grin_lines[1]["coords"])  # type: ignore[arg-type]
        smile_w = _bbox_size(smile_lines[1]["coords"])[0]  # type: ignore[arg-type]
        grin_w = _bbox_size(grin_lines[1]["coords"])[0]  # type: ignore[arg-type]

        self.assertLess(neu_w, smile_w)
        self.assertLess(smile_w, grin_w)
        self.assertLess(max(smile_pts[0][1], smile_pts[-1][1]), neu_tip_y)
        self.assertLess(max(grin_pts[0][1], grin_pts[-1][1]), max(smile_pts[0][1], smile_pts[-1][1]))
        # proud_smile lifts right side higher than left side (asymmetric smirk).
        self.assertLess(proud_pts[-1][1], proud_pts[0][1] - 2.0)

        frown_lines, _ = _snout_items("frown")
        fsmall_lines, _ = _snout_items("frown_small")
        pout_lines, _ = _snout_items("pout")
        for name, lns in (("frown", frown_lines), ("frown_small", fsmall_lines), ("pout", pout_lines)):
            pts = _to_pairs(lns[1]["coords"])  # type: ignore[arg-type]
            self.assertGreater(
                max(pts[0][1], pts[-1][1]),
                neu_low_y + 2.0,
                msg=f"{name} tips did not droop below neutral",
            )
        self.assertGreater(
            _bbox_size(frown_lines[1]["coords"])[0],  # type: ignore[arg-type]
            _bbox_size(fsmall_lines[1]["coords"])[0],  # type: ignore[arg-type]
        )

        _, o_ovals = _snout_items("small_o")
        _, s_ovals = _snout_items("soft_sigh")
        ow, oh = _bbox_size(o_ovals[0]["coords"])  # type: ignore[arg-type]
        sw, sh = _bbox_size(s_ovals[0]["coords"])  # type: ignore[arg-type]
        self.assertGreater(sw / sh, (ow / oh) * 1.4)

        left_xs: list[float] = []
        for ph in range(4):
            t_lines, _ = _snout_items("tremble", phase=ph)
            left_xs.append(_to_pairs(t_lines[1]["coords"])[0][0])  # type: ignore[arg-type]
        span_x = max(left_xs) - min(left_xs)
        self.assertGreater(span_x, 1.0)
        self.assertLess(span_x, 6.0)

    def test_3_all_mouths_strictly_inside_body_and_outside_eyes(self) -> None:
        """Every mouth vertex across all 10 mouths & 13 sheet states stays inside BODY_POLY and off eyes."""
        cases: list[tuple[str, list[str], str]] = []
        for mouth in sorted(pet_canvas.SUPPORTED_MOUTHS):
            cases.append(("binh_thuong", [], mouth))
        for primary in sorted(expressions.EMOTION_EXPRESSIONS.keys()):
            cases.append((primary, [], str(expressions.EMOTION_EXPRESSIONS[primary]["mouth"])))
        for tag in sorted(expressions.EMOTION_TAG_OVERLAYS.keys()):
            expr = expressions.get_expression("binh_thuong", [tag])
            cases.append(("binh_thuong", [tag], str(expr["mouth"])))

        rec = _RecorderCanvas(200)
        for primary, tags, mouth in cases:
            expr = expressions.get_expression(primary, tags)
            expr["mouth"] = mouth
            state = BodyState.from_expression_dict(expr)
            pet_canvas.draw_pet(rec, state, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]

            body_poly = next(
                it
                for it in rec.items
                if it["kind"] == "polygon"
                and it.get("fill") == cfg.COLOR_BODY_MAIN
                and len(it["coords"]) == len(geo.BODY_POLY) * 2  # type: ignore[arg-type]
            )
            body_pts = _to_pairs(body_poly["coords"])  # type: ignore[arg-type]
            scleras = [
                it
                for it in rec.items
                if it["kind"] == "polygon"
                and it.get("fill") == cfg.COLOR_EYE_WHITE
                and it.get("outline") == cfg.COLOR_OUTLINE
            ]
            sec_eye_pts = _to_pairs(scleras[0]["coords"])  # type: ignore[arg-type]
            main_eye_pts = _to_pairs(scleras[1]["coords"])  # type: ignore[arg-type]

            nose_idx = _find_nose_idx(rec)
            # Only inspect _draw_snout items immediately following nose (1-2 lines or stem + dark oval);
            # skip sparkle/question-mark overlays drawn after _draw_snout.
            snout_slice = rec.items[nose_idx + 1 : nose_idx + 3]
            for it in snout_slice:
                if it["kind"] != "line" and it.get("fill") != cfg.COLOR_BODY_DARK:
                    continue
                for px, py in _to_pairs(it["coords"]):  # type: ignore[arg-type]
                    self.assertTrue(
                        geo.point_in_polygon(px, py, body_pts),
                        msg=f"Mouth vertex {(px, py)} outside BODY_POLY for {primary} {tags} {mouth}",
                    )
                    self.assertFalse(
                        geo.point_in_polygon(px, py, main_eye_pts),
                        msg=f"Mouth vertex {(px, py)} inside main eye for {primary} {tags} {mouth}",
                    )
                    self.assertFalse(
                        geo.point_in_polygon(px, py, sec_eye_pts),
                        msg=f"Mouth vertex {(px, py)} inside secondary eye for {primary} {tags} {mouth}",
                    )

    def test_4_canh_giac_pa_b_locked_and_pa_a_removed(self) -> None:
        """PA-A helper _tense_pupil_factor is removed; +canh_giac keeps tense posture + ~10% smaller pupil."""
        self.assertFalse(hasattr(pet_canvas, "_tense_pupil_factor"))

        rec = _RecorderCanvas(200)
        neutral = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        pet_canvas.draw_pet(rec, neutral, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
        s_neu, p_neu, _ = _main_eye_items(rec)
        r_neu = _bbox_size(p_neu["coords"])[0] / _bbox_size(s_neu["coords"])[0]  # type: ignore[arg-type]

        tense = BodyState.from_expression_dict(expressions.get_expression("binh_thuong", ("canh_giac",)))
        pet_canvas.draw_pet(rec, tense, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
        s_tense, p_tense, main_sclera_idx = _main_eye_items(rec)
        r_tense = _bbox_size(p_tense["coords"])[0] / _bbox_size(s_tense["coords"])[0]  # type: ignore[arg-type]

        self.assertGreaterEqual(r_tense / r_neu, 0.85)
        self.assertLessEqual(r_tense / r_neu, 0.95)
        main_eye_pts = _to_pairs(s_tense["coords"])  # type: ignore[arg-type]
        for it in rec.items[main_sclera_idx + 1 :]:
            if it["kind"] != "line":
                continue
            for px, py in _to_pairs(it["coords"]):  # type: ignore[arg-type]
                self.assertFalse(geo.point_in_polygon(px, py, main_eye_pts))


if __name__ == "__main__":
    unittest.main()
