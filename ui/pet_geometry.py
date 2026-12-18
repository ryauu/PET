"""Pure normalized Pebble geometry and transform helpers (no Tkinter, no SQL)."""

from __future__ import annotations

import math
from typing import Mapping, Sequence

from ui import ui_config as cfg

Point = tuple[float, float]


def make_oval_poly(
    cu: float,
    cv: float,
    ru: float,
    rv: float,
    *,
    steps: int = 18,
    tilt_deg: float = 0.0,
) -> list[Point]:
    """Build a closed polygon approximating an ellipse in normalized 0..1 space."""
    rad = math.radians(tilt_deg)
    ca = math.cos(rad)
    sa = math.sin(rad)
    pts: list[Point] = []
    for i in range(steps):
        theta = (2.0 * math.pi * i) / steps
        lx = ru * math.cos(theta)
        ly = rv * math.sin(theta)
        pts.append((cu + lx * ca - ly * sa, cv + lx * sa + ly * ca))
    return pts


def make_clover_poly(
    cu: float,
    cv: float,
    radius: float,
    *,
    lobe_depth: float = 0.38,
    tilt_deg: float = 18.0,
    steps: int = 24,
) -> list[Point]:
    """Build a rounded 4-lobed clover / cross emblem in normalized 0..1 space."""
    rot_rad = math.radians(tilt_deg)
    pts: list[Point] = []
    for i in range(steps):
        theta = (2.0 * math.pi * i) / steps
        r = radius * (1.0 - lobe_depth * (0.5 - 0.5 * math.cos(4.0 * (theta - rot_rad))))
        pts.append((cu + r * math.cos(theta), cv + r * math.sin(theta)))
    return pts


# Chunky 3/4-view faceted stone body (normalized 0..1 facing left)
BODY_POLY: list[Point] = [
    (0.155, 0.036),
    (0.285, 0.018),
    (0.415, 0.025),
    (0.515, 0.078),
    (0.625, 0.165),
    (0.715, 0.310),
    (0.762, 0.480),
    (0.775, 0.640),
    (0.732, 0.785),
    (0.635, 0.855),
    (0.475, 0.878),
    (0.315, 0.858),
    (0.205, 0.812),
    (0.112, 0.678),
    (0.058, 0.520),
    (0.044, 0.398),
    (0.050, 0.248),
    (0.088, 0.130),
    (0.122, 0.072),
]

# Three distinct interior rock seam groups
BODY_SEAMS: dict[str, list[list[Point]]] = {
    "cheek": [
        [(0.048, 0.400), (0.205, 0.348), (0.388, 0.312)],
    ],
    "crown": [
        [(0.452, 0.052), (0.464, 0.095), (0.462, 0.132)],
    ],
    "flank": [
        [(0.558, 0.402), (0.635, 0.502), (0.695, 0.625), (0.722, 0.750)],
        [(0.648, 0.504), (0.708, 0.498), (0.760, 0.492)],
    ],
}

# Small rounded 4-lobed clover emblem on right flank below-right of main eye
FLANK_CLOVER_POLY: list[Point] = make_clover_poly(
    0.652,
    0.415,
    0.062,
    lobe_depth=0.52,
    tilt_deg=22.0,
    steps=32,
)

# Four distinct light-gray paws flaring slightly at bottom (left -> right)
LEGS: dict[str, dict[str, object]] = {
    "leg_back_left": {
        "behind_body": True,
        "poly": [
            (0.215, 0.855),
            (0.275, 0.835),
            (0.338, 0.848),
            (0.352, 0.918),
            (0.285, 0.934),
            (0.218, 0.922),
            (0.208, 0.892),
        ],
    },
    "leg_front_left": {
        "behind_body": False,
        "poly": [
            (0.295, 0.785),
            (0.325, 0.742),
            (0.372, 0.752),
            (0.415, 0.820),
            (0.436, 0.905),
            (0.434, 0.955),
            (0.405, 0.968),
            (0.362, 0.936),
            (0.315, 0.878),
            (0.292, 0.825),
        ],
    },
    "leg_front_right": {
        "behind_body": False,
        "poly": [
            (0.435, 0.768),
            (0.468, 0.710),
            (0.518, 0.706),
            (0.562, 0.745),
            (0.576, 0.835),
            (0.568, 0.935),
            (0.532, 0.982),
            (0.482, 0.985),
            (0.448, 0.942),
            (0.430, 0.848),
        ],
    },
    "leg_back_right": {
        "behind_body": False,
        "poly": [
            (0.582, 0.825),
            (0.628, 0.782),
            (0.682, 0.786),
            (0.718, 0.835),
            (0.734, 0.922),
            (0.710, 0.972),
            (0.645, 0.976),
            (0.592, 0.952),
            (0.574, 0.892),
        ],
    },
}

LEG_BACK_RIGHT_CREASE: list[Point] = [(0.596, 0.880), (0.618, 0.922)]

# One thick faceted rock tail pointing down-right (drawn behind body)
TAIL_POLY: list[Point] = [
    (0.715, 0.662),
    (0.875, 0.722),
    (0.952, 0.818),
    (0.982, 0.916),
    (0.942, 0.956),
    (0.818, 0.964),
    (0.708, 0.922),
]

TAIL_FACET_LINES: list[list[Point]] = [
    [(0.768, 0.775), (0.800, 0.848), (0.936, 0.916)],
    [(0.800, 0.848), (0.746, 0.920)],
]

# Main right eye & secondary left peeking eye (drawn behind body so body masks right half)
MAIN_EYE: dict[str, float] = {
    "cu": 0.512,
    "cv": 0.258,
    "rx": 0.126,
    "ry": 0.145,
    "pupil_ratio": 0.62,
    "pupil_du": 0.016,
    "pupil_dv": 0.010,
}

SECONDARY_EYE: dict[str, float] = {
    "cu": 0.074,
    "cv": 0.215,
    "rx": 0.064,
    "ry": 0.114,
    "pupil_ratio": 0.56,
    "pupil_du": -0.025,
    "pupil_dv": 0.008,
    "tilt_deg": -12.0,
}

# Snout cluster: flat horizontal oval nose, vertical philtrum, inverted-Y mouth, chin tick
SNOUT: dict[str, object] = {
    "nose_u": 0.240,
    "nose_v": 0.072,
    "nose_rx": 0.028,
    "nose_ry": 0.013,
    "philtrum": [(0.238, 0.083), (0.226, 0.142)],
    "mouth_u": 0.226,
    "mouth_v": 0.165,
    "chin": [(0.195, 0.232), (0.218, 0.240)],
}


def compute_canvas_size(
    scale: float = cfg.PET_SCALE,
    dpi_scale: float = 1.0,
) -> int:
    """Compute square canvas pixel size from PET_BASE_SIZE, scale, and physical DPI scale."""
    clamped_scale = max(cfg.PET_MIN_SCALE, min(cfg.PET_MAX_SCALE, float(scale)))
    clamped_dpi = max(1.0, min(2.5, float(dpi_scale)))
    return max(64, round(cfg.PET_BASE_SIZE * clamped_scale * clamped_dpi))


def compute_outline_width(canvas_size: int) -> int:
    """Compute proportional bold outline width (>= 2 px)."""
    ratio = max(0.5, float(canvas_size) / float(cfg.PET_BASE_SIZE))
    return max(2, round(cfg.PET_OUTLINE_BASE_WIDTH * ratio))


def _clamp_coord(val: float, limit: float) -> float:
    return min(max(val, 1.0), max(1.0, limit - 1.0))


def unit_to_canvas(
    u: float,
    v: float,
    *,
    canvas_size: int,
    facing: int,
    tf: Mapping[str, float],
    padding_ratio: float = cfg.PET_PADDING_RATIO,
    du: float = 0.0,
    dv: float = 0.0,
) -> Point:
    """Map normalized Pebble (u, v) in 0..1 space into canvas pixels with mirror, tilt, and squish."""
    u_eff = u + du
    v_eff = v + dv
    if facing >= 0:
        u_eff = 1.0 - u_eff

    size = float(canvas_size)
    pad = size * float(padding_ratio)
    inner = max(10.0, size - 2.0 * pad)

    base_x = pad + u_eff * inner
    base_y = pad + v_eff * inner

    cx = size * 0.5
    cy = size * 0.54
    lx = base_x - cx
    ly = (base_y - cy) * float(tf.get("squish_y", 1.0))

    tilt_rad = float(tf.get("tilt_rad", 0.0))
    cos_a = math.cos(tilt_rad)
    sin_a = math.sin(tilt_rad)

    scale_ratio = size / float(cfg.PET_BASE_SIZE)
    dx = float(tf.get("dx", 0.0)) * scale_ratio
    dy = float(tf.get("dy", 0.0)) * scale_ratio

    rx = cx + dx + lx * cos_a - ly * sin_a
    ry = cy + dy + lx * sin_a + ly * cos_a
    return (_clamp_coord(rx, size), _clamp_coord(ry, size))


def transform_poly(
    pts: Sequence[Point],
    *,
    canvas_size: int,
    facing: int,
    tf: Mapping[str, float],
    du: float = 0.0,
    dv: float = 0.0,
) -> list[Point]:
    """Transform a list of normalized points into canvas pixel coordinates."""
    return [
        unit_to_canvas(
            px,
            py,
            canvas_size=canvas_size,
            facing=facing,
            tf=tf,
            du=du,
            dv=dv,
        )
        for px, py in pts
    ]


def flatten_pts(pts: Sequence[Point]) -> list[float]:
    """Flatten [(x, y), ...] into [x0, y0, x1, y1, ...] for Tkinter Canvas."""
    out: list[float] = []
    for x, y in pts:
        out.extend((x, y))
    return out


def point_in_polygon(px: float, py: float, poly: Sequence[Point]) -> bool:
    """Ray-casting point-in-polygon check for hitbox verification."""
    n = len(poly)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside
