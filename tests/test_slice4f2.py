"""Unit and GUI tests for Slice 4f.2: Windows HKCU Run autostart (100% mocked winreg)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.engine import Engine
from sensors import startup_reg
from storage import db
from ui import settings_window as sw_mod
from ui import ui_config as cfg
from ui.pet_body import PetBodyWindow

PROJECT_DIR = Path(__file__).resolve().parent.parent


class _FakeKey:
    def __init__(self, reg: _FakeWinReg, path: str, access: int) -> None:
        self.reg = reg
        self.path = path
        self.access = access

    def __enter__(self) -> _FakeKey:
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        return None


class _FakeWinReg:
    HKEY_CURRENT_USER = 0x80000001
    KEY_READ = 0x20019
    KEY_SET_VALUE = 0x0002
    REG_SZ = 1
    REG_BINARY = 3

    def __init__(
        self,
        *,
        raise_oserror: bool = False,
        fail_delete_approved: bool = False,
    ) -> None:
        self.store: dict[str, dict[str, tuple[int, object]]] = {}
        self.calls: list[tuple[str, object]] = []
        self.raise_oserror = raise_oserror
        self.fail_delete_approved = fail_delete_approved

    def OpenKey(self, root: int, subkey: str, _reserved: int, access: int) -> _FakeKey:
        self.calls.append(("OpenKey", (root, subkey, access)))
        if self.raise_oserror:
            raise OSError("simulated registry error")
        if subkey not in self.store:
            raise FileNotFoundError(subkey)
        return _FakeKey(self, subkey, access)

    def CreateKeyEx(self, root: int, subkey: str, _reserved: int, access: int) -> _FakeKey:
        self.calls.append(("CreateKeyEx", (root, subkey, access)))
        if self.raise_oserror:
            raise OSError("simulated registry create error")
        self.store.setdefault(subkey, {})
        return _FakeKey(self, subkey, access)

    def QueryValueEx(self, key: _FakeKey, name: str) -> tuple[object, int]:
        self.calls.append(("QueryValueEx", (key.path, name)))
        if self.raise_oserror:
            raise OSError("simulated registry query error")
        bucket = self.store.get(key.path, {})
        if name not in bucket:
            raise FileNotFoundError(name)
        reg_type, val = bucket[name]
        return val, reg_type

    def SetValueEx(self, key: _FakeKey, name: str, _reserved: int, reg_type: int, value: object) -> None:
        self.calls.append(("SetValueEx", (key.path, name, reg_type, value)))
        if self.raise_oserror:
            raise OSError("simulated registry write error")
        self.store.setdefault(key.path, {})[name] = (reg_type, value)

    def DeleteValue(self, key: _FakeKey, name: str) -> None:
        self.calls.append(("DeleteValue", (key.path, name)))
        if self.raise_oserror:
            raise OSError("simulated registry delete error")
        if self.fail_delete_approved and key.path == startup_reg.APPROVED_RUN_KEY_PATH:
            raise OSError("simulated delete denied on StartupApproved")
        bucket = self.store.get(key.path, {})
        if name not in bucket:
            raise FileNotFoundError(name)
        del bucket[name]


class TestSlice4f2(unittest.TestCase):
    def test_1_build_startup_command_quotes_path_with_spaces(self) -> None:
        """Executable path with spaces is always wrapped in double quotes."""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "My Pebble App" / "Pebble.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"")
            cmd = startup_reg.build_startup_command(exe)
            self.assertEqual(cmd, f'"{exe.resolve()}"')
            self.assertTrue(cmd.startswith('"') and cmd.endswith('"'))

    def test_2_frozen_winreg_enable_disable_idempotent_and_oserror_fallback(self) -> None:
        """Enable/disable writes/deletes HKCU Run entry cleanly, handles idempotency and OSError."""
        fake = _FakeWinReg()
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Pebble Dir" / "Pebble.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"")
            log_path = Path(tmp) / "pebble.log"

            # Initially absent -> False
            self.assertFalse(startup_reg.is_autostart_enabled(frozen=True, executable_path=exe, reg_module=fake))

            # Enable -> writes quoted REG_SZ
            self.assertTrue(
                startup_reg.set_autostart_enabled(
                    True,
                    frozen=True,
                    executable_path=exe,
                    reg_module=fake,
                )
            )
            self.assertTrue(startup_reg.is_autostart_enabled(frozen=True, executable_path=exe, reg_module=fake))
            saved_type, saved_val = fake.store[startup_reg.RUN_KEY_PATH][startup_reg.VALUE_NAME]
            self.assertEqual(saved_type, _FakeWinReg.REG_SZ)
            self.assertEqual(saved_val, f'"{exe.resolve()}"')

            # Disable twice -> idempotent True
            self.assertTrue(startup_reg.set_autostart_enabled(False, frozen=True, reg_module=fake))
            self.assertFalse(startup_reg.is_autostart_enabled(frozen=True, executable_path=exe, reg_module=fake))
            self.assertTrue(startup_reg.set_autostart_enabled(False, frozen=True, reg_module=fake))

            # OSError -> safe False + warning log (never crashes)
            broken = _FakeWinReg(raise_oserror=True)
            with mock.patch("core.app_paths.get_log_file_path", return_value=log_path):
                self.assertFalse(startup_reg.is_autostart_enabled(frozen=True, executable_path=exe, reg_module=broken))
                self.assertFalse(
                    startup_reg.set_autostart_enabled(
                        True,
                        frozen=True,
                        executable_path=exe,
                        reg_module=broken,
                    )
                )
            self.assertTrue(log_path.is_file())
            self.assertIn("khởi động cùng Windows", log_path.read_text(encoding="utf-8"))

    def test_3_dev_mode_never_touches_registry_and_locks_settings_row(self) -> None:
        """Dev mode (not frozen) shows dimmed locked row with note, no 'Riêng tư' badge, zero registry calls."""
        fake = _FakeWinReg()
        spec = next(sp for sp in sw_mod.SETTINGS_REGISTRY if sp.key == "autostart_windows")
        self.assertEqual(spec.group, "HỆ THỐNG")
        self.assertEqual(spec.badge, "")
        self.assertFalse(spec.default)

        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with (
                    mock.patch("core.app_paths.is_frozen", return_value=False),
                    mock.patch("sensors.startup_reg._load_winreg", return_value=fake) as load_mock,
                    mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0),
                ):
                    self.assertFalse(startup_reg.is_autostart_enabled())
                    self.assertFalse(startup_reg.set_autostart_enabled(True))
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    try:
                        win._open_settings_window()
                        sw = win.settings_window
                        self.assertIsNotNone(sw)
                        self.assertTrue(sw.is_row_locked("autostart_windows"))
                        self.assertFalse(sw._values["autostart_windows"])
                        self.assertFalse(sw.trigger_row_click("autostart_windows"))
                        self.assertFalse(sw._values["autostart_windows"])
                        sub_texts = [
                            sw.list_canvas.itemcget(iid, "text")
                            for iid in sw.list_canvas.find_withtag("settings_row_sub")
                        ]
                        self.assertIn("Chỉ dùng cho bản cài đặt (.exe).", sub_texts)
                        load_mock.assert_not_called()
                        self.assertEqual(fake.calls, [])
                    finally:
                        win.close()
            finally:
                conn.close()

    def test_4_settings_window_reflects_live_registry_state_on_open_and_reopen(self) -> None:
        """Frozen mode reads live registry on open/reopen and syncs toggles into HKCU Run."""
        fake = _FakeWinReg()
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Pebble.exe"
            exe.write_bytes(b"")
            fake.store[startup_reg.RUN_KEY_PATH] = {
                startup_reg.VALUE_NAME: (_FakeWinReg.REG_SZ, f'"{exe.resolve()}"')
            }
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with (
                    mock.patch("core.app_paths.is_frozen", return_value=True),
                    mock.patch("core.app_paths.get_bundle_dir", return_value=PROJECT_DIR),
                    mock.patch("core.app_paths.get_data_dir", return_value=Path(tmp)),
                    mock.patch("sensors.startup_reg.sys.executable", str(exe)),
                    mock.patch("sensors.startup_reg._load_winreg", return_value=fake),
                    mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0),
                ):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    try:
                        # Opening reflects external registry ON state matching current exe
                        win._open_settings_window()
                        sw = win.settings_window
                        self.assertIsNotNone(sw)
                        self.assertFalse(sw.is_row_locked("autostart_windows"))
                        self.assertTrue(sw._values["autostart_windows"])

                        # Simulate external removal in Task Manager / Regedit, then reopen Settings
                        del fake.store[startup_reg.RUN_KEY_PATH][startup_reg.VALUE_NAME]
                        win._open_settings_window()
                        self.assertFalse(sw._values["autostart_windows"])

                        # Toggle ON -> writes quoted exe path to fake registry
                        self.assertTrue(sw.trigger_row_click("autostart_windows"))
                        self.assertTrue(sw._values["autostart_windows"])
                        self.assertEqual(
                            fake.store[startup_reg.RUN_KEY_PATH][startup_reg.VALUE_NAME],
                            (_FakeWinReg.REG_SZ, f'"{exe.resolve()}"'),
                        )

                        # Toggle OFF -> removes entry
                        self.assertTrue(sw.trigger_row_click("autostart_windows"))
                        self.assertFalse(sw._values["autostart_windows"])
                        self.assertNotIn(
                            startup_reg.VALUE_NAME,
                            fake.store.get(startup_reg.RUN_KEY_PATH, {}),
                        )
                    finally:
                        win.close()
            finally:
                conn.close()

    def test_5_static_layer_and_security_scan(self) -> None:
        """sensors/startup_reg.py uses stdlib winreg HKCU Run only with zero forbidden dependencies."""
        src = (PROJECT_DIR / "sensors" / "startup_reg.py").read_text(encoding="utf-8")
        self.assertIn("winreg", src)
        self.assertIn(r"Software\Microsoft\Windows\CurrentVersion\Run", src)
        self.assertIn(r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run", src)
        self.assertIn("HKEY_CURRENT_USER", src)
        for forbidden in (
            "sqlite3",
            "SELECT ",
            "INSERT ",
            "UPDATE ",
            "DELETE ",
            "tkinter",
            "PIL",
            "threading",
            "subprocess",
            "ctypes",
            "schtasks",
            "GetWindowText",
            "SetWindowsHookEx",
            "HKEY_LOCAL_MACHINE",
        ):
            self.assertNotIn(forbidden, src, f"Forbidden token {forbidden!r} in sensors/startup_reg.py")

    def test_6_task_manager_disabled_shows_off_with_note_and_reenable_clears_block(self) -> None:
        """Explorer StartupApproved\\Run disabled bytes show OFF + note; toggling ON clears or re-approves."""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Pebble.exe"
            exe.write_bytes(b"")
            log_path = Path(tmp) / "pebble.log"
            fake = _FakeWinReg()
            fake.store[startup_reg.RUN_KEY_PATH] = {
                startup_reg.VALUE_NAME: (_FakeWinReg.REG_SZ, f'"{exe.resolve()}"')
            }

            # Verify enabled/disabled byte interpretation
            for disabled_byte in (0x01, 0x03, 0x07):
                fake.store[startup_reg.APPROVED_RUN_KEY_PATH] = {
                    startup_reg.VALUE_NAME: (_FakeWinReg.REG_BINARY, bytes([disabled_byte]) + b"\x00" * 11)
                }
                st = startup_reg.get_autostart_status(frozen=True, executable_path=exe, reg_module=fake)
                self.assertEqual(st["state"], "disabled_by_task_manager")
                self.assertFalse(st["enabled"])
                self.assertEqual(st["note"], "Bị tắt ở Task Manager. Bật để mở lại.")

            for enabled_byte in (0x02, 0x06):
                fake.store[startup_reg.APPROVED_RUN_KEY_PATH] = {
                    startup_reg.VALUE_NAME: (_FakeWinReg.REG_BINARY, bytes([enabled_byte]) + b"\x00" * 11)
                }
                st = startup_reg.get_autostart_status(frozen=True, executable_path=exe, reg_module=fake)
                self.assertEqual(st["state"], "enabled")
                self.assertTrue(st["enabled"])
                self.assertEqual(st["note"], "")

            # Set disabled again and verify SettingsWindow UI + toggle ON clears StartupApproved entry
            fake.store[startup_reg.APPROVED_RUN_KEY_PATH] = {
                startup_reg.VALUE_NAME: (_FakeWinReg.REG_BINARY, b"\x03" + b"\x00" * 11)
            }
            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with (
                    mock.patch("core.app_paths.is_frozen", return_value=True),
                    mock.patch("core.app_paths.get_bundle_dir", return_value=PROJECT_DIR),
                    mock.patch("core.app_paths.get_data_dir", return_value=Path(tmp)),
                    mock.patch("sensors.startup_reg.sys.executable", str(exe)),
                    mock.patch("sensors.startup_reg._load_winreg", return_value=fake),
                    mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0),
                ):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    try:
                        win._open_settings_window()
                        sw = win.settings_window
                        self.assertIsNotNone(sw)
                        self.assertFalse(sw._values["autostart_windows"])
                        sub_texts = [
                            sw.list_canvas.itemcget(iid, "text")
                            for iid in sw.list_canvas.find_withtag("settings_row_sub")
                        ]
                        self.assertIn("Bị tắt ở Task Manager. Bật để mở lại.", sub_texts)

                        # Toggle ON -> deletes StartupApproved override & restores default note
                        self.assertTrue(sw.trigger_row_click("autostart_windows"))
                        self.assertTrue(sw._values["autostart_windows"])
                        self.assertNotIn(
                            startup_reg.VALUE_NAME,
                            fake.store.get(startup_reg.APPROVED_RUN_KEY_PATH, {}),
                        )
                        sub_texts_after = [
                            sw.list_canvas.itemcget(iid, "text")
                            for iid in sw.list_canvas.find_withtag("settings_row_sub")
                        ]
                        self.assertIn("Tự mở Pebble khi đăng nhập máy.", sub_texts_after)
                    finally:
                        win.close()
            finally:
                conn.close()

            # Fallback when DeleteValue fails on StartupApproved -> writes REG_BINARY 0x02 blob
            fake_fb = _FakeWinReg(fail_delete_approved=True)
            fake_fb.store[startup_reg.RUN_KEY_PATH] = {
                startup_reg.VALUE_NAME: (_FakeWinReg.REG_SZ, f'"{exe.resolve()}"')
            }
            fake_fb.store[startup_reg.APPROVED_RUN_KEY_PATH] = {
                startup_reg.VALUE_NAME: (_FakeWinReg.REG_BINARY, b"\x03" + b"\x00" * 11)
            }
            with mock.patch("core.app_paths.get_log_file_path", return_value=log_path):
                self.assertTrue(
                    startup_reg.set_autostart_enabled(
                        True,
                        frozen=True,
                        executable_path=exe,
                        reg_module=fake_fb,
                    )
                )
            reg_t, reg_blob = fake_fb.store[startup_reg.APPROVED_RUN_KEY_PATH][startup_reg.VALUE_NAME]
            self.assertEqual(reg_t, _FakeWinReg.REG_BINARY)
            self.assertEqual(reg_blob, b"\x02" + b"\x00" * 11)
            self.assertTrue(startup_reg.is_autostart_enabled(frozen=True, executable_path=exe, reg_module=fake_fb))

    def test_7_path_mismatch_moved_folder_shows_off_and_toggle_on_updates_path(self) -> None:
        """Moved executable path shows OFF + update note; toggling ON updates path and avoids switch overlap."""
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "NewFolder" / "Pebble.exe"
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_bytes(b"")
            fake = _FakeWinReg()
            fake.store[startup_reg.RUN_KEY_PATH] = {
                startup_reg.VALUE_NAME: (_FakeWinReg.REG_SZ, '"C:\\OldMovedFolder\\Pebble.exe"')
            }

            st = startup_reg.get_autostart_status(frozen=True, executable_path=exe, reg_module=fake)
            self.assertEqual(st["state"], "path_mismatch")
            self.assertFalse(st["enabled"])
            self.assertEqual(st["note"], "Đang trỏ vị trí cũ. Bật để cập nhật.")

            conn = db.connect(Path(tmp) / "t.db")
            try:
                db.init_schema(conn)
                eng = Engine(conn, debug=False)
                with (
                    mock.patch("core.app_paths.is_frozen", return_value=True),
                    mock.patch("core.app_paths.get_bundle_dir", return_value=PROJECT_DIR),
                    mock.patch("core.app_paths.get_data_dir", return_value=Path(tmp)),
                    mock.patch("sensors.startup_reg.sys.executable", str(exe)),
                    mock.patch("sensors.startup_reg._load_winreg", return_value=fake),
                    mock.patch("sensors.screen_workarea.get_dpi_scale", return_value=1.0),
                ):
                    win = PetBodyWindow(eng, is_real_db=False, config_path=Path(tmp) / "cfg.json")
                    try:
                        win._open_settings_window()
                        sw = win.settings_window
                        self.assertIsNotNone(sw)
                        win.root.update()
                        self.assertFalse(sw._values["autostart_windows"])

                        # Verify subtitle does not overlap the switch on 100% DPI
                        row_rect = sw._row_rects["autostart_windows"]
                        sw_x0 = row_rect[2] - round(3 * sw._eff_scale) - round(cfg.SETTINGS_SWITCH_WIDTH_PX * sw._eff_scale) - round(2 * sw._eff_scale)
                        found_note = False
                        for iid in sw.list_canvas.find_withtag("settings_row_sub"):
                            if sw.list_canvas.itemcget(iid, "text") == "Đang trỏ vị trí cũ. Bật để cập nhật.":
                                bbox = sw.list_canvas.bbox(iid)
                                self.assertIsNotNone(bbox)
                                self.assertLess(bbox[2], sw_x0, f"Subtitle bbox {bbox} overlaps switch x={sw_x0}")
                                found_note = True
                        self.assertTrue(found_note)

                        # Toggle ON -> updates Run\Pebble to current exe path & clears note
                        self.assertTrue(sw.trigger_row_click("autostart_windows"))
                        self.assertTrue(sw._values["autostart_windows"])
                        self.assertEqual(
                            fake.store[startup_reg.RUN_KEY_PATH][startup_reg.VALUE_NAME],
                            (_FakeWinReg.REG_SZ, f'"{exe.resolve()}"'),
                        )
                        st_after = startup_reg.get_autostart_status(frozen=True, executable_path=exe, reg_module=fake)
                        self.assertEqual(st_after["state"], "enabled")
                        self.assertTrue(st_after["enabled"])
                        sub_texts_after = [
                            sw.list_canvas.itemcget(iid, "text")
                            for iid in sw.list_canvas.find_withtag("settings_row_sub")
                        ]
                        self.assertIn("Tự mở Pebble khi đăng nhập máy.", sub_texts_after)
                    finally:
                        win.close()
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
