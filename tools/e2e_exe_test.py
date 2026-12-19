"""Dev-only E2E UI test harness for the built Pebble.exe (NOT bundled in executable).

Drives ONLY the compiled Pebble.exe via real Win32 SendInput mouse/keyboard events,
with a stripped PATH and an isolated temporary APPDATA directory. Never touches the
developer's real mind.db or real %APPDATA%.

Emergency stop: press ESC, or move the mouse into the top-left screen corner (<= 3 px).
The harness then stops immediately, kills every Pebble.exe it spawned, and reports
"aborted" in report.json.

Privacy: a plain gray backdrop window (harness-owned) covers the desktop work area so
screenshots never include other applications. Every screenshot is additionally masked:
pixels outside the Pebble process windows are painted gray, and the taskbar band is
painted dark gray (hides pinned apps / clock / account info).
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageGrab

DEFAULT_EXE = Path(r"C:\pebble_build\dist\Pebble\Pebble.exe")
DEFAULT_WORK_ROOT = Path(r"C:\pebble_build\e2e_run")
DEFAULT_OUT_DIR = Path(r"C:\pebble_build\e2e_out")

BACKDROP_COLOR = (216, 216, 216)
TASKBAR_MASK_COLOR = (58, 58, 58)

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_DOWN = 0x28
SM_CXSCREEN = 0
SM_CYSCREEN = 1
GWL_STYLE = -16
WS_CAPTION = 0x00C00000

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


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


user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
psapi = ctypes.windll.psapi

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetDpiForWindow.argtypes = [wintypes.HWND]
user32.GetDpiForWindow.restype = ctypes.c_uint
user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.POINTER(RECT), wintypes.UINT]
user32.SystemParametersInfoW.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = wintypes.BOOL
psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
psapi.GetProcessMemoryInfo.restype = wintypes.BOOL


class E2EAborted(RuntimeError):
    """Raised when the user presses ESC or moves the mouse into the top-left corner."""


_SPAWNED: list[subprocess.Popen] = []
_IGNORE_ESC_UNTIL = 0.0
_BACKDROP_HWND: int | None = None


def check_abort() -> None:
    """Emergency stop: ESC held (not sent by harness) or cursor in top-left corner."""
    pt = POINT()
    if user32.GetCursorPos(ctypes.byref(pt)) and pt.x <= 3 and pt.y <= 3:
        raise E2EAborted("Chuột ở góc trên trái màn hình")
    if time.monotonic() >= _IGNORE_ESC_UNTIL and (user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000):
        raise E2EAborted("Phím ESC")


def sleep(seconds: float) -> None:
    end = time.monotonic() + seconds
    while True:
        check_abort()
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.03, left))


def _send_inputs(*items: INPUT) -> None:
    check_abort()
    arr = (INPUT * len(items))(*items)
    user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def _mouse_abs(x: int, y: int) -> tuple[int, int]:
    sw = max(2, user32.GetSystemMetrics(SM_CXSCREEN))
    sh = max(2, user32.GetSystemMetrics(SM_CYSCREEN))
    return (int(x * 65535 / (sw - 1)), int(y * 65535 / (sh - 1)))


def _mouse_event(flags: int, x: int = 0, y: int = 0) -> INPUT:
    inp = INPUT(type=INPUT_MOUSE)
    inp.union.mi = MOUSEINPUT(dx=x, dy=y, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0)
    return inp


def move_mouse(x: int, y: int) -> None:
    x = max(8, int(x))
    y = max(8, int(y))
    check_abort()
    user32.SetCursorPos(x, y)
    ax, ay = _mouse_abs(x, y)
    _send_inputs(_mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ax, ay))


def left_click(x: int, y: int) -> None:
    move_mouse(x, y)
    sleep(0.08)
    _send_inputs(_mouse_event(MOUSEEVENTF_LEFTDOWN))
    sleep(0.05)
    _send_inputs(_mouse_event(MOUSEEVENTF_LEFTUP))
    sleep(0.2)


def right_click(x: int, y: int) -> None:
    move_mouse(x, y)
    sleep(0.08)
    _send_inputs(_mouse_event(MOUSEEVENTF_RIGHTDOWN))
    sleep(0.05)
    _send_inputs(_mouse_event(MOUSEEVENTF_RIGHTUP))
    sleep(0.3)


def drag_mouse(x0: int, y0: int, x1: int, y1: int, steps: int = 18) -> None:
    move_mouse(x0, y0)
    sleep(0.08)
    _send_inputs(_mouse_event(MOUSEEVENTF_LEFTDOWN))
    sleep(0.05)
    for i in range(1, steps + 1):
        t = i / steps
        move_mouse(int(x0 + (x1 - x0) * t), int(y0 + (y1 - y0) * t))
        sleep(0.016)
    _send_inputs(_mouse_event(MOUSEEVENTF_LEFTUP))


def press_vk(vk: int) -> None:
    global _IGNORE_ESC_UNTIL
    if vk == VK_ESCAPE:
        _IGNORE_ESC_UNTIL = time.monotonic() + 0.5
    dn = INPUT(type=INPUT_KEYBOARD)
    dn.union.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
    up = INPUT(type=INPUT_KEYBOARD)
    up.union.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
    if vk == VK_ESCAPE:
        arr = (INPUT * 2)(dn, up)
        user32.SendInput(2, arr, ctypes.sizeof(INPUT))
    else:
        _send_inputs(dn)
        sleep(0.03)
        _send_inputs(up)
    sleep(0.08)


def type_unicode(text: str) -> None:
    for ch in text:
        code = ord(ch)
        dn = INPUT(type=INPUT_KEYBOARD)
        dn.union.ki = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
        up = INPUT(type=INPUT_KEYBOARD)
        up.union.ki = KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        _send_inputs(dn, up)
        sleep(0.02)


def get_work_area() -> tuple[int, int, int, int]:
    r = RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)
    return (int(r.left), int(r.top), int(r.right), int(r.bottom))


def clean_env(appdata_dir: Path) -> dict[str, str]:
    env = {
        "SystemRoot": os.environ.get("SystemRoot", r"C:\Windows"),
        "WINDIR": os.environ.get("WINDIR", r"C:\Windows"),
        "PATH": r"C:\Windows\System32;C:\Windows",
        "APPDATA": str(appdata_dir),
        "LOCALAPPDATA": str(appdata_dir / "_local"),
        "TEMP": str(appdata_dir / "_temp"),
        "TMP": str(appdata_dir / "_temp"),
        "USERPROFILE": os.environ.get("USERPROFILE", r"C:\Users\Public"),
        "COMSPEC": os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe"),
    }
    Path(env["LOCALAPPDATA"]).mkdir(parents=True, exist_ok=True)
    Path(env["TEMP"]).mkdir(parents=True, exist_ok=True)
    return env


def list_windows(pids: set[int]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    def _cb(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        win_pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
        if int(win_pid.value) not in pids:
            return True
        rect = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        tlen = user32.GetWindowTextLengthW(hwnd)
        tbuf = ctypes.create_unicode_buffer(tlen + 2)
        user32.GetWindowTextW(hwnd, tbuf, tlen + 1)
        cbuf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hwnd, cbuf, 128)
        style = int(user32.GetWindowLongPtrW(hwnd, GWL_STYLE))
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        results.append(
            {
                "hwnd": int(hwnd),
                "pid": int(win_pid.value),
                "class": cbuf.value,
                "title": tbuf.value,
                "rect": (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)),
                "w": w,
                "h": h,
                "caption": bool(style & WS_CAPTION),
            }
        )
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return results


def find_pet(pid: int) -> dict[str, Any] | None:
    for w in list_windows({pid}):
        if w["class"] == "TkTopLevel" and not w["caption"] and abs(w["w"] - w["h"]) <= 4 and w["w"] >= 140:
            return w
    return None


def find_dot(pid: int) -> dict[str, Any] | None:
    for w in list_windows({pid}):
        if w["class"] == "TkTopLevel" and not w["caption"] and 28 <= w["w"] <= 60 and 28 <= w["h"] <= 60:
            return w
    return None


def find_input(pid: int) -> dict[str, Any] | None:
    for w in list_windows({pid}):
        if w["class"] == "TkTopLevel" and w["caption"]:
            return w
    return None


def find_bubble(pid: int) -> dict[str, Any] | None:
    for w in list_windows({pid}):
        if w["class"] != "TkTopLevel" or w["caption"]:
            continue
        if abs(w["w"] - w["h"]) <= 4 and w["w"] >= 140:
            continue
        if w["w"] <= 60 and w["h"] <= 60:
            continue
        return w
    return None


def find_menu(pid: int) -> dict[str, Any] | None:
    for w in list_windows({pid}):
        if w["class"] == "#32768":
            return w
    return None


def find_dialog(pid: int) -> dict[str, Any] | None:
    for w in list_windows({pid}):
        if w["class"] == "#32770":
            return w
    return None


def get_ram_mb(pid: int) -> tuple[float, float] | None:
    hproc = kernel32.OpenProcess(0x1000 | 0x0010, False, int(pid))
    if not hproc:
        return None
    try:
        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(pmc)
        if not psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
            return None
        return (round(pmc.WorkingSetSize / 1048576.0, 2), round(pmc.PeakWorkingSetSize / 1048576.0, 2))
    finally:
        kernel32.CloseHandle(hproc)


def wait_for(fn, timeout: float = 12.0, interval: float = 0.12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = fn()
        if res:
            return res
        sleep(interval)
    return None


def wait_exit(proc: subprocess.Popen, timeout: float = 8.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return True
        sleep(0.1)
    return proc.poll() is not None


def spawn(exe: Path, env: dict[str, str]) -> subprocess.Popen:
    p = subprocess.Popen([str(exe)], env=env, cwd=str(exe.parent))
    _SPAWNED.append(p)
    return p


def kill_all_spawned() -> list[int]:
    killed: list[int] = []
    for p in _SPAWNED:
        if p.poll() is None:
            try:
                p.kill()
                p.wait(timeout=3.0)
                killed.append(p.pid)
            except Exception:
                pass
    return killed


def masked_shot(path: Path, bbox: tuple[int, int, int, int], pids: set[int], wa: tuple[int, int, int, int]) -> dict[str, Any]:
    """Grab bbox, paint pixels outside Pebble windows gray and the taskbar band dark gray."""
    sw = user32.GetSystemMetrics(SM_CXSCREEN)
    sh = user32.GetSystemMetrics(SM_CYSCREEN)
    l, t = max(0, bbox[0]), max(0, bbox[1])
    r, b = min(sw, bbox[2]), min(sh, bbox[3])
    img = ImageGrab.grab(bbox=(l, t, r, b), all_screens=False).convert("RGB")
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    own = list_windows(pids)
    for w in own:
        wr = w["rect"]
        md.rectangle([wr[0] - l, wr[1] - t, wr[2] - l - 1, wr[3] - t - 1], fill=255)
    gray = Image.new("RGB", img.size, BACKDROP_COLOR)
    out = Image.composite(img, gray, mask)
    od = ImageDraw.Draw(out)
    redactions = ["vùng ngoài cửa sổ Pebble tô xám"]
    if b > wa[3]:
        od.rectangle([0, max(0, wa[3] - t), out.width, out.height], fill=TASKBAR_MASK_COLOR)
        redactions.append("dải taskbar tô xám đậm (che icon/đồng hồ/tài khoản)")
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)
    return {"file": path.name, "bbox": (l, t, r, b), "redactions": redactions, "own_windows": len(own)}


def union_rect(rects: list[tuple[int, int, int, int]], pad: int = 16) -> tuple[int, int, int, int]:
    return (
        min(x[0] for x in rects) - pad,
        min(x[1] for x in rects) - pad,
        max(x[2] for x in rects) + pad,
        max(x[3] for x in rects) + pad,
    )


def query_links_ro(db_file: Path) -> list[tuple[str, str]]:
    if not db_file.exists():
        return []
    conn = sqlite3.connect(f"file:{db_file.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT a.display, b.display FROM concept_links l "
            "JOIN concepts a ON a.id = l.src_id JOIN concepts b ON b.id = l.dst_id"
        ).fetchall()
        return [(str(x[0]), str(x[1])) for x in rows]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def query_reply_links_ro(db_file: Path) -> list[tuple[str, str]]:
    if not db_file.exists():
        return []
    conn = sqlite3.connect(f"file:{db_file.as_posix()}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT input_norm, sentence FROM reply_links").fetchall()
        return [(str(x[0]), str(x[1])) for x in rows]
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def start_backdrop(wa: tuple[int, int, int, int]) -> subprocess.Popen:
    """Harness-owned plain gray window over the work area (6 px side margins -> never 'fullscreen')."""
    global _BACKDROP_HWND
    l, t, r, b = wa
    x, w = l + 6, (r - l) - 12
    y, h = t, (b - t)
    code = (
        "import tkinter as tk\n"
        "import ctypes\n"
        "try:\n ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))\n"
        "except Exception:\n pass\n"
        "r=tk.Tk(); r.overrideredirect(True); r.attributes('-topmost', True); r.configure(bg='#d8d8d8')\n"
        f"r.geometry('{w}x{h}+{x}+{y}')\n"
        "r.after(900000, r.destroy); r.mainloop()\n"
    )
    p = subprocess.Popen([sys.executable, "-c", code])
    _SPAWNED.append(p)
    win = wait_for(lambda: (list_windows({p.pid}) or [None])[0], timeout=6.0)
    _BACKDROP_HWND = win["hwnd"] if win else None
    return p


def place_backdrop_behind(pids: set[int]) -> None:
    """Place the plain #d8d8d8 backdrop directly beneath the lowest visible Pebble window."""
    if not _BACKDROP_HWND:
        return
    own = list_windows(pids)
    if not own:
        return
    # EnumWindows returns windows in top-to-bottom Z-order, so own[-1] is lowest Pebble window.
    anchor = own[-1]["hwnd"]
    user32.SetWindowPos(
        _BACKDROP_HWND,
        anchor,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )
    time.sleep(0.08)


def main(argv: list[str] | None = None) -> int:  # noqa: C901
    quick = "--quick" in (sys.argv[1:] if argv is None else argv)
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass
    exe = DEFAULT_EXE
    if not exe.exists():
        print(f"Missing exe: {exe}", file=sys.stderr)
        return 2
    for d in (DEFAULT_WORK_ROOT, DEFAULT_OUT_DIR):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    appdata = DEFAULT_WORK_ROOT / "appdata"
    appdata.mkdir(parents=True, exist_ok=True)
    out = DEFAULT_OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    env = clean_env(appdata)
    data_dir = appdata / "Pebble"
    db_file = data_dir / "mind.db"
    wa = get_work_area()
    sw = user32.GetSystemMetrics(SM_CXSCREEN)

    res: dict[str, Any] = {"exe": str(exe), "work_area": wa, "checks": {}, "shots": [], "aborted": False}
    proc: subprocess.Popen | None = None

    def shot(name: str, rects: list[tuple[int, int, int, int]], pids: set[int], pad: int = 18) -> None:
        place_backdrop_behind(pids)
        res["shots"].append(masked_shot(out / name, union_rect(rects, pad), pids, wa))

    def entry_point(inp: dict[str, Any]) -> tuple[int, int]:
        ir = inp["rect"]
        # input_row packs at the top (~y=ir[1]+54) when teach_frame is closed inside fixed-height input_win.
        return (ir[0] + 70, ir[1] + 54)

    def send_chat(text: str) -> dict[str, Any] | None:
        assert proc is not None
        inp = find_input(proc.pid)
        if inp is None:
            pet = find_pet(proc.pid)
            if pet is None:
                return None
            pr = pet["rect"]
            left_click((pr[0] + pr[2]) // 2, (pr[1] + pr[3]) // 2)
            inp = wait_for(lambda: find_input(proc.pid), timeout=4.0)
        if inp is None:
            return None
        # Raise input_win above any overlapping bubble by clicking its title bar right side.
        ir = inp["rect"]
        left_click(ir[2] - 70, ir[1] + 12)
        sleep(0.12)
        inp = find_input(proc.pid) or inp
        ex, ey = entry_point(inp)
        left_click(ex, ey)
        type_unicode(text)
        sleep(0.1)
        press_vk(VK_RETURN)
        sleep(0.8)
        return find_input(proc.pid) or inp

    def close_input() -> None:
        assert proc is not None
        inp = find_input(proc.pid)
        if inp is not None:
            ex, ey = entry_point(inp)
            left_click(ex, ey)
            press_vk(VK_ESCAPE)
            sleep(0.3)

    def pet_center() -> tuple[int, int]:
        assert proc is not None
        pet = find_pet(proc.pid)
        pr = pet["rect"]
        return ((pr[0] + pr[2]) // 2, (pr[1] + pr[3]) // 2)

    try:
        start_backdrop(wa)

        # 1. First launch
        t0 = time.monotonic()
        proc = spawn(exe, env)
        pet = wait_for(lambda: find_pet(proc.pid), timeout=25.0)
        res["startup_first_sec"] = round(time.monotonic() - t0, 2)
        if pet is None:
            res["checks"]["1"] = {"status": "FAIL", "detail": "không thấy cửa sổ pet"}
            return 1
        sleep(1.0)
        pet = find_pet(proc.pid) or pet
        has_console = any(w["class"] == "ConsoleWindowClass" for w in list_windows({proc.pid}))
        res["ram_first_mb"] = get_ram_mb(proc.pid)
        on_taskbar = abs(pet["rect"][3] - wa[3]) <= 40
        shot("01_mo_lan_dau.png", [pet["rect"], (pet["rect"][0], pet["rect"][1], pet["rect"][2], wa[3] + 30)], {proc.pid}, pad=30)
        res["checks"]["1"] = {
            "status": "PASS" if (db_file.exists() and not has_console and on_taskbar) else "FAIL",
            "db_created_in_appdata_pebble": db_file.exists(),
            "console_window": has_console,
            "pet_rect": pet["rect"],
            "work_area_bottom": wa[3],
            "dpi": int(user32.GetDpiForWindow(pet["hwnd"])),
        }

        # 2. Teach "mèo là động vật" + ask
        inp = send_chat("mèo là động vật")
        bub_teach = find_bubble(proc.pid)
        send_chat("mèo là gì?")
        sleep(0.3)
        bub = find_bubble(proc.pid)
        inp = find_input(proc.pid)
        rects = [find_pet(proc.pid)["rect"]] + ([bub["rect"]] if bub else []) + ([inp["rect"]] if inp else [])
        shot("02_chat_day.png", rects, {proc.pid})
        links = query_links_ro(db_file)
        taught = any(a.lower() == "mèo" and b.lower() == "động vật" for a, b in links)
        res["checks"]["2"] = {
            "status": "PASS" if (bub_teach is not None and bub is not None and taught) else "FAIL",
            "links_in_db": links,
            "note": "Nội dung câu trả lời kiểm bằng mắt trên 02_chat_day.png",
        }

        # 3. Dạy con -> Đúng / Sai rồi
        send_chat("mèo ơi")
        sleep(0.4)
        b1 = find_bubble(proc.pid)
        b1_rect = b1["rect"] if b1 else None
        teach_opened = False
        if b1:
            shot("03a_nut_day_con.png", [find_pet(proc.pid)["rect"], b1["rect"]], {proc.pid})
            left_click(b1["rect"][0] + 38, b1["rect"][3] - 18)  # "Dạy con"
            sleep(0.5)
            inp_t = find_input(proc.pid)
            if inp_t:
                teach_opened = inp_t["h"] > 90
            # _open_teach_box already focuses teach_entry; type directly without clicking bubble overlap.
            type_unicode("dạ con đây")
            sleep(0.12)
            press_vk(VK_RETURN)
            sleep(0.8)
        replies_after_teach = query_reply_links_ro(db_file)
        send_chat("mèo ơi")
        sleep(0.4)
        b2 = find_bubble(proc.pid)
        got_reply_buttons = b2 is not None and b2["h"] >= 50
        if b2:
            shot("03_nut_dung_sai.png", [find_pet(proc.pid)["rect"], b2["rect"]] + ([find_input(proc.pid)["rect"]] if find_input(proc.pid) else []), {proc.pid})
            left_click(b2["rect"][0] + 30, b2["rect"][3] - 18)  # "Đúng"
            sleep(0.8)
            b3 = find_bubble(proc.pid)
            if b3:
                shot("03b_sau_nut_dung.png", [find_pet(proc.pid)["rect"], b3["rect"]] + ([find_input(proc.pid)["rect"]] if find_input(proc.pid) else []), {proc.pid})

        # 3d. Right after clicking "Đúng" (without clicking inside Entry!), type directly -> must go to main entry,
        # NOT reply "Con không nhớ vừa nói gì.", AND bubble must sit above input_win with zero overlap.
        type_unicode("mèo là gì?")
        sleep(0.12)
        press_vk(VK_RETURN)
        sleep(0.8)
        b3d = find_bubble(proc.pid)
        inp3d = find_input(proc.pid)
        pet3d = find_pet(proc.pid)
        no_overlap_3d = bool(b3d and inp3d and b3d["rect"][3] <= inp3d["rect"][1] + 2)
        if b3d and inp3d and pet3d:
            shot("03d_khong_che_o_nhap.png", [pet3d["rect"], inp3d["rect"], b3d["rect"]], {proc.pid})
        res["checks"]["3d"] = {
            "status": "PASS" if (b3d is not None and inp3d is not None and no_overlap_3d and b3d["w"] < 160) else "FAIL",
            "bubble_rect": b3d["rect"] if b3d else None,
            "input_rect": inp3d["rect"] if inp3d else None,
            "input_height": inp3d["h"] if inp3d else None,
            "input_title": inp3d["title"] if inp3d else None,
            "no_overlap": no_overlap_3d,
            "note": "Kiểm bằng mắt 03d_khong_che_o_nhap.png: 'Mèo là động vật ạ.', không che ô nhập, tiêu đề 'Pebble'.",
        }

        send_chat("mèo ơi")
        sleep(0.4)
        b4 = find_bubble(proc.pid)
        sai_ok = False
        if b4 and b4["h"] >= 50:
            left_click(b4["rect"][0] + 78, b4["rect"][3] - 18)  # "Sai rồi"
            sleep(0.5)
            inp_sai = find_input(proc.pid)
            if inp_sai:
                shot("03c_nut_sai_roi.png", [find_pet(proc.pid)["rect"], inp_sai["rect"]], {proc.pid})
                sai_ok = inp_sai["h"] > 90
            # _open_teach_box already focuses teach_entry; type directly.
            type_unicode("dạ con nghe")
            sleep(0.12)
            press_vk(VK_RETURN)
            sleep(0.8)
        replies_final = query_reply_links_ro(db_file)
        res["checks"]["3"] = {
            "status": "PASS" if (got_reply_buttons and sai_ok) else "FAIL",
            "b1_rect": b1_rect,
            "b2_rect": b2["rect"] if b2 else None,
            "teach_opened": teach_opened,
            "reply_bubble_with_buttons": got_reply_buttons,
            "sai_roi_opened_teach_box": sai_ok,
            "replies_after_teach": replies_after_teach,
            "replies_final": replies_final,
            "note": "Nét mặt đổi: so sánh bằng mắt 03_nut_dung_sai.png và 03b_sau_nut_dung.png",
        }
        close_input()

        # 4. Drag high and release (3 tries)
        if not quick:
            drops: list[dict[str, Any]] = []
            for k in range(3):
                cx, cy = pet_center()
                drag_mouse(cx, cy, sw // 2 + (k - 1) * 220, 150, steps=16)
                ys: list[int] = []
                for i in range(30):
                    sleep(0.06)
                    pw = find_pet(proc.pid)
                    if pw:
                        ys.append(pw["rect"][1])
                        if k == 0 and i in (5, 12, 22):
                            shot(f"04_tha_roi_{i:02d}.png", [pw["rect"]], {proc.pid}, pad=40)
                sleep(3.4)
                pw = find_pet(proc.pid)
                drops.append({"delta_px": (max(ys) - min(ys)) if ys else 0, "end_bottom": pw["rect"][3] if pw else None})
            if find_pet(proc.pid):
                shot("04_tha_roi.png", [find_pet(proc.pid)["rect"]], {proc.pid}, pad=40)
            res["checks"]["4"] = {
                "status": "PASS" if all(d["delta_px"] >= 120 and d["end_bottom"] and abs(d["end_bottom"] - wa[3]) <= 4 for d in drops) else "FAIL",
                "drops": drops,
                "note": "Chỉ thao tác người dùng; biểu cảm té lấy theo cảm xúc lúc đó (không ép bằng debug).",
            }

            # 5. Left / right edges
            cx, cy = pet_center()
            drag_mouse(cx, cy, 40, 300, steps=16)
            sleep(3.8)
            pl = find_pet(proc.pid)
            cx, cy = pet_center()
            drag_mouse(cx, cy, sw - 40, 300, steps=20)
            sleep(3.8)
            pr_ = find_pet(proc.pid)
            ok5 = bool(pl and pr_ and pl["rect"][0] >= wa[0] - 2 and pr_["rect"][2] <= wa[2] + 2 and abs(pl["rect"][3] - wa[3]) <= 4 and abs(pr_["rect"][3] - wa[3]) <= 4)
            res["checks"]["5"] = {"status": "PASS" if ok5 else "FAIL", "left": pl["rect"] if pl else None, "right": pr_["rect"] if pr_ else None}

            # 6. Chat popup during fall
            cx, cy = pet_center()
            drag_mouse(cx, cy, sw // 2, 120, steps=14)
            sleep(0.12)
            pw = find_pet(proc.pid)
            follow = None
            if pw:
                pr2 = pw["rect"]
                left_click((pr2[0] + pr2[2]) // 2, (pr2[1] + pr2[3]) // 2)
                i1 = find_input(proc.pid)
                sleep(1.5)
                i2 = find_input(proc.pid)
                p2 = find_pet(proc.pid)
                follow = {"input_before": i1["rect"] if i1 else None, "input_after": i2["rect"] if i2 else None, "pet_after": p2["rect"] if p2 else None}
            res["checks"]["6"] = {
                "status": "cần người thử tay",
                "detail": "Bấm trúng pet giữa lúc rơi (<1 s) bằng SendInput không ổn định; ghi lại số liệu tham khảo.",
                "observed": follow,
            }
            sleep(3.0)
            close_input()

        # 10. Right-click menu (user mode)
        cx, cy = pet_center()
        right_click(cx, cy)
        menu = wait_for(lambda: find_menu(proc.pid), timeout=3.0)
        if menu:
            shot("05_menu_chuot_phai.png", [menu["rect"], find_pet(proc.pid)["rect"]], {proc.pid})
        press_vk(VK_ESCAPE)
        sleep(0.3)
        res["checks"]["10"] = {
            "status": "PASS" if menu else "FAIL",
            "note": "Kiểm bằng mắt 05_menu_chuot_phai.png: có 'Pebble v0.5.0', không có 'Bảng debug'.",
        }

        if not quick:
            # 11. Hide pet + restore dot
            cx, cy = pet_center()
            right_click(cx, cy)
            dot = None
            restored = None
            if wait_for(lambda: find_menu(proc.pid), timeout=3.0):
                for _ in range(8):
                    press_vk(VK_DOWN)
                press_vk(VK_RETURN)
                sleep(0.5)
                hidden_ok = find_pet(proc.pid) is None
                dot = wait_for(lambda: find_dot(proc.pid), timeout=3.0)
                if dot:
                    dr = dot["rect"]
                    shot("07_an_pet_cham_tron.png", [dr, (dr[0], dr[1], dr[2], wa[3] + 20)], {proc.pid}, pad=60)
                    left_click((dr[0] + dr[2]) // 2, (dr[1] + dr[3]) // 2)
                    restored = wait_for(lambda: find_pet(proc.pid), timeout=3.0)
            else:
                hidden_ok = False
            res["checks"]["11"] = {
                "status": "PASS" if (hidden_ok and dot and restored) else "FAIL",
                "pet_hidden": hidden_ok,
                "dot_rect": dot["rect"] if dot else None,
                "dot_bottom_right": bool(dot and dot["rect"][0] > (wa[0] + wa[2]) // 2 and dot["rect"][1] > (wa[1] + wa[3]) // 2),
                "restored": restored is not None,
            }

            # 9. Second instance
            proc2 = spawn(exe, env)
            dlg = wait_for(lambda: find_dialog(proc2.pid), timeout=15.0)
            if dlg:
                shot("06_hop_thoai_lan_hai.png", [dlg["rect"]], {proc2.pid}, pad=0)
                dr = dlg["rect"]
                left_click(dr[0] + 80, dr[1] + 14)
                press_vk(VK_RETURN)
            exited2 = wait_exit(proc2, timeout=6.0)
            pets_alive = 1 if find_pet(proc.pid) else 0
            res["checks"]["9"] = {
                "status": "PASS" if (dlg and exited2 and pets_alive == 1) else "FAIL",
                "dialog_title": dlg["title"] if dlg else None,
                "second_exited": exited2,
                "pets_alive": pets_alive,
            }

        # 7. "sao lưu" then "thoát"
        send_chat("sao lưu")
        sleep(0.5)
        bub = find_bubble(proc.pid)
        if bub:
            shot("08_sao_luu.png", [find_pet(proc.pid)["rect"], bub["rect"]] + ([find_input(proc.pid)["rect"]] if find_input(proc.pid) else []), {proc.pid})
        baks = sorted(p.name for p in (data_dir / "backups").glob("*.bak-*")) if (data_dir / "backups").exists() else []
        res["ram_after_use_mb"] = get_ram_mb(proc.pid)
        send_chat("thoát")
        exited = wait_exit(proc, timeout=8.0)
        res["checks"]["7"] = {"status": "PASS" if (baks and exited) else "FAIL", "backup_files": baks, "exited_on_thoat": exited}

        # 8. Relaunch (warm) and remember
        t1 = time.monotonic()
        proc = spawn(exe, env)
        pet = wait_for(lambda: find_pet(proc.pid), timeout=20.0)
        res["startup_warm_sec"] = round(time.monotonic() - t1, 2)
        remembered = any(a.lower() == "mèo" and b.lower() == "động vật" for a, b in query_links_ro(db_file))
        bub = None
        if pet:
            sleep(0.8)
            send_chat("mèo là gì?")
            sleep(0.3)
            bub = find_bubble(proc.pid)
            if bub:
                shot("09_mo_lai_van_nho.png", [find_pet(proc.pid)["rect"], bub["rect"]] + ([find_input(proc.pid)["rect"]] if find_input(proc.pid) else []), {proc.pid})
            send_chat("thoát")
        wait_exit(proc, timeout=8.0)
        res["checks"]["8"] = {"status": "PASS" if (pet and remembered and bub) else "FAIL", "remembered_in_db": remembered}

        if not quick:
            # 12. Delete mind.db while closed, relaunch
            for suffix in ("", "-wal", "-shm"):
                p = Path(str(db_file) + suffix)
                if p.exists():
                    p.unlink()
            proc = spawn(exe, env)
            pet = wait_for(lambda: find_pet(proc.pid), timeout=20.0)
            recreated = db_file.exists()
            if pet:
                sleep(0.6)
                send_chat("thoát")
            ex12 = wait_exit(proc, timeout=8.0)
            res["checks"]["12"] = {"status": "PASS" if (pet and recreated and ex12) else "FAIL", "db_recreated": recreated}

            # 13. Uninstall simulation on a copy of the install folder
            inst = DEFAULT_WORK_ROOT / "install_copy" / "Pebble"
            shutil.copytree(exe.parent, inst)
            proc = spawn(inst / "Pebble.exe", env)
            pet = wait_for(lambda: find_pet(proc.pid), timeout=20.0)
            if pet:
                sleep(0.6)
                send_chat("thoát")
            ex13 = wait_exit(proc, timeout=8.0)
            sleep(0.5)
            shutil.rmtree(inst.parent, ignore_errors=True)
            shutil.rmtree(data_dir, ignore_errors=True)
            alive = [p.pid for p in _SPAWNED if p.poll() is None and p.args and str(p.args[0]).lower().endswith("pebble.exe")]
            res["checks"]["13"] = {
                "status": "PASS" if (ex13 and not inst.exists() and not data_dir.exists() and not alive) else "FAIL",
                "install_removed": not inst.exists(),
                "appdata_pebble_removed": not data_dir.exists(),
                "pebble_processes_alive": alive,
            }
            res["checks"]["F11"] = {"status": "cần người thử tay", "detail": "F11 trong trình duyệt/game thật khi pet đứng trên taskbar."}
        return 0
    except E2EAborted as exc:
        res["aborted"] = True
        res["abort_reason"] = str(exc)
        print(f"ĐÃ DỪNG GIỮA CHỪNG: {exc}", file=sys.stderr)
        return 3
    finally:
        res["killed_on_cleanup"] = kill_all_spawned()
        (out / "report.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
