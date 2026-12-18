"""Unit tests for Slice 3a.4 (natural wording, leading fillers, 'con' pronoun, negation guard)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from mind import vitality
from storage import db


class TestSlice3a4(unittest.TestCase):
    """Tests for Slice 3a.4 requirements."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a4.db"
        self.backup_dir = self.tmp_path / "backups"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)
        self.engine = Engine(self.conn, backup_dir=self.backup_dir)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_strip_leading_question_fillers(self) -> None:
        """1: Leading fillers (vậy, thế, còn, ờ, à, ừ) are stripped before subject extraction."""
        self.engine.handle("con mèo là động vật")

        for q in (
            "vậy con mèo là gì",
            "thế con mèo là con gì?",
            "còn con mèo là gì?",
            "ờ, con mèo là sao",
            "à, vậy con mèo là gì?",
        ):
            self.assertEqual(
                self.engine.handle(q).text,
                "Con mèo là động vật ạ.",
                f"Failed for question: {q!r}",
            )

        self.assertEqual(
            self.engine.handle("ừ, con biết con mèo không?").text,
            "Dạ biết, con mèo là động vật ạ.",
        )

    def test_natural_knowledge_reply_without_numbers(self) -> None:
        """2: Knowledge replies read naturally without (1), (2) depth numbers."""
        self.engine.handle("con mèo là động vật")
        self.engine.handle("động vật là sinh vật")

        self.assertEqual(
            self.engine.handle("con mèo là gì?").text,
            "Con mèo là động vật, mà động vật là sinh vật ạ.",
        )
        self.assertEqual(
            self.engine.handle("con biết con mèo không?").text,
            "Dạ biết, con mèo là động vật, mà động vật là sinh vật ạ.",
        )
        instances_reply = self.engine.handle("có gì là sinh vật?").text
        self.assertNotIn("(1)", instances_reply)
        self.assertNotIn("(2)", instances_reply)

    def test_sai_after_unknown_replies_da_con_nho_roi(self) -> None:
        """3: /sai right after unknown fallback replies 'Dạ, con nhớ rồi.'"""
        r1 = self.engine.handle("chào con")
        self.assertEqual(r1.text, "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>")

        r2 = self.engine.handle("/sai dạ chào ba")
        self.assertEqual(r2.text, "Dạ, con nhớ rồi.")

        self.assertEqual(self.engine.handle("chào con").text, "dạ chào ba")
        r3 = self.engine.handle("/sai con chào ba ạ")
        self.assertEqual(r3.text, "Đã sửa! Con sẽ không nói câu kia nữa.")

    def test_pet_always_uses_con_never_minh(self) -> None:
        """4: Every pet response uses 'con' and never 'mình'."""
        replies = [
            self.engine.handle("con gì là rồng?").text,
            self.engine.handle("có gì là rồng?").text,
            self.engine.handle("/quen rồng").text,
            self.engine.handle("/luat").text,
            self.engine.handle("/sai câu mới").text,
            self.engine.handle("/dung").text,
            self.engine.handle("/bao đi chơi").text,
        ]

        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm")
        self.engine.handle("/tinhhuong tối muộn")
        # keep 5 -> refuse; break 2 -> negotiate; break 2 -> obey
        for _ in range(5):
            replies.append(self.engine.handle("/bao chơi game").text)
            replies.append(self.engine.handle("/giu").text)
        replies.append(self.engine.handle("/bao chơi game").text)  # refuse
        for _ in range(2):
            replies.append(self.engine.handle("/chieu").text)
            replies.append(self.engine.handle("/bao chơi game").text)
        for _ in range(2):
            replies.append(self.engine.handle("/chieu").text)
            replies.append(self.engine.handle("/bao chơi game").text)

        self.engine.handle("chào con")
        replies.append(self.engine.handle("/sai dạ chào ba").text)
        self.engine.handle("chào con")
        replies.append(self.engine.handle("/dung").text)

        for text in replies:
            self.assertNotIn("mình", text.lower(), f"Found 'mình' in reply: {text!r}")

    def test_fuzzy_match_blocks_negation_mismatch(self) -> None:
        """5: Fuzzy matching rejects pairs differing in negation words (không, chưa, chẳng)."""
        allowed_unknown = {
            "Con chưa biết trả lời câu này, dạy con bằng /sai <câu>",
            *(msg for msgs in vitality.POSITIVE_REPLIES.values() for msg in msgs),
        }

        self.engine.handle("con không đói")
        self.engine.handle("/sai vậy con chơi tiếp nha")
        r_mismatch_0 = self.engine.handle("con đói")
        self.assertEqual(r_mismatch_0.kind, "chat_unknown")
        self.assertIn(r_mismatch_0.text, allowed_unknown)

        self.engine.handle("con ăn cơm rồi")
        self.engine.handle("/sai giỏi quá")
        r_mismatch_1 = self.engine.handle("con chưa ăn cơm rồi")
        self.assertEqual(r_mismatch_1.kind, "chat_unknown")
        self.assertIn(r_mismatch_1.text, allowed_unknown)

        self.engine.handle("con thích cá")
        self.engine.handle("/sai ngon lắm")
        r_mismatch_2 = self.engine.handle("con chẳng thích cá")
        self.assertEqual(r_mismatch_2.kind, "chat_unknown")
        self.assertIn(r_mismatch_2.text, allowed_unknown)

        # Same negation still matches fuzzily
        self.engine.handle("hôm nay con không đói")
        self.engine.handle("/sai tốt rồi")
        self.assertEqual(self.engine.handle("hôm nay con ko đói lắm").text, "tốt rồi")


if __name__ == "__main__":
    unittest.main()
