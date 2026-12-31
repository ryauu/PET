"""Unit tests for Slice 5a.1: packaging readiness (paths, guards, mutex, logs, frozen debug lock, stdio=None)."""

from __future__ import annotations

import ast
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main as app_main
from core import app_paths, clock as clock_mod, single_instance
from core.engine import Engine
from storage import db
from ui import character_painter as cp
from ui import climb_motion as cm
from ui import pet_canvas
from ui.chat_window import ChatWindow
from ui.debug_panel import DebugPreviewController
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


class TestSlice5a1(unittest.TestCase):
    def test_1_app_paths_dev_and_frozen_resolution(self) -> None:
        """is_frozen separates read-only _MEIPASS bundle dir from writable %APPDATA%\\Pebble data dir."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meipass = tmp_path / "bundle_meipass"
            appdata = tmp_path / "appdata_roaming"
            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", str(meipass), create=True),
                mock.patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False),
            ):
                self.assertTrue(app_paths.is_frozen())
                self.assertEqual(app_paths.get_bundle_dir(), meipass)
                self.assertEqual(app_paths.get_schema_path(), meipass / "storage" / "schema.sql")
                self.assertEqual(app_paths.get_migrations_dir(), meipass / "storage" / "migrations")
                expected_data = appdata / "Pebble"
                self.assertEqual(app_paths.get_data_dir(), expected_data)
                self.assertEqual(app_paths.get_config_path(), expected_data / "config.json")
                self.assertEqual(app_paths.get_default_db_path(), expected_data / "mind.db")
                self.assertEqual(app_paths.get_backups_dir(), expected_data / "backups")
                self.assertEqual(app_paths.get_characters_dir(), expected_data / "characters")
                self.assertEqual(app_paths.get_logs_dir(), expected_data / "logs")
                self.assertEqual(app_paths.get_log_file_path(), expected_data / "logs" / "pebble.log")

        # Non-frozen fallback matches repo layout
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertFalse(app_paths.is_frozen())
            self.assertEqual(app_paths.get_bundle_dir(), PROJECT_DIR)
            self.assertEqual(app_paths.get_data_dir(), PROJECT_DIR)
            self.assertEqual(app_paths.get_default_db_path(), PROJECT_DIR / "storage" / "mind.db")

    def test_2_load_config_frozen_defaults_and_missing_keys(self) -> None:
        """Frozen mode returns safe defaults when config.json is absent or missing new keys."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            meipass = tmp_path / "meipass"
            appdata = tmp_path / "appdata"
            with (
                mock.patch.object(sys, "frozen", True, create=True),
                mock.patch.object(sys, "_MEIPASS", str(meipass), create=True),
                mock.patch.dict(os.environ, {"APPDATA": str(appdata)}, clear=False),
            ):
                # Absent user config.json -> safe defaults (debug False)
                cfg = db.load_config()
                self.assertIs(cfg["debug"], False)
                self.assertIs(cfg["allow_window_climb"], True)
                self.assertIs(cfg["playful_climb"], True)
                self.assertIs(cfg["drop_fall"], True)
                self.assertEqual(cfg["character_pack"], "pebble")
                self.assertFalse(db.get_debug_flag())

                # Partial config.json -> preserves user value, fills missing keys
                user_cfg = appdata / "Pebble" / "config.json"
                user_cfg.parent.mkdir(parents=True, exist_ok=True)
                user_cfg.write_text(json.dumps({"drop_fall": False}), encoding="utf-8")
                merged = db.load_config()
                self.assertIs(merged["drop_fall"], False)
                self.assertIs(merged["allow_window_climb"], True)
                self.assertIs(merged["debug"], False)

    def test_3_schema_downgrade_guard_refuses_newer_db_without_write_or_backup(self) -> None:
        """init_schema raises SchemaDowngradeError without modifying or backing up a newer DB."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_file = tmp_path / "future.db"
            backup_dir = tmp_path / "backups"
            conn = db.connect(db_file)
            try:
                db.init_schema(conn, backup_dir=backup_dir)
                with conn:
                    conn.execute("UPDATE schema_meta SET version = 99")
                    conn.execute(
                        "INSERT INTO concepts (key, norm_key, display) VALUES ('meo', 'mèo', 'mèo')"
                    )
                changes_before = conn.total_changes
                with self.assertRaises(db.SchemaDowngradeError) as ctx:
                    db.init_schema(conn, backup_dir=backup_dir)
                self.assertEqual(ctx.exception.db_version, 99)
                self.assertEqual(ctx.exception.app_version, db.get_latest_schema_version())
                self.assertEqual(db.get_schema_version(conn), 99)
                self.assertEqual(conn.total_changes, changes_before)
                self.assertEqual(list(backup_dir.glob("*")) if backup_dir.exists() else [], [])
            finally:
                conn.close()

    def test_4_verify_fts5_support_passes_and_raises_when_missing(self) -> None:
        """verify_fts5_support succeeds cleanly on SQLite with FTS5 and raises MissingFts5Error otherwise."""
        conn = db.connect(":memory:")
        try:
            self.assertTrue(db.verify_fts5_support(conn))
            leftover = conn.execute(
                "SELECT name FROM sqlite_temp_master WHERE name = '_pebble_fts5_probe'"
            ).fetchall()
            self.assertEqual(leftover, [])
        finally:
            conn.close()

        fake_conn = mock.MagicMock()
        fake_conn.execute.side_effect = sqlite3.OperationalError("no such module: fts5")
        with self.assertRaises(db.MissingFts5Error):
            db.verify_fts5_support(fake_conn)

    def test_5_resolve_debug_mode_frozen_locked_unless_pet_dev_and_dev_unchanged(self) -> None:
        """Frozen builds lock debug OFF regardless of --debug/config unless PET_DEV=1."""
        # Frozen without PET_DEV
        self.assertFalse(app_paths.resolve_debug_mode(True, True, frozen=True, environ={}))
        self.assertFalse(app_paths.resolve_debug_mode(None, True, frozen=True, environ={}))
        self.assertFalse(app_paths.resolve_debug_mode(True, False, frozen=True, environ={}))

        # Frozen with PET_DEV=1
        self.assertTrue(app_paths.resolve_debug_mode(None, False, frozen=True, environ={"PET_DEV": "1"}))
        self.assertTrue(app_paths.resolve_debug_mode(True, False, frozen=True, environ={"PET_DEV": "1"}))
        self.assertFalse(app_paths.resolve_debug_mode(False, True, frozen=True, environ={"PET_DEV": "1"}))

        # Dev mode (not frozen) preserves legacy behavior
        self.assertTrue(app_paths.resolve_debug_mode(None, True, frozen=False, environ={}))
        self.assertFalse(app_paths.resolve_debug_mode(None, False, frozen=False, environ={}))
        self.assertTrue(app_paths.resolve_debug_mode(True, False, frozen=False, environ={}))
        self.assertFalse(app_paths.resolve_debug_mode(False, True, frozen=False, environ={}))

    def test_6_user_mode_blocks_debug_ui_triggers_and_personality_commands(self) -> None:
        """With debug=False, Engine blocks /tinhcach commands and PetBodyWindow blocks debug triggers."""
        conn = db.connect(":memory:")
        try:
            db.init_schema(conn)
            engine = Engine(conn, debug=False)
            self.assertEqual(engine.format_debug_status(), "")

            r_show = engine.handle("/tinhcach")
            r_reset = engine.handle("/tinhcach reset")
            self.assertNotEqual(r_show.kind, "personality")
            self.assertNotEqual(r_reset.kind, "personality")
            self.assertNotIn("warmth", r_show.text.lower())
            self.assertNotIn("đặt lại", r_reset.text.lower())

            win = object.__new__(PetBodyWindow)
            win.engine = engine
            win._closed = False
            win._hidden = False
            win._allow_window_climb = True
            win._drop_fall = True
            win.preview = DebugPreviewController()
            win.debug_panel = None

            self.assertEqual(win.trigger_debug_climb(), "Chế độ debug đang tắt.")
            self.assertEqual(win.trigger_debug_slip(), "Chế độ debug đang tắt.")
            self.assertEqual(win.trigger_debug_drop(), "Chế độ debug đang tắt.")
            self.assertEqual(win.toggle_debug_floor(), "Chế độ debug đang tắt.")
            win._open_debug_panel()
            self.assertIsNone(win.debug_panel)

            # Verify menu guard in source & APP_VERSION label
            src = (PROJECT_DIR / "ui" / "pet_body.py").read_text(encoding="utf-8")
            self.assertIn('if self.engine.debug:\n            self.menu.add_command(label="Bảng debug"', src)
            self.assertIn('f"{app_paths.APP_NAME} v{app_paths.APP_VERSION}"', src)
        finally:
            conn.close()

    def test_7_single_instance_lock_same_vs_different_db_and_release(self) -> None:
        """SingleInstanceLock blocks duplicate locks on same canonical DB path and releases cleanly."""
        with tempfile.TemporaryDirectory() as tmp:
            db_a = Path(tmp) / "Sub" / "mind.db"
            db_a_variant = Path(str(db_a).replace("\\", "/").lower())
            db_b = Path(tmp) / "other.db"

            lock1 = single_instance.SingleInstanceLock(db_a)
            lock2 = single_instance.SingleInstanceLock(db_a_variant)
            lock3 = single_instance.SingleInstanceLock(db_b)
            try:
                self.assertTrue(lock1.acquire())
                self.assertFalse(lock2.acquire())
                self.assertTrue(lock3.acquire())
                lock1.release()
                self.assertTrue(lock2.acquire())
            finally:
                lock1.release()
                lock2.release()
                lock3.release()

        # Verify restore-dot claim in ALREADY_RUNNING_MESSAGE matches real code
        pos = pet_canvas.compute_restore_dot_position((0, 0, 1200, 800))
        self.assertGreater(pos[0], 1000)
        self.assertGreater(pos[1], 700)
        self.assertIn("chấm tròn", single_instance.ALREADY_RUNNING_MESSAGE)
        self.assertIn("góc dưới bên phải", single_instance.ALREADY_RUNNING_MESSAGE)

    def test_8_rotating_log_caps_size_and_rotates(self) -> None:
        """append_rotating_log rotates files cleanly and bounds backup count."""
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "logs" / "pebble.log"
            payload = "X" * 240
            for idx in range(10):
                app_paths.append_rotating_log(
                    f"entry-{idx}: {payload}",
                    log_path,
                    max_bytes=512,
                    backup_count=2,
                )
            files = sorted(p.name for p in log_path.parent.iterdir())
            self.assertIn("pebble.log", files)
            self.assertLessEqual(len(files), 3)
            self.assertTrue(any(name != "pebble.log" for name in files))

    def test_9_windowed_stdout_stderr_none_never_crashes(self) -> None:
        """With sys.stdout=None and sys.stderr=None, stdio helpers, dispatch error paths, and CLI parse stay safe."""
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "pebble.log"
            with (
                mock.patch.object(sys, "stdout", None),
                mock.patch.object(sys, "stderr", None),
            ):
                app_paths.safe_write_stdout("hello\n")
                app_paths.safe_write_stderr("oops\n")

                # PetBodyWindow._dispatch exception path
                body_stub = object.__new__(PetBodyWindow)
                body_stub._closed = False
                body_stub.error_log_path = log_path
                body_stub.preview = DebugPreviewController()
                body_stub._hide_teach_box = mock.MagicMock()  # type: ignore[method-assign]
                body_stub.engine = mock.MagicMock()
                body_stub.engine.handle.side_effect = RuntimeError("petboom")
                body_stub.engine.get_body_state.return_value = mock.MagicMock()
                body_stub.render = mock.MagicMock()  # type: ignore[method-assign]
                body_stub._dispatch("xin chào")

                # ChatWindow._dispatch exception path
                chat_stub = object.__new__(ChatWindow)
                chat_stub.error_log_path = log_path
                chat_stub._clear_context_actions = mock.MagicMock()  # type: ignore[method-assign]
                chat_stub._append_line = mock.MagicMock()  # type: ignore[method-assign]
                chat_stub._restore_focus = mock.MagicMock()  # type: ignore[method-assign]
                chat_stub.engine = mock.MagicMock()
                chat_stub.engine.handle.side_effect = RuntimeError("chatboom")
                chat_stub._dispatch("xin chào")

                # argparse --help / invalid flag under stdout=None, stderr=None
                with self.assertRaises(SystemExit) as ctx_help:
                    app_main._parse_args_safe(["--help"])
                self.assertEqual(ctx_help.exception.code, 0)

                with mock.patch.object(app_paths, "append_rotating_log") as log_mock:
                    res = app_main._parse_args_safe(["--unknown-flag-xyz"])
                    self.assertIsNone(res)
                    log_mock.assert_called_once()

            content = log_path.read_text(encoding="utf-8")
            self.assertIn("petboom", content)
            self.assertIn("chatboom", content)

    def test_10_dev_mode_regression_identical_to_before(self) -> None:
        """Running from source preserves debug default, DB path, characters path, and real-DB guard."""
        self.assertFalse(app_paths.is_frozen())
        self.assertTrue(db.get_debug_flag())
        self.assertEqual(db.get_db_path(), (PROJECT_DIR / "storage" / "mind.db").resolve())
        self.assertEqual(cp.get_characters_dir(), PROJECT_DIR / "characters")
        self.assertEqual(cm.DEFAULT_CONFIG_PATH, PROJECT_DIR / "config.json")
        self.assertTrue(clock_mod.is_real_db_path(None))
        self.assertFalse(clock_mod.is_real_db_path(":memory:"))

    def test_11_static_no_sql_and_64bit_ctypes_declarations(self) -> None:
        """core/app_paths.py and core/single_instance.py contain zero SQL and declare ctypes signatures."""
        for rel in ("core/app_paths.py", "core/single_instance.py"):
            src = (PROJECT_DIR / rel).read_text(encoding="utf-8")
            self.assertNotIn(".execute(", src, msg=rel)
            self.assertNotIn("SELECT ", src.upper(), msg=rel)
            for forbidden in ("GetWindowText", "GetWindowThreadProcessId", "SetWindowsHookEx", "BitBlt"):
                self.assertNotIn(forbidden, src, msg=f"{rel}:{forbidden}")

        si_src = (PROJECT_DIR / "core/single_instance.py").read_text(encoding="utf-8")
        tree = ast.parse(si_src)
        assigned_argtypes: set[str] = set()
        assigned_restype: set[str] = set()
        called_k32: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if (
                        isinstance(tgt, ast.Attribute)
                        and isinstance(tgt.value, ast.Attribute)
                        and isinstance(tgt.value.value, ast.Name)
                        and tgt.value.value.id == "kernel32"
                    ):
                        if tgt.attr == "argtypes":
                            assigned_argtypes.add(tgt.value.attr)
                        elif tgt.attr == "restype":
                            assigned_restype.add(tgt.value.attr)
            elif isinstance(node, ast.Call):
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "kernel32"
                ):
                    called_k32.add(func.attr)
        self.assertTrue(called_k32)
        for fn in called_k32:
            self.assertIn(fn, assigned_argtypes, f"kernel32.{fn} missing argtypes")
            self.assertIn(fn, assigned_restype, f"kernel32.{fn} missing restype")

    def test_12_app_version_and_main_downgrade_or_second_instance_exit_cleanly(self) -> None:
        """APP_NAME/APP_VERSION match spec; main() shows dialog and exits cleanly on lock or downgrade."""
        self.assertEqual(app_paths.APP_NAME, "Pebble")
        self.assertRegex(app_paths.APP_VERSION, r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")

        with tempfile.TemporaryDirectory() as tmp:
            db_file = Path(tmp) / "test_main.db"
            # Second instance blocked
            holder = single_instance.SingleInstanceLock(db_file)
            try:
                self.assertTrue(holder.acquire())
                with mock.patch.object(app_main, "_show_native_dialog") as dlg_mock:
                    app_main.main(["--db", str(db_file), "--ui", "chat"])
                    dlg_mock.assert_called_once()
                    self.assertIn("chấm tròn", dlg_mock.call_args.args[1])
            finally:
                holder.release()

            # Downgrade guard in main()
            conn = db.connect(db_file)
            try:
                db.init_schema(conn)
                with conn:
                    conn.execute("UPDATE schema_meta SET version = 99")
            finally:
                conn.close()

            with (
                mock.patch.object(app_main, "_show_native_dialog") as dlg_mock,
                mock.patch.object(app_paths, "append_rotating_log"),
            ):
                app_main.main(["--db", str(db_file), "--ui", "chat"])
                dlg_mock.assert_called_once()
                self.assertTrue(dlg_mock.call_args.kwargs.get("is_error"))
                self.assertIn("schema v99", dlg_mock.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
