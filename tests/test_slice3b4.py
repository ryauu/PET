"""Unit tests for Slice 3b.4 (pure emotion computation, pure expression table, debug-only text label)."""

from __future__ import annotations

import copy
import inspect
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import emotion, expressions, vitality
from storage import db, queries
from ui import chat_window


class _FakeClock:
    def __init__(self, initial: float = 1_700_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice3b4(unittest.TestCase):
    """Tests for pure emotion model, EMOTION_EXPRESSIONS data table, and read-only Engine accessors."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3b4.db"
        self.backup_dir = self.tmp_path / "backups"
        self.wall_clock = _FakeClock()
        self.mono_clock = _FakeClock(100.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(
            self.conn,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        self.engine = Engine(
            self.conn,
            clock=self.mono_clock,
            wall_clock=self.wall_clock,
            backup_dir=self.backup_dir,
            debug=True,
        )

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_1_compute_emotion_primaries_thresholds_and_purity(self) -> None:
        """compute_emotion covers all 5 primaries, exact boundaries, so_set > doi, and never mutates input."""
        base_state = {
            "stress": 0.0,
            "hurt": 0.0,
            "scar": 0.0,
            "safe_streak": 0,
            "soothe_mult": 1.0,
            "soothe_until_ts": 0.0,
            "energy": 100.0,
            "tired": False,
        }
        snapshot = copy.deepcopy(base_state)
        primary, _ = emotion.compute_emotion(base_state, now=1000.0)
        self.assertEqual(primary, "binh_thuong")
        self.assertEqual(base_state, snapshot)

        self.assertEqual(emotion.compute_emotion({**base_state, "stress": 20.0})[0], "buon")
        self.assertEqual(emotion.compute_emotion({**base_state, "stress": 50.0})[0], "tui")
        self.assertEqual(emotion.compute_emotion({**base_state, "stress": 80.0})[0], "doi")

        # Boundary checks for so_set: scar >= 40 AND (stress >= 50 OR (hurt - scar) >= 20)
        # Just below scar threshold (39.9) -> doi at stress=85
        self.assertEqual(
            emotion.compute_emotion({**base_state, "scar": 39.9, "hurt": 70.0, "stress": 85.0})[0],
            "doi",
        )
        # scar=40.0, stress=49.9, hurt-scar=19.9 -> falls through to buon (stress 49.9)
        self.assertEqual(
            emotion.compute_emotion({**base_state, "scar": 40.0, "hurt": 59.9, "stress": 49.9})[0],
            "buon",
        )
        # scar=40.0 and hurt-scar=20.0 triggers so_set even if stress < 50
        self.assertEqual(
            emotion.compute_emotion({**base_state, "scar": 40.0, "hurt": 60.0, "stress": 10.0})[0],
            "so_set",
        )
        # so_set overrides doi when stress >= 80 and scar >= 40
        fear_state = {**base_state, "scar": 45.0, "hurt": 45.0, "stress": 85.0}
        fear_snapshot = copy.deepcopy(fear_state)
        self.assertEqual(emotion.compute_emotion(fear_state, now=1000.0)[0], "so_set")
        self.assertEqual(fear_state, fear_snapshot)

    def test_2_compute_emotion_tags_and_max_tags_cap(self) -> None:
        """Tags follow tired-only 'met', 'canh_giac', 'dang_nguoi' with clock, 'yen_tam', capped at 2."""
        # 'met' relies strictly on 'tired', NOT energy < TIRED_ENTER_THRESHOLD
        _, tags_not_tired = emotion.compute_emotion({"energy": 5.0, "tired": False})
        self.assertNotIn("met", tags_not_tired)

        _, tags_tired = emotion.compute_emotion({"energy": 40.0, "tired": True})
        self.assertIn("met", tags_tired)

        # 'canh_giac' requires scar >= 20, primary != 'so_set', safe_streak < 3
        _, tags_wary = emotion.compute_emotion({"scar": 20.0, "hurt": 20.0, "safe_streak": 2})
        self.assertEqual(tags_wary, ["canh_giac"])
        _, tags_wary_cleared = emotion.compute_emotion({"scar": 20.0, "hurt": 20.0, "safe_streak": 3})
        self.assertEqual(tags_wary_cleared, ["yen_tam"])

        # 'dang_nguoi' active strictly before soothe_until_ts (fake clock)
        soothe_state = {"soothe_mult": 2.0, "soothe_until_ts": 500.0}
        self.assertEqual(emotion.compute_emotion(soothe_state, now=499.0)[1], ["dang_nguoi"])
        self.assertEqual(emotion.compute_emotion(soothe_state, now=500.0)[1], [])

        # Capped at EMOTION_MAX_TAGS = 2 in priority order ('met', 'canh_giac' before 'dang_nguoi')
        multi = {
            "tired": True,
            "scar": 25.0,
            "hurt": 25.0,
            "safe_streak": 0,
            "soothe_mult": 2.5,
            "soothe_until_ts": 500.0,
        }
        primary, tags = emotion.compute_emotion(multi, now=400.0)
        self.assertEqual(primary, "binh_thuong")
        self.assertEqual(len(tags), vitality.EMOTION_MAX_TAGS)
        self.assertEqual(tags, ["met", "canh_giac"])

    def test_3_emotion_expressions_complete_and_pure_data(self) -> None:
        """Every primary in EMOTION_PRIORITY has an entry in EMOTION_EXPRESSIONS; no tkinter or SQL."""
        for primary in emotion.EMOTION_PRIORITY:
            self.assertIn(primary, expressions.EMOTION_EXPRESSIONS)
            entry = expressions.EMOTION_EXPRESSIONS[primary]
            for field in ("expression", "eyes", "mouth", "posture", "brow", "aura"):
                self.assertIn(field, entry)
                self.assertTrue(entry[field])

        src = Path(expressions.__file__).read_text(encoding="utf-8")
        self.assertNotIn("tkinter", src)
        self.assertNotIn("sqlite3", src)
        self.assertNotIn(".execute(", src)

    def test_4_get_expression_merges_overlays_without_mutation(self) -> None:
        """get_expression applies overlays up to EMOTION_MAX_TAGS cleanly without mutating tables."""
        base_before = copy.deepcopy(expressions.EMOTION_EXPRESSIONS)
        overlay_before = copy.deepcopy(expressions.EMOTION_TAG_OVERLAYS)

        merged = expressions.get_expression("buon", ["met", "dang_nguoi", "yen_tam"])
        self.assertEqual(merged["primary"], "buon")
        self.assertEqual(merged["expression"], "sad")
        self.assertEqual(merged["eyes"], "droopy")
        self.assertEqual(merged["posture"], "slouched")
        self.assertEqual(merged["mouth"], "soft_sigh")
        self.assertEqual(merged["tags"], ["met", "dang_nguoi"])

        self.assertEqual(expressions.EMOTION_EXPRESSIONS, base_before)
        self.assertEqual(expressions.EMOTION_TAG_OVERLAYS, overlay_before)

    def test_5_engine_emotion_getters_perform_zero_db_writes(self) -> None:
        """Engine get_emotion_state, get_emotion, get_expression, and format_debug_status write nothing."""
        queries.update_stress_state(
            self.conn,
            level=65.0,
            updated_ts=self.wall_clock(),
            hurt=25.0,
            scar=0.0,
            scar_peak=0.0,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=0,
            last_care_ts=0.0,
            last_scar_day="2026-12-17",
        )
        self.wall_clock.advance(180.0)
        before_changes = self.conn.total_changes
        before_stress_ts = float(queries.get_stress_row(self.conn)["updated_ts"])
        before_energy_ts = float(queries.get_study_energy_row(self.conn)["updated_ts"])

        state = self.engine.get_emotion_state()
        primary, tags = self.engine.get_emotion()
        expr = self.engine.get_expression()
        dbg = self.engine.format_debug_status()

        self.assertEqual(self.conn.total_changes, before_changes)
        self.assertEqual(float(queries.get_stress_row(self.conn)["updated_ts"]), before_stress_ts)
        self.assertEqual(float(queries.get_study_energy_row(self.conn)["updated_ts"]), before_energy_ts)
        self.assertLess(float(state["stress"]), 65.0)
        self.assertEqual(primary, "tui")
        self.assertIsInstance(tags, list)
        self.assertEqual(expr["primary"], "tui")
        self.assertIn("Cảm xúc: tui", dbg)

    def test_6_so_set_at_high_stress_uses_fear_replies_never_sulks_or_asks(self) -> None:
        """scar>=40 + stress>=80 -> primary='so_set', uses STRESS_REPLIES['so_set'], never SULK_IDLE_REPLIES."""
        self.engine.handle("ngu là xúc phạm")
        queries.update_stress_state(
            self.conn,
            level=85.0,
            updated_ts=self.wall_clock(),
            hurt=70.0,
            scar=45.0,
            scar_peak=45.0,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=0,
            last_care_ts=0.0,
            last_scar_day="2026-12-17",
        )
        self.assertEqual(self.engine.get_emotion()[0], "so_set")

        # Neutral chat with unknown word -> fear reply, NOT SULK_IDLE_REPLIES, NOT ask_word
        neutral_reply = self.engine.handle("hôm nay xì trét quá")
        self.assertEqual(neutral_reply.kind, "chat_reply")
        self.assertIn(neutral_reply.text, vitality.STRESS_REPLIES["so_set"])
        self.assertNotIn(neutral_reply.text, vitality.SULK_IDLE_REPLIES)
        self.assertEqual(self.engine.asked_words, {})

        # Insult while so_set -> also STRESS_REPLIES['so_set'], NOT 'doi'
        insult_reply = self.engine.handle("mày ngu thế")
        self.assertEqual(insult_reply.kind, "chat_reply")
        self.assertIn(insult_reply.text, vitality.STRESS_REPLIES["so_set"])

    def test_7_control_low_scar_high_stress_still_sulks_with_sulk_replies(self) -> None:
        """Control: scar < 40 and stress >= 80 keeps 3b.2 sulking behavior (SULK_IDLE_REPLIES)."""
        queries.update_stress_state(
            self.conn,
            level=85.0,
            updated_ts=self.wall_clock(),
            hurt=10.0,
            scar=10.0,
            scar_peak=10.0,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=0,
            last_care_ts=0.0,
            last_scar_day="2026-12-17",
        )
        self.assertEqual(self.engine.get_emotion()[0], "doi")
        r = self.engine.handle("hôm nay trời sao")
        self.assertEqual(r.kind, "chat_reply")
        self.assertIn(r.text, vitality.SULK_IDLE_REPLIES)
        self.assertEqual(self.engine.asked_words, {})

    def test_8_tui_blocks_ask_word_and_returns_chat_unknown(self) -> None:
        """When primary == 'tui', neutral unknown chat returns chat_unknown without ask_word."""
        queries.update_stress_state(
            self.conn,
            level=60.0,
            updated_ts=self.wall_clock(),
            hurt=0.0,
            scar=0.0,
            scar_peak=0.0,
            soothe_mult=1.0,
            soothe_until_ts=0.0,
            safe_streak=0,
            last_care_ts=0.0,
            last_scar_day="2026-12-17",
        )
        self.assertEqual(self.engine.get_emotion()[0], "tui")
        r = self.engine.handle("bánh xèo")
        self.assertEqual(r.kind, "chat_unknown")
        self.assertEqual(self.engine.asked_words, {})

    def test_9_debug_flag_controls_emotion_text_visibility_and_latest_schema(self) -> None:
        """Text emotion/tag label appears ONLY when debug=True; schema matches latest version."""
        self.assertEqual(db.get_schema_version(self.conn), db.get_latest_schema_version())

        queries.update_study_energy(self.conn, level=15.0, tired=1, updated_ts=self.wall_clock())
        dbg_text = self.engine.format_debug_status()
        self.assertIn("Cảm xúc: binh_thuong [met]", dbg_text)

        quiet_engine = Engine(
            self.conn,
            clock=self.mono_clock,
            wall_clock=self.wall_clock,
            backup_dir=self.backup_dir,
            debug=False,
        )
        self.assertEqual(quiet_engine.format_debug_status(), "")

        # Verify ChatWindow guards creation of energy_label strictly behind self.engine.debug
        init_src = inspect.getsource(chat_window.ChatWindow.__init__)
        self.assertIn("if self.engine.debug:", init_src)
        self.assertIn("format_debug_status", inspect.getsource(chat_window.ChatWindow._refresh_energy_label))

    def test_10_canh_giac_and_met_overlay_priority_and_yen_tam_aura(self) -> None:
        """Earlier tags win on conflicting fields via locked_fields; canh_giac keeps brow; yen_tam uses aura."""
        wary_only = expressions.get_expression("binh_thuong", ["canh_giac"])
        self.assertEqual(wary_only["brow"], "wary")
        self.assertEqual(wary_only["posture"], "tense")
        self.assertEqual(wary_only["eyes"], "normal")
        self.assertEqual(wary_only["aura"], "none")

        combined = expressions.get_expression("binh_thuong", ["met", "canh_giac"])
        self.assertEqual(combined["eyes"], "droopy")
        self.assertEqual(combined["posture"], "slouched")
        self.assertEqual(combined["brow"], "wary")
        self.assertEqual(combined["tags"], ["met", "canh_giac"])

        reversed_order = expressions.get_expression("binh_thuong", ["canh_giac", "met"])
        self.assertEqual(reversed_order["posture"], "tense")
        self.assertEqual(reversed_order["eyes"], "droopy")
        self.assertEqual(reversed_order["brow"], "wary")
        self.assertEqual(reversed_order["tags"], ["canh_giac", "met"])

        calm = expressions.get_expression("binh_thuong", ["yen_tam"])
        self.assertEqual(calm["aura"], "warm_calm")
        self.assertEqual(calm["mouth"], "neutral")
        self.assertEqual(calm["posture"], "upright")


if __name__ == "__main__":
    unittest.main()
