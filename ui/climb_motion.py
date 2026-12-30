"""Pure screen-edge climbing, slip/fall, land & recover state machine (no tkinter, no SQL, no EnumWindows)."""

from __future__ import annotations

import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

from core import app_paths
from core.body_state import BodyState
from ui import ui_config as cfg

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_DIR / "config.json"

CLIMB_MODES = frozenset({"idle", "climb_up", "climb_down", "fall", "glide", "land", "recover"})


def is_climb_blocked(state: BodyState) -> bool:
    """Return True when pet must not start/continue climbing (tired, so_set, doi, buon, tui)."""
    return (
        ("met" in state.tags)
        or (state.primary in ("so_set", "doi", "buon", "tui"))
        or (state.posture in ("cower", "turned_away"))
    )


def describe_climb_block_reason(state: BodyState) -> str | None:
    """Return a concise Vietnamese reason string when climbing is blocked, else None."""
    if not is_climb_blocked(state):
        return None
    if "met" in state.tags:
        return "Bị chặn khi pet đang mệt (met)."
    return f"Bị chặn khi pet đang ở trạng thái tiêu cực ({state.primary})."


def compute_climb_pose(mode: str, wall_side: str) -> tuple[float, int]:
    """Return (rotation_deg, facing) so feet hug wall and head points up (climb_up) or down (climb_down)."""
    side = "right" if wall_side == "right" else "left"
    if mode == "climb_up":
        return (90.0, -1) if side == "left" else (-90.0, 1)
    if mode == "climb_down":
        # Head faces downward toward floor (approved option: quay đầu hướng xuống).
        return (90.0, 1) if side == "left" else (-90.0, -1)
    return (0.0, -1)


def compute_cooldown_bounds() -> tuple[float, float]:
    """Return (min_sec, max_sec) base cooldown bounds from CLIMB_COOLDOWN_BASE_SEC and JITTER."""
    base = float(cfg.CLIMB_COOLDOWN_BASE_SEC)
    jitter = max(0.0, float(cfg.CLIMB_COOLDOWN_JITTER))
    return (base * (1.0 - jitter), base * (1.0 + jitter))


def cooldown_emotion_factor(state: BodyState) -> float:
    """Return cooldown multiplier for current primary emotion (smaller = counts down faster)."""
    return float(cfg.CLIMB_COOLDOWN_EMOTION_FACTORS.get(state.primary, 1.0))


def compute_slip_probability(
    state: BodyState,
    *,
    elapsed_sec: float,
    height_above_floor_px: int,
    dt_sec: float,
) -> float:
    """Compute per-tick slip probability independent of FPS (0 when blocked, early, or near floor)."""
    if is_climb_blocked(state):
        return 0.0
    if elapsed_sec < cfg.CLIMB_FALL_MIN_ELAPSED_SEC:
        return 0.0
    if height_above_floor_px < cfg.CLIMB_FALL_MIN_HEIGHT_PX:
        return 0.0
    if dt_sec <= 0.0:
        return 0.0
    factor = float(cfg.CLIMB_FALL_EMOTION_FACTORS.get(state.primary, 0.0))
    if factor <= 0.0:
        return 0.0
    rate = (
        float(cfg.CLIMB_FALL_BASE_RATE_PER_SEC)
        * factor
        * (1.0 + float(cfg.CLIMB_FALL_TIME_SLOPE) * max(0.0, elapsed_sec - float(cfg.CLIMB_FALL_MIN_ELAPSED_SEC)))
    )
    return min(0.5, 1.0 - math.exp(-rate * float(dt_sec)))


def choose_recover_style(state: BodyState, *, reason: str = "slip") -> str | None:
    """Map current BodyState + fall reason to post-fall recovery animation style."""
    if reason == "blocked":
        if ("met" in state.tags) or (state.primary in ("so_set", "doi")):
            return None
        if state.primary in ("vui", "phan_khich"):
            return "laugh_bounce"
        if state.primary == "to_mo":
            return "look_up"
        if state.primary in ("buon", "tui"):
            return "sit_quiet"
        return "brush_off"
    if "met" in state.tags:
        return "tired_recover"
    if state.primary in ("vui", "phan_khich"):
        return "laugh_bounce"
    if state.primary == "to_mo":
        return "look_up"
    if state.primary in ("buon", "tui"):
        return "sit_quiet"
    if state.primary == "doi":
        return "sulk_recover"
    if state.primary == "so_set":
        return "cower_recover"
    return "brush_off"


def get_recover_duration(state: BodyState, *, reason: str = "slip") -> float:
    """Return total recover duration (seconds) for current emotion and fall reason."""
    if reason == "blocked":
        return float(
            cfg.CLIMB_RECOVER_SIT_DURATION_SEC
            if state.primary in ("buon", "tui")
            else cfg.CLIMB_RECOVER_DURATION_SEC
        )
    if "met" in state.tags:
        return float(cfg.DROP_RECOVER_DURATIONS["met"])
    return float(cfg.DROP_RECOVER_DURATIONS.get(state.primary, 2.0))


def get_recover_subphase(progress: float) -> tuple[str, float]:
    """Split recover progress [0..1] into ('down' | 'get_up' | 'react', sub_progress [0..1])."""
    p = min(1.0, max(0.0, float(progress)))
    d_end = float(cfg.DROP_DOWN_RATIO)
    g_end = d_end + float(cfg.DROP_GETUP_RATIO)
    if p < d_end:
        return ("down", p / max(1e-6, d_end))
    if p < g_end:
        return ("get_up", (p - d_end) / max(1e-6, g_end - d_end))
    return ("react", (p - g_end) / max(1e-6, 1.0 - g_end))


def _load_config_flag(key: str, config_path: Path | str | None, default: bool = True) -> bool:
    cfg_file = Path(config_path) if config_path is not None else app_paths.get_config_path()
    try:
        raw = json.loads(cfg_file.read_text(encoding="utf-8"))
        return bool(raw.get(key, default))
    except Exception:
        return default


def _save_config_flag(key: str, value: bool, config_path: Path | str | None) -> None:
    cfg_file = Path(config_path) if config_path is not None else app_paths.get_config_path()
    data: dict[str, object] = {}
    if cfg_file.exists():
        try:
            loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    data[key] = bool(value)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_allow_window_climb(config_path: Path | str | None = None) -> bool:
    """Read allow_window_climb flag from config.json (defaults to True)."""
    return _load_config_flag("allow_window_climb", config_path, default=True)


def save_allow_window_climb(allowed: bool, config_path: Path | str | None = None) -> None:
    """Persist allow_window_climb flag into config.json while preserving other keys."""
    _save_config_flag("allow_window_climb", allowed, config_path)


def load_playful_climb(config_path: Path | str | None = None) -> bool:
    """Read playful_climb flag from config.json (defaults to True)."""
    return _load_config_flag("playful_climb", config_path, default=True)


def save_playful_climb(playful: bool, config_path: Path | str | None = None) -> None:
    """Persist playful_climb flag into config.json while preserving other keys."""
    _save_config_flag("playful_climb", playful, config_path)


def load_drop_fall(config_path: Path | str | None = None) -> bool:
    """Read drop_fall flag from config.json (defaults to True; independent of allow_window_climb)."""
    return _load_config_flag("drop_fall", config_path, default=True)


def save_drop_fall(enabled: bool, config_path: Path | str | None = None) -> None:
    """Persist drop_fall flag into config.json while preserving other keys."""
    _save_config_flag("drop_fall", enabled, config_path)


@dataclass
class ClimbState:
    mode: str = "idle"
    wall_side: str = "left"
    fall_speed: float = 0.0
    fall_reason: str = ""
    slip_from_mode: str = ""
    recover_style: str = ""
    sub_elapsed_sec: float = 0.0
    sub_duration_sec: float = 0.0
    active_elapsed_sec: float = 0.0
    active_limit_sec: float = 0.0
    idle_cooldown_left_sec: float = cfg.CLIMB_COOLDOWN_BASE_SEC
    debug_forced: bool = False
    debug_slip_after_sec: float = 0.0


class ClimbController:
    """Deterministic single-threaded controller for climb_up / climb_down / fall / land / recover."""

    def __init__(self, *, rng: random.Random | None = None) -> None:
        self._rng = rng if rng is not None else random.Random()
        self.state = ClimbState(idle_cooldown_left_sec=self._next_cooldown())

    def _next_cooldown(self) -> float:
        lo, hi = compute_cooldown_bounds()
        return float(self._rng.uniform(lo, hi))

    def _next_duration(self) -> float:
        return float(self._rng.uniform(cfg.CLIMB_DURATION_MIN_SEC, cfg.CLIMB_DURATION_MAX_SEC))

    def _edge_x(self, wall_side: str, canvas_size: int, work_area: tuple[int, int, int, int]) -> int:
        wa_l, _wa_t, wa_r, _wa_b = work_area
        if wall_side == "right":
            return max(wa_l, wa_r - canvas_size)
        return wa_l

    def _nearest_wall(self, pet_x: int, canvas_size: int, work_area: tuple[int, int, int, int]) -> str:
        wa_l, _wa_t, wa_r, _wa_b = work_area
        dist_left = abs(pet_x - wa_l)
        dist_right = abs((pet_x + canvas_size) - wa_r)
        return "left" if dist_left <= dist_right else "right"

    def current_effect(self) -> str:
        """Return active visual overlay key for renderers ('slip', 'land', 'recover_*', or '')."""
        if self.state.mode == "fall" and self.state.fall_reason in ("slip", "drop", "floor_drop"):
            return "slip"
        if self.state.mode == "land":
            return "land"
        if self.state.mode == "recover" and self.state.recover_style:
            return f"recover_{self.state.recover_style}"
        return ""

    def current_progress(self) -> float:
        """Return normalized progress [0..1] for timed land/recover animations."""
        if self.state.sub_duration_sec <= 0.0:
            return 0.0
        return min(1.0, max(0.0, self.state.sub_elapsed_sec / self.state.sub_duration_sec))

    def start_climb(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
        *,
        wall_side: str | None = None,
        debug_forced: bool = False,
    ) -> tuple[int, int]:
        _wa_l, wa_t, _wa_r, wa_b = work_area
        side = wall_side if wall_side in ("left", "right") else self._nearest_wall(pet_x, canvas_size, work_area)
        self.state.mode = "climb_up"
        self.state.wall_side = side
        self.state.fall_speed = 0.0
        self.state.fall_reason = ""
        self.state.slip_from_mode = ""
        self.state.recover_style = ""
        self.state.sub_elapsed_sec = 0.0
        self.state.sub_duration_sec = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = self._next_duration()
        self.state.debug_forced = bool(debug_forced)
        self.state.debug_slip_after_sec = 0.0
        floor_y = max(wa_t, wa_b - canvas_size)
        ny = min(max(pet_y, wa_t), floor_y)
        return (self._edge_x(side, canvas_size, work_area), ny)

    def start_debug_climb_then_slip(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
        *,
        wall_side: str | None = None,
        climb_sec: float | None = None,
        mode: str = "climb_up",
    ) -> tuple[int, int]:
        """Place pet on nearest wall with safe drop clearance, climb briefly, then slip & recover."""
        _wa_l, wa_t, _wa_r, wa_b = work_area
        floor_y = max(wa_t, wa_b - canvas_size)
        target_height = max(
            int(cfg.CLIMB_FALL_MIN_HEIGHT_PX) + int(cfg.CLIMB_DEBUG_SLIP_HEIGHT_PAD_PX),
            canvas_size,
        )
        start_y = min(floor_y, max(wa_t + 30, floor_y - target_height))
        nx, ny = self.start_climb(
            pet_x,
            start_y,
            canvas_size,
            work_area,
            wall_side=wall_side,
            debug_forced=True,
        )
        if mode == "climb_down":
            self.state.mode = "climb_down"
        delay = float(cfg.CLIMB_DEBUG_SLIP_AFTER_SEC if climb_sec is None else climb_sec)
        self.state.debug_slip_after_sec = max(0.0, delay)
        self.state.active_limit_sec = max(
            self.state.active_limit_sec,
            self.state.debug_slip_after_sec * 3.0,
        )
        return (nx, ny)

    def start_fall(self, reason: str = "blocked") -> None:
        if self.state.mode in ("climb_up", "climb_down"):
            self.state.slip_from_mode = self.state.mode
            self.state.mode = "fall"
            self.state.fall_reason = reason
            self.state.fall_speed = 0.0
            self.state.sub_elapsed_sec = 0.0
            self.state.sub_duration_sec = 0.0

    def trigger_debug_slip(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
    ) -> tuple[int, int]:
        """Trigger a visual slip fall immediately for hands-on testing (zero DB/emotion side effects)."""
        _wa_l, wa_t, _wa_r, wa_b = work_area
        floor_y = max(wa_t, wa_b - canvas_size)
        if self.state.mode in ("climb_up", "climb_down"):
            self.start_fall(reason="slip")
            return (pet_x, pet_y)
        side = self._nearest_wall(pet_x, canvas_size, work_area)
        drop_h = max(cfg.CLIMB_FALL_MIN_HEIGHT_PX + 100, canvas_size)
        ny = max(wa_t + 20, floor_y - drop_h)
        ny = min(ny, floor_y)
        nx = self._edge_x(side, canvas_size, work_area)
        self.state.mode = "fall"
        self.state.wall_side = side
        self.state.fall_reason = "slip"
        self.state.slip_from_mode = "climb_up"
        self.state.fall_speed = 0.0
        self.state.recover_style = ""
        self.state.sub_elapsed_sec = 0.0
        self.state.sub_duration_sec = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = 0.0
        return (nx, ny)

    def start_floor_drop(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
    ) -> tuple[int, int]:
        """Start a gravity fall caused by the floor lowering (ignores emotion/climb flags)."""
        wa_l, wa_t, wa_r, wa_b = work_area
        floor_y = max(wa_t, wa_b - canvas_size)
        nx = min(max(pet_x, wa_l), max(wa_l, wa_r - canvas_size))
        ny = min(max(pet_y, wa_t), floor_y)
        self.state.mode = "fall"
        self.state.fall_reason = "floor_drop"
        self.state.slip_from_mode = ""
        self.state.fall_speed = 0.0
        self.state.recover_style = ""
        self.state.sub_elapsed_sec = 0.0
        self.state.sub_duration_sec = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = 0.0
        self.state.debug_forced = False
        self.state.debug_slip_after_sec = 0.0
        return (nx, ny)

    def start_drop_fall(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
        *,
        debug_forced: bool = False,
    ) -> tuple[int, int]:
        """Start a gravity fall from dragging & dropping above the floor (all emotions)."""
        wa_l, wa_t, wa_r, wa_b = work_area
        floor_y = max(wa_t, wa_b - canvas_size)
        nx = min(max(pet_x, wa_l), max(wa_l, wa_r - canvas_size))
        ny = min(max(pet_y, wa_t), floor_y)
        self.state.mode = "fall"
        self.state.fall_reason = "drop"
        self.state.slip_from_mode = ""
        self.state.fall_speed = 0.0
        self.state.recover_style = ""
        self.state.sub_elapsed_sec = 0.0
        self.state.sub_duration_sec = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = 0.0
        self.state.debug_forced = bool(debug_forced)
        self.state.debug_slip_after_sec = 0.0
        return (nx, ny)

    def start_debug_drop(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
    ) -> tuple[int, int]:
        """Lift pet to DROP_DEBUG_HEIGHT_PX above floor and drop immediately (works in preview & negatives)."""
        _wa_l, wa_t, _wa_r, wa_b = work_area
        floor_y = max(wa_t, wa_b - canvas_size)
        start_y = min(floor_y, max(wa_t + 20, floor_y - int(cfg.DROP_DEBUG_HEIGHT_PX)))
        return self.start_drop_fall(pet_x, start_y, canvas_size, work_area, debug_forced=True)

    def start_gentle_glide(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
        *,
        debug_forced: bool = False,
    ) -> tuple[int, int]:
        """Smoothly lower pet onto the floor without tumbling (Q1 when drop_fall is disabled)."""
        wa_l, wa_t, wa_r, wa_b = work_area
        floor_y = max(wa_t, wa_b - canvas_size)
        nx = min(max(pet_x, wa_l), max(wa_l, wa_r - canvas_size))
        ny = min(max(pet_y, wa_t), floor_y)
        self.state.mode = "glide"
        self.state.fall_reason = "gentle"
        self.state.slip_from_mode = ""
        self.state.fall_speed = 0.0
        self.state.recover_style = ""
        self.state.sub_elapsed_sec = 0.0
        self.state.sub_duration_sec = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = 0.0
        self.state.debug_forced = bool(debug_forced)
        self.state.debug_slip_after_sec = 0.0
        return (nx, ny)

    def cancel_for_drag(self) -> None:
        self.state.mode = "idle"
        self.state.fall_speed = 0.0
        self.state.fall_reason = ""
        self.state.slip_from_mode = ""
        self.state.recover_style = ""
        self.state.sub_elapsed_sec = 0.0
        self.state.sub_duration_sec = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = 0.0
        self.state.debug_forced = False
        self.state.debug_slip_after_sec = 0.0
        self.state.idle_cooldown_left_sec = self._next_cooldown()

    def step(
        self,
        dt_sec: float,
        *,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
        state: BodyState,
        allow_climb: bool,
        playful_climb: bool = True,
        is_walking: bool,
        preview_active: bool,
        input_open: bool,
        hidden: bool,
        dragging: bool,
    ) -> tuple[int, int]:
        wa_l, wa_t, wa_r, wa_b = work_area
        floor_y = max(wa_t, wa_b - canvas_size)
        dt = max(0.0, float(dt_sec))

        if dragging:
            self.cancel_for_drag()
            return (pet_x, pet_y)

        if hidden:
            if (
                self.state.mode != "idle"
                or self.state.debug_forced
                or self.state.debug_slip_after_sec > 0.0
            ):
                self.cancel_for_drag()
            return (pet_x, pet_y)

        is_drop_chain = (
            self.state.fall_reason in ("drop", "floor_drop")
            and self.state.mode != "idle"
        )
        is_glide = self.state.mode == "glide"

        if preview_active and (not self.state.debug_forced) and (not is_drop_chain) and (not is_glide):
            if self.state.mode != "idle":
                self.cancel_for_drag()
            return (pet_x, pet_y)

        if (not allow_climb) and (not is_drop_chain) and (not is_glide):
            self.state.debug_forced = False
            self.state.debug_slip_after_sec = 0.0
            if preview_active and self.state.mode != "idle":
                self.cancel_for_drag()
                return (pet_x, pet_y)

        if self.state.mode == "glide":
            nx = min(max(pet_x, wa_l), max(wa_l, wa_r - canvas_size))
            ny = min(floor_y, pet_y + max(1, int(cfg.DROP_GENTLE_SPEED_PX)))
            if ny >= floor_y:
                # End glide cleanly without resetting climb cooldown.
                self.state.mode = "idle"
                self.state.fall_reason = ""
                self.state.fall_speed = 0.0
                self.state.debug_forced = False
                self.state.debug_slip_after_sec = 0.0
                return (nx, floor_y)
            return (nx, ny)

        if self.state.mode in ("climb_up", "climb_down"):
            if (not allow_climb) or is_climb_blocked(state):
                self.state.debug_forced = False
                self.state.debug_slip_after_sec = 0.0
                self.start_fall(reason="blocked")
            else:
                self.state.active_elapsed_sec += dt
                nx = self._edge_x(self.state.wall_side, canvas_size, work_area)
                if (
                    self.state.debug_forced
                    and self.state.debug_slip_after_sec > 0.0
                    and self.state.active_elapsed_sec >= self.state.debug_slip_after_sec
                ):
                    self.state.debug_slip_after_sec = 0.0
                    self.start_fall(reason="slip")
                    return (nx, pet_y)
                if playful_climb:
                    p_slip = compute_slip_probability(
                        state,
                        elapsed_sec=self.state.active_elapsed_sec,
                        height_above_floor_px=max(0, floor_y - pet_y),
                        dt_sec=dt,
                    )
                    if p_slip > 0.0 and self._rng.random() < p_slip:
                        self.start_fall(reason="slip")
                        return (nx, pet_y)
                if self.state.mode == "climb_up":
                    ny = max(wa_t, pet_y - cfg.CLIMB_STEP_UP_PX)
                    if ny <= wa_t or self.state.active_elapsed_sec >= self.state.active_limit_sec * 0.55:
                        self.state.mode = "climb_down"
                    return (nx, ny)
                ny = min(floor_y, pet_y + cfg.CLIMB_STEP_DOWN_PX)
                if ny >= floor_y:
                    self.cancel_for_drag()
                    return (nx, floor_y)
                if self.state.active_elapsed_sec >= self.state.active_limit_sec:
                    self.start_fall(reason="blocked")
                return (nx, ny)

        if self.state.mode == "fall":
            self.state.sub_elapsed_sec += dt
            if self.state.fall_reason == "drop":
                accel = float(cfg.DROP_FALL_ACCEL_PX)
                max_spd = float(cfg.DROP_FALL_MAX_SPEED_PX)
            else:
                accel = float(cfg.CLIMB_FALL_ACCEL_PX)
                max_spd = float(cfg.CLIMB_FALL_MAX_SPEED_PX)
            self.state.fall_speed = min(max_spd, self.state.fall_speed + accel)
            ny = min(floor_y, pet_y + round(self.state.fall_speed))
            nx = min(max(pet_x, wa_l), max(wa_l, wa_r - canvas_size))
            if ny >= floor_y:
                if (not allow_climb) and (not is_drop_chain):
                    self.cancel_for_drag()
                    return (nx, floor_y)
                should_land = is_drop_chain or (
                    (playful_climb or self.state.debug_forced)
                    and (
                        (self.state.fall_reason == "slip")
                        or (self.state.fall_reason == "blocked" and state.primary in ("buon", "tui"))
                    )
                )
                if should_land:
                    self.state.mode = "land"
                    self.state.fall_speed = 0.0
                    self.state.sub_elapsed_sec = 0.0
                    self.state.sub_duration_sec = float(
                        cfg.DROP_LAND_DURATION_SEC if is_drop_chain else cfg.CLIMB_LAND_DURATION_SEC
                    )
                    return (nx, floor_y)
                self.cancel_for_drag()
                return (nx, floor_y)
            return (nx, ny)

        if self.state.mode == "land":
            if (not is_drop_chain) and ((not allow_climb) or (not (playful_climb or self.state.debug_forced))):
                self.cancel_for_drag()
                return (pet_x, floor_y)
            self.state.sub_elapsed_sec += dt
            if self.state.sub_elapsed_sec >= self.state.sub_duration_sec:
                style = choose_recover_style(state, reason=self.state.fall_reason)
                if style is None:
                    self.cancel_for_drag()
                else:
                    self.state.mode = "recover"
                    self.state.recover_style = style
                    self.state.sub_elapsed_sec = 0.0
                    self.state.sub_duration_sec = get_recover_duration(
                        state,
                        reason=self.state.fall_reason,
                    )
            return (pet_x, floor_y)

        if self.state.mode == "recover":
            if (not is_drop_chain) and (
                (not allow_climb)
                or (not (playful_climb or self.state.debug_forced))
                or (
                    self.state.fall_reason == "blocked"
                    and (("met" in state.tags) or (state.primary in ("so_set", "doi")))
                )
            ):
                self.cancel_for_drag()
                return (pet_x, floor_y)
            self.state.sub_elapsed_sec += dt
            if self.state.sub_elapsed_sec >= self.state.sub_duration_sec:
                reset_max_cd = (
                    self.state.fall_reason in ("slip", "drop", "floor_drop")
                    or self.state.recover_style == "sit_quiet"
                )
                self.cancel_for_drag()
                if reset_max_cd:
                    self.state.idle_cooldown_left_sec = compute_cooldown_bounds()[1]
            return (pet_x, floor_y)

        # Idle state: cooldown counts down ONLY while truly idle and eligible.
        can_count_cooldown = (
            allow_climb
            and (not is_walking)
            and (not preview_active)
            and (not input_open)
            and (not hidden)
            and (not is_climb_blocked(state))
        )
        if can_count_cooldown:
            factor = max(0.1, cooldown_emotion_factor(state))
            self.state.idle_cooldown_left_sec -= dt / factor
            if self.state.idle_cooldown_left_sec <= 0.0:
                return self.start_climb(pet_x, pet_y, canvas_size, work_area)

        return (pet_x, pet_y)


class FloorTracker:
    """Confirms work-area changes across consecutive polls to prevent Alt+Tab flicker."""

    def __init__(
        self,
        initial_work_area: tuple[int, int, int, int],
        *,
        confirm_polls: int = cfg.FLOOR_CONFIRM_POLLS,
    ) -> None:
        self.confirmed_work_area: tuple[int, int, int, int] = initial_work_area
        self.confirm_polls = max(1, int(confirm_polls))
        self._pending_work_area: tuple[int, int, int, int] | None = None
        self._pending_count: int = 0

    def observe(
        self,
        raw_work_area: tuple[int, int, int, int],
    ) -> tuple[bool, tuple[int, int, int, int], tuple[int, int, int, int]]:
        """Observe one poll sample; returns (changed, prev_confirmed, new_confirmed)."""
        if raw_work_area == self.confirmed_work_area:
            self._pending_work_area = None
            self._pending_count = 0
            return (False, self.confirmed_work_area, self.confirmed_work_area)
        if raw_work_area == self._pending_work_area:
            self._pending_count += 1
        else:
            self._pending_work_area = raw_work_area
            self._pending_count = 1
        if self._pending_count >= self.confirm_polls:
            prev = self.confirmed_work_area
            self.confirmed_work_area = raw_work_area
            self._pending_work_area = None
            self._pending_count = 0
            return (True, prev, self.confirmed_work_area)
        return (False, self.confirmed_work_area, self.confirmed_work_area)

    def force_apply(
        self,
        work_area: tuple[int, int, int, int],
    ) -> tuple[bool, tuple[int, int, int, int], tuple[int, int, int, int]]:
        """Immediately apply work_area (used by debug floor toggle) and clear pending state."""
        self._pending_work_area = None
        self._pending_count = 0
        if work_area == self.confirmed_work_area:
            return (False, self.confirmed_work_area, self.confirmed_work_area)
        prev = self.confirmed_work_area
        self.confirmed_work_area = work_area
        return (True, prev, work_area)


def apply_floor_change(
    ctrl: ClimbController,
    *,
    prev_work_area: tuple[int, int, int, int],
    new_work_area: tuple[int, int, int, int],
    pet_x: int,
    pet_y: int,
    canvas_size: int,
    is_walking: bool,
    dragging: bool,
    hidden: bool,
) -> tuple[int, int, bool, bool]:
    """React to a confirmed floor change across all pet modes.

    Returns (nx, ny, new_is_walking, deferred).
    """
    prev_floor_y = max(prev_work_area[1], prev_work_area[3] - canvas_size)
    new_wa_l, new_wa_t, new_wa_r, new_wa_b = new_work_area
    new_floor_y = max(new_wa_t, new_wa_b - canvas_size)
    nx = min(max(pet_x, new_wa_l), max(new_wa_l, new_wa_r - canvas_size))

    # Dragging: defer reaction until pointer release.
    if dragging:
        return (pet_x, pet_y, is_walking, True)

    # Hidden: cancel active motion without starting a drop animation; snap if on old floor or below new floor.
    if hidden:
        if ctrl.state.mode != "idle":
            ctrl.cancel_for_drag()
        if pet_y > new_floor_y or abs(pet_y - prev_floor_y) <= cfg.FLOOR_SNAP_TOLERANCE_PX:
            ny = new_floor_y
        else:
            ny = min(max(pet_y, new_wa_t), new_floor_y)
        return (nx, ny, False, False)

    # Climbing: cancel climb first, then handle against the new floor.
    if ctrl.state.mode in ("climb_up", "climb_down"):
        ctrl.cancel_for_drag()
        if pet_y > new_floor_y:
            return (nx, new_floor_y, False, False)
        if new_floor_y - pet_y >= cfg.FLOOR_DROP_MIN_PX:
            dx, dy = ctrl.start_floor_drop(nx, pet_y, canvas_size, new_work_area)
            return (dx, dy, False, False)
        return (nx, new_floor_y, False, False)

    # Already falling or gliding: keep horizontal clamp and ensure pet is not below new floor.
    if ctrl.state.mode in ("fall", "glide"):
        return (nx, min(max(pet_y, new_wa_t), new_floor_y), False, False)

    # Land / recover: follow floor up or drop if floor lowered significantly beneath pet.
    if ctrl.state.mode in ("land", "recover"):
        if pet_y > new_floor_y:
            return (nx, new_floor_y, False, False)
        if new_floor_y - pet_y >= cfg.FLOOR_DROP_MIN_PX:
            dx, dy = ctrl.start_floor_drop(nx, pet_y, canvas_size, new_work_area)
            return (dx, dy, False, False)
        return (nx, new_floor_y, False, False)

    # Idle or walking:
    if pet_y > new_floor_y:
        # Floor rose above pet -> push pet up cleanly onto the new floor.
        return (nx, new_floor_y, is_walking, False)
    if new_floor_y > pet_y and abs(pet_y - prev_floor_y) <= cfg.FLOOR_SNAP_TOLERANCE_PX:
        # Pet was standing on the old floor and the floor lowered.
        if new_floor_y - pet_y >= cfg.FLOOR_DROP_MIN_PX:
            dx, dy = ctrl.start_floor_drop(nx, pet_y, canvas_size, new_work_area)
            return (dx, dy, False, False)
        return (nx, new_floor_y, is_walking, False)

    # Pet was intentionally floating above the old floor (leave untouched until 4c.1.3).
    return (nx, min(max(pet_y, new_wa_t), new_floor_y), is_walking, False)
