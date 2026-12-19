"""Pure screen-edge climbing & falling state machine (no tkinter, no SQL, no EnumWindows)."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

from core.body_state import BodyState
from ui import ui_config as cfg

PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_DIR / "config.json"

CLIMB_MODES = frozenset({"idle", "climb_up", "climb_down", "fall"})


def is_climb_blocked(state: BodyState) -> bool:
    """Return True when pet must not climb/stay on walls (tired, so_set, doi)."""
    return (
        ("met" in state.tags)
        or (state.primary in ("so_set", "doi"))
        or (state.posture in ("cower", "turned_away"))
    )


def compute_climb_pose(mode: str, wall_side: str) -> tuple[float, int]:
    """Return (rotation_deg, facing) so feet hug wall and head points up (climb_up) or down (climb_down)."""
    side = "right" if wall_side == "right" else "left"
    if mode == "climb_up":
        return (90.0, -1) if side == "left" else (-90.0, 1)
    if mode == "climb_down":
        # Head faces downward toward floor (approved option: quay đầu hướng xuống).
        return (90.0, 1) if side == "left" else (-90.0, -1)
    return (0.0, -1)


def load_allow_window_climb(config_path: Path | str | None = None) -> bool:
    """Read allow_window_climb flag from config.json (defaults to True)."""
    cfg_file = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    try:
        raw = json.loads(cfg_file.read_text(encoding="utf-8"))
        return bool(raw.get("allow_window_climb", True))
    except Exception:
        return True


def save_allow_window_climb(allowed: bool, config_path: Path | str | None = None) -> None:
    """Persist allow_window_climb flag into config.json while preserving other keys."""
    cfg_file = Path(config_path) if config_path is not None else DEFAULT_CONFIG_PATH
    data: dict[str, object] = {}
    if cfg_file.exists():
        try:
            loaded = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except Exception:
            data = {}
    data["allow_window_climb"] = bool(allowed)
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


@dataclass
class ClimbState:
    mode: str = "idle"
    wall_side: str = "left"
    fall_speed: float = 0.0
    active_elapsed_sec: float = 0.0
    active_limit_sec: float = 0.0
    idle_cooldown_left_sec: float = cfg.CLIMB_COOLDOWN_MIN_SEC


class ClimbController:
    """Deterministic single-threaded controller for screen-edge climb_up / climb_down / fall."""

    def __init__(self, *, rng: random.Random | None = None) -> None:
        self._rng = rng if rng is not None else random.Random()
        self.state = ClimbState(idle_cooldown_left_sec=self._next_cooldown())

    def _next_cooldown(self) -> float:
        return float(self._rng.uniform(cfg.CLIMB_COOLDOWN_MIN_SEC, cfg.CLIMB_COOLDOWN_MAX_SEC))

    def _next_duration(self) -> float:
        return float(self._rng.uniform(cfg.CLIMB_DURATION_MIN_SEC, cfg.CLIMB_DURATION_MAX_SEC))

    def _edge_x(self, wall_side: str, canvas_size: int, work_area: tuple[int, int, int, int]) -> int:
        wa_l, _wa_t, wa_r, _wa_b = work_area
        if wall_side == "right":
            return max(wa_l, wa_r - canvas_size)
        return wa_l

    def start_climb(
        self,
        pet_x: int,
        pet_y: int,
        canvas_size: int,
        work_area: tuple[int, int, int, int],
        *,
        wall_side: str | None = None,
    ) -> tuple[int, int]:
        wa_l, wa_t, wa_r, wa_b = work_area
        if wall_side in ("left", "right"):
            side = wall_side
        else:
            dist_left = abs(pet_x - wa_l)
            dist_right = abs((pet_x + canvas_size) - wa_r)
            side = "left" if dist_left <= dist_right else "right"
        self.state.mode = "climb_up"
        self.state.wall_side = side
        self.state.fall_speed = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = self._next_duration()
        floor_y = max(wa_t, wa_b - canvas_size)
        ny = min(max(pet_y, wa_t), floor_y)
        return (self._edge_x(side, canvas_size, work_area), ny)

    def start_fall(self) -> None:
        if self.state.mode in ("climb_up", "climb_down"):
            self.state.mode = "fall"
            self.state.fall_speed = 0.0

    def cancel_for_drag(self) -> None:
        self.state.mode = "idle"
        self.state.fall_speed = 0.0
        self.state.active_elapsed_sec = 0.0
        self.state.active_limit_sec = 0.0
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

        if self.state.mode in ("climb_up", "climb_down"):
            if (not allow_climb) or preview_active or hidden or is_climb_blocked(state):
                self.start_fall()
            else:
                self.state.active_elapsed_sec += dt
                nx = self._edge_x(self.state.wall_side, canvas_size, work_area)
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
                    self.start_fall()
                return (nx, ny)

        if self.state.mode == "fall":
            self.state.fall_speed = min(
                cfg.CLIMB_FALL_MAX_SPEED_PX,
                self.state.fall_speed + cfg.CLIMB_FALL_ACCEL_PX,
            )
            ny = min(floor_y, pet_y + round(self.state.fall_speed))
            nx = min(max(pet_x, wa_l), max(wa_l, wa_r - canvas_size))
            if ny >= floor_y:
                self.cancel_for_drag()
                return (nx, floor_y)
            return (nx, ny)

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
            self.state.idle_cooldown_left_sec -= dt
            if self.state.idle_cooldown_left_sec <= 0.0:
                return self.start_climb(pet_x, pet_y, canvas_size, work_area)

        return (pet_x, pet_y)
