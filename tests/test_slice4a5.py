"""Unit tests for Slice 4a.5: diagonal-pair walk animation, smooth stop, bounds, signature, and APNG."""

from __future__ import annotations

import inspect
import struct
import tempfile
import unittest
from pathlib import Path

from core.body_state import BodyState
from mind import expressions
from tools import capture_preview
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


def _centroid(flat: list[float]) -> tuple[float, float]:
    pts = _to_pairs(flat)
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def _walk_items(rec: _RecorderCanvas) -> dict[str, list[float]]:
    """Extract key geometry coords by fixed draw order in render_pet_frame."""
    light_polys = [it for it in rec.items if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_BODY_LIGHT]
    # light_polys[0]=leg_back_left, [1]=leg_front_left, [2]=leg_front_right, [3]=leg_back_right
    body_poly = next(
        it
        for it in rec.items
        if it["kind"] == "polygon"
        and it.get("fill") == cfg.COLOR_BODY_MAIN
        and len(it["coords"]) == len(geo.BODY_POLY) * 2  # type: ignore[arg-type]
    )
    tail_poly = next(
        it
        for it in rec.items
        if it["kind"] == "polygon"
        and it.get("fill") == cfg.COLOR_BODY_MAIN
        and len(it["coords"]) == len(geo.TAIL_POLY) * 2  # type: ignore[arg-type]
    )
    crease_line = next(
        it
        for it in rec.items
        if it["kind"] == "line"
        and it.get("width") == max(2, max(2, round(geo.compute_outline_width(200) * 0.72)) - 1)
    )
    return {
        "leg_back_left": light_polys[0]["coords"],  # type: ignore[dict-item]
        "leg_front_left": light_polys[1]["coords"],  # type: ignore[dict-item]
        "leg_front_right": light_polys[2]["coords"],  # type: ignore[dict-item]
        "leg_back_right": light_polys[3]["coords"],  # type: ignore[dict-item]
        "crease": crease_line["coords"],  # type: ignore[dict-item]
        "body": body_poly["coords"],  # type: ignore[dict-item]
        "tail": tail_poly["coords"],  # type: ignore[dict-item]
    }


class TestSlice4a5(unittest.TestCase):
    def test_1_walk_offsets_zero_when_idle_preview_or_blocked_postures(self) -> None:
        """Offsets stay strictly zero when not moving or posture is cower (so_set) / turned_away (doi)."""
        for ph in range(8):
            w_idle = pet_canvas.compute_walk_offsets(ph, is_moving=False, posture="upright")
            self.assertEqual(w_idle["body_dy"], 0.0)
            self.assertEqual(w_idle["tail_dv"], 0.0)
            self.assertTrue(all(v == 0.0 for v in w_idle["leg_du"].values()))  # type: ignore[union-attr]
            self.assertTrue(all(v == 0.0 for v in w_idle["leg_dv"].values()))  # type: ignore[union-attr]

            for blocked in ("cower", "turned_away"):
                w_blk = pet_canvas.compute_walk_offsets(ph, is_moving=True, posture=blocked)
                self.assertEqual(w_blk["body_dy"], 0.0)
                self.assertEqual(w_blk["tail_dv"], 0.0)
                self.assertTrue(all(v == 0.0 for v in w_blk["leg_dv"].values()))  # type: ignore[union-attr]

        rec_a = _RecorderCanvas(200)
        rec_b = _RecorderCanvas(200)
        scared = BodyState.from_expression_dict(expressions.get_expression("so_set"))
        pet_canvas.render_pet_frame(rec_a, scared, phase=2, facing=-1, is_moving=False)  # type: ignore[arg-type]
        pet_canvas.render_pet_frame(rec_b, scared, phase=2, facing=-1, is_moving=True)  # type: ignore[arg-type]
        self.assertEqual(rec_a.items, rec_b.items)

    def test_2_eight_frame_cycle_two_frames_per_phase_and_synced_parts(self) -> None:
        """Default 8-frame cycle holds each stride phase for 2 frames and syncs diagonal pairs + crease."""
        self.assertEqual(cfg.WALK_FRAMES_PER_PHASE, 2)
        phases_seen = [
            pet_canvas.compute_walk_offsets(ph, is_moving=True, posture="upright")["stride_phase"]
            for ph in range(8)
        ]
        self.assertEqual(phases_seen, [0, 0, 1, 1, 2, 2, 3, 3])
        self.assertEqual(
            pet_canvas.compute_walk_offsets(8, is_moving=True, posture="upright"),
            pet_canvas.compute_walk_offsets(0, is_moving=True, posture="upright"),
        )

        w0 = pet_canvas.compute_walk_offsets(0, is_moving=True, posture="upright")
        w2 = pet_canvas.compute_walk_offsets(4, is_moving=True, posture="upright")
        self.assertEqual(w0["leg_dv"]["leg_front_left"], w0["leg_dv"]["leg_back_right"])  # type: ignore[index]
        self.assertEqual(w0["leg_dv"]["leg_front_right"], w0["leg_dv"]["leg_back_left"])  # type: ignore[index]
        self.assertLess(w0["leg_dv"]["leg_front_left"], 0.0)  # type: ignore[operator,index]
        self.assertGreater(w0["leg_dv"]["leg_front_right"], 0.0)  # type: ignore[operator,index]
        self.assertLess(w2["leg_dv"]["leg_front_right"], 0.0)  # type: ignore[operator,index]
        self.assertLess(w0["body_dy"], 0.0)  # type: ignore[operator]
        self.assertLess(w0["tail_dv"], 0.0)  # type: ignore[operator]
        self.assertGreater(w2["tail_dv"], 0.0)  # type: ignore[operator]

        # Back-right crease stays rigidly synced to leg_back_right (distance invariant under idle sway tilt).
        rec = _RecorderCanvas(200)
        state = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        dists: list[float] = []
        for ph in (0, 2, 4, 6):
            pet_canvas.render_pet_frame(rec, state, phase=ph, facing=-1, is_moving=True)  # type: ignore[arg-type]
            parts = _walk_items(rec)
            lc = _centroid(parts["leg_back_right"])
            cc = _centroid(parts["crease"])
            dists.append(round(((cc[0] - lc[0]) ** 2 + (cc[1] - lc[1]) ** 2) ** 0.5, 3))
        self.assertEqual(len(set(dists)), 1)

    def test_3_stop_walking_returns_exact_locked_geometry_and_preserves_fps(self) -> None:
        """Stopping walk matches draw_pet exact geometry and keeps IDLE=350ms / ACTIVE=60ms pacing."""
        state = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        rec_static = _RecorderCanvas(200)
        rec_stopped = _RecorderCanvas(200)
        pet_canvas.draw_pet(rec_static, state, phase=3, facing=-1, blink=False, tilt_offset=0.0)  # type: ignore[arg-type]
        pet_canvas.render_pet_frame(
            rec_stopped,  # type: ignore[arg-type]
            state,
            phase=3,
            facing=-1,
            blink=False,
            tilt_offset=0.0,
            is_moving=False,
        )
        self.assertEqual(rec_static.items, rec_stopped.items)
        self.assertEqual(pet_canvas.select_frame_interval_ms(state, is_moving=False), cfg.IDLE_FRAME_MS)
        self.assertEqual(pet_canvas.select_frame_interval_ms(state, is_moving=True), cfg.ACTIVE_FRAME_MS)
        self.assertEqual(
            pet_canvas.select_frame_interval_ms(state, is_moving=False, is_preview=True),
            cfg.ACTIVE_FRAME_MS,
        )

    def test_4_all_walk_phases_within_bounds_and_clear_of_face(self) -> None:
        """Across all 8 frames x both facings, drawings stay in 0..200 and lifted legs stay far below main eye."""
        state = BodyState.from_expression_dict(expressions.get_expression("binh_thuong"))
        rec = _RecorderCanvas(200)
        for facing in (-1, 1):
            for ph in range(8):
                pet_canvas.render_pet_frame(
                    rec,  # type: ignore[arg-type]
                    state,
                    phase=ph,
                    facing=facing,
                    blink=False,
                    tilt_offset=5.0 * facing,
                    is_moving=True,
                )
                for it in rec.items:
                    for px, py in _to_pairs(it["coords"]):  # type: ignore[arg-type]
                        self.assertGreaterEqual(px, 0.0)
                        self.assertLessEqual(px, 200.0)
                        self.assertGreaterEqual(py, 0.0)
                        self.assertLessEqual(py, 200.0)

                scleras = [
                    it
                    for it in rec.items
                    if it["kind"] == "polygon"
                    and it.get("fill") == cfg.COLOR_EYE_WHITE
                    and it.get("outline") == cfg.COLOR_OUTLINE
                ]
                main_eye_bottom = max(p[1] for p in _to_pairs(scleras[1]["coords"]))  # type: ignore[arg-type]
                parts = _walk_items(rec)
                for leg_name in ("leg_back_left", "leg_front_left", "leg_front_right", "leg_back_right"):
                    leg_top = min(p[1] for p in _to_pairs(parts[leg_name]))
                    self.assertGreater(
                        leg_top,
                        main_eye_bottom + 25.0,
                        msg=f"{leg_name} too close to main eye at phase={ph} facing={facing}",
                    )

    def test_5_draw_pet_signature_unchanged_and_apng_chunks_valid(self) -> None:
        """draw_pet keeps 6 parameters; write_apng outputs valid APNG signature + acTL/fcTL/IDAT/fdAT/IEND."""
        sig = inspect.signature(pet_canvas.draw_pet)
        self.assertEqual(
            list(sig.parameters.keys()),
            ["canvas", "state", "phase", "facing", "blink", "tilt_offset"],
        )

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "test.apng"
            frame_a = [bytes([10, 20, 30] * 4) for _ in range(4)]
            frame_b = [bytes([40, 50, 60] * 4) for _ in range(4)]
            capture_preview.write_apng(out, 4, 4, [frame_a, frame_b], delay_ms=120)
            blob = out.read_bytes()
            self.assertEqual(blob[:8], b"\x89PNG\r\n\x1a\n")

            chunks: list[bytes] = []
            pos = 8
            while pos < len(blob):
                length = struct.unpack("!I", blob[pos : pos + 4])[0]
                tag = blob[pos + 4 : pos + 8]
                chunks.append(tag)
                pos += 12 + length
            self.assertEqual(chunks, [b"IHDR", b"acTL", b"fcTL", b"IDAT", b"fcTL", b"fdAT", b"IEND"])


if __name__ == "__main__":
    unittest.main()
