"""Unit tests for Slice 3a.3 (no random fallback, fuzzy input matching, know questions)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import language, vitality
from storage import db, queries


class TestSlice3a3(unittest.TestCase):
    """Tests for Slice 3a.3 requirements."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a3.db"
        self.backup_dir = self.tmp_path / "backups"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)
        self.engine = Engine(self.conn, backup_dir=self.backup_dir)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_unlinked_chat_does_not_reply_randomly_and_allows_sai(self) -> None:
        """1: Unlinked chat replies unknown prompt instead of random phrase and allows /sai."""
        self.engine.handle("dạy nói: mình đói rồi")

        r1 = self.engine.handle("chào con")
        self.assertEqual(r1.text, "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>")

        sai_reply = self.engine.handle("/sai dạ chào ba")
        self.assertEqual(sai_reply.text, "Dạ, con nhớ rồi.")

        self.assertEqual(self.engine.handle("chào con").text, "dạ chào ba")
        haha_reply = self.engine.handle("haha")
        self.assertEqual(haha_reply.kind, "chat_unknown")
        self.assertIn(
            haha_reply.text,
            {
                "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>",
                *(msg for msgs in vitality.POSITIVE_REPLIES.values() for msg in msgs),
            },
        )

    def test_input_key_normalizes_negations_and_trailing_fillers(self) -> None:
        """2: Input key maps ko/k/hong/hông -> 'khong' and strips trailing fillers."""
        self.engine.handle("con ăn cơm không")
        self.engine.handle("/sai dạ con ăn rồi")

        for variant in (
            "con ăn cơm ko?",
            "con ăn cơm k ạ?",
            "con ăn cơm hong nhé",
            "con ăn cơm hông nha",
        ):
            self.assertEqual(
                self.engine.handle(variant).text,
                "dạ con ăn rồi",
                f"Failed for variant: {variant!r}",
            )

        # Accented 'hồng' must stay 'hong', not 'khong'
        self.assertEqual(language.make_input_key("bông hồng"), "bong hong")

    def test_fuzzy_word_overlap_match_requires_ge_06_and_min_2_words(self) -> None:
        """3: Fuzzy word-overlap match requires >= 0.6 Jaccard and >= 2 words."""
        self.engine.handle("chào con")
        self.engine.handle("/sai dạ chào ba")

        self.engine.handle("hôm nay con khỏe không")
        self.engine.handle("/sai dạ con khỏe")

        # 2/3 = 0.667 >= 0.6
        self.assertEqual(self.engine.handle("chào con yêu").text, "dạ chào ba")
        # 5/6 = 0.833 >= 0.6
        self.assertEqual(self.engine.handle("hôm nay con có khỏe không").text, "dạ con khỏe")

        allowed_unknown = {
            "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>",
            *(msg for msgs in vitality.POSITIVE_REPLIES.values() for msg in msgs),
        }
        # 1 word (< 2 words) -> fallback
        short_reply = self.engine.handle("chào")
        self.assertEqual(short_reply.kind, "chat_unknown")
        self.assertIn(short_reply.text, allowed_unknown)
        # Low overlap (2/5 = 0.4 < 0.6) -> fallback (uses already-known word 'khỏe')
        low_reply = self.engine.handle("con khỏe")
        self.assertEqual(low_reply.kind, "chat_unknown")
        self.assertIn(low_reply.text, allowed_unknown)

    def test_know_questions_and_extended_ask_meaning_variants(self) -> None:
        """4: 'con biết A không/ko', 'A là gì vậy/thế', 'A là sao' never teach and answer properly."""
        for q in (
            "con biết mèo không",
            "con biết mèo ko?",
            "mèo là gì vậy",
            "mèo là gì thế?",
            "mèo là sao",
        ):
            self.assertEqual(
                self.engine.handle(q).text,
                "Con chưa biết mèo, dạy con đi",
                f"Failed unknown question: {q!r}",
            )
        self.assertEqual(queries.count_concepts(self.conn), 0)

        self.engine.handle("mèo là động vật")

        for q in (
            "con biết mèo không",
            "con biết mèo ko?",
            "chào, con biết mèo hông ạ?",
        ):
            self.assertEqual(
                self.engine.handle(q).text,
                "Dạ biết, mèo là động vật ạ.",
                f"Failed know question: {q!r}",
            )

        for q in (
            "mèo là gì vậy",
            "mèo là gì thế?",
            "mèo là sao",
        ):
            self.assertEqual(
                self.engine.handle(q).text,
                "Mèo là động vật ạ.",
                f"Failed extended ask_meaning: {q!r}",
            )


if __name__ == "__main__":
    unittest.main()
