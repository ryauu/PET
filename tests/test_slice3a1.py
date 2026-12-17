"""Unit tests for Slice 3a.1 backfill on top of current codebase."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import text_norm
from core.engine import Engine
from mind import rules
from storage import db


class TestSlice3a1(unittest.TestCase):
    """Tests for Slice 3a.1 requirements (filler stripping, re-teach preservation, ask_why)."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a1.db"
        self.backup_dir = self.tmp_path / "backups"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)
        self.engine = Engine(self.conn, backup_dir=self.backup_dir)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_bao_strips_trailing_fillers_for_match_and_reply(self) -> None:
        """1: /bao strips trailing fillers (đi, thôi, nha, nhé, nào, ạ) on Y and B without emptying."""
        self.assertEqual(text_norm.strip_trailing_fillers("đi"), "đi")
        self.assertEqual(text_norm.strip_trailing_fillers("thôi đi"), "thôi")

        self.engine.handle("nếu tối muộn thì đi ngủ đi")
        self.engine.handle("/tinhhuong tối muộn")

        obey_reply = self.engine.handle("/bao đi ngủ nhé")
        self.assertEqual(obey_reply.text, "Vâng, mình sẽ đi ngủ.")
        self.assertIsNone(self.engine.last_command_context)

        conflict_reply = self.engine.handle("/bao chơi game thôi nào ạ")
        self.assertIn("Sao lại chơi game?", conflict_reply.text)
        self.assertNotIn("thôi", conflict_reply.text)
        self.assertNotIn("nào", conflict_reply.text)
        self.assertNotIn("chơi game thôi", conflict_reply.text)

    def test_reteach_preserves_old_severity_and_reason_when_omitted(self) -> None:
        """2: Re-teaching a rule keeps old severity if [mức] omitted and old reason if 'vì' omitted."""
        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm [nặng]")
        r1 = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(r1["severity"], 1.5)
        self.assertEqual(r1["because_text"], "mai đi làm")

        # Omit both [mức] and 'vì'
        self.engine.handle("nếu tối muộn thì đi ngủ")
        r2 = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(r2["severity"], 1.5)
        self.assertEqual(r2["because_text"], "mai đi làm")

        # Provide 'vì', omit [mức] -> update reason, keep severity 1.5
        self.engine.handle("nếu tối muộn thì đi ngủ vì cần nghỉ ngơi")
        r3 = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(r3["severity"], 1.5)
        self.assertEqual(r3["because_text"], "cần nghỉ ngơi")

        # Provide [nhẹ], omit 'vì' -> update severity 0.5, keep reason
        self.engine.handle("nếu tối muộn thì đi ngủ [nhẹ]")
        r4 = rules.find_strongest_rule(self.conn, "tối muộn")
        self.assertEqual(r4["severity"], 0.5)
        self.assertEqual(r4["because_text"], "cần nghỉ ngơi")

    def test_ask_why_exact_template_with_and_without_reason(self) -> None:
        """3: ask_why uses exact template with or without (vì C)."""
        self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm")
        self.engine.handle("/tinhhuong tối muộn")
        reply_with_c = self.engine.handle("/bao chơi game đi")
        self.assertEqual(
            reply_with_c.text,
            "Sao lại chơi game? Đang tối muộn mà, bạn dặn đi ngủ (vì mai đi làm). Có chuyện gì à?",
        )

        self.engine.handle("nếu trời mưa thì ở nhà")
        self.engine.handle("/tinhhuong trời mưa")
        reply_no_c = self.engine.handle("/bao đi chơi nhé")
        self.assertEqual(
            reply_no_c.text,
            "Sao lại đi chơi? Đang trời mưa mà, bạn dặn ở nhà. Có chuyện gì à?",
        )


if __name__ == "__main__":
    unittest.main()
