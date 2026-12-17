"""Unit tests for Slice 3b.1 (innate traits and study energy with fatigue hysteresis)."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import concepts, language, vitality
from storage import db, queries
from ui import chat_window


class _FakeClock:
    """Deterministic fake clock for both monotonic TTL and wall-clock timestamps."""

    def __init__(self, initial: float = 10000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def set(self, ts: float) -> None:
        self.now = ts


class TestSlice3b1(unittest.TestCase):
    """Tests for traits, study energy, hysteresis, backward clock, and v5->v6 migration."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3b1.db"
        self.backup_dir = self.tmp_path / "backups"
        self.mono_clock = _FakeClock(initial=100.0)
        self.wall_clock = _FakeClock(initial=1_700_000_000.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(
            self.conn,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        self.engine = Engine(
            self.conn,
            clock=self.mono_clock,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def _set_study_energy(self, level: float, tired: int, updated_ts: float | None = None) -> None:
        ts = self.wall_clock() if updated_ts is None else updated_ts
        queries.update_study_energy(self.conn, level=level, tired=tired, updated_ts=ts)

    def test_traits_above_average_and_persist_after_reopen(self) -> None:
        """Innate traits are generated in [55, 90] once and stay identical across reopen."""
        traits1 = self.engine.get_traits()
        self.assertEqual(
            set(traits1.keys()),
            {"memory", "focus", "stubbornness", "sensitivity"},
        )
        for name, val in traits1.items():
            self.assertGreaterEqual(val, vitality.TRAIT_MIN, name)
            self.assertLessEqual(val, vitality.TRAIT_MAX, name)

        self.conn.close()
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir, wall_clock=self.wall_clock)
        reopened = Engine(
            self.conn,
            clock=self.mono_clock,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        self.assertEqual(reopened.get_traits(), traits1)

    def test_focus_reduces_teach_cost(self) -> None:
        """Higher innate focus lowers the study energy cost of teaching."""
        low_cost = vitality.compute_teach_cost(55.0)
        high_cost = vitality.compute_teach_cost(90.0)
        self.assertGreater(low_cost, high_cost)
        self.assertGreaterEqual(high_cost, vitality.TEACH_MIN_COST)

        # Verify on actual DB with high vs low focus
        p_low = self.tmp_path / "low_focus.db"
        p_high = self.tmp_path / "high_focus.db"
        c_low = db.connect(p_low)
        c_high = db.connect(p_high)
        try:
            db.init_schema(c_low, wall_clock=self.wall_clock)
            db.init_schema(c_high, wall_clock=self.wall_clock)
            with c_low:
                c_low.execute("UPDATE pet_traits SET focus = 55.0 WHERE id = 1")
            with c_high:
                c_high.execute("UPDATE pet_traits SET focus = 90.0 WHERE id = 1")

            e_low = Engine(c_low, clock=self.mono_clock, wall_clock=self.wall_clock)
            e_high = Engine(c_high, clock=self.mono_clock, wall_clock=self.wall_clock)
            e_low.handle("mèo là động vật")
            e_high.handle("mèo là động vật")
            self.assertLess(e_low.get_study_energy(), e_high.get_study_energy())
        finally:
            c_low.close()
            c_high.close()

    def test_teach_deducts_energy_and_failed_teach_does_not(self) -> None:
        """Successful teaching deducts energy; failed teaches and /dung do not."""
        start = self.engine.get_study_energy()
        self.assertAlmostEqual(start, 100.0, places=4)

        self.engine.handle("mèo là động vật")
        after_concept = self.engine.get_study_energy()
        self.assertLess(after_concept, start)

        self.engine.handle("dạy nói: con thích cá")
        after_phrase = self.engine.get_study_energy()
        self.assertLess(after_phrase, after_concept)

        self.engine.handle("nếu đói thì ăn cơm")
        after_rule = self.engine.get_study_energy()
        self.assertLess(after_rule, after_phrase)

        # Failed self-teach must NOT deduct energy
        self.engine.handle("chó là chó")
        self.assertAlmostEqual(self.engine.get_study_energy(), after_rule, places=4)

        # Link reply, then verify /dung does NOT deduct energy
        self.engine.handle("chào")
        self.engine.handle("/sai chào ba")
        after_teach_reply = self.engine.get_study_energy()
        self.assertLess(after_teach_reply, after_rule)

        self.engine.handle("chào")
        self.engine.handle("/dung")
        self.assertAlmostEqual(self.engine.get_study_energy(), after_teach_reply, places=4)

    def test_offline_recovery_and_capped_at_100(self) -> None:
        """Energy recovers across app restarts based on elapsed wall time and caps at 100."""
        self._set_study_energy(40.0, tired=0)
        self.conn.close()

        # Simulate 10 minutes passed while app was closed (+20.0 points at 2/min)
        self.wall_clock.advance(600.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir, wall_clock=self.wall_clock)
        reopened = Engine(
            self.conn,
            clock=self.mono_clock,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        self.assertAlmostEqual(reopened.get_study_energy(), 60.0, places=4)

        # 24 hours later -> capped strictly at 100.0
        self.wall_clock.advance(86400.0)
        self.assertAlmostEqual(reopened.get_study_energy(), 100.0, places=4)

    def test_backward_clock_keeps_level_and_resets_updated_ts(self) -> None:
        """When now_ts < updated_ts, keep level unchanged, update updated_ts, then recover normally."""
        self._set_study_energy(40.0, tired=0, updated_ts=self.wall_clock())

        # Clock jumps backward 1 hour
        self.wall_clock.advance(-3600.0)
        level_after_back = self.engine.get_study_energy()
        self.assertAlmostEqual(level_after_back, 40.0, places=4)
        row = queries.get_study_energy_row(self.conn)
        self.assertAlmostEqual(float(row["updated_ts"]), self.wall_clock(), places=4)

        # Then 5 minutes pass (+10.0 points -> 50.0)
        self.wall_clock.advance(300.0)
        self.assertAlmostEqual(self.engine.get_study_energy(), 50.0, places=4)

    def test_hysteresis_19_tired_30_still_tired_on_reopen_50_ok(self) -> None:
        """Hysteresis: <20 enters tired, stays tired at 30 across reopen, exits only at >=50."""
        self._set_study_energy(19.0, tired=0)
        self.assertTrue(self.engine.is_tired())
        r_tired = self.engine.handle("cá là động vật")
        self.assertEqual(r_tired.text, vitality.TIRED_REPLY_TEXT)
        self.assertEqual(queries.count_concepts(self.conn), 0)

        # Recover +11 energy (5.5 minutes) -> 30.0, still tired
        self.wall_clock.advance(330.0)
        self.assertAlmostEqual(self.engine.get_study_energy(), 30.0, places=4)
        self.assertTrue(self.engine.is_tired())

        # Close and reopen at 30.0 -> tired flag persisted in DB, still tired
        self.conn.close()
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir, wall_clock=self.wall_clock)
        reopened = Engine(
            self.conn,
            clock=self.mono_clock,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        self.assertAlmostEqual(reopened.get_study_energy(), 30.0, places=4)
        self.assertTrue(reopened.is_tired())
        self.assertEqual(reopened.handle("cá là động vật").text, vitality.TIRED_REPLY_TEXT)

        # Recover +20 more energy (10 minutes) -> 50.0 -> exits tired and allows teaching
        self.wall_clock.advance(600.0)
        self.assertAlmostEqual(reopened.get_study_energy(), 50.0, places=4)
        self.assertFalse(reopened.is_tired())
        r_ok = reopened.handle("cá là động vật")
        self.assertEqual(r_ok.text, "Đã nhớ: cá là động vật")

    def test_tired_blocks_teaching_but_allows_chat_and_system_commands(self) -> None:
        """Tired state refuses teach commands while keeping chat, queries, and system commands working."""
        self.engine.handle("mèo là động vật")
        self.engine.handle("chào")
        self.engine.handle("/sai chào ba")

        self._set_study_energy(10.0, tired=1)

        # Blocked teachings
        for teach_cmd in (
            "chó là động vật",
            "dạy nói: con buồn ngủ",
            "nếu khuya thì đi ngủ",
        ):
            r = self.engine.handle(teach_cmd)
            self.assertEqual(r.text, vitality.TIRED_REPLY_TEXT, teach_cmd)

        # Allowed chat, queries, and system commands
        self.assertEqual(self.engine.handle("chào").text, "chào ba")
        self.assertEqual(self.engine.handle("mèo là gì?").text, "Mèo là động vật ạ.")
        self.assertIn("Đã sao lưu tại:", self.engine.handle("sao lưu").text)
        self.assertTrue(self.engine.handle("thoát").exit)

    def test_sai_when_tired_blocks_teach_new_preserves_context_but_allows_correction(self) -> None:
        """When tired: /sai after unknown is blocked (keeping context), /sai after known reply succeeds."""
        # Prepare a known reply while still energized
        self.engine.handle("alo")
        self.engine.handle("/sai dạ con nghe")

        # Enter tired state
        self._set_study_energy(15.0, tired=1)

        # Branch 1: spoken_text is None ("Dạy con") -> blocked, preserves context, no energy spent
        r_unknown = self.engine.handle("hôm nay thế nào")
        self.assertEqual(r_unknown.kind, "chat_unknown")
        self.assertIsNotNone(self.engine.last_turn_context)

        r_sai_blocked = self.engine.handle("/sai con khỏe ạ")
        self.assertEqual(r_sai_blocked.text, vitality.TIRED_REPLY_TEXT)
        self.assertAlmostEqual(self.engine.get_study_energy(), 15.0, places=4)
        self.assertIsNotNone(self.engine.last_turn_context)
        self.assertIsNone(queries.get_best_reply_link(self.conn, "hom nay the nao"))

        # Recover to 50.0 within 60s monotonic TTL -> previous context still works for /sai
        self.wall_clock.advance(1050.0)  # +35 points -> 50.0
        self.mono_clock.advance(10.0)
        self.assertFalse(self.engine.is_tired())
        r_sai_after_recover = self.engine.handle("/sai con khỏe ạ")
        self.assertEqual(r_sai_after_recover.text, "Dạ, con nhớ rồi.")
        self.assertLess(self.engine.get_study_energy(), 50.0)

        # Branch 2: spoken_text != None ("Sai rồi") when tired -> ALWAYS succeeds, no energy deducted
        self._set_study_energy(10.0, tired=1)
        r_known = self.engine.handle("alo")
        self.assertEqual(r_known.kind, "chat_reply")
        self.assertEqual(r_known.text, "dạ con nghe")

        r_fix = self.engine.handle("/sai dạ alo ba")
        self.assertEqual(r_fix.text, "Đã sửa! Con sẽ không nói câu kia nữa.")
        self.assertAlmostEqual(self.engine.get_study_energy(), 10.0, places=4)
        self.assertEqual(self.engine.handle("alo").text, "dạ alo ba")

    def test_tired_suppresses_ask_word_and_skips_cooldown(self) -> None:
        """When tired, unknown words do not trigger ask_word and are not added to asked_words cooldown."""
        self._set_study_energy(10.0, tired=1)
        r1 = self.engine.handle("mày ngu lắm")
        self.assertEqual(r1.kind, "chat_unknown")
        self.assertIsNone(r1.data)
        self.assertEqual(self.engine.asked_words, {})

        # Once recovered (>= 50), the same unknown word is asked immediately
        self.wall_clock.advance(1200.0)  # +40 points -> 50.0
        r2 = self.engine.handle("mày ngu lắm")
        self.assertEqual(r2.kind, "ask_word")
        self.assertEqual(r2.data, "ngu")

    def test_migrate_from_v5_preserves_data_and_seeds_traits_and_energy(self) -> None:
        """Migrating v5 -> v6 creates backup, keeps taught data, and seeds pet_traits & pet_study_energy."""
        v5_path = self.tmp_path / "old_v5.db"
        v5_backup = self.tmp_path / "v5_backups"
        v5_conn = db.connect(v5_path)
        try:
            v5_conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
            for mig_name in (
                "002_phrase_unique.sql",
                "003_phrase_rejected.sql",
                "004_rules_will.sql",
                "005_reply_links.sql",
            ):
                v5_conn.executescript((db.MIGRATIONS_DIR / mig_name).read_text(encoding="utf-8"))
            self.assertEqual(db.get_schema_version(v5_conn), 5)

            concepts.teach(v5_conn, "mèo", "động vật")
            language.learn_sentence(v5_conn, "con chào ba")

            new_ver = db.init_schema(
                v5_conn,
                backup_dir=v5_backup,
                wall_clock=self.wall_clock,
            )
            self.assertEqual(new_ver, db.get_latest_schema_version())
            self.assertEqual(len(list(v5_backup.glob("old_v5.db.bak-v5-*"))), 1)

            # Preserved existing data
            self.assertEqual(concepts.ask_what_is(v5_conn, "mèo"), [("động vật", 1)])
            self.assertGreater(queries.count_phrases(v5_conn), 0)

            # Seeded traits & study energy
            traits = queries.get_pet_traits(v5_conn)
            self.assertIsNotNone(traits)
            for col in ("memory", "focus", "stubbornness", "sensitivity"):
                self.assertGreaterEqual(float(traits[col]), vitality.TRAIT_MIN)
                self.assertLessEqual(float(traits[col]), vitality.TRAIT_MAX)

            energy_row = queries.get_study_energy_row(v5_conn)
            self.assertIsNotNone(energy_row)
            self.assertAlmostEqual(float(energy_row["level"]), 100.0, places=4)
            self.assertEqual(int(energy_row["tired"]), 0)
        finally:
            v5_conn.close()

    def test_no_sql_outside_storage(self) -> None:
        """mind/vitality.py and ui/chat_window.py contain zero raw SQL or execute calls."""
        ui_source = Path(chat_window.__file__).read_text(encoding="utf-8")
        self.assertNotIn("sqlite3", ui_source)

        for module in (vitality, chat_window):
            source = Path(module.__file__).read_text(encoding="utf-8")
            self.assertNotIn(".execute(", source)
            for kw in ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "CREATE TABLE"):
                self.assertNotIn(kw, source.upper())


if __name__ == "__main__":
    unittest.main()
