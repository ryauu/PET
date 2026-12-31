"""Centralized path, version, debug-mode, safe-stdio, and rotating-log helpers (no SQL, no Tkinter)."""

from __future__ import annotations

import datetime
import logging
import logging.handlers
import os
import sys
from collections.abc import Mapping
from pathlib import Path

APP_NAME = "Pebble"
APP_VERSION = "1.0.0-beta.1"
DEV_OVERRIDE_ENV = "PET_DEV"
LOG_MAX_BYTES = 1_048_576  # 1 MiB
LOG_BACKUP_COUNT = 3
LOG_FILENAME = "pebble.log"

_SOURCE_PROJECT_DIR = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    """Return True when running from a PyInstaller frozen executable."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def is_dev_override_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """Return True when PET_DEV=1 is explicitly set in the environment."""
    env = os.environ if environ is None else environ
    return env.get(DEV_OVERRIDE_ENV) == "1"


def get_source_project_dir() -> Path:
    """Return the repository my_pet/ directory."""
    return _SOURCE_PROJECT_DIR


def get_bundle_dir() -> Path:
    """Return read-only directory containing bundled schema and migration assets."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS"))
    return get_source_project_dir()


def get_appdata_root(environ: Mapping[str, str] | None = None) -> Path:
    """Return the per-user AppData Roaming root directory."""
    env = os.environ if environ is None else environ
    raw = env.get("APPDATA", "").strip()
    if raw:
        return Path(raw)
    return Path.home() / "AppData" / "Roaming"


def get_data_dir(environ: Mapping[str, str] | None = None) -> Path:
    """Return writable data root: %APPDATA%\\Pebble when frozen, else source project dir."""
    if is_frozen():
        return get_appdata_root(environ) / APP_NAME
    return get_source_project_dir()


def get_schema_path() -> Path:
    """Return path to bundled storage/schema.sql."""
    return get_bundle_dir() / "storage" / "schema.sql"


def get_migrations_dir() -> Path:
    """Return path to bundled storage/migrations directory."""
    return get_bundle_dir() / "storage" / "migrations"


def get_frames_dir() -> Path:
    """Return path to bundled pre-rendered PNG window frame assets."""
    return get_bundle_dir() / "assets" / "frames" / "wall"


def get_settings_frames_dir() -> Path:
    """Return path to bundled pre-rendered PNG settings frame assets."""
    return get_bundle_dir() / "assets" / "frames" / "settings"


def get_config_path() -> Path:
    """Return writable user config.json path."""
    return get_data_dir() / "config.json"


def get_default_db_path() -> Path:
    """Return default SQLite database path."""
    if is_frozen():
        return get_data_dir() / "mind.db"
    return get_data_dir() / "storage" / "mind.db"


def get_backups_dir() -> Path:
    """Return writable backup directory."""
    if is_frozen():
        return get_data_dir() / "backups"
    return get_data_dir() / "storage" / "backups"


def get_characters_dir() -> Path:
    """Return writable directory for custom character packs."""
    return get_data_dir() / "characters"


def get_logs_dir() -> Path:
    """Return writable directory for rotating log files."""
    if is_frozen():
        return get_data_dir() / "logs"
    return get_data_dir() / "storage" / "logs"


def get_log_file_path() -> Path:
    """Return default rotating error log file path."""
    return get_logs_dir() / LOG_FILENAME


def default_user_config() -> dict[str, object]:
    """Return safe default configuration dictionary for user builds and missing keys."""
    return {
        "debug": False,
        "walk_taskbar": True,
        "allow_window_climb": True,
        "playful_climb": True,
        "drop_fall": True,
        "input_borderless": True,
        "frame_theme": "light",
        "pet_size": "medium",
        "character_pack": "pebble",
    }


def resolve_debug_mode(
    cli_debug: bool | None,
    config_debug: bool,
    *,
    frozen: bool | None = None,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Resolve effective debug flag; frozen builds stay locked OFF unless PET_DEV=1."""
    frozen_now = is_frozen() if frozen is None else bool(frozen)
    if frozen_now:
        if not is_dev_override_enabled(environ):
            return False
        return True if cli_debug is None else bool(cli_debug)
    return bool(config_debug) if cli_debug is None else bool(cli_debug)


def safe_write_stderr(text: str) -> None:
    """Write text to sys.stderr if present, ignoring None streams in windowed builds."""
    stream = sys.stderr
    if stream is None:
        return
    try:
        stream.write(text)
        stream.flush()
    except Exception:
        pass


def safe_write_stdout(text: str) -> None:
    """Write text to sys.stdout if present, ignoring None streams in windowed builds."""
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(text)
        stream.flush()
    except Exception:
        pass


def append_rotating_log(
    text: str,
    log_path: Path | str | None = None,
    *,
    max_bytes: int = LOG_MAX_BYTES,
    backup_count: int = LOG_BACKUP_COUNT,
) -> Path:
    """Append a timestamped entry to a size-capped rotating UTF-8 log file."""
    target = Path(log_path) if log_path is not None else get_log_file_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    body = text if text.endswith("\n") else f"{text}\n"
    formatted = f"[{timestamp}]\n{body}"

    handler = logging.handlers.RotatingFileHandler(
        str(target),
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    try:
        handler.setFormatter(logging.Formatter("%(message)s"))
        record = logging.LogRecord(
            name=APP_NAME,
            level=logging.ERROR,
            pathname="",
            lineno=0,
            msg=formatted,
            args=(),
            exc_info=None,
        )
        handler.emit(record)
        handler.flush()
    finally:
        handler.close()
    return target
