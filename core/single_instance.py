"""Single-instance lock per canonical SQLite DB path (Windows named mutex + POSIX fallback)."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

ALREADY_RUNNING_MESSAGE = (
    "Pebble đang chạy rồi (nếu đã bấm Ẩn pet, bấm nút chấm tròn ở góc dưới bên phải "
    "màn hình để gọi lại)."
)

_ERROR_ALREADY_EXISTS = 183


def build_mutex_name(db_path: Path | str) -> str:
    """Build a deterministic Windows Local mutex name keyed by canonical DB path."""
    canonical = os.path.normcase(os.path.normpath(str(Path(db_path).resolve())))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return f"Local\\PebblePet_{digest}"


def _build_lockfile_path(db_path: Path | str) -> Path:
    canonical = os.path.normcase(os.path.normpath(str(Path(db_path).resolve())))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return Path(tempfile.gettempdir()) / f"pebble_pet_{digest}.lock"


class SingleInstanceLock:
    """Prevent two instances of Pebble from opening the same SQLite database simultaneously."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.mutex_name = build_mutex_name(self.db_path)
        self._handle: int | None = None
        self._lockfile: Path | None = None

    def acquire(self) -> bool:
        """Attempt to acquire the lock; return False if another instance already holds it."""
        if self._handle is not None or self._lockfile is not None:
            return True

        if os.name == "nt":
            import ctypes
            import ctypes.wintypes as wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [
                ctypes.c_void_p,
                wintypes.BOOL,
                wintypes.LPCWSTR,
            ]
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.CreateMutexW(None, False, self.mutex_name)
            last_err = ctypes.get_last_error()
            if not handle:
                return True
            if last_err == _ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(ctypes.c_void_p(handle))
                return False
            self._handle = int(handle)
            return True

        lockfile = _build_lockfile_path(self.db_path)
        try:
            fd = os.open(str(lockfile), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        except OSError:
            return True
        try:
            os.write(fd, str(os.getpid()).encode("ascii", errors="ignore"))
        finally:
            os.close(fd)
        self._lockfile = lockfile
        return True

    def release(self) -> None:
        """Idempotently release the mutex or lockfile."""
        if self._handle is not None:
            handle = self._handle
            self._handle = None
            if os.name == "nt":
                import ctypes
                import ctypes.wintypes as wintypes

                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
                kernel32.CloseHandle.restype = wintypes.BOOL
                kernel32.CloseHandle(ctypes.c_void_p(handle))
        if self._lockfile is not None:
            lockfile = self._lockfile
            self._lockfile = None
            try:
                lockfile.unlink()
            except OSError:
                pass

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.release()
