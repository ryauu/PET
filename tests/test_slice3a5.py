"""Unit tests for Slice 3a.5 (Reply.kind and SQL-free UI module, no GUI window opened)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from storage import db


class TestSlice3a5(unittest.TestCase):
    """Tests for Reply.kind values used by the Tkinter ChatWindow."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a5.db"
        self.backup_dir = self.tmp_path / "backups"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)
        self.engine = Engine(self.conn, backup_dir=self.backup_dir)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def test_chat_unknown_and_chat_reply_kinds(self) -> None:
        """Unlinked chat returns 'chat_unknown'; linked chat returns 'chat_reply'; /sai & /dung return 'info'."""
        r_unknown = self.engine.handle("chào con")
        self.assertEqual(r_unknown.kind, "chat_unknown")

        r_teach = self.engine.handle("/sai dạ chào ba")
        self.assertEqual(r_teach.kind, "info")

        r_known = self.engine.handle("chào con")
        self.assertEqual(r_known.kind, "chat_reply")
        self.assertEqual(r_known.text, "dạ chào ba")

        r_dung = self.engine.handle("/dung")
        self.assertEqual(r_dung.kind, "info")

        self.engine.handle("chào con")
        r_fix = self.engine.handle("/sai con chào ba ạ")
        self.assertEqual(r_fix.kind, "info")

    def test_rule_reaction_and_obey_kinds(self) -> None:
        """Conflicting /bao returns 'rule_reaction'; matching B, /giu, /chieu, or no-rule /bao return 'info'."""
        self.assertEqual(self.engine.handle("/bao đi chơi").kind, "info")

        self.assertEqual(
            self.engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm").kind,
            "info",
        )
        self.assertEqual(self.engine.handle("/tinhhuong tối muộn").kind, "info")

        # Matching B obeys immediately -> 'info'
        self.assertEqual(self.engine.handle("/bao đi ngủ").kind, "info")

        # ask_why -> 'rule_reaction', /giu -> 'info'
        self.assertEqual(self.engine.handle("/bao chơi game").kind, "rule_reaction")
        self.assertEqual(self.engine.handle("/giu").kind, "info")

        # negotiate -> 'rule_reaction', /chieu -> 'info'
        self.assertEqual(self.engine.handle("/bao chơi game").kind, "rule_reaction")
        self.assertEqual(self.engine.handle("/chieu").kind, "info")

        # obey via will.evaluate -> still 'rule_reaction' so user can confirm/break
        self.assertEqual(self.engine.handle("/bao chơi game").kind, "rule_reaction")

    def test_other_commands_return_info_kind(self) -> None:
        """Knowledge, phrase teaching, rules list, backup, and exit all return 'info'."""
        for cmd in (
            "mèo là động vật",
            "mèo là gì?",
            "con biết mèo không?",
            "có gì là động vật?",
            "/quen mèo",
            "dạy nói: con chào ba",
            "/luat",
            "sao lưu",
            "thoát",
        ):
            reply = self.engine.handle(cmd)
            self.assertEqual(reply.kind, "info", f"Unexpected kind for {cmd!r}")

    def test_ui_module_imports_and_contains_no_sql(self) -> None:
        """ui.chat_window and main import cleanly without opening Tk and contain no SQL."""
        import main as app_main
        from ui import chat_window

        self.assertTrue(hasattr(chat_window, "ChatWindow"))
        self.assertTrue(hasattr(app_main, "main"))

        ui_source = Path(chat_window.__file__).read_text(encoding="utf-8")
        self.assertNotIn("sqlite3", ui_source)
        for sql_kw in ("SELECT ", "INSERT ", "UPDATE ", "DELETE "):
            self.assertNotIn(sql_kw, ui_source.upper())


if __name__ == "__main__":
    unittest.main()
