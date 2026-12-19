"""Adjustable wall clock for debug time-warp and real-DB path guard (no SQL, no Tkinter)."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from core import app_paths
from storage import db


class AdjustableClock:
    """Thread-free wall clock wrapper supporting virtual offsets when allow_warp is True."""

    def __init__(
        self,
        base_clock: Callable[[], float] = time.time,
        *,
        allow_warp: bool = True,
    ) -> None:
        self._base_clock = base_clock
        self.allow_warp = bool(allow_warp)
        self.offset_seconds: float = 0.0

    def __call__(self) -> float:
        return float(self._base_clock()) + self.offset_seconds

    def advance(self, seconds: float) -> bool:
        """Advance virtual offset if allow_warp is True; returns False cleanly when blocked."""
        if not self.allow_warp:
            return False
        self.offset_seconds += float(seconds)
        return True

    def reset_offset(self) -> None:
        """Clear accumulated virtual time offset."""
        self.offset_seconds = 0.0


def _canonical_path_str(path_obj: Path, base_dir: Path) -> str:
    resolved = path_obj if path_obj.is_absolute() else (base_dir / path_obj)
    return os.path.normcase(os.path.normpath(str(resolved.resolve())))


def is_real_db_path(
    db_path: Path | str | None,
    *,
    default_db_path: Path | str | None = None,
    base_dir: Path | None = None,
) -> bool:
    """Return True if db_path refers to the real production mind.db (case/slash invariant)."""
    if db_path is None:
        return True
    raw = str(db_path).strip()
    if not raw:
        return True
    if raw == ":memory:":
        return False

    anchor = base_dir.resolve() if base_dir is not None else app_paths.get_data_dir().resolve()
    real_target = (
        Path(default_db_path)
        if default_db_path is not None
        else db.get_db_path()
    )
    return _canonical_path_str(Path(raw), anchor) == _canonical_path_str(real_target, anchor)
