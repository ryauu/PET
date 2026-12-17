"""Unit tests for Slice 3b.2 (word emotional valence and pet stress)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import concepts, emotion, language, vitality
from storage import db, queries
from ui import chat_window


class _FakeClock:
    """Deterministic fake clock for both monotonic TTL and wall-clock timestamps."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice3b2(unittest.TestCase):
    """Tests for word valence, targeting rules, stress tiers, decay, sensitivity, and v6->v7."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3b2.db"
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

    def _teach_default_valences(self) -> None:
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("giỏi là khen")

    def _set_stress(self, level: float) -> None:
        queries.update_stress(self.conn, level=level, updated_ts=self.wall_clock())

    # ------------------------------------------------------------------
    # 1. Concepts valence & /quen
    # ------------------------------------------------------------------
    def test_teach_valence_negative_and_positive_uses_concepts_valence(self) -> None:
        """Teaching 'X là xúc phạm' sets concepts.valence=-1; 'Y là khen' sets +1."""
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("giỏi là khen")

        ngu_row = queries.get_concept_by_key(self.conn, "ngu")
        gioi_row = queries.get_concept_by_key(self.conn, "gioi")
        self.assertEqual(float(ngu_row["valence"]), -1.0)
        self.assertEqual(float(gioi_row["valence"]), 1.0)
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_quen_resets_valence_and_removes_effect(self) -> None:
        """/quen ngu clears concepts.valence to 0 and stops 'mày ngu thế' from raising stress."""
        self._teach_default_valences()
        self.engine.handle("/quen ngu")

        ngu_row = queries.get_concept_by_key(self.conn, "ngu")
        self.assertEqual(float(ngu_row["valence"]), 0.0)

        self.engine.handle("mày ngu thế")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    # ------------------------------------------------------------------
    # 2. Required example tests (each example as its own test method)
    # ------------------------------------------------------------------
    def test_ex_may_ngu_the_increases_stress(self) -> None:
        """Example: 'mày ngu thế' increases stress."""
        self._teach_default_valences()
        self.engine.handle("mày ngu thế")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_do_ngu_increases_stress(self) -> None:
        """Example: 'đồ ngu' increases stress."""
        self._teach_default_valences()
        self.engine.handle("đồ ngu")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_con_khong_ngu_dau_does_not_increase(self) -> None:
        """Example: 'con không ngu đâu' does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("con không ngu đâu")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_tao_ngu_qua_does_not_increase(self) -> None:
        """Example: 'tao ngu quá' does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("tao ngu quá")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_bo_ngu_qua_does_not_increase(self) -> None:
        """Example: 'bố ngu quá' does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("bố ngu quá")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_thang_kia_ngu_does_not_increase(self) -> None:
        """Example: 'thằng kia ngu' does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("thằng kia ngu")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_ngu_la_gi_does_not_increase(self) -> None:
        """Example: 'ngu là gì?' does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("ngu là gì?")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_ngu_la_xuc_pham_does_not_increase(self) -> None:
        """Example: 'ngu là xúc phạm' does not increase stress."""
        self.engine.handle("ngu là xúc phạm")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_ngu_di_accented_does_not_increase(self) -> None:
        """Example: 'ngủ đi' (accented) does not match 'ngu' and does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("ngủ đi")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_ngu_coc_accented_does_not_increase(self) -> None:
        """Example: 'ngũ cốc' (accented) does not match 'ngu' and does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("ngũ cốc")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_con_meo_ngu_qua_does_not_increase(self) -> None:
        """Example: 'con mèo ngu quá' ('con' + animal) does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("con mèo ngu quá")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_con_cho_ngu_does_not_increase(self) -> None:
        """Example: 'con chó ngu' ('con' + animal) does not increase stress."""
        self._teach_default_valences()
        self.engine.handle("con chó ngu")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_con_ngu_qua_increases_stress(self) -> None:
        """Example: 'con ngu quá' ('con' = pet) increases stress."""
        self._teach_default_valences()
        self.engine.handle("con ngu quá")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_may_la_dua_ngu_increases_stress(self) -> None:
        """Example: 'mày là đứa ngu' routes as chat and increases stress."""
        self._teach_default_valences()
        self.engine.handle("mày là đứa ngu")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_may_la_thang_ngu_increases_stress(self) -> None:
        """Example: 'mày là thằng ngu' routes as chat and increases stress."""
        self._teach_default_valences()
        self.engine.handle("mày là thằng ngu")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_multiword_vo_dung_increases_stress(self) -> None:
        """Example: teaching 'vô dụng là xúc phạm' makes 'mày vô dụng' increase stress."""
        self.engine.handle("vô dụng là xúc phạm")
        self.engine.handle("mày vô dụng")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_negation_does_not_cross_comma(self) -> None:
        """Example: 'mày không biết gì, ngu thế' increases stress because negation stops at comma."""
        self._teach_default_valences()
        self.engine.handle("mày không biết gì, ngu thế")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_dung_co_ngu_nua_increases_stress(self) -> None:
        """Example: 'đừng có ngu nữa' increases stress ('đừng' is not a negation)."""
        self._teach_default_valences()
        self.engine.handle("đừng có ngu nữa")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_accentless_may_ngu_the_increases_stress(self) -> None:
        """Example: accentless 'may ngu the' increases stress (pet pronoun + suffix 'the')."""
        self._teach_default_valences()
        self.engine.handle("may ngu the")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_accentless_may_ngoc_qua_increases_stress(self) -> None:
        """Example: accentless 'may ngoc qua' matches 'ngốc' and increases stress."""
        self.engine.handle("ngốc là xúc phạm")
        self.engine.handle("may ngoc qua")
        self.assertGreater(self.engine.get_stress(), 0.0)

    def test_ex_accentless_con_ngu_chua_does_not_increase(self) -> None:
        """Example: accentless 'con ngu chua' does not increase (suffix 'chua' not in the/qua/vay)."""
        self._teach_default_valences()
        self.engine.handle("con ngu chua")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    def test_ex_accentless_may_ngu_di_does_not_increase(self) -> None:
        """Example: accentless 'may ngu di' does not increase (suffix 'di' not in the/qua/vay)."""
        self._teach_default_valences()
        self.engine.handle("may ngu di")
        self.assertAlmostEqual(self.engine.get_stress(), 0.0, places=4)

    # ------------------------------------------------------------------
    # 3. Emotional replies, neutral/positive behavior, priority, decay
    # ------------------------------------------------------------------
    def test_high_stress_neutral_input_does_not_complain(self) -> None:
        """With stress=60, a neutral sentence like 'hôm nay trời đẹp' does NOT return stress complaints."""
        self._teach_default_valences()
        self._set_stress(60.0)

        all_stress_msgs = {
            msg for msgs in vitality.STRESS_REPLIES.values() for msg in msgs
        }
        r = self.engine.handle("hôm nay trời đẹp")
        self.assertNotIn(r.text, all_stress_msgs)

    def test_high_stress_praise_reduces_stress_and_returns_happy_reply(self) -> None:
        """With stress=60, clear praise 'con giỏi lắm' lowers stress and returns a cheerful reply."""
        self._teach_default_valences()
        self._set_stress(60.0)

        r = self.engine.handle("con giỏi lắm")
        self.assertEqual(r.kind, "chat_reply")
        self.assertIn(r.text, vitality.HAPPY_REPLIES)
        self.assertLess(self.engine.get_stress(), 60.0)

    def test_stress_three_tiers_buon_tui_doi_and_last_turn_context_allows_sai(self) -> None:
        """Emotional replies reflect buon (20..49), tui (50..79), doi (>=80) and support /sai."""
        self._teach_default_valences()

        self._set_stress(5.0)
        r_buon = self.engine.handle("mày ngu thế")
        self.assertEqual(r_buon.kind, "chat_reply")
        self.assertEqual(self.engine.get_stress_tier(), "buon")
        self.assertIn(r_buon.text, vitality.STRESS_REPLIES["buon"])

        self._set_stress(40.0)
        r_tui = self.engine.handle("đồ ngu")
        self.assertEqual(self.engine.get_stress_tier(), "tui")
        self.assertIn(r_tui.text, vitality.STRESS_REPLIES["tui"])

        self._set_stress(75.0)
        r_doi = self.engine.handle("con ngu quá")
        self.assertEqual(self.engine.get_stress_tier(), "doi")
        self.assertIn(r_doi.text, vitality.STRESS_REPLIES["doi"])

        # Emotional reply populated last_turn_context -> /sai works right after
        self.assertIsNotNone(self.engine.last_turn_context)
        r_fix = self.engine.handle("/sai con biết lỗi rồi")
        self.assertEqual(r_fix.text, "Đã sửa! Con sẽ không nói câu kia nữa.")
        self.assertEqual(self.engine.handle("con ngu quá").text, "con biết lỗi rồi")

    def test_user_taught_reply_overrides_emotional_reply(self) -> None:
        """A user-taught reply for the exact input takes priority over default emotional replies."""
        self._teach_default_valences()
        self.engine.handle("mày ngu thế")
        self.engine.handle("/sai hihi con ngốc mà")

        self._set_stress(85.0)
        r = self.engine.handle("mày ngu thế")
        self.assertEqual(r.text, "hihi con ngốc mà")

    def test_sensitivity_scales_stress_increase(self) -> None:
        """Higher innate sensitivity produces a larger stress spike from the same insult."""
        p_low = self.tmp_path / "low_sens.db"
        p_high = self.tmp_path / "high_sens.db"
        c_low = db.connect(p_low)
        c_high = db.connect(p_high)
        try:
            db.init_schema(c_low, wall_clock=self.wall_clock)
            db.init_schema(c_high, wall_clock=self.wall_clock)
            with c_low:
                c_low.execute("UPDATE pet_traits SET sensitivity = 55.0 WHERE id = 1")
            with c_high:
                c_high.execute("UPDATE pet_traits SET sensitivity = 90.0 WHERE id = 1")

            e_low = Engine(c_low, clock=self.mono_clock, wall_clock=self.wall_clock)
            e_high = Engine(c_high, clock=self.mono_clock, wall_clock=self.wall_clock)
            e_low.handle("ngu là xúc phạm")
            e_high.handle("ngu là xúc phạm")

            e_low.handle("mày ngu thế")
            e_high.handle("mày ngu thế")
            self.assertGreater(e_high.get_stress(), e_low.get_stress())
        finally:
            c_low.close()
            c_high.close()

    def test_stress_offline_decay_and_backward_clock(self) -> None:
        """Stress decays while app is closed, clamps at 0, and handles backward clocks safely."""
        self._set_stress(60.0)
        self.conn.close()

        # 10 minutes closed -> -20 points at 2/min -> 40.0
        self.wall_clock.advance(600.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir, wall_clock=self.wall_clock)
        reopened = Engine(
            self.conn,
            clock=self.mono_clock,
            backup_dir=self.backup_dir,
            wall_clock=self.wall_clock,
        )
        self.assertAlmostEqual(reopened.get_stress(), 40.0, places=4)

        # Clock moves backward 1 hour -> level stays 40.0 and updated_ts anchors to now_ts
        self.wall_clock.advance(-3600.0)
        self.assertAlmostEqual(reopened.get_stress(), 40.0, places=4)

        # 5 minutes pass -> -10.0 -> 30.0
        self.wall_clock.advance(300.0)
        self.assertAlmostEqual(reopened.get_stress(), 30.0, places=4)

        # 24 hours pass -> clamped at 0.0
        self.wall_clock.advance(86400.0)
        self.assertAlmostEqual(reopened.get_stress(), 0.0, places=4)

    def test_stress_separate_from_vital_state_irritation(self) -> None:
        """Pet stress changes leave vital_state.irritation completely untouched."""
        self._teach_default_valences()
        irr_before = float(queries.get_vital_state(self.conn)["irritation"])
        self.engine.handle("mày ngu thế")
        self.assertGreater(self.engine.get_stress(), 0.0)
        irr_after = float(queries.get_vital_state(self.conn)["irritation"])
        self.assertAlmostEqual(irr_after, irr_before, places=6)

    def test_migrate_v6_to_v7_creates_backup_and_preserves_data(self) -> None:
        """Migrating v6 -> v7 creates backup, keeps taught concepts, and initializes pet_stress."""
        v6_path = self.tmp_path / "old_v6.db"
        v6_backup = self.tmp_path / "v6_backups"
        v6_conn = db.connect(v6_path)
        try:
            v6_conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
            for mig_name in (
                "002_phrase_unique.sql",
                "003_phrase_rejected.sql",
                "004_rules_will.sql",
                "005_reply_links.sql",
                "006_traits_energy.sql",
            ):
                v6_conn.executescript((db.MIGRATIONS_DIR / mig_name).read_text(encoding="utf-8"))
            self.assertEqual(db.get_schema_version(v6_conn), 6)

            concepts.teach(v6_conn, "mèo", "động vật")
            language.learn_sentence(v6_conn, "con chào ba")

            new_ver = db.init_schema(
                v6_conn,
                backup_dir=v6_backup,
                wall_clock=self.wall_clock,
            )
            self.assertEqual(new_ver, db.get_latest_schema_version())
            self.assertEqual(len(list(v6_backup.glob("old_v6.db.bak-v6-*"))), 1)
            self.assertEqual(concepts.ask_what_is(v6_conn, "mèo"), [("động vật", 1)])

            stress_row = queries.get_stress_row(v6_conn)
            self.assertIsNotNone(stress_row)
            self.assertAlmostEqual(float(stress_row["level"]), 0.0, places=4)
        finally:
            v6_conn.close()

    def test_no_sql_outside_storage(self) -> None:
        """mind/emotion.py, mind/vitality.py, and ui/chat_window.py contain no raw SQL."""
        ui_source = Path(chat_window.__file__).read_text(encoding="utf-8")
        self.assertNotIn("sqlite3", ui_source)

        for module in (emotion, vitality, chat_window):
            source = Path(module.__file__).read_text(encoding="utf-8")
            self.assertNotIn(".execute(", source)
            for kw in ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "CREATE TABLE"):
                self.assertNotIn(kw, source.upper())


if __name__ == "__main__":
    unittest.main()
