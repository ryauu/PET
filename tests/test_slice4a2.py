"""Unit tests for Slice 4a.2: 16 FPS DebugPanel preview animation and so_set tremor/squish."""

from __future__ import annotations

import datetime
import tempfile
import unittest
from pathlib import Path

from core import clock as clock_mod
from core.body_state import BodyState
from core.engine import Engine
from mind import expressions
from storage import db, queries
from ui import pet_canvas
from ui import ui_config as cfg
from ui.debug_panel import DebugPreviewController, build_preview_body_state

_TZ_VN = datetime.timezone(datetime.timedelta(hours=7))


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
    pts = _to_pairs(flat)
    xs = [p[0] for p in pts]
    return max(xs) - min(xs)


class TestSlice4a2(unittest.TestCase):
    def test_1_preview_uses_active_fps_and_exits_cleanly_to_idle_fps(self) -> None:
        """is_preview=True runs at ACTIVE_FRAME_MS; exiting returns neutral idle to IDLE_FRAME_MS."""
        neutral = build_preview_body_state("binh_thuong")
        self.assertEqual(
            pet_canvas.select_frame_interval_ms(neutral, is_moving=False, is_preview=True),
            cfg.ACTIVE_FRAME_MS,
        )
        self.assertEqual(
            pet_canvas.select_frame_interval_ms(neutral, is_moving=False, is_preview=False),
            cfg.IDLE_FRAME_MS,
        )
        self.assertEqual(
            pet_canvas.select_frame_interval_ms(neutral, is_moving=False),
            cfg.IDLE_FRAME_MS,
        )

    def test_2_so_set_cower_squish_jitter_and_small_pupil(self) -> None:
        """so_set uses squish_y in 0.90..0.92, 1-2px face tremor, and small pupil vs to_mo/binh_thuong."""
        tf_cower = pet_canvas.compute_posture_transform("cower", phase=1, facing=-1)
        self.assertGreaterEqual(tf_cower["squish_y"], 0.90)
        self.assertLessEqual(tf_cower["squish_y"], 0.92)

        rec = _RecorderCanvas(200)
        so_set_state = build_preview_body_state("so_set")
        to_mo_state = build_preview_body_state("to_mo")
        neutral_state = build_preview_body_state("binh_thuong")

        def _main_pupil_ratio(st: BodyState) -> float:
            pet_canvas.draw_pet(rec, st, phase=1, facing=-1, blink=False)  # type: ignore[arg-type]
            whites = [it for it in rec.items if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_EYE_WHITE]
            # pupils[0] = secondary eye pupil, pupils[1] = main eye pupil (before snout nose / curious '?')
            pupils = [it for it in rec.items if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_EYE_PUPIL]
            w_sclera = _bbox_width(whites[-1]["coords"])  # type: ignore[arg-type]
            w_pupil = _bbox_width(pupils[1]["coords"])  # type: ignore[arg-type]
            return w_pupil / w_sclera

        r_scared = _main_pupil_ratio(so_set_state)
        r_curious = _main_pupil_ratio(to_mo_state)
        r_neutral = _main_pupil_ratio(neutral_state)
        self.assertLessEqual(r_scared, 0.40)
        self.assertGreaterEqual(r_curious, 0.55)
        self.assertGreaterEqual(r_neutral, 0.62)

        # Verify 1-2px jitter on wide_shaky + tremble across phases 0..3
        pupil_centers: list[tuple[float, float]] = []
        mouth_first_pts: list[tuple[float, float]] = []
        for ph in range(4):
            pet_canvas.draw_pet(rec, so_set_state, phase=ph, facing=-1, blink=False)  # type: ignore[arg-type]
            pupils = [it for it in rec.items if it["kind"] == "polygon" and it.get("fill") == cfg.COLOR_EYE_PUPIL]
            pts = _to_pairs(pupils[1]["coords"])  # type: ignore[arg-type]
            pupil_centers.append((sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)))
            lines = [it for it in rec.items if it["kind"] == "line"]
            mouth_line = next(ln for ln in lines if len(ln["coords"]) == 10)  # type: ignore[arg-type]
            mouth_first_pts.append(_to_pairs(mouth_line["coords"])[0])  # type: ignore[arg-type]
        dx_span = max(c[0] for c in pupil_centers) - min(c[0] for c in pupil_centers)
        dy_span = max(c[1] for c in pupil_centers) - min(c[1] for c in pupil_centers)
        self.assertGreater(dx_span, 1.0)
        self.assertLess(dx_span, 8.0)
        self.assertGreater(dy_span, 0.5)
        self.assertLess(dy_span, 6.0)
        m_dx = max(c[0] for c in mouth_first_pts) - min(c[0] for c in mouth_first_pts)
        self.assertGreater(m_dx, 1.0)
        self.assertLess(m_dx, 8.0)

    def test_3_preview_animation_ticks_write_zero_db_and_diary_rows(self) -> None:
        """Repeated preview draws across phases touch 0 DB and 0 diary rows."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            conn = db.connect(tmp_path / "t4a2.db")
            wall = clock_mod.AdjustableClock(
                base_clock=lambda: datetime.datetime(2026, 8, 1, 10, 0, tzinfo=_TZ_VN).timestamp(),
                allow_warp=True,
            )
            db.init_schema(conn, backup_dir=tmp_path / "bak", wall_clock=wall, local_tz=_TZ_VN)
            engine = Engine(conn, wall_clock=wall, local_tz=_TZ_VN, debug=True)
            ctrl = DebugPreviewController()
            ctrl.set_preview("so_set")

            changes_before = conn.total_changes
            diary_before = queries.get_diary_event_count(conn)
            rec = _RecorderCanvas(200)
            for ph in range(20):
                shown = ctrl.resolve(engine.get_body_state())
                pet_canvas.draw_pet(rec, shown, phase=ph, facing=-1, blink=(ph % 12 == 0))  # type: ignore[arg-type]
            ctrl.clear_preview()
            self.assertFalse(ctrl.is_active)
            self.assertEqual(conn.total_changes, changes_before)
            self.assertEqual(queries.get_diary_event_count(conn), diary_before)
            conn.close()


if __name__ == "__main__":
    unittest.main()
