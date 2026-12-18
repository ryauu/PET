"""Windows display work-area & DPI awareness helpers via stdlib ctypes (no SQL)."""

from __future__ import annotations

import os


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
        left, top, right, bottom = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        if right <= left or bottom <= top:
            return None
        return (left, top, right, bottom)
    except Exception:
        return None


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
