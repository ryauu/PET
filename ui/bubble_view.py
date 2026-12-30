"""Comic-style speech bubble geometry, text truncation, state machine, and Canvas renderer (no SQL)."""

from __future__ import annotations

import math
import os
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from ui import ui_config as cfg

if TYPE_CHECKING:
    import tkinter as tk
    from tkinter import font as tkfont


# ---------------------------------------------------------------------------
# Win32 WS_EX_NOACTIVATE helper (optional, Windows only, safe fallback)
# ---------------------------------------------------------------------------

def _get_win32_window_style_api():
    """Return (user32, get_wl, set_wl, hwnd_type) with explicit 64-bit argtypes/restype."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        get_wl = user32.GetWindowLongPtrW
        set_wl = user32.SetWindowLongPtrW
        long_ptr = ctypes.c_longlong
    else:
        get_wl = user32.GetWindowLongW
        set_wl = user32.SetWindowLongW
        long_ptr = ctypes.c_long

    get_wl.argtypes = [wintypes.HWND, ctypes.c_int]
    get_wl.restype = long_ptr
    set_wl.argtypes = [wintypes.HWND, ctypes.c_int, long_ptr]
    set_wl.restype = long_ptr
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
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
    return user32, get_wl, set_wl


def _resolve_root_hwnd(user32, win: object) -> int:
    raw = int(win.winfo_id())  # type: ignore[attr-defined]
    ga_root = 2
    root_hwnd = int(user32.GetAncestor(raw, ga_root) or 0)
    return root_hwnd if root_hwnd != 0 else raw


def apply_noactivate(win: object) -> bool:
    """Apply WS_EX_NOACTIVATE to a Windows Tk Toplevel so showing/clicking avoids stealing focus."""
    if os.name != "nt":
        return False
    try:
        gwl_exstyle = -20
        ws_ex_noactivate = 0x08000000
        swp_flags = 0x0002 | 0x0001 | 0x0004 | 0x0010 | 0x0020  # NOMOVE|NOSIZE|NOZORDER|NOACTIVATE|FRAMECHANGED
        user32, get_wl, set_wl = _get_win32_window_style_api()
        hwnd = _resolve_root_hwnd(user32, win)
        if not hwnd:
            return False
        ex_style = int(get_wl(hwnd, gwl_exstyle))
        if not (ex_style & ws_ex_noactivate):
            set_wl(hwnd, gwl_exstyle, ex_style | ws_ex_noactivate)
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, swp_flags)
        return bool(int(get_wl(hwnd, gwl_exstyle)) & ws_ex_noactivate)
    except Exception:
        return False


def has_noactivate_style(win: object) -> bool:
    """Return True if the top-level HWND currently has WS_EX_NOACTIVATE set (Windows only)."""
    if os.name != "nt":
        return False
    try:
        gwl_exstyle = -20
        ws_ex_noactivate = 0x08000000
        user32, get_wl, _set_wl = _get_win32_window_style_api()
        hwnd = _resolve_root_hwnd(user32, win)
        if not hwnd:
            return False
        return bool(int(get_wl(hwnd, gwl_exstyle)) & ws_ex_noactivate)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Pure comic bubble polygon & tail placement math
# ---------------------------------------------------------------------------

def compute_tail_placement(
    pet_x: int,
    pet_y: int,
    pet_w: int,
    pet_h: int,
    bx: int,
    by: int,
    bw: int,
    bh: int,
) -> tuple[str, float]:
    """Choose tail side ('bottom'/'top') and clamped horizontal anchor ratio [0.18, 0.82]."""
    pet_cy = float(pet_y) + float(pet_h) * 0.5
    bub_cy = float(by) + float(bh) * 0.5
    tail_side = "bottom" if bub_cy <= pet_cy else "top"
    pet_cx = float(pet_x) + float(pet_w) * 0.5
    raw_ratio = (pet_cx - float(bx)) / max(1.0, float(bw))
    anchor_ratio = min(0.82, max(0.18, raw_ratio))
    return tail_side, anchor_ratio


def _arc_points(
    cx: float,
    cy: float,
    radius: float,
    start_deg: float,
    end_deg: float,
    steps: int,
) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    n = max(1, int(steps))
    for i in range(n + 1):
        ang = math.radians(start_deg + (end_deg - start_deg) * (i / n))
        pts.append((cx + math.cos(ang) * radius, cy + math.sin(ang) * radius))
    return pts


def build_rounded_rect_tail_polygon(
    body_w: float,
    body_h: float,
    *,
    radius: float = cfg.BUBBLE_CORNER_RADIUS,
    tail_side: str = "bottom",
    tail_anchor_x: float | None = None,
    tail_width: float = cfg.BUBBLE_TAIL_WIDTH,
    tail_height: float = cfg.BUBBLE_TAIL_HEIGHT,
    border_pad: float = 3.0,
    corner_steps: int = cfg.BUBBLE_CORNER_STEPS,
) -> tuple[list[float], tuple[float, float, float, float]]:
    """Build a single closed rounded-rect + seamless pointed tail polygon (flat coordinates).

    Returns (flat_points, body_rect) where body_rect = (x0, y0, x1, y1).
    """
    bw = max(24.0, float(body_w))
    bh = max(20.0, float(body_h))
    pad = max(1.0, float(border_pad))
    th = max(4.0, float(tail_height))
    tw = max(6.0, float(tail_width))
    r = max(2.0, min(float(radius), bw * 0.5 - 2.0, bh * 0.5 - 2.0))
    side = "top" if tail_side == "top" else "bottom"

    x0 = pad
    x1 = pad + bw
    if side == "top":
        y0 = pad + th
        y1 = y0 + bh
    else:
        y0 = pad
        y1 = y0 + bh

    half_tw = tw * 0.5
    min_tx = x0 + r + half_tw + 1.0
    max_tx = x1 - r - half_tw - 1.0
    if min_tx > max_tx:
        tx = (x0 + x1) * 0.5
        half_tw = max(3.0, min(half_tw, (x1 - x0 - 2.0 * r) * 0.45))
    else:
        desired_tx = (x0 + bw * 0.5) if tail_anchor_x is None else float(tail_anchor_x)
        tx = min(max_tx, max(min_tx, desired_tx))

    pts: list[tuple[float, float]] = []
    # Top-left corner (180 -> 270 deg)
    pts.extend(_arc_points(x0 + r, y0 + r, r, 180.0, 270.0, corner_steps))
    if side == "top":
        pts.append((tx - half_tw, y0))
        pts.append((tx, y0 - th))
        pts.append((tx + half_tw, y0))
    # Top-right corner (270 -> 360 deg)
    pts.extend(_arc_points(x1 - r, y0 + r, r, 270.0, 360.0, corner_steps))
    # Bottom-right corner (0 -> 90 deg)
    pts.extend(_arc_points(x1 - r, y1 - r, r, 0.0, 90.0, corner_steps))
    if side == "bottom":
        pts.append((tx + half_tw, y1))
        pts.append((tx, y1 + th))
        pts.append((tx - half_tw, y1))
    # Bottom-left corner (90 -> 180 deg)
    pts.extend(_arc_points(x0 + r, y1 - r, r, 90.0, 180.0, corner_steps))

    flat: list[float] = []
    for px, py in pts:
        flat.append(round(px, 2))
        flat.append(round(py, 2))
    return flat, (x0, y0, x1, y1)


# ---------------------------------------------------------------------------
# Text wrapping & truncation (real font.measure with approx fallback)
# ---------------------------------------------------------------------------

def _wrap_paragraph_measure(
    paragraph: str,
    max_width_px: int,
    measure_fn: Callable[[str], int],
) -> list[str]:
    if not paragraph:
        return [""]
    words = paragraph.split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        if not word:
            continue
        candidate = word if not cur else f"{cur} {word}"
        if measure_fn(candidate) <= max_width_px:
            cur = candidate
            continue
        if cur:
            lines.append(cur)
            cur = ""
        if measure_fn(word) <= max_width_px:
            cur = word
        else:
            # Break single overlong token by character
            chunk = ""
            for ch in word:
                test_chunk = chunk + ch
                if chunk and measure_fn(test_chunk) > max_width_px:
                    lines.append(chunk)
                    chunk = ch
                else:
                    chunk = test_chunk
            cur = chunk
    if cur:
        lines.append(cur)
    return lines or [""]


def _wrap_paragraph_approx(paragraph: str, approx_chars: int) -> list[str]:
    limit = max(4, int(approx_chars))
    if not paragraph:
        return [""]
    words = paragraph.split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        if not word:
            continue
        candidate = word if not cur else f"{cur} {word}"
        if len(candidate) <= limit:
            cur = candidate
            continue
        if cur:
            lines.append(cur)
            cur = ""
        if len(word) <= limit:
            cur = word
        else:
            for idx in range(0, len(word), limit):
                part = word[idx : idx + limit]
                if idx + limit < len(word):
                    lines.append(part)
                else:
                    cur = part
    if cur:
        lines.append(cur)
    return lines or [""]


def _fit_ellipsis_on_last_line(
    line: str,
    *,
    max_width_px: int | None,
    measure_fn: Callable[[str], int] | None,
    max_chars_remaining: int,
) -> str:
    """Trim line (preferring word boundary) so line + '…' fits char & pixel limits."""
    ellipsis = "…"
    allowed = max(0, max_chars_remaining)
    base = line.rstrip()
    if len(base) > allowed:
        cut = base[:allowed]
        sp = cut.rfind(" ")
        if sp >= max(1, len(cut) // 2):
            base = cut[:sp].rstrip()
        else:
            base = cut.rstrip()

    if measure_fn is not None and max_width_px is not None and max_width_px > 0:
        while base and measure_fn(base + ellipsis) > max_width_px:
            sp = base.rfind(" ")
            if sp > 0 and measure_fn(base[:sp].rstrip() + ellipsis) <= max_width_px:
                base = base[:sp].rstrip()
                break
            base = base[:-1].rstrip()
    return base + ellipsis


def truncate_bubble_text(
    text: str,
    *,
    max_lines: int = cfg.BUBBLE_MAX_LINES,
    max_chars: int = cfg.BUBBLE_MAX_CHARS,
    max_width_px: int | None = None,
    measure_fn: Callable[[str], int] | None = None,
    approx_chars_per_line: int = cfg.BUBBLE_APPROX_CHARS_PER_LINE,
) -> tuple[str, bool]:
    """Wrap and cap bubble text to max_lines & max_chars, returning (display_text, was_truncated)."""
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return "", False

    max_l = max(1, int(max_lines))
    max_c = max(2, int(max_chars))
    use_measure = measure_fn is not None and max_width_px is not None and max_width_px > 0

    wrapped: list[str] = []
    for raw_para in normalized.split("\n"):
        para = " ".join(raw_para.split())
        if use_measure:
            wrapped.extend(_wrap_paragraph_measure(para, int(max_width_px), measure_fn))  # type: ignore[arg-type]
        else:
            wrapped.extend(_wrap_paragraph_approx(para, approx_chars_per_line))

    while len(wrapped) > 1 and not wrapped[-1]:
        wrapped.pop()

    joined_full = "\n".join(wrapped)
    if len(wrapped) <= max_l and len(joined_full) <= max_c:
        return joined_full, False

    kept: list[str] = []
    used_chars = 0
    for idx, line in enumerate(wrapped):
        if idx >= max_l:
            break
        sep = 1 if kept else 0
        if used_chars + sep + len(line) > (max_c - 1):
            remaining = (max_c - 1) - used_chars - sep
            last = _fit_ellipsis_on_last_line(
                line,
                max_width_px=max_width_px if use_measure else None,
                measure_fn=measure_fn if use_measure else None,
                max_chars_remaining=remaining,
            )
            if not kept and not last.strip("…"):
                last = "…"
            if last != "…" or not kept:
                kept.append(last)
            else:
                # Backtrack onto previous line cleanly
                prev = kept.pop()
                used_prev = used_chars - len(prev) - (1 if kept else 0)
                prev_rem = (max_c - 1) - used_prev - (1 if kept else 0)
                kept.append(
                    _fit_ellipsis_on_last_line(
                        prev,
                        max_width_px=max_width_px if use_measure else None,
                        measure_fn=measure_fn if use_measure else None,
                        max_chars_remaining=prev_rem,
                    )
                )
            return "\n".join(kept), True
        kept.append(line)
        used_chars += sep + len(line)

    # Cut occurred solely due to max_lines
    if kept:
        last_line = kept.pop()
        sep_prev = 1 if kept else 0
        used_prev = used_chars - len(last_line) - sep_prev
        remaining = (max_c - 1) - used_prev - sep_prev
        kept.append(
            _fit_ellipsis_on_last_line(
                last_line,
                max_width_px=max_width_px if use_measure else None,
                measure_fn=measure_fn if use_measure else None,
                max_chars_remaining=remaining,
            )
        )
    else:
        kept.append("…")
    return "\n".join(kept), True


# ---------------------------------------------------------------------------
# Display duration & injectable-clock bubble state machine
# ---------------------------------------------------------------------------

def compute_bubble_duration_ms(
    text: str,
    *,
    has_actions: bool,
    action_hold_ms: int = cfg.BUBBLE_ACTION_HOLD_MS,
) -> int:
    """Compute bubble display duration (ms).

    - Normal bubbles: clamp(BUBBLE_BASE_MS + len(text) * BUBBLE_MS_PER_CHAR, MIN, MAX)
    - Context-action bubbles: hold >= BUBBLE_ACTION_HOLD_MS (30 s) before fade starts
      (engine commands /dung, /sai, /giu, /chieu keep CORRECTION_TTL_SECONDS = 60.0 s).
    """
    if has_actions:
        return max(int(action_hold_ms), int(cfg.BUBBLE_MIN_MS))
    raw = int(cfg.BUBBLE_BASE_MS) + len(str(text or "")) * int(cfg.BUBBLE_MS_PER_CHAR)
    return max(int(cfg.BUBBLE_MIN_MS), min(int(cfg.BUBBLE_MAX_MS), raw))


def compute_hold_and_fade_ms(
    text: str,
    *,
    has_actions: bool,
    action_hold_ms: int = cfg.BUBBLE_ACTION_HOLD_MS,
    fade_ms: int = cfg.BUBBLE_FADE_DURATION_MS,
) -> tuple[int, int]:
    """Return (hold_ms, fade_ms) where hold_ms runs at alpha=1.0 before fading over fade_ms."""
    f_ms = max(1, int(fade_ms))
    if has_actions:
        return max(int(action_hold_ms), int(cfg.BUBBLE_MIN_MS)), f_ms
    total = compute_bubble_duration_ms(text, has_actions=False)
    return max(0, total - f_ms), f_ms


class BubbleStateController:
    """Pure state machine for comic bubble visibility, hover hold, fade-out, and Q5 clicks.

    Time is always injected via `clock` (or explicit `now` args) so tests never sleep.
    """

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._clock = clock if clock is not None else time.monotonic
        self.state: str = "hidden"
        self.alpha: float = 1.0
        self.show_close_x: bool = False
        self.has_actions: bool = False
        self.hold_ms: int = cfg.BUBBLE_MIN_MS - cfg.BUBBLE_FADE_DURATION_MS
        self.fade_ms: int = cfg.BUBBLE_FADE_DURATION_MS
        self.phase_start_sec: float = 0.0

    def _now(self, now: float | None) -> float:
        return float(self._clock() if now is None else now)

    def show(
        self,
        text: str,
        *,
        has_actions: bool = False,
        now: float | None = None,
    ) -> int:
        """Show a new bubble (replacing any active/fading one) and return hold_ms."""
        hold_ms, fade_ms = compute_hold_and_fade_ms(text, has_actions=has_actions)
        self.state = "shown"
        self.alpha = 1.0
        self.show_close_x = False
        self.has_actions = bool(has_actions)
        self.hold_ms = hold_ms
        self.fade_ms = fade_ms
        self.phase_start_sec = self._now(now)
        return hold_ms

    def on_hover_enter(self, now: float | None = None) -> bool:
        """Pause fade / hold timer, restore alpha=1.0, and reveal corner × button."""
        if self.state == "hidden":
            return False
        self.state = "hover_hold"
        self.alpha = 1.0
        self.show_close_x = True
        self.phase_start_sec = self._now(now)
        return True

    def on_hover_leave(self, now: float | None = None) -> int | None:
        """Hide corner × and restart the hold countdown from scratch."""
        if self.state != "hover_hold":
            return None
        self.state = "shown"
        self.alpha = 1.0
        self.show_close_x = False
        self.phase_start_sec = self._now(now)
        return self.hold_ms

    def begin_fade(self, now: float | None = None) -> bool:
        """Transition from shown -> fading."""
        if self.state != "shown":
            return False
        self.state = "fading"
        self.alpha = 1.0
        self.phase_start_sec = self._now(now)
        return True

    def step_fade(self, now: float | None = None) -> tuple[float, bool]:
        """Advance fade-out and return (alpha, is_done)."""
        if self.state != "fading":
            return self.alpha, False
        elapsed_ms = max(0.0, (self._now(now) - self.phase_start_sec) * 1000.0)
        if elapsed_ms >= float(self.fade_ms):
            self.state = "hidden"
            self.alpha = 0.0
            self.show_close_x = False
            self.has_actions = False
            return 0.0, True
        self.alpha = max(0.0, min(1.0, 1.0 - elapsed_ms / float(self.fade_ms)))
        return self.alpha, False

    def on_body_click(self) -> bool:
        """Q5: clicking body closes normal bubbles; action bubbles ignore body clicks."""
        if self.state == "hidden" or self.has_actions:
            return False
        self.hide()
        return True

    def consume_actions(self, text: str, now: float | None = None) -> int | None:
        """Strip action state after one click and revert bubble to normal 4-12s duration."""
        if self.state == "hidden" or not self.has_actions:
            return None
        hold_ms, fade_ms = compute_hold_and_fade_ms(text, has_actions=False)
        self.has_actions = False
        self.hold_ms = hold_ms
        self.fade_ms = fade_ms
        self.alpha = 1.0
        self.phase_start_sec = self._now(now)
        if self.state == "hover_hold":
            return None
        self.state = "shown"
        return hold_ms

    def on_close_click(self) -> bool:
        """Q5: clicking × always closes both normal and action bubbles."""
        if self.state == "hidden":
            return False
        self.hide()
        return True

    def hide(self) -> None:
        """Reset bubble state to hidden."""
        self.state = "hidden"
        self.alpha = 1.0
        self.show_close_x = False
        self.has_actions = False


# ---------------------------------------------------------------------------
# Shared Tkinter Canvas comic bubble renderer (used by PetBodyWindow & preview)
# ---------------------------------------------------------------------------

def render_comic_bubble_canvas(
    canvas: tk.Canvas,
    display_text: str,
    *,
    font: tkfont.Font,
    dpi_scale: float = 1.0,
    tail_side: str = "bottom",
    tail_anchor_ratio: float = 0.5,
    show_close_x: bool = False,
    actions_widget: tk.Widget | None = None,
    actions_size: tuple[int, int] = (0, 0),
    on_body_click: Callable[[object], object] | None = None,
    on_close_click: Callable[[object], object] | None = None,
    on_close_enter: Callable[[object], object] | None = None,
    on_close_leave: Callable[[object], object] | None = None,
) -> dict[str, object]:
    """Render comic rounded-rect + tail bubble onto canvas, keeping text/buttons on cream fill.

    Returns layout metadata dict with total_w, total_h, body_rect, close_rect, text_bbox.
    """
    scale = max(0.5, float(dpi_scale))
    border_w = max(2, round(cfg.BUBBLE_BORDER_WIDTH * scale))
    border_pad = float(max(2, math.ceil(border_w * 0.5) + 1))
    radius = round(cfg.BUBBLE_CORNER_RADIUS * scale)
    tail_w = round(cfg.BUBBLE_TAIL_WIDTH * scale)
    tail_h = round(cfg.BUBBLE_TAIL_HEIGHT * scale)
    pad_x = round(cfg.BUBBLE_PAD_X * scale)
    pad_y = round(cfg.BUBBLE_PAD_Y * scale)
    min_w = round(cfg.BUBBLE_MIN_WIDTH * scale)
    close_size = max(16, round(cfg.BUBBLE_CLOSE_BTN_SIZE * scale))
    close_gap = round(6 * scale)
    act_top_gap = round(8 * scale)

    lines = display_text.split("\n") if display_text else [""]
    text_w = max((int(font.measure(ln)) for ln in lines), default=0)
    linespace = int(font.metrics("linespace"))
    # Slight extra vertical cushion so tall stacked Vietnamese diacritics never clip.
    line_extra = max(2, round(2 * scale))
    text_h = max(linespace, len(lines) * linespace + max(0, len(lines) - 1) * line_extra)

    act_w, act_h = int(actions_size[0]), int(actions_size[1])
    has_actions = act_w > 0 and act_h > 0

    content_w = max(text_w + close_size + close_gap, act_w if has_actions else 0)
    body_w = max(min_w, content_w + 2 * pad_x)
    content_h = text_h + (act_top_gap + act_h if has_actions else 0)
    body_h = max(close_size + 2 * pad_y, content_h + 2 * pad_y)

    total_w = int(math.ceil(body_w + 2.0 * border_pad))
    total_h = int(math.ceil(body_h + tail_h + 2.0 * border_pad))
    anchor_x = border_pad + body_w * min(0.82, max(0.18, float(tail_anchor_ratio)))

    poly_pts, body_rect = build_rounded_rect_tail_polygon(
        body_w,
        body_h,
        radius=radius,
        tail_side=tail_side,
        tail_anchor_x=anchor_x,
        tail_width=tail_w,
        tail_height=tail_h,
        border_pad=border_pad,
        corner_steps=cfg.BUBBLE_CORNER_STEPS,
    )
    x0, y0, x1, y1 = body_rect

    canvas.delete("bubble_shape")
    canvas.configure(width=total_w, height=total_h, bg=cfg.TRANSPARENT_KEY)

    canvas.create_polygon(
        *poly_pts,
        fill=cfg.COLOR_BUBBLE_BG,
        outline=cfg.BUBBLE_OUTLINE_COLOR,
        width=border_w,
        joinstyle="miter",
        tags=("bubble_shape", "bubble_body"),
    )

    text_x = x0 + pad_x
    text_y = y0 + pad_y
    canvas.create_text(
        text_x,
        text_y,
        text=display_text,
        anchor="nw",
        justify="left",
        fill=cfg.COLOR_BUBBLE_FG,
        font=font,
        tags=("bubble_shape", "bubble_text"),
    )

    if actions_widget is not None and has_actions:
        act_x = x0 + pad_x
        act_y = text_y + text_h + act_top_gap
        canvas.create_window(
            act_x,
            act_y,
            window=actions_widget,
            anchor="nw",
            tags=("bubble_shape", "bubble_actions_win"),
        )

    # Corner × button strictly inside top-right opaque cream corner (never on TRANSPARENT_KEY).
    cx1 = x1 - max(6, round(radius * 0.55))
    cx0 = cx1 - close_size
    cy0 = y0 + max(6, round(radius * 0.45))
    cy1 = cy0 + close_size
    close_state = "normal" if show_close_x else "hidden"
    canvas.create_rectangle(
        cx0,
        cy0,
        cx1,
        cy1,
        fill=cfg.BUBBLE_CLOSE_BG,
        outline=cfg.BUBBLE_PILL_BORDER,
        width=1,
        state=close_state,
        tags=("bubble_shape", "bubble_close_x", "bubble_close_x_bg"),
    )
    canvas.create_text(
        (cx0 + cx1) * 0.5,
        (cy0 + cy1) * 0.5 - 0.5,
        text="×",
        fill=cfg.BUBBLE_CLOSE_FG,
        font=(cfg.BUBBLE_FONT_FAMILY, -max(11, round(13 * scale)), "bold"),
        state=close_state,
        tags=("bubble_shape", "bubble_close_x", "bubble_close_x_lbl"),
    )

    if on_body_click is not None:
        canvas.tag_bind("bubble_body", "<Button-1>", on_body_click)
        canvas.tag_bind("bubble_text", "<Button-1>", on_body_click)
    if on_close_click is not None:
        canvas.tag_bind("bubble_close_x", "<Button-1>", on_close_click)
    if on_close_enter is not None:
        canvas.tag_bind("bubble_close_x", "<Enter>", on_close_enter)
    if on_close_leave is not None:
        canvas.tag_bind("bubble_close_x", "<Leave>", on_close_leave)

    return {
        "total_w": total_w,
        "total_h": total_h,
        "body_rect": body_rect,
        "close_rect": (cx0, cy0, cx1, cy1),
        "text_bbox": (text_x, text_y, text_x + text_w, text_y + text_h),
        "tail_side": tail_side,
        "tail_anchor_ratio": tail_anchor_ratio,
        "tail_anchor_x": anchor_x,
    }
