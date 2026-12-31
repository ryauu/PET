"""Windows HKCU Run registry helper for optional autostart (stdlib only, no SQL, no UI)."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from core import app_paths

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
VALUE_NAME = app_paths.APP_NAME

_APPROVED_ENABLED_FIRST_BYTES = frozenset({0x02, 0x06})
_APPROVED_ENABLED_BLOB = b"\x02" + b"\x00" * 11
_EXE_TOKEN_RE = re.compile(r"^(.*?\.exe)(?:\s|$)", re.IGNORECASE)


def is_supported_runtime(*, frozen: bool | None = None) -> bool:
    """Return True only on Windows when running as a frozen executable."""
    frozen_now = app_paths.is_frozen() if frozen is None else bool(frozen)
    return os.name == "nt" and frozen_now


def build_startup_command(executable_path: Path | str | None = None) -> str:
    """Return a double-quoted absolute command string pointing to the executable."""
    raw = sys.executable if executable_path is None else executable_path
    resolved = Path(raw).resolve()
    return f'"{resolved}"'


def _canonical_path(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(Path(path).resolve())))


def extract_executable_from_command(command: str) -> str | None:
    """Extract the executable path from a HKCU Run command string."""
    stripped = str(command or "").strip()
    if not stripped:
        return None
    if stripped.startswith('"'):
        end_idx = stripped.find('"', 1)
        if end_idx > 1:
            inner = stripped[1:end_idx].strip()
            return inner or None
        return None
    match = _EXE_TOKEN_RE.match(stripped)
    if match:
        return match.group(1).strip() or None
    return stripped.split()[0] or None


def command_matches_executable(
    command: str,
    executable_path: Path | str | None = None,
) -> bool:
    """Return True when the registered Run command points to the current executable."""
    extracted = extract_executable_from_command(command)
    if not extracted:
        return False
    target = sys.executable if executable_path is None else executable_path
    try:
        return _canonical_path(extracted) == _canonical_path(target)
    except OSError:
        return os.path.normcase(os.path.normpath(extracted)) == os.path.normcase(
            os.path.normpath(str(target))
        )


def _load_winreg(reg_module: object | None) -> object:
    if reg_module is not None:
        return reg_module
    import winreg

    return winreg


def _warn_log(message: str) -> None:
    try:
        app_paths.append_rotating_log(f"[WARN] {message}\n")
    except OSError:
        pass


def is_startup_approved(
    *,
    reg_module: object | None = None,
    value_name: str = VALUE_NAME,
) -> bool:
    """Check Explorer StartupApproved Run entry; True unless explicitly disabled in Task Manager."""
    try:
        reg = _load_winreg(reg_module)
        with reg.OpenKey(reg.HKEY_CURRENT_USER, APPROVED_RUN_KEY_PATH, 0, reg.KEY_READ) as key:
            value, _reg_type = reg.QueryValueEx(key, value_name)
    except (FileNotFoundError, OSError):
        return True
    if isinstance(value, (bytes, bytearray)) and len(value) >= 1:
        return int(value[0]) in _APPROVED_ENABLED_FIRST_BYTES
    return True


def _approved_entry_exists(reg: object, value_name: str) -> bool:
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, APPROVED_RUN_KEY_PATH, 0, reg.KEY_READ) as key:
            reg.QueryValueEx(key, value_name)
            return True
    except (FileNotFoundError, OSError):
        return False


def _clear_or_approve_task_manager_entry(
    reg: object,
    value_name: str,
    *,
    delete_only: bool,
) -> bool:
    """Remove Task Manager disable override, falling back to REG_BINARY 0x02 when enabling."""
    if not _approved_entry_exists(reg, value_name):
        return True
    try:
        with reg.OpenKey(
            reg.HKEY_CURRENT_USER,
            APPROVED_RUN_KEY_PATH,
            0,
            reg.KEY_SET_VALUE,
        ) as key:
            try:
                reg.DeleteValue(key, value_name)
                return True
            except FileNotFoundError:
                return True
            except OSError as del_exc:
                if delete_only:
                    return True
                reg.SetValueEx(key, value_name, 0, reg.REG_BINARY, _APPROVED_ENABLED_BLOB)
                _warn_log(
                    f"Không xóa được StartupApproved\\Run ({value_name}: {del_exc}); "
                    "đã ghi lại trạng thái bật (0x02)."
                )
                return True
    except FileNotFoundError:
        return True
    except OSError as exc:
        if delete_only:
            return True
        _warn_log(f"Không thể cập nhật StartupApproved\\Run ({value_name}): {exc}")
        return False


def get_autostart_status(
    *,
    frozen: bool | None = None,
    executable_path: Path | str | None = None,
    reg_module: object | None = None,
    value_name: str = VALUE_NAME,
) -> dict[str, object]:
    """Inspect Run + StartupApproved state and return normalized status dict for the UI."""
    if not is_supported_runtime(frozen=frozen):
        return {
            "state": "unsupported",
            "enabled": False,
            "locked": True,
            "note": "Chỉ dùng cho bản cài đặt (.exe).",
            "registered_command": None,
        }
    try:
        reg = _load_winreg(reg_module)
        with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, reg.KEY_READ) as key:
            value, _reg_type = reg.QueryValueEx(key, value_name)
    except (FileNotFoundError, OSError):
        return {
            "state": "disabled",
            "enabled": False,
            "locked": False,
            "note": "",
            "registered_command": None,
        }

    if not isinstance(value, str) or not value.strip():
        return {
            "state": "disabled",
            "enabled": False,
            "locked": False,
            "note": "",
            "registered_command": None,
        }

    raw_cmd = value.strip()
    if not command_matches_executable(raw_cmd, executable_path):
        return {
            "state": "path_mismatch",
            "enabled": False,
            "locked": False,
            "note": "Đang trỏ vị trí cũ. Bật để cập nhật.",
            "registered_command": raw_cmd,
        }

    if not is_startup_approved(reg_module=reg, value_name=value_name):
        return {
            "state": "disabled_by_task_manager",
            "enabled": False,
            "locked": False,
            "note": "Bị tắt ở Task Manager. Bật để mở lại.",
            "registered_command": raw_cmd,
        }

    return {
        "state": "enabled",
        "enabled": True,
        "locked": False,
        "note": "",
        "registered_command": raw_cmd,
    }


def is_autostart_enabled(
    *,
    frozen: bool | None = None,
    executable_path: Path | str | None = None,
    reg_module: object | None = None,
    value_name: str = VALUE_NAME,
) -> bool:
    """Return True only when Run matches this exe and Task Manager has not disabled it."""
    status = get_autostart_status(
        frozen=frozen,
        executable_path=executable_path,
        reg_module=reg_module,
        value_name=value_name,
    )
    return bool(status["enabled"])


def set_autostart_enabled(
    enabled: bool,
    *,
    frozen: bool | None = None,
    executable_path: Path | str | None = None,
    reg_module: object | None = None,
    value_name: str = VALUE_NAME,
) -> bool:
    """Enable or disable HKCU Run entry and clear Task Manager disable state when enabling."""
    if not is_supported_runtime(frozen=frozen):
        return False
    try:
        reg = _load_winreg(reg_module)
        if enabled:
            cmd = build_startup_command(executable_path)
            if hasattr(reg, "CreateKeyEx"):
                key_ctx = reg.CreateKeyEx(
                    reg.HKEY_CURRENT_USER,
                    RUN_KEY_PATH,
                    0,
                    reg.KEY_SET_VALUE,
                )
            else:
                try:
                    key_ctx = reg.OpenKey(
                        reg.HKEY_CURRENT_USER,
                        RUN_KEY_PATH,
                        0,
                        reg.KEY_SET_VALUE,
                    )
                except FileNotFoundError:
                    key_ctx = reg.CreateKey(reg.HKEY_CURRENT_USER, RUN_KEY_PATH)
            with key_ctx as key:
                reg.SetValueEx(key, value_name, 0, reg.REG_SZ, cmd)
            return _clear_or_approve_task_manager_entry(reg, value_name, delete_only=False)

        try:
            with reg.OpenKey(reg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, reg.KEY_SET_VALUE) as key:
                try:
                    reg.DeleteValue(key, value_name)
                except FileNotFoundError:
                    pass
        except FileNotFoundError:
            pass
        _clear_or_approve_task_manager_entry(reg, value_name, delete_only=True)
        return True
    except OSError as exc:
        _warn_log(f"Không thể cập nhật khởi động cùng Windows ({value_name}): {exc}")
        return False
