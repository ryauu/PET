"""Pure geometry helpers and normalized Pebble Tkinter Canvas renderer (no SQL)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from core.body_state import BodyState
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
    """Compute pure geometry offsets (dx, dy, tilt_rad, squish_y, tail_dv) for Pebble."""
    dir_sign = 1.0 if facing >= 0 else -1.0
    sway = math.sin(phase * 0.45) * 1.4
    dx = 0.0
    dy = sway * 0.45
    tilt_deg = 1.5 * dir_sign + float(tilt_offset) + math.sin(phase * 0.35) * 1.5
    squish_y = 1.0
    shake_x = 0.0
    tail_dv = 0.0

    if posture == "cower":
        dy += 8.0
        squish_y = 0.86
        tilt_deg = -3.0 * dir_sign + float(tilt_offset)
        shake_x = 2.0 if (phase % 2 == 0) else -2.0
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
        squish_y = 1.04
        tilt_deg = -2.5 * dir_sign + float(tilt_offset)
        tail_dv = -0.022
    elif posture == "lean_forward":
        dx += 4.0 * dir_sign
        tilt_deg = 8.5 * dir_sign + float(tilt_offset)
    elif posture == "upright_relaxed":
        dy = math.sin(phase * 0.35) * 1.0
        tilt_deg = 0.5 * dir_sign + float(tilt_offset) + math.sin(phase * 0.3) * 1.2
    elif posture == "tense":
        dy += 1.5
        squish_y = 0.97
        tilt_deg = 1.0 * dir_sign + float(tilt_offset)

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
) -> None:
    """Render left peeking eye BEFORE body so BODY_POLY naturally covers its inner side."""
    se = geo.SECONDARY_EYE
    cu = se["cu"]
    cv = se["cv"]
    rx = se["rx"]
    ry = se["ry"]
    tilt_deg = se["tilt_deg"]
    jitter_v = -0.008 if (state.eyes == "wide_shaky" and phase % 2 == 0) else 0.0

    if state.eyes in ("happy_arc", "confident_smile") or blink:
        # Subtle cheek bulge behind body outline + peeking closed/happy arc notch
        bulge = geo.make_oval_poly(cu + 0.006, cv, rx * 0.85, ry * 0.88, steps=16, tilt_deg=tilt_deg)
        _draw_poly(
            canvas,
            bulge,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_BODY_MAIN,
            outline=cfg.COLOR_OUTLINE,
            width=outline_w,
        )
        if state.eyes == "happy_arc":
            arc_pts = [(cu - rx * 0.85, cv + 0.012), (cu - rx * 0.42, cv - 0.018), (cu + rx * 0.15, cv + 0.005)]
        elif state.eyes == "confident_smile":
            arc_pts = [(cu - rx * 0.85, cv + 0.005), (cu - rx * 0.35, cv - 0.012), (cu + rx * 0.15, cv + 0.006)]
        else:
            arc_pts = [(cu - rx * 0.85, cv), (cu + rx * 0.15, cv)]
        _draw_line(
            canvas,
            arc_pts,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=max(2, round(outline_w * 0.85)),
        )
        return

    scale_rx = rx * (1.10 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)
    scale_ry = ry * (1.06 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)
    sclera = geo.make_oval_poly(
        cu,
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

    p_ratio = 0.38 if state.eyes == "wide_shaky" else se["pupil_ratio"]
    pdu = se["pupil_du"]
    pdv = se["pupil_dv"]
    if state.eyes == "glare_side":
        pdu += 0.012
    elif state.eyes in ("downcast", "droopy"):
        pdv += 0.028
    elif state.eyes == "wide_tilt":
        pdv -= 0.020

    pupil = geo.make_oval_poly(
        cu + pdu,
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
        lid = [(cu - scale_rx * 0.95, cv - 0.005)] + sorted(lid_top, key=lambda p: p[0]) + [
            (cu + scale_rx * 0.92, cv - 0.005)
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
        lid = [(cu - scale_rx * 0.95, cv - 0.024)] + sorted(lid_top, key=lambda p: p[0]) + [
            (cu + scale_rx * 0.90, cv + 0.012)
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

    if state.eyes == "happy_arc":
        arc = [
            (cu - rx * 0.86, cv + 0.025),
            (cu - rx * 0.45, cv - 0.045),
            (cu, cv - 0.068),
            (cu + rx * 0.45, cv - 0.045),
            (cu + rx * 0.86, cv + 0.025),
        ]
        _draw_line(
            canvas,
            arc,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=max(3, outline_w),
        )
        return

    if state.eyes == "confident_smile":
        arc = [
            (cu - rx * 0.88, cv + 0.015),
            (cu - rx * 0.35, cv - 0.032),
            (cu + rx * 0.25, cv - 0.038),
            (cu + rx * 0.88, cv - 0.005),
        ]
        _draw_line(
            canvas,
            arc,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=max(3, outline_w),
        )
        return

    jitter_v = -0.008 if (state.eyes == "wide_shaky" and phase % 2 == 0) else 0.0
    scale_rx = rx * (1.07 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)
    scale_ry = ry * (1.07 if state.eyes in ("sparkle_wide", "wide_shaky") else 1.0)

    sclera = geo.make_oval_poly(cu, cv + jitter_v, scale_rx, scale_ry, steps=22)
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
    if state.eyes == "glare_side":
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
        p_ratio = 0.34
    elif state.eyes == "wide_tilt":
        pdu = -0.030
        pdv = -0.018
        p_ratio = 0.58

    pupil = geo.make_oval_poly(
        cu + pdu,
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

    if state.eyes == "sparkle_wide":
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


def _draw_brow(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    outline_w: int,
) -> None:
    """Render brow above main eye; neutral leaves Pebble's forehead clean."""
    me = geo.MAIN_EYE
    cu = me["cu"]
    cv = me["cv"] - me["ry"] - 0.026
    span = 0.088
    brow_w = max(2, round(outline_w * 0.75))

    if state.brow == "neutral":
        return
    if state.brow == "relaxed":
        _draw_line(
            canvas,
            [(cu - span * 0.35, cv + 0.002), (cu + 0.025, cv - 0.010), (cu + span * 0.78, cv + 0.004)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=max(2, brow_w - 1),
        )
    elif state.brow == "confident":
        _draw_line(
            canvas,
            [(cu - span * 0.8, cv + 0.012), (cu + 0.01, cv - 0.012), (cu + span * 0.85, cv - 0.004)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=brow_w,
        )
    elif state.brow == "furrowed_angry":
        _draw_line(
            canvas,
            [(cu - span, cv + 0.030), (cu + span * 0.9, cv - 0.016)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=max(3, outline_w),
        )
    elif state.brow == "wary":
        _draw_line(
            canvas,
            [(cu - span * 0.9, cv + 0.014), (cu + span * 0.9, cv - 0.004)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=brow_w,
        )
    elif state.brow == "upturned_sad":
        _draw_line(
            canvas,
            [(cu - span * 0.85, cv - 0.016), (cu + span * 0.85, cv + 0.022)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=brow_w,
        )
    elif state.brow == "drooped":
        _draw_line(
            canvas,
            [(cu - span * 0.8, cv + 0.005), (cu + span * 0.85, cv + 0.026)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=brow_w,
        )
    elif state.brow in ("raised_fear", "raised_excited", "one_raised"):
        lift = -0.022 if state.brow != "one_raised" else -0.016
        tilt = 0.0 if state.brow != "one_raised" else -0.016
        _draw_line(
            canvas,
            [
                (cu - span * 0.85, cv + 0.010 + lift + tilt),
                (cu, cv - 0.016 + lift),
                (cu + span * 0.85, cv + 0.010 + lift - tilt),
            ],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=brow_w,
        )


def _draw_snout(
    canvas: tk.Canvas,
    state: BodyState,
    *,
    canvas_size: int,
    facing: int,
    tf: dict[str, float],
    outline_w: int,
) -> None:
    """Render Pebble's horizontal oval nose, philtrum, mouth expression, and chin tick."""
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
    _draw_line(
        canvas,
        philtrum,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_OUTLINE,
        width=seam_w,
    )

    mu = float(sn["mouth_u"])  # type: ignore[arg-type]
    mv = float(sn["mouth_v"])  # type: ignore[arg-type]
    top_u, top_v = philtrum[-1]

    if state.mouth == "neutral":
        _draw_line(
            canvas,
            [(mu - 0.028, mv + 0.008), (top_u, top_v), (mu + 0.020, mv + 0.014)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
    elif state.mouth == "smile":
        _draw_line(
            canvas,
            [
                (mu - 0.044, mv - 0.004),
                (mu - 0.022, mv + 0.014),
                (top_u, top_v),
                (mu + 0.016, mv + 0.016),
                (mu + 0.040, mv - 0.002),
            ],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
    elif state.mouth == "proud_smile":
        _draw_line(
            canvas,
            [
                (mu - 0.036, mv + 0.004),
                (mu - 0.012, mv + 0.014),
                (top_u, top_v),
                (mu + 0.020, mv + 0.012),
                (mu + 0.048, mv - 0.014),
            ],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
    elif state.mouth == "big_grin":
        grin = [
            (mu - 0.046, mv - 0.006),
            (top_u, top_v - 0.002),
            (mu + 0.046, mv - 0.004),
            (mu + 0.030, mv + 0.034),
            (mu, mv + 0.042),
            (mu - 0.032, mv + 0.032),
        ]
        _draw_poly(
            canvas,
            grin,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_EYE_WHITE,
            outline=cfg.COLOR_OUTLINE,
            width=max(2, seam_w - 1),
        )
    elif state.mouth == "small_o":
        dot = geo.make_oval_poly(mu, mv + 0.014, 0.020, 0.020, steps=12)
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
    elif state.mouth == "soft_sigh":
        sigh = geo.make_oval_poly(mu - 0.002, mv + 0.022, 0.015, 0.012, steps=12)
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
    elif state.mouth == "frown":
        _draw_line(
            canvas,
            [(mu - 0.042, mv + 0.022), (mu - 0.014, mv + 0.002), (mu + 0.016, mv + 0.004), (mu + 0.040, mv + 0.025)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
    elif state.mouth == "frown_small":
        _draw_line(
            canvas,
            [(mu - 0.026, mv + 0.018), (top_u, top_v + 0.004), (mu + 0.024, mv + 0.020)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
    elif state.mouth == "pout":
        _draw_line(
            canvas,
            [(mu - 0.024, mv + 0.006), (mu + 0.006, mv - 0.004), (mu + 0.032, mv + 0.014)],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )
    elif state.mouth == "tremble":
        _draw_line(
            canvas,
            [
                (mu - 0.042, mv + 0.008),
                (mu - 0.020, mv + 0.018),
                (mu, mv + 0.004),
                (mu + 0.020, mv + 0.018),
                (mu + 0.042, mv + 0.006),
            ],
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            fill=cfg.COLOR_OUTLINE,
            width=seam_w,
        )

    chin: list[geo.Point] = sn["chin"]  # type: ignore[assignment]
    _draw_line(
        canvas,
        chin,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_OUTLINE,
        width=max(2, seam_w - 1),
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
    """Render BodyState onto a Tkinter Canvas using Pebble's normalized 0..1 anatomy."""
    canvas.delete("all")
    canvas_size = _read_canvas_size(canvas)
    outline_w = geo.compute_outline_width(canvas_size)
    seam_w = max(2, round(outline_w * 0.72))
    clover_w = max(2, round(outline_w * 0.72))

    tf = compute_posture_transform(
        state.posture,
        phase=phase,
        facing=facing,
        tilt_offset=tilt_offset,
    )
    tail_dv = float(tf.get("tail_dv", 0.0))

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
    for leg_data in geo.LEGS.values():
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
    for leg_data in geo.LEGS.values():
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
            )
    _draw_line(
        canvas,
        geo.LEG_BACK_RIGHT_CREASE,
        canvas_size=canvas_size,
        facing=facing,
        tf=tf,
        fill=cfg.COLOR_OUTLINE,
        width=max(2, seam_w - 1),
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
