"""Validated atomic config.json load/save helpers for Settings (stdlib only, no SQL, no Tkinter)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from core import app_paths
from ui import ui_config as cfg

SETTINGS_DEFAULTS: dict[str, object] = {
    "walk_taskbar": cfg.WALK_TASKBAR_DEFAULT,
    "allow_window_climb": True,
    "playful_climb": True,
    "drop_fall": True,
    "frame_theme": cfg.FRAME_THEME_DEFAULT,
    "input_borderless": cfg.INPUT_BORDERLESS_DEFAULT,
    "pet_size": cfg.PET_SIZE_DEFAULT,
}

_BOOL_KEYS = frozenset(
    {
        "walk_taskbar",
        "allow_window_climb",
        "playful_climb",
        "drop_fall",
        "input_borderless",
    }
)


def _resolve_path(config_path: Path | str | None) -> Path:
    return Path(config_path) if config_path is not None else app_paths.get_config_path()


def _warn_log(message: str, log_path: Path | str | None = None) -> None:
    target = Path(log_path) if log_path is not None else None
    try:
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("a", encoding="utf-8") as fh:
                fh.write(f"[WARN] {message}\n")
        else:
            app_paths.append_rotating_log(f"[WARN] {message}\n")
    except OSError:
        pass


def _read_raw_dict(path: Path, *, log_path: Path | str | None = None) -> dict[str, object]:
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        _warn_log(f"config.json hỏng JSON ({path}): {exc} -> dùng mặc định", log_path)
        return {}
    if not isinstance(loaded, dict):
        _warn_log(f"config.json gốc không phải dict ({path}) -> dùng mặc định", log_path)
        return {}
    return loaded


def validate_setting(key: str, value: object, *, log_path: Path | str | None = None) -> object:
    """Validate one known setting key; fall back to default on bad type/value with warning log."""
    if key in _BOOL_KEYS:
        if isinstance(value, bool):
            return value
        default_val = bool(SETTINGS_DEFAULTS[key])
        _warn_log(f"config.json '{key}' sai kiểu ({value!r}) -> fallback {default_val!r}", log_path)
        return default_val
    if key == "frame_theme":
        raw = str(value).strip().lower() if isinstance(value, str) else ""
        if raw in cfg.FRAME_THEMES:
            return raw
        _warn_log(
            f"config.json 'frame_theme' không hợp lệ ({value!r}) -> fallback {cfg.FRAME_THEME_DEFAULT!r}",
            log_path,
        )
        return cfg.FRAME_THEME_DEFAULT
    if key == "pet_size":
        raw = str(value).strip().lower() if isinstance(value, str) else ""
        if raw in cfg.PET_SIZE_SCALES:
            return raw
        _warn_log(
            f"config.json 'pet_size' không hợp lệ ({value!r}) -> fallback {cfg.PET_SIZE_DEFAULT!r}",
            log_path,
        )
        return cfg.PET_SIZE_DEFAULT
    return value


def load_settings(
    config_path: Path | str | None = None,
    *,
    log_path: Path | str | None = None,
) -> dict[str, object]:
    """Load validated settings dictionary (falling back to defaults on missing/corrupt/invalid data)."""
    path = _resolve_path(config_path)
    raw = _read_raw_dict(path, log_path=log_path)
    result: dict[str, object] = {}
    for key, default_val in SETTINGS_DEFAULTS.items():
        if key in raw:
            result[key] = validate_setting(key, raw[key], log_path=log_path)
        else:
            result[key] = default_val
    return result


def save_setting(
    key: str,
    value: object,
    config_path: Path | str | None = None,
    *,
    log_path: Path | str | None = None,
) -> dict[str, object]:
    """Atomically save one setting key into config.json while preserving all existing keys."""
    path = _resolve_path(config_path)
    raw = _read_raw_dict(path, log_path=log_path)
    clean_val = validate_setting(key, value, log_path=log_path)
    raw[key] = clean_val

    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(payload, encoding="utf-8")
    os.replace(tmp_path, path)
    return raw


def load_walk_taskbar(
    config_path: Path | str | None = None,
    *,
    log_path: Path | str | None = None,
) -> bool:
    """Read validated walk_taskbar boolean from config.json (defaults to True)."""
    return bool(load_settings(config_path, log_path=log_path)["walk_taskbar"])


def save_walk_taskbar(
    enabled: bool,
    config_path: Path | str | None = None,
    *,
    log_path: Path | str | None = None,
) -> None:
    """Persist walk_taskbar boolean into config.json while preserving other keys."""
    save_setting("walk_taskbar", bool(enabled), config_path, log_path=log_path)


def load_pet_size(
    config_path: Path | str | None = None,
    *,
    log_path: Path | str | None = None,
) -> str:
    """Read validated pet_size preset key from config.json (defaults to 'medium')."""
    return str(load_settings(config_path, log_path=log_path)["pet_size"])


def save_pet_size(
    size_key: str,
    config_path: Path | str | None = None,
    *,
    log_path: Path | str | None = None,
) -> str:
    """Persist validated pet_size preset key into config.json while preserving other keys."""
    resolved = str(validate_setting("pet_size", size_key, log_path=log_path))
    save_setting("pet_size", resolved, config_path, log_path=log_path)
    return resolved
