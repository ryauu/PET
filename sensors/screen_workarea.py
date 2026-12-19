"""Windows display work-area, fullscreen geometry & DPI awareness helpers via stdlib ctypes (no SQL)."""

from __future__ import annotations

import os
from collections.abc import Iterable


def _rect_tuple(rect: object) -> tuple[int, int, int, int]:
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))  # type: ignore[attr-defined]


def enable_dpi_awareness() -> bool:
    """Enable per-monitor DPI awareness on Windows before creating Tk windows."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        user32 = ctypes.windll.user32
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == -4 (HANDLE / void*)
        try:
            user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
            if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
                return True
        except Exception:
            pass

        try:
            shcore = ctypes.windll.shcore
            shcore.SetProcessDpiAwareness.argtypes = [ctypes.c_int]
            shcore.SetProcessDpiAwareness.restype = ctypes.c_long
            if shcore.SetProcessDpiAwareness(1) == 0:
                return True
        except Exception:
            pass

        try:
            user32.SetProcessDPIAware.argtypes = []
            user32.SetProcessDPIAware.restype = ctypes.c_int
            return bool(user32.SetProcessDPIAware())
        except Exception:
            return False
    except Exception:
        return False


def get_work_area() -> tuple[int, int, int, int] | None:
    """Return primary monitor work area (left, top, right, bottom) excluding taskbar."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        import ctypes.wintypes as wintypes

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        rect = RECT()
        user32 = ctypes.windll.user32
        spi_getworkarea = 0x0030
        user32.SystemParametersInfoW.argtypes = [
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(RECT),
            wintypes.UINT,
        ]
        user32.SystemParametersInfoW.restype = wintypes.BOOL
        if not user32.SystemParametersInfoW(spi_getworkarea, 0, ctypes.byref(rect), 0):
            return None
        left, top, right, bottom = _rect_tuple(rect)
        if right <= left or bottom <= top:
            return None
        return (left, top, right, bottom)
    except Exception:
        return None


def get_primary_monitor_info() -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]] | None:
    """Return (rcMonitor, rcWork) for the primary monitor via geometry-only Win32 APIs."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        import ctypes.wintypes as wintypes

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", RECT),
                ("rcWork", RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        user32 = ctypes.windll.user32
        monitor_default_to_primary = 1
        user32.MonitorFromRect.argtypes = [ctypes.POINTER(RECT), wintypes.DWORD]
        user32.MonitorFromRect.restype = ctypes.c_void_p
        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL

        probe = RECT(0, 0, 1, 1)
        hmon = user32.MonitorFromRect(ctypes.byref(probe), monitor_default_to_primary)
        if not hmon:
            return None
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(ctypes.c_void_p(hmon), ctypes.byref(info)):
            return None
        mon_rect = _rect_tuple(info.rcMonitor)
        work_rect = _rect_tuple(info.rcWork)
        if mon_rect[2] <= mon_rect[0] or mon_rect[3] <= mon_rect[1]:
            return None
        if work_rect[2] <= work_rect[0] or work_rect[3] <= work_rect[1]:
            return None
        return (mon_rect, work_rect)
    except Exception:
        return None


def is_rect_covering(
    window_rect: tuple[int, int, int, int],
    monitor_rect: tuple[int, int, int, int],
    *,
    tolerance_px: int = 2,
) -> bool:
    """Return True if window_rect covers monitor_rect within tolerance_px."""
    tol = max(0, int(tolerance_px))
    wl, wt, wr, wb = window_rect
    ml, mt, mr, mb = monitor_rect
    return (
        wl <= ml + tol
        and wt <= mt + tol
        and wr >= mr - tol
        and wb >= mb - tol
    )


def resolve_effective_work_area(
    monitor_rect: tuple[int, int, int, int] | None,
    work_rect: tuple[int, int, int, int] | None,
    *,
    fullscreen_active: bool,
) -> tuple[int, int, int, int] | None:
    """Choose effective floor area: monitor bottom when fullscreen, else work_rect."""
    if fullscreen_active and monitor_rect is not None:
        return monitor_rect
    if work_rect is not None:
        return work_rect
    return monitor_rect


def is_primary_fullscreen_active(
    *,
    own_hwnds: Iterable[int] = (),
    tolerance_px: int = 2,
    monitor_rect: tuple[int, int, int, int] | None = None,
) -> bool:
    """Return True if a visible non-minimized foreground window covers the primary monitor.

    Geometry-only check: NEVER reads window titles, process IDs, or screen pixels.
    """
    if os.name != "nt":
        return False
    try:
        import ctypes
        import ctypes.wintypes as wintypes

        class RECT(ctypes.Structure):
            _fields_ = [
                ("left", wintypes.LONG),
                ("top", wintypes.LONG),
                ("right", wintypes.LONG),
                ("bottom", wintypes.LONG),
            ]

        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetShellWindow.argtypes = []
        user32.GetShellWindow.restype = ctypes.c_void_p
        user32.GetDesktopWindow.argtypes = []
        user32.GetDesktopWindow.restype = ctypes.c_void_p
        user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [ctypes.c_void_p]
        user32.IsIconic.restype = wintypes.BOOL
        user32.MonitorFromRect.argtypes = [ctypes.POINTER(RECT), wintypes.DWORD]
        user32.MonitorFromRect.restype = ctypes.c_void_p
        user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, wintypes.DWORD]
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL

        fg = user32.GetForegroundWindow()
        if not fg:
            return False
        fg_int = int(fg)
        if fg_int in {int(h) for h in own_hwnds if h}:
            return False
        shell_hwnd = user32.GetShellWindow()
        desktop_hwnd = user32.GetDesktopWindow()
        if shell_hwnd and fg_int == int(shell_hwnd):
            return False
        if desktop_hwnd and fg_int == int(desktop_hwnd):
            return False
        if not user32.IsWindowVisible(ctypes.c_void_p(fg)):
            return False
        if user32.IsIconic(ctypes.c_void_p(fg)):
            return False

        # Primary monitor only: ignore fullscreen windows on secondary monitors.
        monitor_default_to_null = 0
        monitor_default_to_primary = 1
        probe = RECT(0, 0, 1, 1)
        primary_hmon = user32.MonitorFromRect(ctypes.byref(probe), monitor_default_to_primary)
        fg_hmon = user32.MonitorFromWindow(ctypes.c_void_p(fg), monitor_default_to_null)
        if not primary_hmon or not fg_hmon or int(fg_hmon) != int(primary_hmon):
            return False

        mon = monitor_rect
        if mon is None:
            info = get_primary_monitor_info()
            if info is None:
                return False
            mon = info[0]

        fg_rect = RECT()
        if not user32.GetWindowRect(ctypes.c_void_p(fg), ctypes.byref(fg_rect)):
            return False
        return is_rect_covering(_rect_tuple(fg_rect), mon, tolerance_px=tolerance_px)
    except Exception:
        return False


def get_effective_work_area(
    *,
    own_hwnds: Iterable[int] = (),
    tolerance_px: int = 2,
) -> tuple[int, int, int, int] | None:
    """Return effective primary work area (accounts for taskbar auto-hide & F11 fullscreen).

    Falls back cleanly to get_work_area() SPI on any failure.
    """
    try:
        info = get_primary_monitor_info()
        if info is None:
            return get_work_area()
        mon_rect, work_rect = info
        fullscreen = is_primary_fullscreen_active(
            own_hwnds=own_hwnds,
            tolerance_px=tolerance_px,
            monitor_rect=mon_rect,
        )
        resolved = resolve_effective_work_area(
            mon_rect,
            work_rect,
            fullscreen_active=fullscreen,
        )
        if resolved is None:
            return get_work_area()
        return resolved
    except Exception:
        return get_work_area()


def get_dpi_scale(hwnd: int | None = None) -> float:
    """Return physical DPI scale factor (dpi / 96.0, clamped 1.0..2.5) once on Windows."""
    if os.name != "nt":
        return 1.0
    try:
        import ctypes

        user32 = ctypes.windll.user32
        dpi = 0
        if hwnd:
            try:
                user32.GetDpiForWindow.argtypes = [ctypes.c_void_p]
                user32.GetDpiForWindow.restype = ctypes.c_uint
                dpi = int(user32.GetDpiForWindow(ctypes.c_void_p(hwnd)))
            except Exception:
                dpi = 0
        if dpi <= 0:
            try:
                user32.GetDpiForSystem.argtypes = []
                user32.GetDpiForSystem.restype = ctypes.c_uint
                dpi = int(user32.GetDpiForSystem())
            except Exception:
                dpi = 0
        if dpi <= 0:
            return 1.0
        return max(1.0, min(2.5, dpi / 96.0))
    except Exception:
        return 1.0
