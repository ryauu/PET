"""Centralized UI layout, animation, color palette, and debug time-warp parameters."""

from __future__ import annotations

PET_WINDOW_TITLE = "Pebble"

# Transparent background key for Windows -transparentcolor (never used in drawing!)
TRANSPARENT_KEY = "#ff00fe"

# Character palette (from approved design brief)
COLOR_BODY_MAIN = "#8a8a8a"
COLOR_BODY_DARK = "#6b6b6b"
COLOR_BODY_LIGHT = "#b5b5b5"
COLOR_OUTLINE = "#111111"
COLOR_EYE_WHITE = "#ffffff"
COLOR_EYE_PUPIL = "#111111"
COLOR_TEAR = "#5fa8d3"
COLOR_AURA_WARM = "#f7d774"
COLOR_SPARKLE = "#ffe066"

# Bubble, input popup, and restore-dot colors
COLOR_BUBBLE_BG = "#fffdf7"
COLOR_BUBBLE_BORDER = "#333333"
COLOR_BUBBLE_FG = "#111111"
COLOR_RESTORE_BG = "#6b6b6b"
COLOR_RESTORE_RING = "#111111"
COLOR_RESTORE_TEXT = "#ffffff"

PET_PALETTE_COLORS = frozenset(
    {
        COLOR_BODY_MAIN,
        COLOR_BODY_DARK,
        COLOR_BODY_LIGHT,
        COLOR_OUTLINE,
        COLOR_EYE_WHITE,
        COLOR_EYE_PUPIL,
        COLOR_TEAR,
        COLOR_AURA_WARM,
        COLOR_SPARKLE,
        COLOR_BUBBLE_BG,
        COLOR_BUBBLE_BORDER,
        COLOR_BUBBLE_FG,
        COLOR_RESTORE_BG,
        COLOR_RESTORE_RING,
        COLOR_RESTORE_TEXT,
    }
)

# Canvas & body geometry
PET_BASE_SIZE = 200
PET_SCALE = 1.0
PET_MIN_SCALE = 0.5
PET_MAX_SCALE = 2.0
PET_PADDING_RATIO = 0.08
PET_OUTLINE_BASE_WIDTH = 4

PET_CANVAS_WIDTH = round(PET_BASE_SIZE * PET_SCALE)
PET_CANVAS_HEIGHT = round(PET_BASE_SIZE * PET_SCALE)
PET_OUTLINE_WIDTH = PET_OUTLINE_BASE_WIDTH
PET_DRAG_THRESHOLD_PX = 4

# Adaptive single-threaded root.after() pacing & walk behavior
IDLE_FRAME_MS = 350
ACTIVE_FRAME_MS = 60
WALK_STEP_PX = 3
WALK_PAUSE_MIN_TICKS = 10
WALK_PAUSE_MAX_TICKS = 26
WALK_MOVE_MIN_TICKS = 18
WALK_MOVE_MAX_TICKS = 45
BLINK_EVERY_TICKS = 12

# Walk stride animation (4 stride phases x WALK_FRAMES_PER_PHASE ticks @ ACTIVE_FRAME_MS)
WALK_FRAMES_PER_PHASE = 2
WALK_LEG_LIFT_V = 0.024
WALK_LEG_PLANT_V = 0.004
WALK_LEG_STRIDE_U = 0.014
WALK_LEG_PLANT_U = 0.012
WALK_LEG_TRANSITION_U = 0.006
WALK_BODY_BOB_PX = 1.5
WALK_TAIL_SWAY_V = 0.018

# Bubble, input popup & floating restore dot dimensions
BUBBLE_TTL_MS = 8000
BUBBLE_MAX_WIDTH = 260
BUBBLE_GAP_PX = 8
INPUT_POPUP_WIDTH = 340
INPUT_POPUP_HEIGHT = 76
RESTORE_DOT_SIZE = 38
RESTORE_DOT_MARGIN = 16
WORK_AREA_MARGIN = 4

# Debug time-warp intervals (seconds)
DEBUG_TIME_STEP_SHORT_SEC = 600.0
DEBUG_TIME_STEP_MEDIUM_SEC = 21600.0
DEBUG_TIME_STEP_LONG_SEC = 86400.0

# Custom character sprite packs (slice-4d.1)
CHARACTER_DIR_NAME = "characters"
CHARACTER_DEFAULT_ID = "pebble"
CHARACTER_MAX_FILE_MB = 5.0
CHARACTER_MAX_SRC_DIM = 2048
CHARACTER_MAX_IMPORT_DIM = 400
CHARACTER_MAX_PIXELS = 4_194_304
CHARACTER_ALPHA_THRESHOLD = 128
CHARACTER_CACHE_SIZE = 32
CHARACTER_ANGLE_STEP_DEG = 1.0
CHARACTER_SQUISH_STEP = 0.02
CHARACTER_WALK_HOP_PX = 6.0
CHARACTER_WALK_LAND_SQUISH = 0.94
CHARACTER_WALK_AIR_SQUISH = 1.04
CHARACTER_SHADOW_COLOR = "#444444"
CHARACTER_DEFAULT_ANCHOR_FEET = (0.50, 0.96)
CHARACTER_DEFAULT_ANCHOR_MOUTH = (0.50, 0.45)

# Screen-edge & window climb/fall animation (slice-4c.1 + slice-4c.1.1)
CLIMB_STEP_UP_PX = 2
CLIMB_STEP_DOWN_PX = 3
CLIMB_FALL_ACCEL_PX = 2.0
CLIMB_FALL_MAX_SPEED_PX = 12.0
CLIMB_COOLDOWN_BASE_SEC = 60.0
CLIMB_COOLDOWN_JITTER = 0.2
CLIMB_COOLDOWN_EMOTION_FACTORS: dict[str, float] = {
    "phan_khich": 0.5,
    "vui": 0.7,
    "hanh_dien": 0.7,
    "to_mo": 0.8,
    "binh_thuong": 1.0,
}
CLIMB_DURATION_MIN_SEC = 8.0
CLIMB_DURATION_MAX_SEC = 15.0
CLIMB_ANGLE_STEP_DEG = 2.0
CLIMB_FALL_BASE_RATE_PER_SEC = 0.015
CLIMB_FALL_TIME_SLOPE = 0.08
CLIMB_FALL_MIN_ELAPSED_SEC = 2.5
CLIMB_FALL_MIN_HEIGHT_PX = 80
CLIMB_FALL_EMOTION_FACTORS: dict[str, float] = {
    "phan_khich": 3.3,
    "vui": 1.0,
    "to_mo": 1.0,
    "hanh_dien": 1.0,
    "binh_thuong": 0.25,
}
CLIMB_LAND_DURATION_SEC = 0.30
CLIMB_RECOVER_DURATION_SEC = 1.4
CLIMB_RECOVER_SIT_DURATION_SEC = 2.0
CLIMB_SLIP_TILT_DEG = 18.0
CLIMB_DEBUG_SLIP_AFTER_SEC = 0.85
CLIMB_DEBUG_SLIP_HEIGHT_PAD_PX = 120
COLOR_DUST_FILL = "#b5b5b5"
COLOR_DUST_OUTLINE = "#6b6b6b"
COLOR_MOTION_LINE = "#444444"

# Dynamic floor detection (taskbar / auto-hide / F11 fullscreen) (slice-4c.1.2)
FLOOR_POLL_INTERVAL_SEC = 0.5
FLOOR_CONFIRM_POLLS = 2
FLOOR_SNAP_TOLERANCE_PX = 8
FLOOR_DROP_MIN_PX = 20
FLOOR_FULLSCREEN_TOLERANCE_PX = 2
FLOOR_DEBUG_OFFSET_PX = 48

# Drag-drop falling & per-emotion down/get_up/react animation (slice-4c.1.3)
DROP_FALL_MIN_HEIGHT_PX = 40
DROP_DEBUG_HEIGHT_PX = 220
DROP_FALL_ACCEL_PX = 4.5
DROP_FALL_MAX_SPEED_PX = 48.0
DROP_GENTLE_SPEED_PX = 10
DROP_DOWN_RATIO = 0.28
DROP_GETUP_RATIO = 0.27
DROP_RECOVER_DURATIONS: dict[str, float] = {
    "vui": 2.0,
    "phan_khich": 2.0,
    "hanh_dien": 2.0,
    "to_mo": 2.0,
    "binh_thuong": 2.0,
    "doi": 2.6,
    "buon": 2.8,
    "tui": 2.8,
    "so_set": 3.0,
    "met": 3.2,
}

# Temporary preview flag for slice-4c.1.3.1 (remove with unchosen eye branch after selection):
# "A" = concave-up closed-eye arc (∪) at eye center; "B" = open eye with shrunk pupil.
DOWN_EYE_PREVIEW_MODE: str = "A"
