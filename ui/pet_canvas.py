"""Pure geometry helpers and normalized Pebble Tkinter Canvas renderer (no SQL)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from core.body_state import BodyState
from ui import climb_motion
from ui import pet_geometry as geo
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
    avoid_rect: tuple[int, int, int, int] | None = None,
) -> tuple[int, int]:
    """Place bubble above pet by default, flipping below near top and avoiding avoid_rect if given."""
    left, top, right, bottom = work_area
    bw = int(bub_w)
    bh = int(bub_h)
    raw_x = int(pet_x) + (int(pet_w) - bw) // 2
    above_y = int(pet_y) - bh - cfg.BUBBLE_GAP_PX
    if above_y >= top:
        raw_y = above_y
    else:
        raw_y = int(pet_y) + int(pet_h) + cfg.BUBBLE_GAP_PX
    bx, by = clamp_position(raw_x, raw_y, bw, bh, (left, top, right, bottom))

    if avoid_rect is not None:
        ax1, ay1, ax2, ay2 = (int(v) for v in avoid_rect)
        overlaps = (bx < ax2) and ((bx + bw) > ax1) and (by < ay2) and ((by + bh) > ay1)
        if overlaps:
            above_avoid = ay1 - bh - cfg.BUBBLE_GAP_PX
            if above_avoid >= top:
                by = above_avoid
            else:
                below_avoid = ay2 + cfg.BUBBLE_GAP_PX
                if below_avoid + bh <= bottom:
                    by = below_avoid
            bx, by = clamp_position(bx, by, bw, bh, (left, top, right, bottom))
    return bx, by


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


def select_frame_interval_ms(
    state: BodyState,
    is_moving: bool,
    *,
    is_preview: bool = False,
    climb_mode: str = "idle",
) -> int:
    """Use high FPS during movement, climbing/falling, preview, or lively/shaky states."""
    if (
        is_preview
        or is_moving
        or climb_mode != "idle"
        or state.posture in ("bouncy",)
        or state.eyes == "wide_shaky"
    ):
        return cfg.ACTIVE_FRAME_MS
    return cfg.IDLE_FRAME_MS


def compute_posture_transform(
    posture: str,
    phase: int = 0,
    facing: int = 1,
    tilt_offset: float = 0.0,
) -> dict[str, float]:
    """Compute pure geometry offsets (dx, dy, tilt_rad, squish_y, tail_dv) for Pebble."""
    dir_sign = 1.0 if facing >= 0 else -1.0
    sway = math.sin(phase * 0.45) * 1.4
    dx = 0.0
    dy = sway * 0.45
    tilt_deg = float(tilt_offset) + math.sin(phase * 0.35) * 1.2
    squish_y = 1.0
    shake_x = 0.0
    tail_dv = 0.0

    if posture == "cower":
        dy += 6.0
        squish_y = 0.91
        tilt_deg = -3.0 * dir_sign + float(tilt_offset)
        shake_x = 1.5 if (phase % 2 == 0) else -1.5
        tail_dv = 0.032
    elif posture == "turned_away":
        tilt_deg = -9.0 * dir_sign + float(tilt_offset)
        dx -= 4.0 * dir_sign
        tail_dv = 0.022
    elif posture == "hunched":
        dy += 5.0
        squish_y = 0.90
        tilt_deg += 4.0 * dir_sign
        tail_dv = 0.024
    elif posture == "drooped":
        dy += 6.0
        squish_y = 0.93
        tilt_deg += 2.5 * dir_sign
        tail_dv = 0.028
    elif posture == "slouched":
        dy += 4.5
        squish_y = 0.89
        tilt_deg += 3.0 * dir_sign
        tail_dv = 0.020
    elif posture == "bouncy":
        dy -= abs(math.sin(phase * 0.65)) * 8.0
        squish_y = 1.03
        tilt_deg += math.sin(phase * 0.65) * 4.5
    elif posture == "chest_up":
        dy -= 3.5
        squish_y = 1.0
        tilt_deg = -2.5 * dir_sign + float(tilt_offset)
        tail_dv = -0.022
    elif posture == "lean_forward":
        dx += 4.0 * dir_sign
        tilt_deg = 8.5 * dir_sign + float(tilt_offset)
    elif posture == "upright_relaxed":
        dy = math.sin(phase * 0.35) * 1.0
        tilt_deg = 0.5 * dir_sign + float(tilt_offset) + math.sin(phase * 0.3) * 1.2
    elif posture == "tense":
        dx -= 3.5 * dir_sign
        dy = 3.5
        squish_y = 0.94
        tilt_deg = -5.5 * dir_sign + float(tilt_offset)
        tail_dv = 0.018

    return {
        "dx": dx + shake_x,
        "dy": dy,
        "tilt_rad": math.radians(tilt_deg),
        "squish_y": squish_y,
        "tail_dv": tail_dv,
    }


def _read_canvas_size(canvas: object) -> int:
    try:
        w = int(float(canvas.cget("width")))  # type: ignore[attr-defined]
        if w > 0:
            return w
    except Exception:
        pass
    return cfg.PET_CANVAS_WIDTH


def _draw_poly(
    canvas: tk.Canvas,
    pts: list[geo.Point],
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    fill: str,
    outline: str,
    width: int = 0,
    du: float = 0.0,
    dv: float = 0.0,
) -> list[float]:
    mapped = geo.transform_poly(
        pts,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        du=du,
        dv=dv,
    )
    flat = geo.flatten_pts(mapped)
    canvas.create_polygon(
        flat,
        fill=fill,
        outline=outline,
        width=width,
        joinstyle="round",
    )
    return flat


def _draw_line(
    canvas: tk.Canvas,
    pts: list[geo.Point],
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    fill: str,
    width: int,
    du: float = 0.0,
    dv: float = 0.0,
) -> None:
    mapped = geo.transform_poly(
        pts,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        du=du,
        dv=dv,
    )
    canvas.create_line(
        geo.flatten_pts(mapped),
        fill=fill,
        width=width,
        capstyle="round",
        joinstyle="round",
    )


def _draw_secondary_eye(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    outline_w: int,
    blink: bool,
    phase: int,
    shrink_pupil: bool = False,
) -> None:
    """Render left peeking eye BEFORE body so BODY_POLY naturally covers its inner side."""
    se = geo.SECONDARY_EYE
    cu = se["cu"]
    cv = se["cv"]
    rx = se["rx"]
    ry = se["ry"]
    tilt_deg = se["tilt_deg"]
    jitter_u = (0.006 if (phase % 2 == 0) else -0.006) if state.eyes == "wide_shaky" else 0.0
    jitter_v = (-0.006 if ((phase // 2) % 2 == 0) else 0.006) if state.eyes == "wide_shaky" else 0.0

    if blink:
        # Slim cheek-hugging silhouette peeking gently past cheek during blink
        lid_w = max(2, round(outline_w * 0.72))
        bulge = geo.make_oval_poly(
            cu - 0.002,
            cv + 0.002,
            rx * 0.94,
            ry * 0.86,
            steps=18,
            tilt_deg=tilt_deg,
        )
        _draw_poly(
            canvas,
            bulge,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_MAIN,
            outline=cfg.COLOR_OUTLINE,
            width=lid_w,
        )
        arc_pts = [(cu - rx * 0.90, cv + 0.002), (cu - 0.004, cv + 0.002)]
        _draw_line(
            canvas,
            arc_pts,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=lid_w,
        )
        return

    scale_rx = rx * (1.10 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)
    scale_ry = ry * (1.06 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)
    sclera = geo.make_oval_poly(
        cu + jitter_u,
        cv + jitter_v,
        scale_rx,
        scale_ry,
        steps=18,
        tilt_deg=tilt_deg,
    )
    _draw_poly(
        canvas,
        sclera,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_EYE_WHITE,
        outline=cfg.COLOR_OUTLINE,
        width=outline_w,
    )

    p_ratio = 0.36 if state.eyes == "wide_shaky" else se["pupil_ratio"]
    if state.posture == "tense" and state.eyes != "wide_shaky":
        p_ratio *= 0.90
    if shrink_pupil:
        p_ratio *= 0.62
    pdu = se["pupil_du"]
    pdv = se["pupil_dv"]
    if state.eyes == "glare_side":
        pdu += 0.012
    elif state.eyes in ("downcast", "droopy"):
        pdv += 0.028
        if shrink_pupil and state.eyes == "droopy":
            pdv += 0.016
    elif state.eyes == "wide_tilt":
        pdv -= 0.020

    pupil = geo.make_oval_poly(
        cu + pdu + jitter_u,
        cv + pdv + jitter_v,
        scale_rx * p_ratio,
        scale_ry * p_ratio * 0.92,
        steps=14,
        tilt_deg=tilt_deg,
    )
    _draw_poly(
        canvas,
        pupil,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_EYE_PUPIL,
        outline=cfg.COLOR_OUTLINE,
        width=1,
    )

    if state.eyes == "sparkle_wide":
        sp = geo.make_oval_poly(cu - 0.022, cv - 0.032, 0.012, 0.015, steps=10)
        _draw_poly(
            canvas,
            sp,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_SPARKLE,
            outline="",
        )
    elif state.eyes == "confident_smile":
        sp = geo.make_oval_poly(cu - 0.022, cv - 0.030, 0.011, 0.013, steps=10)
        _draw_poly(
            canvas,
            sp,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_EYE_WHITE,
            outline="",
        )
    elif state.eyes == "droopy":
        oval = geo.make_oval_poly(
            cu,
            cv + jitter_v,
            scale_rx * 0.96,
            scale_ry * 0.98,
            steps=20,
            tilt_deg=tilt_deg,
        )
        lid_top = [pt for pt in oval if pt[1] <= cv - 0.004]
        lid = [(cu - scale_rx * 0.82, cv - 0.005)] + sorted(lid_top, key=lambda p: p[0]) + [
            (cu + scale_rx * 0.72, cv - 0.005)
        ]
        _draw_poly(
            canvas,
            lid,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_MAIN,
            outline=cfg.COLOR_OUTLINE,
            width=max(2, outline_w // 2),
        )
    elif state.eyes == "glare_side":
        oval = geo.make_oval_poly(
            cu,
            cv + jitter_v,
            scale_rx * 0.96,
            scale_ry * 0.98,
            steps=20,
            tilt_deg=tilt_deg,
        )
        lid_top = [pt for pt in oval if pt[1] <= cv + 0.006]
        lid = [(cu - scale_rx * 0.82, cv - 0.020)] + sorted(lid_top, key=lambda p: p[0]) + [
            (cu + scale_rx * 0.72, cv + 0.012)
        ]
        _draw_poly(
            canvas,
            lid,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_MAIN,
            outline=cfg.COLOR_OUTLINE,
            width=max(2, outline_w // 2),
        )
    elif state.eyes == "teary":
        tear = [
            (cu - 0.030, cv + scale_ry * 0.65),
            (cu - 0.044, cv + scale_ry * 1.02),
            (cu - 0.028, cv + scale_ry * 1.18),
            (cu - 0.014, cv + scale_ry * 1.00),
        ]
        _draw_poly(
            canvas,
            tear,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_TEAR,
            outline=cfg.COLOR_OUTLINE,
            width=max(1, outline_w // 3),
        )


def _draw_main_eye(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    outline_w: int,
    blink: bool,
    phase: int,
    shrink_pupil: bool = False,
) -> None:
    """Render Pebble's huge main eye across all 10 eyes tokens + blink."""
    me = geo.MAIN_EYE
    cu = me["cu"]
    cv = me["cv"]
    rx = me["rx"]
    ry = me["ry"]

    if blink:
        _draw_line(
            canvas,
            [(cu - rx * 0.92, cv + 0.005), (cu, cv + 0.015), (cu + rx * 0.92, cv + 0.005)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=max(3, outline_w),
        )
        return

    jitter_u = (0.008 if (phase % 2 == 0) else -0.008) if state.eyes == "wide_shaky" else 0.0
    jitter_v = (-0.008 if ((phase // 2) % 2 == 0) else 0.008) if state.eyes == "wide_shaky" else 0.0
    scale_rx = rx * (1.07 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)
    scale_ry = ry * (1.07 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)

    sclera = geo.make_oval_poly(cu + jitter_u, cv + jitter_v, scale_rx, scale_ry, steps=22)
    _draw_poly(
        canvas,
        sclera,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_EYE_WHITE,
        outline=cfg.COLOR_OUTLINE,
        width=outline_w,
    )

    p_ratio = me["pupil_ratio"]
    pdu = me["pupil_du"]
    pdv = me["pupil_dv"]
    if state.eyes in ("happy_arc", "confident_smile"):
        p_ratio = 0.66
        pdv = me["pupil_dv"] - 0.008
    elif state.eyes == "glare_side":
        pdu = 0.042
        pdv = -0.005
        p_ratio = 0.52
    elif state.eyes in ("downcast", "droopy"):
        pdu = -0.005
        pdv = 0.034
        p_ratio = 0.56
    elif state.eyes == "wide_shaky":
        pdu = 0.0
        pdv = 0.0
        p_ratio = 0.36
    elif state.eyes == "wide_tilt":
        pdu = -0.030
        pdv = -0.018
        p_ratio = 0.58

    if state.posture == "tense" and state.eyes != "wide_shaky":
        p_ratio *= 0.90
    if shrink_pupil:
        p_ratio *= 0.62
        if state.eyes == "droopy":
            pdv += 0.028

    pupil = geo.make_oval_poly(
        cu + pdu + jitter_u,
        cv + pdv + jitter_v,
        scale_rx * p_ratio,
        scale_ry * p_ratio,
        steps=18,
    )
    _draw_poly(
        canvas,
        pupil,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_EYE_PUPIL,
        outline=cfg.COLOR_OUTLINE,
        width=1,
    )

    if state.eyes == "happy_arc":
        sp1 = geo.make_oval_poly(cu - 0.026, cv - 0.042, 0.018, 0.020, steps=12)
        _draw_poly(
            canvas,
            sp1,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_EYE_WHITE,
            outline="",
        )
    elif state.eyes == "confident_smile":
        for hx, hy, hrx, hry, col in (
            (cu - 0.024, cv - 0.046, 0.022, 0.024, cfg.COLOR_EYE_WHITE),
            (cu + 0.036, cv - 0.024, 0.014, 0.014, cfg.COLOR_SPARKLE),
            (cu + 0.028, cv + 0.034, 0.012, 0.012, cfg.COLOR_EYE_WHITE),
        ):
            sp = geo.make_oval_poly(hx, hy, hrx, hry, steps=12)
            _draw_poly(
                canvas,
                sp,
                canvas_size=canvas_size,
                facing=facing,
                tf=tf,
                fill=col,
                outline="",
            )
    elif state.eyes == "sparkle_wide":
        sp1 = geo.make_oval_poly(cu - 0.022, cv - 0.045, 0.024, 0.026, steps=12)
        _draw_poly(
            canvas,
            sp1,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_SPARKLE,
            outline="",
        )
        sp2 = geo.make_oval_poly(cu + 0.035, cv + 0.032, 0.012, 0.012, steps=10)
        _draw_poly(
            canvas,
            sp2,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_EYE_WHITE,
            outline="",
        )

    if state.eyes == "droopy":
        lid = [
            (cu - scale_rx * 0.96, cv - scale_ry * 0.12),
            (cu - scale_rx * 0.72, cv - scale_ry * 0.85),
            (cu, cv - scale_ry * 1.02),
            (cu + scale_rx * 0.72, cv - scale_ry * 0.85),
            (cu + scale_rx * 0.96, cv - scale_ry * 0.12),
        ]
        _draw_poly(
            canvas,
            lid,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_MAIN,
            outline=cfg.COLOR_OUTLINE,
            width=max(2, round(outline_w * 0.8)),
        )
    elif state.eyes == "glare_side":
        lid = [
            (cu - scale_rx * 0.98, cv + 0.005),
            (cu - scale_rx * 0.72, cv - scale_ry * 0.86),
            (cu + scale_rx * 0.10, cv - scale_ry * 1.02),
            (cu + scale_rx * 0.90, cv - scale_ry * 0.56),
            (cu + scale_rx * 0.95, cv - 0.038),
        ]
        _draw_poly(
            canvas,
            lid,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_MAIN,
            outline=cfg.COLOR_OUTLINE,
            width=max(2, round(outline_w * 0.85)),
        )

    if state.eyes == "teary":
        gleam = geo.make_oval_poly(cu - 0.025, cv - 0.036, 0.018, 0.018, steps=10)
        _draw_poly(
            canvas,
            gleam,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_EYE_WHITE,
            outline="",
        )
        tear = [
            (cu - 0.015, cv + scale_ry * 0.80),
            (cu - 0.042, cv + scale_ry * 1.15),
            (cu - 0.015, cv + scale_ry * 1.32),
            (cu + 0.012, cv + scale_ry * 1.14),
        ]
        _draw_poly(
            canvas,
            tear,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_TEAR,
            outline=cfg.COLOR_OUTLINE,
            width=max(1, outline_w // 2),
        )


def _brow_points(brow: str) -> list[geo.Point]:
    """Return normalized brow polyline strictly inside BODY_POLY."""
    if brow == "neutral":
        return []
    if brow == "relaxed":
        return [(0.478, 0.132), (0.515, 0.120), (0.556, 0.134)]
    if brow == "confident":
        return [(0.405, 0.124), (0.472, 0.105), (0.540, 0.122)]
    if brow == "furrowed_angry":
        return [(0.392, 0.150), (0.475, 0.132), (0.556, 0.128)]
    if brow == "wary":
        return [(0.402, 0.134), (0.476, 0.124), (0.548, 0.132)]
    if brow == "upturned_sad":
        return [(0.388, 0.105), (0.468, 0.120), (0.542, 0.140)]
    if brow == "drooped":
        return [(0.396, 0.118), (0.470, 0.128), (0.542, 0.146)]
    if brow == "one_raised":
        return [(0.395, 0.118), (0.455, 0.092), (0.525, 0.108)]
    if brow in ("raised_fear", "raised_excited"):
        return [(0.392, 0.106), (0.462, 0.088), (0.532, 0.110)]
    return []


def _draw_brow(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    outline_w: int,
) -> None:
    """No-op in slice-4a.4.1: stop drawing brow strokes while keeping brow data intact."""
    _ = (canvas, state, canvas_size, facing, tf, outline_w)
    return


def _draw_snout(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    outline_w: int,
    phase: int = 0,
) -> None:
    """Render Pebble's fixed horizontal oval nose and deformed Y mouth (zero extra mouth or chin)."""
    sn = geo.SNOUT
    seam_w = max(2, round(outline_w * 0.78))

    nose = geo.make_oval_poly(
        float(sn["nose_u"]),  # type: ignore[arg-type]
        float(sn["nose_v"]),  # type: ignore[arg-type]
        float(sn["nose_rx"]),  # type: ignore[arg-type]
        float(sn["nose_ry"]),  # type: ignore[arg-type]
        steps=14,
    )
    _draw_poly(
        canvas,
        nose,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_OUTLINE,
        outline=cfg.COLOR_OUTLINE,
        width=1,
    )

    philtrum: list[geo.Point] = sn["philtrum"]  # type: ignore[assignment]
    nu, nv = philtrum[0]
    top_u, top_v = philtrum[-1]
    mu = float(sn["mouth_u"])  # type: ignore[arg-type]
    mv = float(sn["mouth_v"])  # type: ignore[arg-type]

    if state.mouth == "smile":
        stem = [(nu, nv), (top_u, top_v)]
        branches: list[geo.Point] = [
            (mu - 0.056, top_v - 0.004),
            (mu - 0.026, mv + 0.014),
            (top_u, top_v),
            (mu + 0.026, mv + 0.014),
            (mu + 0.056, top_v - 0.004),
        ]
        branch_w = seam_w
    elif state.mouth == "proud_smile":
        stem = [(nu, nv), (top_u, top_v)]
        branches = [
            (mu - 0.046, mv + 0.004),
            (mu - 0.018, mv + 0.016),
            (top_u, top_v),
            (mu + 0.028, mv + 0.012),
            (mu + 0.072, top_v - 0.020),
        ]
        branch_w = seam_w
    elif state.mouth == "big_grin":
        stem = [(nu, nv), (top_u, top_v - 0.006)]
        branches = [
            (mu - 0.076, top_v - 0.022),
            (mu - 0.052, mv + 0.014),
            (mu - 0.022, mv + 0.024),
            (top_u, top_v - 0.006),
            (mu + 0.024, mv + 0.024),
            (mu + 0.054, mv + 0.014),
            (mu + 0.078, top_v - 0.022),
        ]
        branch_w = max(seam_w, round(outline_w * 0.85))
    elif state.mouth == "frown":
        stem = [(nu, nv), (top_u, top_v - 0.008)]
        branches = [
            (mu - 0.062, mv + 0.052),
            (mu - 0.032, mv + 0.012),
            (top_u, top_v - 0.008),
            (mu + 0.032, mv + 0.014),
            (mu + 0.060, mv + 0.054),
        ]
        branch_w = seam_w
    elif state.mouth == "frown_small":
        stem = [(nu, nv), (top_u, top_v)]
        branches = [
            (mu - 0.036, mv + 0.044),
            (mu - 0.020, mv + 0.018),
            (top_u, top_v),
            (mu + 0.020, mv + 0.018),
            (mu + 0.036, mv + 0.044),
        ]
        branch_w = seam_w
    elif state.mouth == "pout":
        stem = [(nu, nv), (top_u + 0.006, top_v - 0.006)]
        branches = [
            (mu - 0.044, mv + 0.026),
            (top_u + 0.006, top_v - 0.006),
            (mu + 0.034, mv + 0.018),
            (mu + 0.052, mv + 0.048),
        ]
        branch_w = seam_w
    elif state.mouth == "small_o":
        _draw_line(
            canvas,
            [(nu, nv), (0.228, 0.132)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
        dot = geo.make_oval_poly(0.226, 0.156, 0.020, 0.022, steps=14)
        _draw_poly(
            canvas,
            dot,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_DARK,
            outline=cfg.COLOR_OUTLINE,
            width=max(2, seam_w - 1),
        )
        return
    elif state.mouth == "soft_sigh":
        _draw_line(
            canvas,
            [(nu, nv), (0.228, 0.136)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
        sigh = geo.make_oval_poly(0.226, 0.158, 0.024, 0.012, steps=14)
        _draw_poly(
            canvas,
            sigh,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_DARK,
            outline=cfg.COLOR_OUTLINE,
            width=max(2, seam_w - 1),
        )
        return
    elif state.mouth == "tremble":
        tu = 0.007 if (phase % 2 == 0) else -0.007
        tv = 0.005 if ((phase // 2) % 2 == 0) else -0.005
        stem = [(nu, nv), (top_u + tu * 0.5, top_v + tv * 0.5)]
        branches = [
            (mu - 0.046 + tu, mv + 0.036 + tv),
            (mu - 0.022 + tu, mv + 0.016 - tv),
            (top_u + tu * 0.5, top_v + tv * 0.5),
            (mu + 0.022 + tu, mv + 0.018 - tv),
            (mu + 0.044 + tu, mv + 0.038 + tv),
        ]
        branch_w = seam_w
    else:
        # neutral (Ref Y-mouth)
        stem = [(nu, nv), (top_u, top_v)]
        branches = [(mu - 0.028, mv + 0.008), (top_u, top_v), (mu + 0.020, mv + 0.014)]
        branch_w = seam_w

    _draw_line(
        canvas,
        stem,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_OUTLINE,
        width=seam_w,
    )
    _draw_line(
        canvas,
        branches,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_OUTLINE,
        width=branch_w,
    )


def compute_walk_offsets(
    phase: int,
    *,
    is_moving: bool,
    posture: str,
    frames_per_phase: int = cfg.WALK_FRAMES_PER_PHASE,
) -> dict[str, object]:
    """Compute diagonal-pair stepping offsets (zero when idle or blocked postures)."""
    leg_names = ("leg_back_left", "leg_front_left", "leg_front_right", "leg_back_right")
    zero_du = {name: 0.0 for name in leg_names}
    zero_dv = {name: 0.0 for name in leg_names}
    if not is_moving or posture in ("cower", "turned_away"):
        return {
            "leg_du": zero_du,
            "leg_dv": zero_dv,
            "body_dy": 0.0,
            "tail_dv": 0.0,
            "stride_phase": 0,
        }

    fpp = max(1, int(frames_per_phase))
    stride_phase = (int(phase) // fpp) % 4
    pair_a = ("leg_front_left", "leg_back_right")
    pair_b = ("leg_front_right", "leg_back_left")
    leg_du = dict(zero_du)
    leg_dv = dict(zero_dv)

    if stride_phase == 0:
        for name in pair_a:
            leg_du[name] = -cfg.WALK_LEG_STRIDE_U
            leg_dv[name] = -cfg.WALK_LEG_LIFT_V
        for name in pair_b:
            leg_du[name] = cfg.WALK_LEG_PLANT_U
            leg_dv[name] = cfg.WALK_LEG_PLANT_V
        body_dy = -cfg.WALK_BODY_BOB_PX
        tail_dv = -cfg.WALK_TAIL_SWAY_V
    elif stride_phase == 1:
        for name in pair_a:
            leg_du[name] = cfg.WALK_LEG_TRANSITION_U
        for name in pair_b:
            leg_du[name] = -cfg.WALK_LEG_TRANSITION_U
        body_dy = cfg.WALK_BODY_BOB_PX
        tail_dv = 0.0
    elif stride_phase == 2:
        for name in pair_b:
            leg_du[name] = -cfg.WALK_LEG_STRIDE_U
            leg_dv[name] = -cfg.WALK_LEG_LIFT_V
        for name in pair_a:
            leg_du[name] = cfg.WALK_LEG_PLANT_U
            leg_dv[name] = cfg.WALK_LEG_PLANT_V
        body_dy = -cfg.WALK_BODY_BOB_PX
        tail_dv = cfg.WALK_TAIL_SWAY_V
    else:
        for name in pair_a:
            leg_du[name] = -cfg.WALK_LEG_TRANSITION_U
        for name in pair_b:
            leg_du[name] = cfg.WALK_LEG_TRANSITION_U
        body_dy = cfg.WALK_BODY_BOB_PX
        tail_dv = 0.0

    return {
        "leg_du": leg_du,
        "leg_dv": leg_dv,
        "body_dy": body_dy,
        "tail_dv": tail_dv,
        "stride_phase": stride_phase,
    }


def _clamp_px(val: float, canvas_size: int, margin: float = 2.0) -> float:
    hi = max(margin, float(canvas_size) - margin)
    return max(margin, min(hi, float(val)))


def _land_squish_for_progress(progress: float) -> float:
    p = max(0.0, min(1.0, float(progress)))
    if p < 0.35:
        return 0.78
    if p < 0.65:
        return 0.86
    if p < 0.90:
        return 0.94
    return 1.0


def compute_drop_land_pose(profile: Mapping[str, object], progress: float) -> tuple[float, float]:
    """Return (abs_angle_deg, squish_y) for Pebble drop/floor_drop land ease-in."""
    p = min(1.0, max(0.0, float(progress)))
    fall_ang = float(profile["fall_tilt"])  # type: ignore[arg-type]
    down_ang = float(profile["down_angle"])  # type: ignore[arg-type]
    start_ang = max(0.45 * down_ang, fall_ang + 0.30 * max(0.0, down_ang - fall_ang))
    ang = start_ang + (0.90 * down_ang - start_ang) * p
    squish_y = 0.80 + 0.08 * p
    return (ang, squish_y)


def compute_slip_land_pose(profile: Mapping[str, object], progress: float) -> tuple[float, float]:
    """Return (abs_angle_deg, squish_y) easing monotonically from 90 deg -> down_angle during 0.30s slip land."""
    p = min(1.0, max(0.0, float(progress)))
    down_ang = float(profile["down_angle"])  # type: ignore[arg-type]
    ang = 90.0 + (down_ang - 90.0) * p
    squish_y = 0.80 + 0.10 * p
    return (ang, squish_y)


def _slip_profile_key(state: BodyState) -> str:
    return "met" if "met" in state.tags else state.primary


# Pebble-only stroke-safe anti-overflow tuples (fit_scale, fit_dx_wall_sign, fit_dy)
# for wall-slip/blocked fall -> land -> down -> get_up -> react (separate from drop/floor_drop).
SLIP_FIT_PROFILES: dict[tuple[str, str], tuple[float, float, float]] = {
    ("climb_up", "vui"): (0.96, -3.6, -6.8),
    ("climb_up", "phan_khich"): (0.90, -3.7, -0.4),
    ("climb_up", "hanh_dien"): (0.97, -5.7, -2.4),
    ("climb_up", "to_mo"): (0.99, 3.6, -8.8),
    ("climb_up", "binh_thuong"): (0.96, -3.8, -6.4),
    ("climb_up", "buon"): (0.94, 0.3, -13.3),
    ("climb_up", "tui"): (0.94, 0.2, -12.2),
    ("climb_down", "vui"): (0.98, -0.4, -0.4),
    ("climb_down", "phan_khich"): (0.94, -0.5, 5.4),
    ("climb_down", "hanh_dien"): (0.99, -1.3, 0.1),
    ("climb_down", "to_mo"): (0.95, -1.3, -6.5),
    ("climb_down", "binh_thuong"): (0.98, 0.0, -5.7),
    ("climb_down", "buon"): (0.97, 1.5, -12.4),
    ("climb_down", "tui"): (0.97, 1.3, -12.2),
}


FALL_VISUAL_PROFILES: dict[str, dict[str, object]] = {
    "vui": {
        "eyes": "happy_arc",
        "mouth": "smile",
        "fall_tilt": 16.0,
        "down_angle": 45.0,
        "getup_steps": (45.0, 16.0, 0.0),
        "down_blink": True,
        "dust_scale": 1.0,
        "fall_shake": False,
        "fall_mark": "sparkle",
        "fit_scale": 0.98,
        "fit_dx": -0.3,
    },
    "phan_khich": {
        "eyes": "sparkle_wide",
        "mouth": "big_grin",
        "fall_tilt": 20.0,
        "down_angle": 60.0,
        "getup_steps": (60.0, 30.0, 0.0),
        "down_blink": False,
        "dust_scale": 1.3,
        "fall_shake": False,
        "fall_mark": "sparkle",
        "fit_scale": 0.94,
        "fit_dx": -0.5,
    },
    "hanh_dien": {
        "eyes": "confident_smile",
        "mouth": "pout",
        "fall_tilt": 10.0,
        "down_angle": 45.0,
        "getup_steps": (45.0, 16.0, 0.0),
        "down_blink": False,
        "dust_scale": 0.9,
        "fall_shake": False,
        "fall_mark": "none",
        "fit_scale": 0.99,
        "fit_dx": -0.8,
    },
    "to_mo": {
        "eyes": "wide_tilt",
        "mouth": "small_o",
        "fall_tilt": 14.0,
        "down_angle": 30.0,
        "getup_steps": (30.0, 12.0, 0.0),
        "down_blink": False,
        "dust_scale": 0.9,
        "fall_shake": False,
        "fall_mark": "question",
        "fit_scale": 0.98,
        "fit_dx": -4.0,
    },
    "binh_thuong": {
        "eyes": "wide_shaky",
        "mouth": "small_o",
        "fall_tilt": 18.0,
        "down_angle": 60.0,
        "getup_steps": (60.0, 30.0, 12.0, 0.0),
        "down_blink": True,
        "dust_scale": 1.0,
        "fall_shake": False,
        "fall_mark": "bang",
        "fit_scale": 0.98,
        "fit_dx": 0.0,
    },
    "doi": {
        "eyes": "glare_side",
        "mouth": "pout",
        "fall_tilt": 12.0,
        "down_angle": 60.0,
        "getup_steps": (60.0, 30.0, 0.0),
        "down_blink": False,
        "dust_scale": 1.0,
        "fall_shake": False,
        "fall_mark": "none",
        "fit_scale": 0.92,
        "fit_dx": 3.7,
    },
    "buon": {
        "eyes": "downcast",
        "mouth": "frown",
        "fall_tilt": 8.0,
        "down_angle": 60.0,
        "getup_steps": (60.0, 30.0, 12.0, 0.0),
        "down_blink": True,
        "dust_scale": 0.8,
        "fall_shake": False,
        "fall_mark": "none",
        "fit_scale": 0.97,
        "fit_dx": 1.5,
    },
    "tui": {
        "eyes": "teary",
        "mouth": "frown_small",
        "fall_tilt": 10.0,
        "down_angle": 60.0,
        "getup_steps": (60.0, 30.0, 12.0, 0.0),
        "down_blink": False,
        "dust_scale": 0.8,
        "fall_shake": False,
        "fall_mark": "none",
        "fit_scale": 0.97,
        "fit_dx": 1.3,
    },
    "so_set": {
        "eyes": "wide_shaky",
        "mouth": "tremble",
        "fall_tilt": 18.0,
        "down_angle": 30.0,
        "getup_steps": (30.0, 12.0, 0.0),
        "down_blink": False,
        "dust_scale": 0.9,
        "fall_shake": True,
        "fall_mark": "bang",
        "fit_scale": 0.95,
        "fit_dx": 0.4,
    },
    "met": {
        "eyes": "droopy",
        "mouth": "soft_sigh",
        "fall_tilt": 6.0,
        "down_angle": 75.0,
        "getup_steps": (75.0, 45.0, 16.0, 0.0),
        "down_blink": True,
        "dust_scale": 1.0,
        "fall_shake": False,
        "fall_mark": "none",
        "fit_scale": 0.98,
        "fit_dx": 0.4,
    },
}


def compute_fall_visual_profile(state: BodyState) -> dict[str, object]:
    """Return shared fall/down/get_up visual profile for Pebble & Sprite (tag 'met' wins)."""
    if "met" in state.tags:
        return FALL_VISUAL_PROFILES["met"]
    return FALL_VISUAL_PROFILES.get(state.primary, FALL_VISUAL_PROFILES["binh_thuong"])


def _step_angle_from_progress(steps: tuple[float, ...], sub_p: float) -> float:
    if not steps:
        return 0.0
    idx = min(len(steps) - 1, max(0, int(sub_p * len(steps))))
    return float(steps[idx])


def _draw_effect_overlay_pebble(
    canvas: tk.Canvas,
    *,
    effect: str,
    progress: float,
    phase: int,
    canvas_size: int,
    wall_side: str,
    outline_w: int,
    has_curious_motif: bool = False,
    dust_scale: float = 1.0,
    fall_mark: str = "bang",
    recover_subphase: str = "react",
    sub_progress: float = 0.0,
) -> None:
    """Draw UI-only visual overlays for slip / land / recover strictly inside canvas bounds."""
    s = float(canvas_size)
    scale = s / float(cfg.PET_BASE_SIZE)
    line_w = max(2, round(2.2 * scale))
    thin_w = max(1, round(1.5 * scale))
    p = max(0.0, min(1.0, float(progress)))

    if effect == "slip":
        shift = 0.015 if ((phase // 2) % 2 == 0) else -0.015
        for u, v0, v1 in ((0.08, 0.18, 0.36), (0.84, 0.10, 0.26), (0.91, 0.20, 0.38)):
            x = _clamp_px((u + shift) * s, canvas_size)
            y0 = _clamp_px(v0 * s, canvas_size)
            y1 = _clamp_px(v1 * s, canvas_size)
            canvas.create_line(x, y0, x, y1, fill=cfg.COLOR_MOTION_LINE, width=line_w)
        if fall_mark == "bang":
            ex = _clamp_px(0.89 * s, canvas_size)
            canvas.create_line(ex, _clamp_px(0.05 * s, canvas_size), ex, _clamp_px(0.13 * s, canvas_size), fill=cfg.COLOR_OUTLINE, width=line_w)
            r = max(2.0, 2.0 * scale)
            ey = _clamp_px(0.165 * s, canvas_size, margin=r + 2.0)
            canvas.create_oval(ex - r, ey - r, ex + r, ey + r, fill=cfg.COLOR_OUTLINE, outline="")
        elif fall_mark == "sparkle":
            for su, sv, sr in ((0.80, 0.08, 0.028), (0.90, 0.17, 0.022)):
                r = sr * s
                cx = _clamp_px(su * s, canvas_size, margin=r + 2.0)
                cy = _clamp_px(sv * s, canvas_size, margin=r + 2.0)
                canvas.create_line(cx - r, cy, cx + r, cy, fill=cfg.COLOR_SPARKLE, width=line_w)
                canvas.create_line(cx, cy - r, cx, cy + r, fill=cfg.COLOR_SPARKLE, width=line_w)
        elif fall_mark == "question" and not has_curious_motif:
            qu = 0.86
            pts = [
                _clamp_px((qu - 0.022) * s, canvas_size), _clamp_px(0.09 * s, canvas_size),
                _clamp_px(qu * s, canvas_size), _clamp_px(0.065 * s, canvas_size),
                _clamp_px((qu + 0.022) * s, canvas_size), _clamp_px(0.09 * s, canvas_size),
                _clamp_px(qu * s, canvas_size), _clamp_px(0.115 * s, canvas_size),
                _clamp_px(qu * s, canvas_size), _clamp_px(0.135 * s, canvas_size),
            ]
            canvas.create_line(pts, fill=cfg.COLOR_OUTLINE, width=max(2, round(outline_w * 0.65)))
            r = max(2.0, 1.8 * scale)
            canvas.create_oval(qu * s - r, 0.16 * s - r, qu * s + r, 0.16 * s + r, fill=cfg.COLOR_OUTLINE, outline="")
    elif effect == "land":
        spread = (0.24 + 0.14 * p) * s
        r = max(2.5, (10.5 * dust_scale * (1.0 - 0.65 * p)) * scale)
        ry = max(2.0, r * 0.62)
        cy = _clamp_px(0.86 * s, canvas_size, margin=ry + 2.0)
        for sign in (-1.0, 1.0):
            cx = _clamp_px(0.50 * s + sign * spread, canvas_size, margin=r + 2.0)
            canvas.create_oval(
                cx - r,
                cy - ry,
                cx + r,
                cy + ry,
                fill=cfg.COLOR_DUST_FILL,
                outline=cfg.COLOR_DUST_OUTLINE,
                width=thin_w,
            )
    elif effect.startswith("recover_") and recover_subphase == "down":
        # Small subtle impact dust specks while lying down
        r = max(2.0, (4.0 * dust_scale * (1.0 - 0.5 * sub_progress)) * scale)
        for sign, v_pos in ((-1.0, 0.86), (1.0, 0.88)):
            cx = _clamp_px(0.50 * s + sign * (0.26 + 0.06 * sub_progress) * s, canvas_size, margin=r + 2.0)
            cy = _clamp_px(v_pos * s, canvas_size, margin=r + 2.0)
            canvas.create_oval(
                cx - r, cy - r * 0.7, cx + r, cy + r * 0.7,
                fill=cfg.COLOR_DUST_FILL, outline=cfg.COLOR_DUST_OUTLINE, width=thin_w,
            )
    elif effect.startswith("recover_") and recover_subphase == "get_up":
        return
    elif effect == "recover_laugh_bounce":
        for su, sv, sr in ((0.78, 0.11, 0.032), (0.88, 0.24, 0.026)):
            cx = _clamp_px(su * s, canvas_size, margin=sr * s + 2.0)
            cy = _clamp_px(sv * s, canvas_size, margin=sr * s + 2.0)
            r = sr * s
            canvas.create_line(cx - r, cy, cx + r, cy, fill=cfg.COLOR_SPARKLE, width=line_w)
            canvas.create_line(cx, cy - r, cx, cy + r, fill=cfg.COLOR_SPARKLE, width=line_w)
    elif effect == "recover_look_up":
        if has_curious_motif:
            return
        qu = 0.22 if wall_side == "left" else 0.78
        pts = [
            _clamp_px((qu - 0.025) * s, canvas_size), _clamp_px(0.11 * s, canvas_size),
            _clamp_px(qu * s, canvas_size), _clamp_px(0.08 * s, canvas_size),
            _clamp_px((qu + 0.025) * s, canvas_size), _clamp_px(0.11 * s, canvas_size),
            _clamp_px(qu * s, canvas_size), _clamp_px(0.14 * s, canvas_size),
            _clamp_px(qu * s, canvas_size), _clamp_px(0.165 * s, canvas_size),
        ]
        canvas.create_line(pts, fill=cfg.COLOR_OUTLINE, width=max(2, round(outline_w * 0.65)))
        r = max(2.0, 2.0 * scale)
        qx = _clamp_px(qu * s, canvas_size, margin=r + 2.0)
        qy = _clamp_px(0.195 * s, canvas_size, margin=r + 2.0)
        canvas.create_oval(qx - r, qy - r, qx + r, qy + r, fill=cfg.COLOR_OUTLINE, outline="")
    elif effect == "recover_brush_off":
        drift = (0.04 + 0.10 * sub_progress) * s
        r = max(2.0, 3.2 * (1.0 - 0.4 * sub_progress) * scale)
        for sign, v_pos in ((-1.0, 0.84), (1.0, 0.87)):
            cx = _clamp_px(0.50 * s + sign * (0.20 * s + drift), canvas_size, margin=r + 2.0)
            cy = _clamp_px(v_pos * s, canvas_size, margin=r + 2.0)
            canvas.create_oval(
                cx - r,
                cy - r,
                cx + r,
                cy + r,
                fill=cfg.COLOR_DUST_FILL,
                outline=cfg.COLOR_DUST_OUTLINE,
                width=thin_w,
            )


def render_pet_frame(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    phase: int = 0,
    facing: int = 1,
    blink: bool = False,
    tilt_offset: float = 0.0,
    is_moving: bool = False,
    climb_mode: str = "idle",
    wall_side: str = "left",
    climb_effect: str = "",
    climb_progress: float = 0.0,
    fall_reason: str = "",
    slip_from_mode: str = "",
) -> None:
    """Render BodyState onto a Tkinter Canvas with strolling, wall-climb, slip/land/recover effects."""
    canvas.delete("all")
    canvas_size = _read_canvas_size(canvas)
    outline_w = geo.compute_outline_width(canvas_size)
    seam_w = max(2, round(outline_w * 0.72))
    clover_w = max(2, round(outline_w * 0.72))

    profile = compute_fall_visual_profile(state)
    recover_subphase = "react"
    recover_sub_p = 0.0
    if climb_effect.startswith("recover_"):
        recover_subphase, recover_sub_p = climb_motion.get_recover_subphase(climb_progress)

    draw_state = state
    eff_facing = facing
    eff_tilt = tilt_offset
    eff_moving = is_moving
    eff_blink = blink
    down_shrink_pupil = False
    overlay_wall_side = wall_side
    use_facing = fall_reason in ("drop", "floor_drop")
    is_wall_slip = fall_reason in ("slip", "blocked")
    has_slip_src = is_wall_slip and slip_from_mode in ("climb_up", "climb_down")
    wall_sign = 1.0 if wall_side == "left" else -1.0
    if climb_mode in ("climb_up", "climb_down"):
        climb_rot, eff_facing = climb_motion.compute_climb_pose(climb_mode, wall_side)
        eff_tilt = climb_rot
        eff_moving = True
    elif climb_effect == "slip":
        draw_state = replace(
            state,
            eyes=str(profile["eyes"]),
            mouth=str(profile["mouth"]),
        )
        if use_facing:
            dir_sign = 1.0 if eff_facing >= 0 else -1.0
            wobble = 1.0 if ((phase // 2) % 2 == 0) else 0.75
            eff_tilt = dir_sign * float(profile["fall_tilt"]) * wobble  # type: ignore[arg-type]
        elif is_wall_slip:
            src_mode = slip_from_mode if has_slip_src else "climb_up"
            climb_rot, eff_facing = climb_motion.compute_climb_pose(src_mode, wall_side)
            wobble = (2.0 if ((phase // 2) % 2 == 0) else -2.0) * wall_sign
            eff_tilt = climb_rot + wobble
        else:
            sign = 1.0 if ((phase // 2) % 2 == 0) else -1.0
            eff_tilt = sign * float(profile["fall_tilt"])  # type: ignore[arg-type]
        eff_moving = False
        eff_blink = False
    elif climb_effect.startswith("recover_") and recover_subphase == "down":
        if has_slip_src:
            _, eff_facing = climb_motion.compute_climb_pose(slip_from_mode, wall_side)
        dir_sign = (1.0 if eff_facing >= 0 else -1.0) if use_facing else wall_sign
        eff_tilt = float(profile["down_angle"]) * dir_sign  # type: ignore[arg-type]
        if bool(profile["down_blink"]):
            down_shrink_pupil = True
            eff_blink = False
        else:
            eff_blink = blink
        eff_moving = False
    elif climb_effect.startswith("recover_") and recover_subphase == "get_up":
        if has_slip_src:
            _, eff_facing = climb_motion.compute_climb_pose(slip_from_mode, wall_side)
        dir_sign = (1.0 if eff_facing >= 0 else -1.0) if use_facing else wall_sign
        steps: tuple[float, ...] = profile["getup_steps"]  # type: ignore[assignment]
        eff_tilt = _step_angle_from_progress(steps, recover_sub_p) * dir_sign
        eff_moving = False
    elif climb_effect == "recover_look_up":
        if use_facing:
            eff_facing = 1 if facing >= 0 else -1
            eff_tilt = (12.0 if eff_facing > 0 else -12.0) * (1.0 if (phase // 4) % 2 == 0 else 0.75)
            overlay_wall_side = "left" if eff_facing < 0 else "right"
        elif has_slip_src:
            _, eff_facing = climb_motion.compute_climb_pose(slip_from_mode, wall_side)
            eff_tilt = (-12.0 if wall_side == "left" else 12.0) * (1.0 if (phase // 4) % 2 == 0 else 0.75)
        else:
            eff_facing = -1 if wall_side == "left" else 1
            eff_tilt = (-12.0 if wall_side == "left" else 12.0) * (1.0 if (phase // 4) % 2 == 0 else 0.75)
        eff_moving = False
    elif climb_effect == "recover_sulk_recover":
        if has_slip_src:
            _, eff_facing = climb_motion.compute_climb_pose(slip_from_mode, wall_side)
        else:
            eff_facing = (1 if facing >= 0 else -1) if use_facing else (1 if wall_side == "left" else -1)
        eff_tilt = -8.0 if eff_facing > 0 else 8.0
        eff_moving = False
    elif climb_effect in ("recover_sit_quiet", "recover_cower_recover", "recover_tired_recover"):
        if has_slip_src:
            _, eff_facing = climb_motion.compute_climb_pose(slip_from_mode, wall_side)
        eff_tilt = 0.0
        eff_moving = False
    elif climb_effect == "land":
        if use_facing:
            dir_sign = 1.0 if eff_facing >= 0 else -1.0
            land_ang, _ = compute_drop_land_pose(profile, climb_progress)
            eff_tilt = land_ang * dir_sign
        elif is_wall_slip:
            src_mode = slip_from_mode if has_slip_src else "climb_up"
            _, eff_facing = climb_motion.compute_climb_pose(src_mode, wall_side)
            land_ang, _ = compute_slip_land_pose(profile, climb_progress)
            eff_tilt = land_ang * wall_sign
        else:
            eff_tilt = 0.0
        eff_moving = False
    elif climb_effect in ("recover_laugh_bounce", "recover_brush_off"):
        if has_slip_src:
            _, eff_facing = climb_motion.compute_climb_pose(slip_from_mode, wall_side)
        eff_tilt = 0.0
        eff_moving = False

    tf = compute_posture_transform(
        draw_state.posture,
        phase=phase,
        facing=eff_facing,
        tilt_offset=eff_tilt,
    )
    scale = float(canvas_size) / float(cfg.PET_BASE_SIZE)
    if climb_effect == "slip" and bool(profile.get("fall_shake", False)):
        tf["dx"] = float(tf["dx"]) + (3.0 if (phase % 2 == 0) else -3.0) * scale
    elif climb_effect == "land":
        if use_facing:
            _, sq = compute_drop_land_pose(profile, climb_progress)
            tf["squish_y"] = sq
            tf["dy"] = float(tf["dy"]) + (1.0 - sq) * 14.0 * scale
            fit_scale = float(profile.get("fit_scale", 1.0))  # type: ignore[arg-type]
            fit_dx = float(profile.get("fit_dx", 0.0))  # type: ignore[arg-type]
            dir_sign = 1.0 if eff_facing >= 0 else -1.0
            tf["fit_scale"] = fit_scale
            tf["dx"] = float(tf["dx"]) + fit_dx * dir_sign
        elif is_wall_slip:
            _, sq = compute_slip_land_pose(profile, climb_progress)
            tf["squish_y"] = sq
            tf["dy"] = float(tf["dy"]) + (1.0 - sq) * 14.0 * scale
        else:
            sq = _land_squish_for_progress(climb_progress)
            tf["squish_y"] = sq
            tf["dy"] = float(tf["dy"]) + (1.0 - sq) * 18.0 * scale
    elif climb_effect.startswith("recover_") and recover_subphase == "down":
        if state.primary == "so_set":
            tf["squish_y"] = 0.84
            tf["dx"] = float(tf["dx"]) + (2.5 if (phase % 2 == 0) else -2.5) * scale
        elif state.primary == "doi":
            tf["dx"] = float(tf["dx"]) + (1.8 if (phase % 2 == 0) else -1.8) * scale
        else:
            tf["squish_y"] = 0.94
        tf["dy"] = float(tf["dy"]) - (4.0 if abs(eff_tilt) >= 60.0 else 0.0) * scale
    elif climb_effect.startswith("recover_") and recover_subphase == "get_up":
        tf["squish_y"] = 0.94 if recover_sub_p < 0.5 else 1.02
    elif climb_effect == "recover_laugh_bounce":
        hop_px = -11.0 if state.primary == "phan_khich" else -8.0
        beat = int(round(recover_sub_p * 7.0)) % 4
        if beat in (0, 2):
            tf["dy"] = float(tf["dy"]) + hop_px * scale
            tf["squish_y"] = 1.04
        else:
            tf["squish_y"] = 0.94
    elif climb_effect == "recover_sit_quiet":
        tf["squish_y"] = 0.92
        tf["dy"] = float(tf["dy"]) + 3.0 * scale
    elif climb_effect == "recover_cower_recover":
        tf["squish_y"] = 0.86
        tf["dx"] = float(tf["dx"]) + (2.0 if (phase % 2 == 0) else -2.0) * scale
    elif climb_effect == "recover_tired_recover":
        tf["squish_y"] = 0.90
        tf["dy"] = float(tf["dy"]) + 4.0 * scale
    elif climb_effect == "recover_brush_off":
        shake = 4.0 if (int(round(recover_sub_p * 10.0)) % 2 == 0) else -4.0
        tf["dx"] = float(tf["dx"]) + shake * scale * (wall_sign if has_slip_src else 1.0)

    if use_facing and climb_effect.startswith("recover_") and recover_subphase in ("down", "get_up"):
        fit_scale = float(profile.get("fit_scale", 1.0))  # type: ignore[arg-type]
        fit_dx = float(profile.get("fit_dx", 0.0))  # type: ignore[arg-type]
        dir_sign = 1.0 if eff_facing >= 0 else -1.0
        tf["fit_scale"] = fit_scale
        tf["dx"] = float(tf["dx"]) + fit_dx * dir_sign
    elif is_wall_slip and (
        climb_effect in ("slip", "land")
        or (has_slip_src and climb_effect.startswith("recover_"))
    ):
        src_mode = slip_from_mode if has_slip_src else "climb_up"
        s_fs, s_dx, s_dy = SLIP_FIT_PROFILES.get(
            (src_mode, _slip_profile_key(state)), (1.0, 0.0, 0.0)
        )
        tf["fit_scale"] = s_fs
        tf["dx"] = float(tf["dx"]) + s_dx * wall_sign
        tf["dy"] = float(tf["dy"]) + s_dy

    walk = compute_walk_offsets(phase, is_moving=eff_moving, posture=draw_state.posture)
    leg_du: dict[str, float] = walk["leg_du"]  # type: ignore[assignment]
    leg_dv: dict[str, float] = walk["leg_dv"]  # type: ignore[assignment]
    tf["dy"] = float(tf["dy"]) + float(walk["body_dy"])  # type: ignore[arg-type]
    tail_dv = float(tf.get("tail_dv", 0.0)) + float(walk["tail_dv"])  # type: ignore[arg-type]
    facing = eff_facing
    blink = eff_blink
    state = draw_state

    # 1. Aura behind character (strictly inside canvas bounds, never TRANSPARENT_KEY)
    if state.aura == "warm_calm":
        aura_poly = geo.make_oval_poly(0.50, 0.50, 0.48, 0.48, steps=28)
        aura_pts = geo.transform_poly(
            aura_poly,
            canvas_size=canvas_size,
            facing=facing,
            tf={"dx": 0.0, "dy": 0.0, "tilt_rad": 0.0, "squish_y": 1.0},
        )
        canvas.create_polygon(
            geo.flatten_pts(aura_pts),
            fill="",
            outline=cfg.COLOR_AURA_WARM,
            width=max(2, round(outline_w * 0.75)),
            dash=(6, 4),
            joinstyle="round",
        )

    # 2. Secondary peeking eye (drawn UNDER body outline so body masks its right half)
    _draw_secondary_eye(
        canvas,
        state,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        outline_w=outline_w,
        blink=blink,
        phase=phase,
        shrink_pupil=down_shrink_pupil,
    )

    # 3. Thick faceted rock tail behind body (static posture offset only; no continuous wag)
    _draw_poly(
        canvas,
        geo.TAIL_POLY,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_BODY_MAIN,
        outline=cfg.COLOR_OUTLINE,
        width=outline_w,
        dv=tail_dv,
    )
    for ridge in geo.TAIL_FACET_LINES:
        _draw_line(
            canvas,
            ridge,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
            dv=tail_dv,
        )

    # 4. Leg 1 (far back-left) behind body
    for leg_name, leg_data in geo.LEGS.items():
        if leg_data["behind_body"]:
            _draw_poly(
                canvas,
                leg_data["poly"],  # type: ignore[arg-type]
                canvas_size=canvas_size,
                facing=facing,
                tf=tf,
                fill=cfg.COLOR_BODY_LIGHT,
                outline=cfg.COLOR_OUTLINE,
                width=outline_w,
                du=leg_du[leg_name],
                dv=leg_dv[leg_name],
            )

    # 5. Main chunky rock body
    _draw_poly(
        canvas,
        geo.BODY_POLY,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_BODY_MAIN,
        outline=cfg.COLOR_OUTLINE,
        width=outline_w,
    )

    # 6. Interior rock seams + small 4-lobed light-gray flank emblem
    for seam_group in geo.BODY_SEAMS.values():
        for polyline in seam_group:
            _draw_line(
                canvas,
                polyline,
                canvas_size=canvas_size,
                facing=facing,
                tf=tf,
                fill=cfg.COLOR_OUTLINE,
                width=seam_w,
            )

    _draw_poly(
        canvas,
        geo.FLANK_CLOVER_POLY,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_BODY_MAIN,
        outline=cfg.COLOR_BODY_LIGHT,
        width=clover_w,
    )

    # 7. Front/right 3 paws in front of body + crease on leg 4
    for leg_name, leg_data in geo.LEGS.items():
        if not leg_data["behind_body"]:
            _draw_poly(
                canvas,
                leg_data["poly"],  # type: ignore[arg-type]
                canvas_size=canvas_size,
                facing=facing,
                tf=tf,
                fill=cfg.COLOR_BODY_LIGHT,
                outline=cfg.COLOR_OUTLINE,
                width=outline_w,
                du=leg_du[leg_name],
                dv=leg_dv[leg_name],
            )
    _draw_line(
        canvas,
        geo.LEG_BACK_RIGHT_CREASE,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_OUTLINE,
        width=max(2, seam_w - 1),
        du=leg_du["leg_back_right"],
        dv=leg_dv["leg_back_right"],
    )

    # 8. Main eye (large white sclera + huge dark pupil)
    _draw_main_eye(
        canvas,
        state,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        outline_w=outline_w,
        blink=blink,
        phase=phase,
        shrink_pupil=down_shrink_pupil,
    )

    # 9. Brow
    _draw_brow(
        canvas,
        state,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        outline_w=outline_w,
    )

    # 10. Snout (nose + philtrum + mouth + chin tick)
    _draw_snout(
        canvas,
        state,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        outline_w=outline_w,
        phase=phase,
    )

    # 11. Subtle expression motifs
    motif_w = max(2, round(outline_w * 0.65))
    if state.expression == "excited":
        for su, sv, sr in ((0.80, 0.14, 0.036), (0.87, 0.24, 0.024)):
            _draw_line(
                canvas,
                [(su - sr, sv), (su + sr, sv)],
                canvas_size=canvas_size,
                facing=facing,
                tf=tf,
                fill=cfg.COLOR_SPARKLE,
                width=motif_w,
            )
            _draw_line(
                canvas,
                [(su, sv - sr), (su, sv + sr)],
                canvas_size=canvas_size,
                facing=facing,
                tf=tf,
                fill=cfg.COLOR_SPARKLE,
                width=motif_w,
            )
    elif state.expression == "curious":
        _draw_line(
            canvas,
            [(0.78, 0.10), (0.81, 0.075), (0.84, 0.10), (0.81, 0.13), (0.81, 0.155)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=motif_w,
        )
        qdot = geo.make_oval_poly(0.81, 0.182, 0.008, 0.008, steps=8)
        _draw_poly(
            canvas,
            qdot,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            outline="",
        )

    if climb_effect:
        _draw_effect_overlay_pebble(
            canvas,
            effect=climb_effect,
            progress=climb_progress,
            phase=phase,
            canvas_size=canvas_size,
            wall_side=overlay_wall_side,
            outline_w=outline_w,
            has_curious_motif=(state.expression == "curious"),
            dust_scale=float(profile["dust_scale"]),  # type: ignore[arg-type]
            fall_mark=str(profile["fall_mark"]),
            recover_subphase=recover_subphase,
            sub_progress=recover_sub_p,
        )


def draw_pet(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    phase: int = 0,
    facing: int = 1,
    blink: bool = False,
    tilt_offset: float = 0.0,
) -> None:
    """Render static-pose BodyState (6-param signature preserved; delegates to render_pet_frame)."""
    render_pet_frame(
        canvas,
        state,
        phase=phase,
        facing=facing,
        blink=blink,
        tilt_offset=tilt_offset,
        is_moving=False,
    )
