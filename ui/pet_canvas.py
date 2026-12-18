"""Pure geometry helpers and 6-layer flat Tkinter Canvas pet renderer (no SQL)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from core.body_state import BodyState
from ui import ui_config as cfg

if TYPE_CHECKING:
    import tkinter as tk

SUPPORTED_EXPRESSIONS = frozenset(
    {
        "scared",
        "sulking",
        "hurt",
        "sad",
        "neutral",
        "excited",
        "proud",
        "curious",
        "happy",
    }
)
SUPPORTED_EYES = frozenset(
    {
        "wide_shaky",
        "glare_side",
        "teary",
        "downcast",
        "normal",
        "sparkle_wide",
        "confident_smile",
        "wide_tilt",
        "happy_arc",
        "droopy",
    }
)
SUPPORTED_MOUTHS = frozenset(
    {
        "tremble",
        "pout",
        "frown_small",
        "frown",
        "neutral",
        "big_grin",
        "proud_smile",
        "small_o",
        "smile",
        "soft_sigh",
    }
)
SUPPORTED_POSTURES = frozenset(
    {
        "cower",
        "turned_away",
        "hunched",
        "drooped",
        "upright",
        "bouncy",
        "chest_up",
        "lean_forward",
        "upright_relaxed",
        "slouched",
        "tense",
    }
)
SUPPORTED_BROWS = frozenset(
    {
        "raised_fear",
        "furrowed_angry",
        "upturned_sad",
        "drooped",
        "neutral",
        "raised_excited",
        "confident",
        "one_raised",
        "relaxed",
        "wary",
    }
)
SUPPORTED_AURAS = frozenset({"none", "warm_calm"})


def clamp_position(
    x: int,
    y: int,
    width: int,
    height: int,
    work_area: tuple[int, int, int, int],
) -> tuple[int, int]:
    """Clamp rectangle (x, y, width, height) strictly inside work_area (l, t, r, b)."""
    left, top, right, bottom = work_area
    max_x = max(left, right - int(width))
    max_y = max(top, bottom - int(height))
    clamped_x = min(max(int(x), left), max_x)
    clamped_y = min(max(int(y), top), max_y)
    return clamped_x, clamped_y


def compute_bubble_position(
    pet_x: int,
    pet_y: int,
    pet_w: int,
    pet_h: int,
    bub_w: int,
    bub_h: int,
    work_area: tuple[int, int, int, int],
) -> tuple[int, int]:
    """Place bubble above pet by default, flipping below when near top of work area."""
    left, top, right, bottom = work_area
    raw_x = int(pet_x) + (int(pet_w) - int(bub_w)) // 2
    above_y = int(pet_y) - int(bub_h) - cfg.BUBBLE_GAP_PX
    if above_y >= top:
        raw_y = above_y
    else:
        raw_y = int(pet_y) + int(pet_h) + cfg.BUBBLE_GAP_PX
    return clamp_position(raw_x, raw_y, bub_w, bub_h, (left, top, right, bottom))


def compute_input_position(
    pet_x: int,
    pet_y: int,
    pet_w: int,
    pet_h: int,
    inp_w: int,
    inp_h: int,
    work_area: tuple[int, int, int, int],
) -> tuple[int, int]:
    """Place mini input box below pet by default, flipping above when near bottom."""
    left, top, right, bottom = work_area
    raw_x = int(pet_x) + (int(pet_w) - int(inp_w)) // 2
    below_y = int(pet_y) + int(pet_h) + cfg.BUBBLE_GAP_PX
    if below_y + int(inp_h) <= bottom:
        raw_y = below_y
    else:
        raw_y = int(pet_y) - int(inp_h) - cfg.BUBBLE_GAP_PX
    return clamp_position(raw_x, raw_y, inp_w, inp_h, (left, top, right, bottom))


def compute_restore_dot_position(
    work_area: tuple[int, int, int, int],
    size: int = cfg.RESTORE_DOT_SIZE,
    margin: int = cfg.RESTORE_DOT_MARGIN,
) -> tuple[int, int]:
    """Place floating restore button cleanly in bottom-right of work_area."""
    _left, _top, right, bottom = work_area
    raw_x = int(right) - int(size) - int(margin)
    raw_y = int(bottom) - int(size) - int(margin)
    return clamp_position(raw_x, raw_y, size, size, work_area)


def select_frame_interval_ms(state: BodyState, is_moving: bool) -> int:
    """Use high FPS only when moving or in lively/shaky postures; low FPS while idle."""
    if is_moving or state.posture in ("bouncy",) or state.eyes == "wide_shaky":
        return cfg.ACTIVE_FRAME_MS
    return cfg.IDLE_FRAME_MS


def compute_posture_transform(
    posture: str,
    phase: int = 0,
    facing: int = 1,
    tilt_offset: float = 0.0,
) -> dict[str, float]:
    """Compute pure geometry offsets (dx, dy, tilt_rad, squish_y) for 1-view tilted body."""
    dir_sign = 1.0 if facing >= 0 else -1.0
    sway = math.sin(phase * 0.45) * 1.8
    dx = 0.0
    dy = sway * 0.5
    tilt_deg = 9.0 * dir_sign + float(tilt_offset) + math.sin(phase * 0.35) * 2.5
    squish_y = 1.0
    shake_x = 0.0

    if posture == "cower":
        dy += 12.0
        squish_y = 0.84
        tilt_deg -= 8.0 * dir_sign
        shake_x = 2.0 if (phase % 2 == 0) else -2.0
    elif posture == "turned_away":
        tilt_deg = -14.0 * dir_sign
        dx -= 4.0 * dir_sign
    elif posture in ("hunched", "drooped", "slouched"):
        dy += 6.0
        squish_y = 0.90
        tilt_deg += 5.0 * dir_sign
    elif posture == "bouncy":
        dy -= abs(math.sin(phase * 0.65)) * 9.0
        squish_y = 1.04
        tilt_deg += math.sin(phase * 0.65) * 6.0
    elif posture == "chest_up":
        dy -= 4.0
        squish_y = 1.05
        tilt_deg = 5.0 * dir_sign
    elif posture == "lean_forward":
        dx += 5.0 * dir_sign
        tilt_deg = 16.0 * dir_sign
    elif posture == "tense":
        dy += 2.0
        squish_y = 0.96
        tilt_deg = 3.0 * dir_sign

    return {
        "dx": dx + shake_x,
        "dy": dy,
        "tilt_rad": math.radians(tilt_deg),
        "squish_y": squish_y,
    }


def _rot(
    x: float,
    y: float,
    cx: float,
    cy: float,
    cos_a: float,
    sin_a: float,
    squish_y: float = 1.0,
) -> tuple[float, float]:
    sx = x
    sy = y * squish_y
    return (
        cx + sx * cos_a - sy * sin_a,
        cy + sx * sin_a + sy * cos_a,
    )


def _flatten_rot(
    pts: list[tuple[float, float]],
    cx: float,
    cy: float,
    cos_a: float,
    sin_a: float,
    squish_y: float,
) -> list[float]:
    out: list[float] = []
    for px, py in pts:
        rx, ry = _rot(px, py, cx, cy, cos_a, sin_a, squish_y)
        out.extend((rx, ry))
    return out


def draw_pet(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    phase: int = 0,
    facing: int = 1,
    blink: bool = False,
    tilt_offset: float = 0.0,
) -> None:
    """Render BodyState onto a Tkinter Canvas across 6 flat non-antialiased layers."""
    canvas.delete("all")
    w = cfg.PET_CANVAS_WIDTH
    h = cfg.PET_CANVAS_HEIGHT
    tf = compute_posture_transform(state.posture, phase=phase, facing=facing, tilt_offset=tilt_offset)

    dir_sign = 1.0 if facing >= 0 else -1.0
    cx = w / 2.0 + tf["dx"]
    cy = h * 0.56 + tf["dy"]
    cos_a = math.cos(tf["tilt_rad"])
    sin_a = math.sin(tf["tilt_rad"])
    sq = tf["squish_y"]

    # Layer 1: Aura (no anti-alias, crisp rings or sparkles, never TRANSPARENT_KEY)
    if state.aura == "warm_calm":
        r = 58
        canvas.create_oval(
            cx - r,
            cy - r,
            cx + r,
            cy + r,
            outline=cfg.COLOR_AURA_WARM,
            width=3,
            dash=(6, 4),
        )

    # Layer 2 & 3: Pointed tail + plump tilted teardrop/capsule silhouette + 3 round toes + X mark
    tail_wag = math.sin(phase * 0.5) * 4.0
    tail_pts = [
        (-28 * dir_sign, 14),
        (-52 * dir_sign, 4 + tail_wag),
        (-30 * dir_sign, 26),
    ]
    canvas.create_polygon(
        _flatten_rot(tail_pts, cx, cy, cos_a, sin_a, sq),
        fill=cfg.COLOR_BODY_DARK,
        outline=cfg.COLOR_OUTLINE,
        width=cfg.PET_OUTLINE_WIDTH,
    )

    # Teardrop/capsule plump body contour
    body_pts = [
        (0, -44),
        (22 * dir_sign, -36),
        (34 * dir_sign, -12),
        (36 * dir_sign, 18),
        (22 * dir_sign, 36),
        (-22 * dir_sign, 36),
        (-34 * dir_sign, 16),
        (-30 * dir_sign, -16),
        (-18 * dir_sign, -38),
    ]
    canvas.create_polygon(
        _flatten_rot(body_pts, cx, cy, cos_a, sin_a, sq),
        smooth=True,
        splinesteps=16,
        fill=cfg.COLOR_BODY_MAIN,
        outline=cfg.COLOR_OUTLINE,
        width=cfg.PET_OUTLINE_WIDTH,
    )

    # Darker belly/back shading band
    shade_pts = [
        (-14 * dir_sign, -24),
        (-28 * dir_sign, 8),
        (-20 * dir_sign, 30),
        (6 * dir_sign, 32),
        (-6 * dir_sign, 6),
    ]
    canvas.create_polygon(
        _flatten_rot(shade_pts, cx, cy, cos_a, sin_a, sq),
        smooth=True,
        splinesteps=10,
        fill=cfg.COLOR_BODY_DARK,
        outline="",
    )

    # Light-gray X mark on the flank
    xc_x, xc_y = _rot(-14 * dir_sign, 8, cx, cy, cos_a, sin_a, sq)
    x_len = 8.0
    canvas.create_line(
        xc_x - x_len,
        xc_y - x_len,
        xc_x + x_len,
        xc_y + x_len,
        fill=cfg.COLOR_BODY_LIGHT,
        width=4,
    )
    canvas.create_line(
        xc_x - x_len,
        xc_y + x_len,
        xc_x + x_len,
        xc_y - x_len,
        fill=cfg.COLOR_BODY_LIGHT,
        width=4,
    )

    # 3 round toes at bottom
    toe_offsets = (-14 * dir_sign, 0.0, 14 * dir_sign)
    for tx_off in toe_offsets:
        tx, ty = _rot(tx_off, 38, cx, cy, cos_a, sin_a, sq)
        canvas.create_oval(
            tx - 7,
            ty - 5,
            tx + 7,
            ty + 6,
            fill=cfg.COLOR_BODY_DARK,
            outline=cfg.COLOR_OUTLINE,
            width=cfg.PET_OUTLINE_WIDTH,
        )

    # Face anchor in local tilted space (upper-front side)
    ex, ey = _rot(10 * dir_sign, -12, cx, cy, cos_a, sin_a, sq)
    eye_r = 14 if state.eyes != "sparkle_wide" else 16

    # Layer 4: Large main eye (white outline + black pupil)
    if state.eyes == "happy_arc" or state.eyes == "confident_smile":
        arc_extent = 180
        canvas.create_arc(
            ex - eye_r,
            ey - 8,
            ex + eye_r,
            ey + 12,
            start=0,
            extent=arc_extent,
            style="arc",
            outline=cfg.COLOR_OUTLINE,
            width=3,
        )
    elif blink:
        canvas.create_line(
            ex - eye_r,
            ey,
            ex + eye_r,
            ey,
            fill=cfg.COLOR_OUTLINE,
            width=3,
        )
    else:
        jitter_y = -1.5 if (state.eyes == "wide_shaky" and phase % 2 == 0) else 0.0
        canvas.create_oval(
            ex - eye_r,
            ey - eye_r + jitter_y,
            ex + eye_r,
            ey + eye_r + jitter_y,
            fill=cfg.COLOR_EYE_WHITE,
            outline=cfg.COLOR_OUTLINE,
            width=cfg.PET_OUTLINE_WIDTH,
        )
        pupil_dx = 3.0 * dir_sign
        pupil_dy = 0.0
        pupil_r = 6
        if state.eyes == "glare_side":
            pupil_dx = -4.0 * dir_sign
            pupil_r = 5
        elif state.eyes == "downcast" or state.eyes == "droopy":
            pupil_dy = 4.0
        elif state.eyes == "wide_shaky":
            pupil_r = 4
            pupil_dx = 0.0
        elif state.eyes == "wide_tilt":
            pupil_dx = 4.0 * dir_sign
            pupil_dy = -2.0
        canvas.create_oval(
            ex + pupil_dx - pupil_r,
            ey + pupil_dy - pupil_r + jitter_y,
            ex + pupil_dx + pupil_r,
            ey + pupil_dy + pupil_r + jitter_y,
            fill=cfg.COLOR_EYE_PUPIL,
            outline=cfg.COLOR_OUTLINE,
        )
        # Eye specular highlight / sparkle
        if state.eyes == "sparkle_wide":
            canvas.create_oval(ex - 4, ey - 8, ex + 1, ey - 3, fill=cfg.COLOR_SPARKLE, outline="")
        if state.eyes == "droopy":
            canvas.create_polygon(
                ex - eye_r,
                ey - eye_r,
                ex + eye_r,
                ey - eye_r,
                ex + eye_r,
                ey - 2,
                ex - eye_r,
                ey - 2,
                fill=cfg.COLOR_BODY_MAIN,
                outline=cfg.COLOR_OUTLINE,
                width=1,
            )
        if state.eyes == "teary":
            canvas.create_oval(
                ex - 4,
                ey + eye_r - 3,
                ex + 4,
                ey + eye_r + 6,
                fill=cfg.COLOR_TEAR,
                outline=cfg.COLOR_OUTLINE,
                width=1,
            )

    # Layer 5: Brow
    bx, by = _rot(10 * dir_sign, -30, cx, cy, cos_a, sin_a, sq)
    if state.brow in ("furrowed_angry", "wary"):
        canvas.create_line(
            bx - 12,
            by - (4 if state.brow == "furrowed_angry" else 1),
            bx + 12,
            by + (4 if state.brow == "furrowed_angry" else 2),
            fill=cfg.COLOR_OUTLINE,
            width=3,
        )
    elif state.brow in ("upturned_sad", "drooped"):
        canvas.create_line(bx - 11, by + 3, bx + 11, by - 4, fill=cfg.COLOR_OUTLINE, width=2)
    elif state.brow in ("raised_fear", "raised_excited", "one_raised"):
        lift = -5 if state.brow != "one_raised" else -4
        canvas.create_arc(
            bx - 12,
            by + lift - 4,
            bx + 12,
            by + lift + 8,
            start=15,
            extent=150,
            style="arc",
            outline=cfg.COLOR_OUTLINE,
            width=2,
        )
    else:
        # neutral, confident, relaxed
        canvas.create_line(bx - 10, by, bx + 10, by, fill=cfg.COLOR_OUTLINE, width=2)

    # Layer 6: Mouth + subtle expression details
    mx, my = _rot(14 * dir_sign, 10, cx, cy, cos_a, sin_a, sq)
    if state.mouth in ("smile", "proud_smile", "big_grin"):
        width_m = 11 if state.mouth != "big_grin" else 14
        height_m = 7 if state.mouth != "big_grin" else 11
        canvas.create_arc(
            mx - width_m,
            my - 3,
            mx + width_m,
            my + height_m,
            start=190,
            extent=160,
            style="arc" if state.mouth != "big_grin" else "chord",
            fill=cfg.COLOR_EYE_WHITE if state.mouth == "big_grin" else "",
            outline=cfg.COLOR_OUTLINE,
            width=2,
        )
    elif state.mouth in ("frown", "frown_small", "pout"):
        span = 10 if state.mouth == "frown" else 7
        canvas.create_arc(
            mx - span,
            my,
            mx + span,
            my + 9,
            start=10,
            extent=160,
            style="arc",
            outline=cfg.COLOR_OUTLINE,
            width=2,
        )
    elif state.mouth in ("small_o", "soft_sigh"):
        r_m = 4 if state.mouth == "small_o" else 3
        canvas.create_oval(
            mx - r_m,
            my - r_m,
            mx + r_m,
            my + r_m,
            fill=cfg.COLOR_BODY_DARK,
            outline=cfg.COLOR_OUTLINE,
            width=2,
        )
    elif state.mouth == "tremble":
        canvas.create_line(
            mx - 9,
            my,
            mx - 3,
            my + 2,
            mx + 3,
            my - 2,
            mx + 9,
            my + 1,
            fill=cfg.COLOR_OUTLINE,
            width=2,
        )
    else:
        # neutral
        canvas.create_line(mx - 8, my, mx + 8, my, fill=cfg.COLOR_OUTLINE, width=2)

    # Extra crisp expression motif marks
    if state.expression == "excited":
        sx, sy = _rot(28 * dir_sign, -32, cx, cy, cos_a, sin_a, sq)
        canvas.create_line(sx - 5, sy, sx + 5, sy, fill=cfg.COLOR_SPARKLE, width=2)
        canvas.create_line(sx, sy - 5, sx, sy + 5, fill=cfg.COLOR_SPARKLE, width=2)
    elif state.expression == "curious":
        qx, qy = _rot(28 * dir_sign, -36, cx, cy, cos_a, sin_a, sq)
        canvas.create_oval(qx - 2, qy + 5, qx + 2, qy + 9, fill=cfg.COLOR_OUTLINE, outline="")
        canvas.create_arc(
            qx - 5,
            qy - 7,
            qx + 5,
            qy + 3,
            start=-30,
            extent=220,
            style="arc",
            outline=cfg.COLOR_OUTLINE,
            width=2,
        )
