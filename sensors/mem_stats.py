"""Read current process working set memory via Windows ctypes (stdlib only, no SQL)."""

from __future__ import annotations

import os


def get_process_memory_mb() -> tuple[float, float] | None:
    """Return (rss_mb, peak_mb) from Windows PROCESS_MEMORY_COUNTERS, or None."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        import ctypes.wintypes as wintypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE

        try:
            get_mem_info = ctypes.windll.psapi.GetProcessMemoryInfo
        except AttributeError:
            get_mem_info = kernel32.K32GetProcessMemoryInfo

        get_mem_info.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        get_mem_info.restype = wintypes.BOOL

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)

        handle = kernel32.GetCurrentProcess()
        if not get_mem_info(handle, ctypes.byref(counters), counters.cb):
            return None

        bytes_per_mb = 1024.0 * 1024.0
        rss_mb = counters.WorkingSetSize / bytes_per_mb
        peak_mb = counters.PeakWorkingSetSize / bytes_per_mb
        return (rss_mb, peak_mb)
    except Exception:
        return None
