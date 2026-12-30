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


# Chunky diagonal 3/4-view faceted stone body (normalized 0..1 facing left)
BODY_POLY: list[Point] = [
    (0.152, 0.036),
    (0.252, 0.016),
    (0.355, 0.010),
    (0.470, 0.052),
    (0.590, 0.125),
    (0.692, 0.248),
    (0.754, 0.435),
    (0.778, 0.618),
    (0.742, 0.768),
    (0.665, 0.842),
    (0.515, 0.862),
    (0.340, 0.855),
    (0.228, 0.818),
    (0.165, 0.705),
    (0.088, 0.555),
    (0.038, 0.398),
    (0.048, 0.270),
    (0.090, 0.150),
    (0.126, 0.082),
]

# Three distinct interior rock seam groups
BODY_SEAMS: dict[str, list[list[Point]]] = {
    "cheek": [
        [(0.042, 0.398), (0.205, 0.348), (0.372, 0.312)],
    ],
    "crown": [
        [(0.452, 0.050), (0.464, 0.088), (0.462, 0.118)],
    ],
    "flank": [
        [(0.556, 0.402), (0.635, 0.502), (0.695, 0.625), (0.722, 0.750)],
        [(0.648, 0.504), (0.708, 0.498), (0.756, 0.490)],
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

# Four tall light-gray paws clustered snugly together and flaring at bottom (left -> right)
LEGS: dict[str, dict[str, object]] = {
    "leg_back_left": {
        "behind_body": True,
        "poly": [
            (0.205, 0.842),
            (0.265, 0.798),
            (0.355, 0.805),
            (0.395, 0.875),
            (0.382, 0.935),
            (0.285, 0.946),
            (0.208, 0.932),
            (0.196, 0.892),
        ],
    },
    "leg_front_left": {
        "behind_body": False,
        "poly": [
            (0.288, 0.770),
            (0.322, 0.726),
            (0.376, 0.735),
            (0.422, 0.805),
            (0.438, 0.905),
            (0.434, 0.962),
            (0.402, 0.978),
            (0.354, 0.948),
            (0.308, 0.882),
            (0.285, 0.818),
        ],
    },
    "leg_front_right": {
        "behind_body": False,
        "poly": [
            (0.430, 0.758),
            (0.464, 0.698),
            (0.518, 0.695),
            (0.564, 0.738),
            (0.580, 0.835),
            (0.570, 0.942),
            (0.532, 0.986),
            (0.478, 0.988),
            (0.442, 0.945),
            (0.426, 0.842),
        ],
    },
    "leg_back_right": {
        "behind_body": False,
        "poly": [
            (0.578, 0.815),
            (0.628, 0.768),
            (0.686, 0.774),
            (0.724, 0.828),
            (0.742, 0.922),
            (0.715, 0.976),
            (0.642, 0.980),
            (0.588, 0.954),
            (0.574, 0.885),
        ],
    },
}

LEG_BACK_RIGHT_CREASE: list[Point] = [(0.594, 0.872), (0.620, 0.922)]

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
    "cu": 0.502,
    "cv": 0.258,
    "rx": 0.140,
    "ry": 0.156,
    "pupil_ratio": 0.65,
    "pupil_du": 0.015,
    "pupil_dv": 0.008,
}

SECONDARY_EYE: dict[str, float] = {
    "cu": 0.088,
    "cv": 0.218,
    "rx": 0.074,
    "ry": 0.120,
    "pupil_ratio": 0.54,
    "pupil_du": -0.022,
    "pupil_dv": -0.012,
    "tilt_deg": 20.0,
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
    fit_scale = float(tf.get("fit_scale", 1.0))
    lx = (base_x - cx) * fit_scale
    ly = (base_y - cy) * float(tf.get("squish_y", 1.0)) * fit_scale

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
