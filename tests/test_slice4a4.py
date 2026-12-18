"""Unit tests for Slice 4a.4: RAM-only last utterance classification label in DebugPanel."""

from __future__ import annotations

import datetime
import tempfile
import unittest
from pathlib import Path

from core import clock as clock_mod
from core.engine import Engine
from storage import db, queries

_TZ_VN = datetime.timezone(datetime.timedelta(hours=7))


class TestSlice4a4(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db_path = self.tmp_path / "test_4a4.db"
        self.wall = clock_mod.AdjustableClock(
            base_clock=lambda: datetime.datetime(2026, 8, 3, 10, 0, tzinfo=_TZ_VN).timestamp(),
            allow_warp=True,
        )
        self.conn = db.connect(self.db_path)
        db.init_schema(
            self.conn,
            backup_dir=self.tmp_path / "bak",
            wall_clock=self.wall,
            local_tz=_TZ_VN,
        )
        self.engine = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN, debug=True)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_1_four_praise_cases_and_insult_labels_are_distinguished(self) -> None:
        """Distinguish all 4 praise outcomes (unlearned, clear, ambiguous, mixed) plus insult & neutral."""
        # Initial state before any input
        self.assertEqual(self.engine.last_classification_label, "chưa có")
        self.assertIn("| Câu cuối: chưa có", self.engine.format_debug_status())

        # Case 1: no positive concepts learned yet -> chưa học từ khen (and khen=0)
        self.engine.handle("mày giỏi")
        self.assertEqual(self.engine.last_classification_label, "chat | chưa học từ khen")
        self.assertIn("khen=0", self.engine.handle("/nhatky").text)
        # /nhatky must NOT overwrite last_classification_label
        self.assertEqual(self.engine.last_classification_label, "chat | chưa học từ khen")

        # Teach praise word
        self.engine.handle("/khen giỏi")
        self.assertEqual(self.engine.last_classification_label, "teach_praise (/khen)")

        # Case 2: clear praise -> khen rõ (and khen=1)
        self.engine.handle("mày giỏi")
        self.assertEqual(self.engine.last_classification_label, "chat | khen rõ")
        self.assertIn("khen=1", self.engine.handle("/nhatky").text)

        # Case 3: ambiguous praise with nhấn particle -> khen mơ hồ (trợ từ nhấn), khen stays 1
        self.engine.handle("mày giỏi quá")
        self.assertEqual(self.engine.last_classification_label, "chat | khen mơ hồ (trợ từ nhấn)")
        self.assertIn("khen=1", self.engine.handle("/nhatky").text)

        # Case 4: mixed insult + praise -> khen bị vô hiệu, chửi 0.6x
        self.engine.handle("/chui ngu")
        self.engine.handle("mày giỏi nhưng ngu")
        self.assertEqual(
            self.engine.last_classification_label,
            "chat | hỗn hợp chửi+khen (khen bị vô hiệu, chửi 0.6x)",
        )

        # Pure insult & neutral with positive word known
        self.engine.handle("đồ ngu")
        self.assertEqual(self.engine.last_classification_label, "chat | chửi (1.0x)")

        self.engine.handle("hôm nay trời đẹp")
        self.assertEqual(self.engine.last_classification_label, "chat | trung tính")

    def test_2_debug_false_hides_label_and_transparent_commands_preserve_it(self) -> None:
        """debug=False keeps format_debug_status() == ''; /tinhcach & /nhatky preserve label with 0 DB writes."""
        self.engine.handle("/khen ngoan")
        self.engine.handle("mày ngoan")
        self.assertEqual(self.engine.last_classification_label, "chat | khen rõ")

        changes_before = self.conn.total_changes
        self.engine.handle("/tinhcach")
        self.engine.handle("/nhatky")
        self.assertEqual(self.conn.total_changes, changes_before)
        self.assertEqual(self.engine.last_classification_label, "chat | khen rõ")

        eng_off = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN, debug=False)
        eng_off.handle("mày ngoan")
        self.assertEqual(eng_off.format_debug_status(), "")

    def test_3_ram_only_zero_chat_text_leaked_and_resets_on_reopen(self) -> None:
        """Label stores no raw user text and resets to 'chưa có' across reopen."""
        secret_msg = "secretword_khongduocluu"
        self.engine.handle("/khen giỏi")
        self.engine.handle(f"mày giỏi {secret_msg}")
        self.assertNotIn(secret_msg, self.engine.last_classification_label)
        self.assertNotIn(secret_msg, self.engine.format_debug_status())

        changes_before = self.conn.total_changes
        _ = self.engine.format_debug_status()
        self.assertEqual(self.conn.total_changes, changes_before)

        reopened = Engine(self.conn, wall_clock=self.wall, local_tz=_TZ_VN, debug=True)
        self.assertEqual(reopened.last_classification_label, "chưa có")


if __name__ == "__main__":
    unittest.main()
