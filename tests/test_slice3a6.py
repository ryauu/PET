"""Unit tests for Slice 3a.6 (rule reply kinds, debug flag, config, and error log)."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from core.engine import Engine
from storage import db
from ui import chat_window


class TestSlice3a6(unittest.TestCase):
    """Tests for Slice 3a.6 improvements."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_slice3a6.db"
        self.backup_dir = self.tmp_path / "backups"
        self.conn = db.connect(self.db_path)
        db.init_schema(self.conn, backup_dir=self.backup_dir)

    def tearDown(self) -> None:
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None
        self.tmpdir.cleanup()

    def _setup_rule(self, engine: Engine) -> None:
        engine.handle("nếu tối muộn thì đi ngủ vì mai đi làm")
        engine.handle("/tinhhuong tối muộn")

    def test_rule_reply_kinds_are_info(self) -> None:
        """/giu, /chieu, and matching /bao all return Reply.kind == 'info'."""
        engine = Engine(self.conn, backup_dir=self.backup_dir)
        self._setup_rule(engine)

        r_match = engine.handle("/bao đi ngủ")
        self.assertEqual(r_match.kind, "info")

        self.assertEqual(engine.handle("/bao chơi game").kind, "rule_reaction")
        r_keep = engine.handle("/giu")
        self.assertEqual(r_keep.kind, "info")

        self.assertEqual(engine.handle("/bao chơi game").kind, "rule_reaction")
        r_break = engine.handle("/chieu")
        self.assertEqual(r_break.kind, "info")

    def test_debug_flag_default_and_on(self) -> None:
        """Engine defaults to debug=True and includes numeric stats for /giu and /chieu."""
        engine = Engine(self.conn, backup_dir=self.backup_dir)
        self.assertTrue(engine.debug)
        self._setup_rule(engine)

        self.assertEqual(engine.handle("/bao chơi game").kind, "rule_reaction")
        r_keep = engine.handle("/giu")
        self.assertEqual(r_keep.kind, "info")
        self.assertIn("giữ=", r_keep.text)
        self.assertIn("độ mạnh=", r_keep.text)

        self.assertEqual(engine.handle("/bao chơi game").kind, "rule_reaction")
        r_break = engine.handle("/chieu")
        self.assertEqual(r_break.kind, "info")
        self.assertIn("phạt=", r_break.text)
        self.assertIn("độ mạnh=", r_break.text)

    def test_debug_flag_off_natural_replies_without_stats(self) -> None:
        """With debug=False, /giu and /chieu reply naturally without digits or stat dumps."""
        engine = Engine(self.conn, backup_dir=self.backup_dir, debug=False)
        self._setup_rule(engine)

        self.assertEqual(engine.handle("/bao chơi game").kind, "rule_reaction")
        r_keep = engine.handle("/giu")
        self.assertEqual(r_keep.kind, "info")
        self.assertIn("con", r_keep.text.lower())
        self.assertNotIn("mình", r_keep.text.lower())
        self.assertIsNone(re.search(r"\d", r_keep.text))
        self.assertNotIn("giữ=", r_keep.text)
        self.assertNotIn("độ mạnh=", r_keep.text)

        self.assertEqual(engine.handle("/bao chơi game").kind, "rule_reaction")
        r_break = engine.handle("/chieu")
        self.assertEqual(r_break.kind, "info")
        self.assertIn("con", r_break.text.lower())
        self.assertNotIn("mình", r_break.text.lower())
        self.assertIsNone(re.search(r"\d", r_break.text))
        self.assertNotIn("phạt=", r_break.text)
        self.assertNotIn("độ mạnh=", r_break.text)

        row = self.conn.execute(
            "SELECT times_kept, times_broken_by_user FROM learned_rules LIMIT 1"
        ).fetchone()
        self.assertEqual(row["times_kept"], 1)
        self.assertEqual(row["times_broken_by_user"], 1)

    def test_config_debug_flag_loading(self) -> None:
        """Project config.json defaults debug=True, and custom configs override cleanly."""
        self.assertTrue(db.get_debug_flag())

        cfg_false = self.tmp_path / "cfg_false.json"
        cfg_false.write_text(json.dumps({"db_path": "x.db", "debug": False}), encoding="utf-8")
        self.assertFalse(db.get_debug_flag(cfg_false))

        cfg_default = self.tmp_path / "cfg_default.json"
        cfg_default.write_text(json.dumps({"db_path": "x.db"}), encoding="utf-8")
        self.assertTrue(db.get_debug_flag(cfg_default))

    def test_error_log_writer_gitignore_and_no_sql_in_ui(self) -> None:
        """Error logger writes tracebacks, .gitignore ignores error.log, and UI stays SQL-free."""
        log_path = self.tmp_path / "nested" / "error.log"
        chat_window.log_error_traceback("Traceback (most recent call last):\nValueError: test\n", log_path)
        self.assertTrue(log_path.exists())
        content = log_path.read_text(encoding="utf-8")
        self.assertIn("ValueError: test", content)

        gitignore_path = Path(db.PROJECT_DIR) / ".gitignore"
        gitignore_lines = [line.strip() for line in gitignore_path.read_text(encoding="utf-8").splitlines()]
        self.assertIn("storage/error.log", gitignore_lines)

        ui_source = Path(chat_window.__file__).read_text(encoding="utf-8")
        self.assertNotIn("sqlite3", ui_source)
        for sql_kw in ("SELECT ", "INSERT ", "UPDATE ", "DELETE "):
            self.assertNotIn(sql_kw, ui_source.upper())


if __name__ == "__main__":
    unittest.main()
