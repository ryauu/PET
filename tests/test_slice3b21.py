"""Unit regression tests for Slice 3b.2.1 (ambiguous praise, compound words, and sulking)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import vitality
from storage import db, queries


class _FakeClock:
    """Deterministic fake clock for monotonic TTL and wall-clock timestamps."""

    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSlice3b21(unittest.TestCase):
    """Regression tests for the 3 bugs fixed in Slice 3b.2.1 (no schema change)."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3b21.db"
        self.backup_dir = self.tmp_path / "backups"
        self.mono_clock = _FakeClock(initial=100.0)
        self.wall_clock = _FakeClock(initial=1_700_000_000.0)
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir, wall_clock=self.wall_clock)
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

    def _set_stress(self, level: float) -> None:
        queries.update_stress(self.conn, level=level, updated_ts=self.wall_clock())

    def test_ambiguous_praise_is_neutral_and_does_not_reduce_stress(self) -> None:
        """Bug 1: praise + ambiguous particle (quá/thật/ghê/thế) is neutral; clear insults still hurt."""
        self.engine.handle("giỏi là khen")
        self.engine.handle("ngu là xúc phạm")

        for sarcastic in ("mày giỏi quá", "mày giỏi thật", "mày giỏi ghê", "mày giỏi thế", "con giỏi quá"):
            self._set_stress(60.0)
            r = self.engine.handle(sarcastic)
            self.assertAlmostEqual(self.engine.get_stress(), 60.0, places=4, msg=sarcastic)
            self.assertNotIn(r.text, vitality.HAPPY_REPLIES, msg=sarcastic)

        # Clear praise still reduces stress and returns happy reply
        self._set_stress(60.0)
        r_happy = self.engine.handle("con giỏi lắm")
        self.assertIn(r_happy.text, vitality.HAPPY_REPLIES)
        self.assertLess(self.engine.get_stress(), 60.0)

        # Clear insults with thật/thế still raise stress
        self._set_stress(0.0)
        self.engine.handle("mày ngu thật")
        s1 = self.engine.get_stress()
        self.assertGreater(s1, 0.0)
        self.engine.handle("mày ngu thế")
        self.assertGreater(self.engine.get_stress(), s1)

    def test_unknown_compound_word_asks_whole_compound_not_syllable(self) -> None:
        """Bug 2: 'không con thông minh mà' asks 'thông minh', never isolated syllable 'thông'."""
        r1 = self.engine.handle("không con thông minh mà")
        self.assertEqual(r1.kind, "ask_word")
        self.assertEqual(r1.data, "thông minh")
        self.assertEqual(r1.text, "Thông minh là gì ạ?")

        # Teaching the compound makes both words known so it won't be asked again
        self.engine.handle("thông minh là giỏi suy nghĩ")
        r2 = self.engine.handle("không con thông minh mà")
        self.assertEqual(r2.kind, "chat_unknown")

        # Runs of >=3 unknown words are skipped instead of asking fragments
        r3 = self.engine.handle("hôm nay trời đẹp")
        self.assertEqual(r3.kind, "chat_unknown")

    def test_sulking_doi_does_not_ask_word_and_replies_sulking(self) -> None:
        """Bug 3 (doi >= 80): refuses to ask unknown words and replies from SULK_IDLE_REPLIES."""
        self.engine.handle("giỏi là khen")
        self._set_stress(85.0)
        self.assertEqual(self.engine.get_stress_tier(), "doi")

        r = self.engine.handle("không con thông minh mà")
        self.assertEqual(r.kind, "chat_reply")
        self.assertIn(r.text, vitality.SULK_IDLE_REPLIES)
        self.assertEqual(self.engine.asked_words, {})

        # Clear praise still reduces stress when sulking
        r_happy = self.engine.handle("con giỏi lắm")
        self.assertIn(r_happy.text, vitality.HAPPY_REPLIES)
        self.assertLess(self.engine.get_stress(), 85.0)

    def test_hurt_tui_blocks_ask_word_without_complaining(self) -> None:
        """Bug 3 (tui 50..79): blocks ask_word without returning complaint/sulk replies."""
        self._set_stress(60.0)
        self.assertEqual(self.engine.get_stress_tier(), "tui")

        r = self.engine.handle("không con thông minh mà")
        self.assertEqual(r.kind, "chat_unknown")
        self.assertIsNone(r.data)
        self.assertEqual(self.engine.asked_words, {})

    def test_stress_base_increase_is_15_and_schema_stays_v7(self) -> None:
        """STRESS_BASE_INCREASE is 15.0 and Slice 3b.2.1 introduces no schema migration."""
        self.assertAlmostEqual(vitality.STRESS_BASE_INCREASE, 15.0, places=4)
        self.assertEqual(db.get_schema_version(self.conn), 7)

        with self.conn:
            self.conn.execute("UPDATE pet_traits SET sensitivity = 80.0 WHERE id = 1")
        self.engine.handle("ngu là xúc phạm")
        self.engine.handle("mày ngu thế")
        # 15.0 * (80.0 / 50.0) = 24.0
        self.assertAlmostEqual(self.engine.get_stress(), 24.0, places=4)


if __name__ == "__main__":
    unittest.main()
