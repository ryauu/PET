"""Unit tests for Slice 4a: BodyState contract, real-DB clock guard, RAM preview, 6-layer UI geometry."""

from __future__ import annotations

import datetime
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core import clock as clock_mod
from core.body_state import BodyRenderer, BodyState
from core.engine import Engine
from mind import diary, expressions, vitality
from sensors import screen_workarea
from storage import db, queries
from ui import pet_body, pet_canvas
from ui import ui_config as cfg
from ui.debug_panel import DebugPreviewController, build_preview_body_state

_TZ_VN = datetime.timezone(datetime.timedelta(hours=7))


class TestSlice4a(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "test_4a.db"
        self.wall = clock_mod.AdjustableClock(
            base_clock=lambda: datetime.datetime(2026, 8, 1, 10, 0, tzinfo=_TZ_VN).timestamp(),
            allow_warp=True,
        )
        self.conn = db.connect(self.db_path)
        db.init_schema(
            self.conn,
            backup_dir=self.tmp_path / "backups",
            wall_clock=self.wall,
            local_tz=_TZ_VN,
        )

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_1_body_state_contract_serialization_and_readonly_engine(self) -> None:
        """BodyState exposes 6 fields + bubble_text, round-trips cleanly, and get_body_state writes 0 DB rows."""
        engine = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN)
        changes_before = self.conn.total_changes
        state = engine.get_body_state(
            bubble_text="Xin chào!",
            bubble_kind="chat_reply",
            bubble_data=None,
        )
        self.assertEqual(self.conn.total_changes, changes_before)
        self.assertEqual(state.bubble_text, "Xin chào!")
        self.assertEqual(state.bubble_kind, "chat_reply")
        for field_name in ("expression", "eyes", "mouth", "posture", "brow", "aura"):
            self.assertTrue(getattr(state, field_name))

        payload = state.to_dict()
        restored = BodyState.from_dict(payload)
        self.assertEqual(restored, state)
        self.assertTrue(issubclass(pet_body.PetBodyWindow, BodyRenderer))

    def test_2_is_real_db_path_case_slashes_relative_and_temp_variants(self) -> None:
        """is_real_db_path recognizes real mind.db across case/slashes/dot-segments while allowing temp DBs."""
        real_abs = db.get_db_path()
        base_dir = db.PROJECT_DIR

        # Different spellings of the real production DB must ALL return True
        real_variants: list[Path | str | None] = [
            None,
            "",
            "storage/mind.db",
            "storage\\mind.db",
            "./storage/mind.db",
            ".\\storage\\mind.db",
            "storage/../storage/mind.db",
            "STORAGE/MIND.DB",
            "StOrAgE\\MiNd.Db",
            str(real_abs).replace("\\", "/"),
            str(real_abs).replace("/", "\\").upper(),
        ]
        for variant in real_variants:
            self.assertTrue(
                clock_mod.is_real_db_path(variant, default_db_path=real_abs, base_dir=base_dir),
                msg=f"Expected True for real DB variant {variant!r}",
            )

        # Temp / custom DBs must return False (time-warp allowed)
        temp_variants: list[Path | str] = [
            ":memory:",
            "storage/test_manual.db",
            "STORAGE\\test_manual.DB",
            self.db_path,
            str(self.tmp_path / "copy_mind.db"),
        ]
        for variant in temp_variants:
            self.assertFalse(
                clock_mod.is_real_db_path(variant, default_db_path=real_abs, base_dir=base_dir),
                msg=f"Expected False for non-real DB variant {variant!r}",
            )

    def test_3_adjustable_clock_blocks_real_db_and_warps_temp_db(self) -> None:
        """AdjustableClock blocks warp on real DB and advances time cleanly on temp DB."""
        base_ts = 1_700_000_000.0
        locked = clock_mod.AdjustableClock(base_clock=lambda: base_ts, allow_warp=False)
        self.assertFalse(locked.advance(cfg.DEBUG_TIME_STEP_SHORT_SEC))
        self.assertFalse(locked.advance(cfg.DEBUG_TIME_STEP_MEDIUM_SEC))
        self.assertFalse(locked.advance(cfg.DEBUG_TIME_STEP_LONG_SEC))
        self.assertEqual(locked(), base_ts)
        self.assertEqual(locked.offset_seconds, 0.0)

        # Temp DB clock warps cleanly across study energy recovery, stress decay, and next-day sync
        queries.update_study_energy(self.conn, level=10.0, tired=1, updated_ts=self.wall())
        queries.update_stress_state(
            self.conn,
            level=60.0,
            updated_ts=self.wall(),
            hurt=40.0,
            scar=0.0,
            scar_peak=0.0,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=0,
            last_care_ts=0.0,
            last_scar_day="2026-07-31",
        )
        engine = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN)
        diary.record_event(self.conn, "insult", self.wall(), _TZ_VN)

        # +10 minutes (600s) -> +20 energy (10 -> 30, still tired) and -20 stress (60 -> 40)
        self.assertTrue(self.wall.advance(cfg.DEBUG_TIME_STEP_SHORT_SEC))
        self.assertAlmostEqual(engine.get_study_energy(), 30.0, places=3)
        self.assertAlmostEqual(engine.get_stress(), 40.0, places=3)

        # +6 hours -> energy 100 (not tired), stress 0
        self.assertTrue(self.wall.advance(cfg.DEBUG_TIME_STEP_MEDIUM_SEC))
        self.assertFalse(engine.is_tired())
        self.assertAlmostEqual(engine.get_stress(), 0.0, places=3)

        # +1 day -> triggers next-day personality sync on next turn
        self.assertTrue(self.wall.advance(cfg.DEBUG_TIME_STEP_LONG_SEC))
        engine.handle("xin chào")
        pers = engine.get_personality()
        self.assertGreater(float(pers["caution"]), 0.0)

    def test_4_debug_preview_override_is_ram_only_zero_db_and_diary_writes(self) -> None:
        """Debug preset preview only changes RAM state; 0 DB writes, 0 diary rows, real state untouched."""
        engine = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN, debug=True)
        real_before = engine.get_body_state()
        diary_before = queries.get_diary_event_count(self.conn)
        emo_state_before = engine.get_emotion_state()
        pers_before = engine.get_personality()
        changes_before = self.conn.total_changes

        ctrl = DebugPreviewController()
        for primary in expressions.EMOTION_EXPRESSIONS:
            prev = ctrl.set_preview(primary, ("met",))
            resolved = ctrl.resolve(real_before)
            self.assertEqual(resolved, prev)
            self.assertEqual(resolved.primary, primary)

        self.assertEqual(self.conn.total_changes, changes_before)
        self.assertEqual(queries.get_diary_event_count(self.conn), diary_before)
        self.assertEqual(engine.get_emotion_state(), emo_state_before)
        self.assertEqual(engine.get_personality(), pers_before)

        ctrl.clear_preview()
        self.assertFalse(ctrl.is_active)
        self.assertEqual(ctrl.resolve(real_before), real_before)
        self.assertEqual(self.conn.total_changes, changes_before)
        self.assertEqual(build_preview_body_state("binh_thuong").aura, "none")

    def test_5_ui_config_palette_six_layer_coverage_and_pure_geometry(self) -> None:
        """UI config palette avoids TRANSPARENT_KEY; pet_canvas supports all 6-layer tokens & geometry."""
        self.assertNotIn(cfg.TRANSPARENT_KEY, cfg.PET_PALETTE_COLORS)

        for primary, row in expressions.EMOTION_EXPRESSIONS.items():
            self.assertIn(row["expression"], pet_canvas.SUPPORTED_EXPRESSIONS, msg=primary)
            self.assertIn(row["eyes"], pet_canvas.SUPPORTED_EYES, msg=primary)
            self.assertIn(row["mouth"], pet_canvas.SUPPORTED_MOUTHS, msg=primary)
            self.assertIn(row["posture"], pet_canvas.SUPPORTED_POSTURES, msg=primary)
            self.assertIn(row["brow"], pet_canvas.SUPPORTED_BROWS, msg=primary)
            self.assertIn(row["aura"], pet_canvas.SUPPORTED_AURAS, msg=primary)
            tf = pet_canvas.compute_posture_transform(row["posture"], phase=3, facing=1)
            self.assertIn("tilt_rad", tf)

        for tag, ov in expressions.EMOTION_TAG_OVERLAYS.items():
            if "eyes" in ov:
                self.assertIn(ov["eyes"], pet_canvas.SUPPORTED_EYES, msg=tag)
            if "mouth" in ov:
                self.assertIn(ov["mouth"], pet_canvas.SUPPORTED_MOUTHS, msg=tag)
            if "posture" in ov:
                self.assertIn(ov["posture"], pet_canvas.SUPPORTED_POSTURES, msg=tag)
            if "brow" in ov:
                self.assertIn(ov["brow"], pet_canvas.SUPPORTED_BROWS, msg=tag)
            if "aura" in ov:
                self.assertIn(ov["aura"], pet_canvas.SUPPORTED_AURAS, msg=tag)

        # Pure geometry helpers (including negative multi-monitor coordinates)
        wa = (-1920, 0, 0, 1040)
        self.assertEqual(
            pet_canvas.clamp_position(-2500, 1200, 160, 160, wa),
            (-1920, 880),
        )
        # Bubble flips below pet when pet is at top of work area
        bx, by = pet_canvas.compute_bubble_position(-1000, 10, 160, 160, 200, 60, wa)
        self.assertGreater(by, 10)
        # Input flips above pet when pet is near bottom of work area
        ix, iy = pet_canvas.compute_input_position(-1000, 880, 160, 160, 340, 76, wa)
        self.assertLess(iy, 880)
        # Restore dot lands inside bottom-right of work area
        rx, ry = pet_canvas.compute_restore_dot_position(wa)
        self.assertGreaterEqual(rx, wa[0])
        self.assertLessEqual(rx + cfg.RESTORE_DOT_SIZE, wa[2])
        self.assertLessEqual(ry + cfg.RESTORE_DOT_SIZE, wa[3])

        # Adaptive FPS: idle slower than active moving/bouncy
        neutral = build_preview_body_state("binh_thuong")
        bouncy = build_preview_body_state("phan_khich")
        self.assertEqual(pet_canvas.select_frame_interval_ms(neutral, is_moving=False), cfg.IDLE_FRAME_MS)
        self.assertEqual(pet_canvas.select_frame_interval_ms(neutral, is_moving=True), cfg.ACTIVE_FRAME_MS)
        self.assertEqual(pet_canvas.select_frame_interval_ms(bouncy, is_moving=False), cfg.ACTIVE_FRAME_MS)

    def test_6_screen_workarea_windows_and_non_windows_safe(self) -> None:
        """screen_workarea returns valid RECT on Windows and degrades safely off Windows."""
        if os.name == "nt":
            wa = screen_workarea.get_work_area()
            self.assertIsNotNone(wa)
            assert wa is not None
            self.assertEqual(len(wa), 4)
            l, t, r, b = wa
            self.assertGreater(r, l)
            self.assertGreater(b, t)

        with mock.patch.object(screen_workarea.os, "name", "posix"):
            self.assertIsNone(screen_workarea.get_work_area())
            self.assertFalse(screen_workarea.enable_dpi_awareness())

    def test_7_layer_isolation_gitignore_design_and_debug_false_gating(self) -> None:
        """No tkinter in core/mind, no SQL outside storage/, design/ gitignored, debug=False hides text labels."""
        root_dir = Path(__file__).resolve().parent.parent
        for folder_name in ("core", "mind"):
            for py_file in (root_dir / folder_name).glob("*.py"):
                src = py_file.read_text(encoding="utf-8")
                self.assertNotIn("tkinter", src, msg=f"Unexpected tkinter reference in {py_file}")

        sql_re = re.compile(
            r"\b(SELECT\s+|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE)\b|\.execute\(",
            re.IGNORECASE,
        )
        for folder_name in ("core", "mind", "ui", "sensors"):
            for py_file in (root_dir / folder_name).glob("*.py"):
                for line in py_file.read_text(encoding="utf-8").splitlines():
                    if '"""' in line or "'''" in line or line.strip().startswith("#"):
                        continue
                    self.assertIsNone(sql_re.search(line), msg=f"SQL in {py_file}: {line}")

        gitignore_text = (root_dir / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("design/", [ln.strip() for ln in gitignore_text])

        # Verify git check-ignore catches design/ sample file
        chk = subprocess.run(
            ["git", "check-ignore", "design/sample.png"],
            cwd=str(root_dir),
            capture_output=True,
            text=True,
        )
        self.assertEqual(chk.returncode, 0)

        engine_no_dbg = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN, debug=False)
        self.assertEqual(engine_no_dbg.format_debug_status(), "")


if __name__ == "__main__":
    unittest.main()
