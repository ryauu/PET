"""Unit tests for Slice 3a.2 (question understanding, /quen, input-conditioned replies)."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from core import router
from core.engine import Engine
from mind import language
from storage import db, queries


class _FakeClock:
    """Deterministic monotonic clock."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice3a2(unittest.TestCase):
    """Tests for Slice 3a.2 features."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a2.db"
        self.backup_dir = self.tmp_path / "backups"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)
        self.clock = _FakeClock()
        self.engine = Engine(self.conn, clock=self.clock, backup_dir=self.backup_dir)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_question_variants_are_ask_meaning_and_never_teach(self) -> None:
        """1: 'là gì/con gì/cái gì/ai' -> ask_meaning; sentences ending with '?' never teach."""
        variants = [
            ("con mèo là con gì", "con mèo"),
            ("con mèo là con gì?", "con mèo"),
            ("cái bàn là cái gì?", "cái bàn"),
            ("Nam là ai?", "Nam"),
            ("mèo là gì?", "mèo"),
        ]
        for sentence, expected_subject in variants:
            kind, payload = router.classify(sentence)
            self.assertEqual(kind, "ask_meaning", f"Failed for {sentence!r}")
            self.assertEqual(payload, expected_subject)

        # Running questions or 'A là B?' must create 0 concepts
        self.engine.handle("con mèo là con gì")
        self.engine.handle("mèo là chó?")
        self.assertEqual(queries.count_concepts(self.conn), 0)

    def test_strip_leading_greeting_in_questions(self) -> None:
        """2: Strip 'chào,', 'này,', 'ê,' at the start of questions."""
        self.engine.handle("con mèo là động vật")

        for q in (
            "chào, con mèo là gì",
            "này, con mèo là con gì?",
            "ê, con mèo là gì?",
        ):
            reply = self.engine.handle(q)
            self.assertEqual(reply.text, "Con mèo là động vật ạ.", f"Failed for {q!r}")

    def test_quen_command_deletes_links_accent_insensitive(self) -> None:
        """3: /quen A deletes learned 'A là ...' links (accent-insensitive)."""
        self.engine.handle("mèo là động vật")
        self.engine.handle("mèo là thú cưng")
        self.engine.handle("động vật là sinh vật")

        forget_reply = self.engine.handle("/quen meo")
        self.assertIn("Đã quên", forget_reply.text)

        self.assertEqual(
            self.engine.handle("mèo là gì?").text,
            "Con chưa biết mèo, dạy con đi",
        )
        self.assertEqual(
            self.engine.handle("động vật là gì?").text,
            "Động vật là sinh vật ạ.",
        )

    def test_input_conditioned_sai_and_isolation(self) -> None:
        """4&5: 'chào con' -> /sai dạ chào ba -> 'chào con' replies 'dạ chào ba', 'haha' unaffected."""
        r1 = self.engine.handle("chào con")
        self.assertEqual(r1.text, "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>")

        sai_reply = self.engine.handle("/sai dạ chào ba")
        self.assertEqual(sai_reply.text, "Dạ, con nhớ rồi.")

        r2 = self.engine.handle("chào con")
        self.assertEqual(r2.text, "dạ chào ba")

        r_other = self.engine.handle("haha")
        self.assertEqual(
            r_other.text,
            "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>",
        )

    def test_dung_increases_reply_link_score_and_highest_wins(self) -> None:
        """4: /dung increases score in reply_links for (input_key, spoken_text); highest score wins."""
        self.engine.handle("dạy nói: mình đói rồi")

        # First link via /sai -> score 1
        self.engine.handle("chào con")
        self.engine.handle("/sai dạ chào ba")
        self.assertEqual(
            queries.get_reply_link_score(self.conn, "chao con", "dạ chào ba"),
            1,
        )

        # /dung on that reply bumps score to 2
        self.assertEqual(self.engine.handle("chào con").text, "dạ chào ba")
        self.engine.handle("/dung")
        self.assertEqual(
            queries.get_reply_link_score(self.conn, "chao con", "dạ chào ba"),
            2,
        )

        # Add a second candidate with score 1 for the same accented input -> score 2 still wins
        queries.bump_reply_link(self.conn, "chao con", "chào ba ạ", delta=1, input_norm="chào con")
        self.assertEqual(self.engine.handle("chào con").text, "dạ chào ba")

        # Bump second candidate to score 3 -> now it wins
        queries.bump_reply_link(self.conn, "chao con", "chào ba ạ", delta=2, input_norm="chào con")
        self.assertEqual(self.engine.handle("chào con").text, "chào ba ạ")

        # Rejecting 'chào ba ạ' via /sai falls back to 'dạ chào ba' (or new reply with higher score)
        self.engine.handle("/sai con đây ạ")
        self.assertTrue(queries.is_reply_rejected(self.conn, "chao con", "chào ba ạ"))

    def test_per_input_reply_rejected_filters_generate_fallback(self) -> None:
        """4: Per-input reply_rejected blocks a sentence for one input without blocking others."""
        queries.bump_reply_link(self.conn, "alo", "mình đói rồi", delta=2)
        queries.bump_reply_link(self.conn, "alo", "mình vui lắm", delta=1)
        queries.bump_reply_link(self.conn, "haha", "mình đói rồi", delta=2)

        queries.add_reply_rejected(self.conn, "alo", "mình đói rồi")
        self.assertEqual(self.engine.handle("alo").text, "mình vui lắm")
        self.assertEqual(self.engine.handle("haha").text, "mình đói rồi")

    def test_migration_005_v4_to_v5_backup_and_tables(self) -> None:
        """4: Migrating v4 -> v5 creates backup and reply_links/reply_rejected tables."""
        v4_path = self.tmp_path / "old_v4.db"
        v4_backup = self.tmp_path / "v4_backups"
        v4_conn = db.connect(v4_path)
        try:
            v4_conn.executescript(db.SCHEMA_PATH.read_text(encoding="utf-8"))
            for name in (
                "002_phrase_unique.sql",
                "003_phrase_rejected.sql",
                "004_rules_will.sql",
            ):
                v4_conn.executescript((db.MIGRATIONS_DIR / name).read_text(encoding="utf-8"))
            self.assertEqual(db.get_schema_version(v4_conn), 4)

            new_ver = db.init_schema(v4_conn, backup_dir=v4_backup)
            self.assertEqual(new_ver, db.get_latest_schema_version())
            self.assertEqual(len(list(v4_backup.glob("old_v4.db.bak-v4-*"))), 1)

            tables = {
                r[0]
                for r in v4_conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            self.assertIn("reply_links", tables)
            self.assertIn("reply_rejected", tables)
        finally:
            v4_conn.close()


if __name__ == "__main__":
    unittest.main()
