"""Unit tests for Slice 3a.7 (asking meaning of unknown words with 10-minute cooldown)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import language
from storage import db


class _FakeClock:
    """Deterministic monotonic clock for cooldown tests."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice3a7(unittest.TestCase):
    """Tests for unknown-word probing, IGNORED_WORDS, and 10-minute cooldown."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a7.db"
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

    def test_unknown_word_triggers_ask_word_and_asks_one_at_a_time(self) -> None:
        """Unknown non-ignored word returns kind='ask_word', data=<word>, asking 1 word per turn."""
        r1 = self.engine.handle("mày ngu quá")
        self.assertEqual(r1.kind, "ask_word")
        self.assertEqual(r1.data, "ngu")
        self.assertEqual(r1.text, "Ngu là gì ạ?")

        # Next turn with two separated unknown words picks only the first unasked one
        r2 = self.engine.handle("mèo và lười")
        self.assertEqual(r2.kind, "ask_word")
        self.assertEqual(r2.data, "mèo")
        self.assertEqual(r2.text, "Mèo là gì ạ?")

    def test_ignored_fillers_and_pronouns_fall_back_to_chat_unknown(self) -> None:
        """Fillers and pronouns in IGNORED_WORDS are never asked; fallback is chat_unknown."""
        for sentence in (
            "ừ dạ vâng ơi nhé thế vậy à",
            "mày tao tôi bạn con ba mẹ",
        ):
            reply = self.engine.handle(sentence)
            self.assertEqual(reply.kind, "chat_unknown", f"Unexpected ask for {sentence!r}")
            self.assertIsNone(reply.data)
            self.assertEqual(
                reply.text,
                "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>",
            )

    def test_words_in_concepts_or_learned_sentences_are_not_asked(self) -> None:
        """Words already in concepts or learned reply/phrase keys are considered known."""
        self.engine.handle("mèo là động vật")
        self.engine.handle("dạy nói: con thích ngủ")
        self.engine.handle("chào bạn hiền")
        self.engine.handle("/sai dạ con chào")

        self.assertIsNone(language.find_unknown_word(self.conn, "mèo hiền thích ngủ"))

        r = self.engine.handle("mèo hiền")
        self.assertEqual(r.kind, "chat_unknown")

    def test_cooldown_prevents_reasking_within_10_minutes(self) -> None:
        """An asked-but-untaught word is not re-asked within 600s, and is asked again after 600s."""
        r1 = self.engine.handle("mày ngu quá")
        self.assertEqual(r1.kind, "ask_word")
        self.assertEqual(r1.data, "ngu")

        # Within 10 minutes -> skipped -> chat_unknown
        self.clock.advance(599.0)
        r2 = self.engine.handle("mày ngu quá")
        self.assertEqual(r2.kind, "chat_unknown")
        self.assertIsNone(r2.data)

        # Past 10 minutes -> allowed to ask again if still untaught
        self.clock.advance(2.0)
        r3 = self.engine.handle("mày ngu quá")
        self.assertEqual(r3.kind, "ask_word")
        self.assertEqual(r3.data, "ngu")

    def test_teaching_asked_word_makes_it_known_permanently(self) -> None:
        """After teaching 'ngu là kém thông minh', 'ngu là gì?' answers and 'ngu' is never asked again."""
        r1 = self.engine.handle("mày ngu quá")
        self.assertEqual(r1.kind, "ask_word")
        self.assertEqual(r1.data, "ngu")

        teach_reply = self.engine.handle("ngu là kém thông minh")
        self.assertEqual(teach_reply.kind, "info")

        ask_reply = self.engine.handle("ngu là gì?")
        self.assertEqual(ask_reply.text, "Ngu là kém thông minh ạ.")

        # Even after 10+ minutes, 'ngu' is now a known concept so it won't be asked again
        self.clock.advance(700.0)
        r_after = self.engine.handle("mày ngu quá")
        self.assertEqual(r_after.kind, "chat_unknown")


if __name__ == "__main__":
    unittest.main()
