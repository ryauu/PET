"""Centralized UI layout, animation, color palette, and debug time-warp parameters."""

from __future__ import annotations

PET_WINDOW_TITLE = "my_pet"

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
