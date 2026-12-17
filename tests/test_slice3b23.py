"""Unit tests for Slice 3b.2.3 (accent-aware norm_key, two-tier lookup, schema v9 migration)."""

from __future__ import annotations

import sqlite3
import tempfile
import unicodedata
import unittest
from pathlib import Path

from core import text_norm
from core.engine import Engine
from mind import concepts, emotion, language, vitality
from storage import db, queries


class _MutableClock:
    def __init__(self, initial: float = 1_700_000_000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _build_v8_db(db_path: Path) -> sqlite3.Connection:
    conn = db.connect(db_path)
    conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
    for mig_name in (
        "002_phrase_unique.sql",
        "003_phrase_rejected.sql",
        "004_rules_will.sql",
        "005_reply_links.sql",
        "006_traits_energy.sql",
        "007_stress.sql",
        "008_hurt_scar_soothe.sql",
    ):
        conn.executescript((db.MIGRATIONS_DIR / mig_name).read_text(encoding="utf-8"))
    return conn


class TestSlice3b23(unittest.TestCase):
    """Tests for accent-preserving norm_key/input_norm and two-tier lookup rules 2a/2b/2c."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3b23.db"
        self.backup_dir = self.tmp_path / "backups"
        self.wall_clock = _MutableClock()
        self.mono_clock = _MutableClock(100.0)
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
        )

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def _current_stress(self) -> float:
        row = queries.get_stress_row(self.conn)
        self.assertIsNotNone(row)
        return float(row["level"])

    def test_1a_both_ngu_and_ngủ_accented_may_ngu_the_increases_stress(self) -> None:
        """Cond 3: With both 'ngu' (-1) and 'ngủ' (0) in DB, 'mày ngu thế' raises stress."""
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("ngủ là trạng thái")

        self.engine.handle("mày ngu thế")
        self.assertGreater(self._current_stress(), 0.0)

    def test_1b_both_ngu_and_ngủ_accentless_may_ngu_the_increases_stress(self) -> None:
        """Cond 3 + Rule 2a: With both 'ngu' (-1) and 'ngủ' (0) in DB, 'may ngu the' raises stress."""
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("ngủ là trạng thái")

        self.engine.handle("may ngu the")
        self.assertGreater(self._current_stress(), 0.0)

    def test_2_ngủ_accented_never_falls_back_even_when_only_ngu_exists(self) -> None:
        """Cond 3 + Rule 2c: 'mày ngủ đi' and 'mày ngủ thế' never trigger 'ngu'."""
        # Case A: DB has ONLY 'ngu' (-1); accented 'mày ngủ thế' must not fallback (Rule 2c)
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("mày ngủ thế")
        self.assertEqual(self._current_stress(), 0.0)

        # Case B: DB now has BOTH 'ngu' (-1) and 'ngủ' (0); assert each input separately
        self.engine.handle("ngủ là trạng thái")
        self.engine.handle("mày ngủ đi")
        self.assertEqual(self._current_stress(), 0.0)

        self.engine.handle("mày ngủ thế")
        self.assertEqual(self._current_stress(), 0.0)

    def test_3_only_ngủ_exists_accentless_may_ngu_the_resolves_neutral(self) -> None:
        """Cond 3 + Rule 2b: With only 'ngủ' (0), 'may ngu the' falls back uniquely to valence 0."""
        self.engine.handle("ngủ là trạng thái")
        self.engine.handle("may ngu the")
        self.assertEqual(self._current_stress(), 0.0)

    def test_4_unambiguous_mèo_fallback_and_ambiguous_key_blocked(self) -> None:
        """Cond 3 + Rules 2b/2c: 'Meo là gì'/'quen meo' work when unique; ambiguous key is ignored."""
        self.engine.handle("mèo là động vật")
        self.assertEqual(concepts.ask_what_is(self.conn, "Meo"), [("động vật", 1)])
        self.assertGreater(concepts.forget(self.conn, "meo"), 0)
        self.assertEqual(concepts.ask_what_is(self.conn, "mèo"), [])

        # Two distinct concepts sharing accentless key 'te' without 'te' itself
        self.engine.handle("tệ là xúc phạm")
        self.engine.handle("tê là cảm giác")

        self.engine.handle("may te the")
        self.assertEqual(self._current_stress(), 0.0)
        self.assertEqual(concepts.ask_what_is(self.conn, "te"), [])
        self.assertEqual(concepts.forget(self.conn, "te"), 0)
        # Exact accented norm_key still works
        self.assertEqual(concepts.ask_what_is(self.conn, "tệ"), [("xúc phạm", 1)])

    def test_4b_engine_handle_meo_fallback_and_quen_meo(self) -> None:
        """Cond 3 + Rule 2b: Engine handles 'Meo là gì' and '/quen meo' when only 'mèo' exists."""
        self.engine.handle("mèo là động vật")
        ask_reply = self.engine.handle("Meo là gì")
        self.assertEqual(ask_reply.text, "Meo là động vật ạ.")

        self.engine.handle("/quen meo")
        after_forget = self.engine.handle("mèo là gì?")
        self.assertEqual(after_forget.text, "Con chưa biết mèo, dạy con đi")

    def test_5_do_khon_nan_accentless_keeps_3b2_behavior(self) -> None:
        """Cond 3 (item 1): 'đồ khốn nạn' hurts, accentless 'do khon nan' stays neutral (3b.2 rule unchanged)."""
        self.engine.handle("khốn nạn là xúc phạm")

        self.engine.handle("do khon nan")
        self.assertEqual(self._current_stress(), 0.0)

        self.engine.handle("đồ khốn nạn")
        self.assertGreater(self._current_stress(), 0.0)

    def test_6_teach_keeps_accentless_separate_from_accented(self) -> None:
        """Cond 2: Teaching 'ngu' and 'ngủ' creates separate concepts and /quen isolates them."""
        self.engine.handle("ngủ là trạng thái")
        self.engine.handle("ngu là xúc phạm")

        ngu_acc = queries.get_concept_by_norm_key(self.conn, "ngủ")
        ngu_plain = queries.get_concept_by_norm_key(self.conn, "ngu")
        self.assertIsNotNone(ngu_acc)
        self.assertIsNotNone(ngu_plain)
        self.assertNotEqual(int(ngu_acc["id"]), int(ngu_plain["id"]))
        self.assertEqual(float(ngu_acc["valence"]), 0.0)
        self.assertEqual(float(ngu_plain["valence"]), -1.0)

        self.engine.handle("/quen ngu")
        self.assertEqual(concepts.ask_what_is(self.conn, "ngủ"), [("trạng thái", 1)])
        self.assertEqual(concepts.ask_what_is(self.conn, "ngu"), [])
        self.engine.handle("mày ngu thế")
        self.assertEqual(self._current_stress(), 0.0)

    def test_7_reply_links_two_tier_exact_fuzzy_and_ambiguity(self) -> None:
        """Cond 4: reply_links matches exact norm, unique accentless fallback, and 2-tier fuzzy."""
        self.engine.handle("hôm nay trời đẹp")
        self.engine.handle("/sai dạ đẹp lắm ạ")

        # Exact accentless fallback (unambiguous)
        self.assertEqual(self.engine.handle("hom nay troi dep").text, "dạ đẹp lắm ạ")
        # Fuzzy Tier 2 accentless (>= 0.6 Jaccard overlap, unambiguous)
        self.assertEqual(self.engine.handle("hom nay troi dep qua").text, "dạ đẹp lắm ạ")

        # Accented vs distinct accented with same accentless key ('chào' vs 'chảo')
        self.engine.handle("chào bạn")
        self.engine.handle("/sai dạ chào")
        r_different_tone = self.engine.handle("chảo bạn")
        self.assertNotEqual(r_different_tone.text, "dạ chào")

        # Teach distinct reply for 'chảo bạn' -> now accentless 'chao ban' is ambiguous
        self.engine.handle("/sai cái chảo ạ")
        r_ambig = self.engine.handle("chao ban")
        self.assertNotIn(r_ambig.text, ("dạ chào", "cái chảo ạ"))

    def test_8_find_unknown_word_and_cooldown_respect_accents(self) -> None:
        """Cond 1: Teaching or cooling down 'ngu' does not mask or suppress accented 'ngủ'."""
        r1 = self.engine.handle("mày ngu quá")
        self.assertEqual(r1.kind, "ask_word")
        self.assertEqual(r1.data, "ngu")

        # Cooldown for 'ngu' must NOT suppress 'ngủ'
        r2 = self.engine.handle("con ngủ đi")
        self.assertEqual(r2.kind, "ask_word")
        self.assertEqual(r2.data, "ngủ")

        # Even after 'ngu' is taught, accented 'ngủ' (after cooldown expires) is still unknown
        self.engine.handle("ngu là xúc phạm")
        self.mono_clock.advance(605.0)
        r3 = self.engine.handle("con ngủ đi")
        self.assertEqual(r3.kind, "ask_word")
        self.assertEqual(r3.data, "ngủ")

    def test_9_migrate_v8_to_v9_and_rollback_on_error(self) -> None:
        """Cond 5: v8->v9 backs up v8, passes PRAGMA foreign_key_check, preserves counts, rolls back on SQL error."""
        v8_path = self.tmp_path / "old_v8.db"
        v8_backup = self.tmp_path / "v8_backups"
        v8_conn = _build_v8_db(v8_path)
        try:
            self.assertEqual(db.get_schema_version(v8_conn), 8)
            concepts.teach(v8_conn, "Đường", "gia vị")
            concepts.teach(v8_conn, "mèo", "động vật")
            concepts.teach(v8_conn, "ngu", "xúc phạm")
            with v8_conn:
                v8_conn.execute(
                    "INSERT INTO reply_links (input_key, sentence, score) VALUES (?, ?, ?)",
                    ("chao con", "dạ chào ba", 2),
                )
                v8_conn.execute(
                    "INSERT INTO reply_rejected (input_key, sentence) VALUES (?, ?)",
                    ("chao con", "im đi"),
                )
            vitality.ensure_stress_initialized(v8_conn, now_ts=self.wall_clock())

            before_concepts = queries.count_concepts(v8_conn)
            before_links = v8_conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0]
            before_reply_links = v8_conn.execute("SELECT COUNT(*) FROM reply_links").fetchone()[0]
            before_rejected = v8_conn.execute("SELECT COUNT(*) FROM reply_rejected").fetchone()[0]

            new_ver = db.init_schema(
                v8_conn,
                backup_dir=v8_backup,
                wall_clock=self.wall_clock,
            )
            self.assertEqual(new_ver, db.get_latest_schema_version())
            self.assertEqual(new_ver, 9)
            self.assertEqual(len(list(v8_backup.glob("old_v8.db.bak-v8-*"))), 1)

            fk_violations = v8_conn.execute("PRAGMA foreign_key_check").fetchall()
            self.assertEqual(fk_violations, [])

            self.assertEqual(queries.count_concepts(v8_conn), before_concepts)
            self.assertEqual(
                v8_conn.execute("SELECT COUNT(*) FROM concept_links").fetchone()[0],
                before_links,
            )
            self.assertEqual(
                v8_conn.execute("SELECT COUNT(*) FROM reply_links").fetchone()[0],
                before_reply_links,
            )
            self.assertEqual(
                v8_conn.execute("SELECT COUNT(*) FROM reply_rejected").fetchone()[0],
                before_rejected,
            )

            # Verify Unicode Đ -> đ backfill on norm_key
            duong_row = queries.get_concept_by_norm_key(v8_conn, text_norm.normalize_text("Đường"))
            self.assertIsNotNone(duong_row)
            self.assertEqual(duong_row["display"], "Đường")
            self.assertEqual(concepts.ask_what_is(v8_conn, "mèo"), [("động vật", 1)])

            # Verify atomic rollback on mid-migration SQL error
            bad_sql = """
            CREATE TABLE _tmp_rollback_probe (id INTEGER PRIMARY KEY);
            INSERT INTO _tmp_rollback_probe (id) VALUES (1);
            SELECT * FROM table_that_does_not_exist_12345;
            """
            with self.assertRaises(sqlite3.OperationalError):
                db.apply_migration_sql(v8_conn, bad_sql)

            probe = v8_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='_tmp_rollback_probe'"
            ).fetchone()
            self.assertIsNone(probe)
            self.assertEqual(int(v8_conn.execute("PRAGMA foreign_keys").fetchone()[0]), 1)
            self.assertEqual(queries.count_concepts(v8_conn), before_concepts)
        finally:
            v8_conn.close()

    def test_10_unicode_nfd_end_to_end(self) -> None:
        """NFD inputs normalize to NFC cleanly for teaching, emotion 2a lookup, and reply_links."""
        # (a) Teach 'ngủ' in NFD -> norm_key persisted as NFC
        ngu_nfd = unicodedata.normalize("NFD", "ngủ")
        ngu_nfc = unicodedata.normalize("NFC", "ngủ")
        self.engine.handle(f"{ngu_nfd} là trạng thái")
        row = queries.get_concept_by_norm_key(self.conn, ngu_nfc)
        self.assertIsNotNone(row)
        self.assertEqual(row["norm_key"], ngu_nfc)

        # (b) With both 'ngu' (-1) and 'ngủ' (0), NFD 'mày ngủ thế' matches 'ngủ' via 2a (stress == 0)
        self.engine.handle("ngu là xúc phạm")
        nfd_utterance = unicodedata.normalize("NFD", "mày ngủ thế")
        self.engine.handle(nfd_utterance)
        self.assertEqual(self._current_stress(), 0.0)

        # (c) reply_links taught in NFC, queried in NFD -> exact 2a match
        self.engine.handle(unicodedata.normalize("NFC", "chào bạn"))
        self.engine.handle("/sai dạ chào ạ")
        r_nfd = self.engine.handle(unicodedata.normalize("NFD", "chào bạn"))
        self.assertEqual(r_nfd.text, "dạ chào ạ")

    def test_11_fresh_db_schema_version_is_9(self) -> None:
        """Fresh DB initialized by init_schema has schema version literally equal to 9."""
        self.assertEqual(db.get_schema_version(self.conn), 9)


if __name__ == "__main__":
    unittest.main()
