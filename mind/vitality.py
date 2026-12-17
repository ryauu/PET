"""Innate traits and study energy/fatigue management with hysteresis (no SQL)."""

from __future__ import annotations

import random
import sqlite3
import time

from storage import queries

TRAIT_MIN = 55.0
TRAIT_MAX = 90.0

ENERGY_MIN = 0.0
ENERGY_MAX = 100.0
ENERGY_INITIAL = 100.0

TEACH_BASE_COST = 10.0
FOCUS_COST_REDUCTION = 0.5
TEACH_MIN_COST = 2.0

ENERGY_REGEN_PER_MINUTE = 2.0
ENERGY_REGEN_PER_SEC = ENERGY_REGEN_PER_MINUTE / 60.0

TIRED_ENTER_THRESHOLD = 20.0
TIRED_EXIT_THRESHOLD = 50.0

UI_ENERGY_REFRESH_MS = 5000
TIRED_REPLY_TEXT = "Con mệt rồi, cho con nghỉ một chút rồi dạy tiếp nha."


def generate_traits(rng: random.Random | None = None) -> dict[str, float]:
    """Generate innate traits above average in [TRAIT_MIN, TRAIT_MAX]."""
    gen = rng if rng is not None else random.Random()
    return {
        "memory": round(gen.uniform(TRAIT_MIN, TRAIT_MAX), 1),
        "focus": round(gen.uniform(TRAIT_MIN, TRAIT_MAX), 1),
        "stubbornness": round(gen.uniform(TRAIT_MIN, TRAIT_MAX), 1),
        "sensitivity": round(gen.uniform(TRAIT_MIN, TRAIT_MAX), 1),
    }


def ensure_initialized(
    conn: sqlite3.Connection,
    now_ts: float | None = None,
    rng: random.Random | None = None,
) -> None:
    """Seed innate traits and initial study energy once if missing."""
    if queries.get_pet_traits(conn) is None:
        generated = generate_traits(rng)
        queries.init_pet_traits_if_missing(
            conn,
            memory=generated["memory"],
            focus=generated["focus"],
            stubbornness=generated["stubbornness"],
            sensitivity=generated["sensitivity"],
        )

    if queries.get_study_energy_row(conn) is None:
        ts = time.time() if now_ts is None else float(now_ts)
        queries.init_study_energy_if_missing(
            conn,
            level=ENERGY_INITIAL,
            tired=0,
            updated_ts=ts,
        )


def get_traits(conn: sqlite3.Connection) -> dict[str, float]:
    """Return the pet's innate traits dict, seeding once if absent."""
    ensure_initialized(conn)
    row = queries.get_pet_traits(conn)
    return {
        "memory": float(row["memory"]),
        "focus": float(row["focus"]),
        "stubbornness": float(row["stubbornness"]),
        "sensitivity": float(row["sensitivity"]),
    }


def compute_teach_cost(focus: float) -> float:
    """Compute energy cost per successful teach turn based on innate focus."""
    clamped_focus = max(0.0, min(100.0, float(focus)))
    cost = TEACH_BASE_COST * (1.0 - FOCUS_COST_REDUCTION * (clamped_focus / 100.0))
    return max(TEACH_MIN_COST, cost)


def _apply_hysteresis(level: float, current_tired: bool) -> bool:
    """Return updated tired state using enter (<20) and exit (>=50) hysteresis."""
    if current_tired:
        return level < TIRED_EXIT_THRESHOLD
    return level < TIRED_ENTER_THRESHOLD


def sync_study_energy(conn: sqlite3.Connection, now_ts: float) -> tuple[float, bool]:
    """Recompute and persist study energy from elapsed wall time and return (level, tired)."""
    now_val = float(now_ts)
    ensure_initialized(conn, now_ts=now_val)
    row = queries.get_study_energy_row(conn)

    level = float(row["level"])
    tired = bool(row["tired"])
    updated_ts = float(row["updated_ts"])
    elapsed = now_val - updated_ts

    if elapsed < 0:
        # System clock moved backward: keep level unchanged and anchor updated_ts to now_ts.
        new_tired = _apply_hysteresis(level, tired)
        queries.update_study_energy(conn, level=level, tired=int(new_tired), updated_ts=now_val)
        return level, new_tired

    if elapsed > 0:
        new_level = min(ENERGY_MAX, max(ENERGY_MIN, level + elapsed * ENERGY_REGEN_PER_SEC))
        new_tired = _apply_hysteresis(new_level, tired)
        queries.update_study_energy(
            conn,
            level=new_level,
            tired=int(new_tired),
            updated_ts=now_val,
        )
        return new_level, new_tired

    new_tired = _apply_hysteresis(level, tired)
    if new_tired != tired:
        queries.update_study_energy(conn, level=level, tired=int(new_tired), updated_ts=updated_ts)
    return level, new_tired


def get_study_energy(conn: sqlite3.Connection, now_ts: float) -> float:
    """Return current study energy in [0.0, 100.0] after passive time recovery."""
    level, _ = sync_study_energy(conn, now_ts)
    return level


def is_tired(conn: sqlite3.Connection, now_ts: float) -> bool:
    """Return True if the pet is currently in the tired state (with hysteresis)."""
    _, tired = sync_study_energy(conn, now_ts)
    return tired


def spend_study_energy(conn: sqlite3.Connection, now_ts: float) -> tuple[float, bool, float]:
    """Deduct study energy after a successful teach turn and return (level, tired, cost)."""
    now_val = float(now_ts)
    level, tired = sync_study_energy(conn, now_val)
    traits = get_traits(conn)
    cost = compute_teach_cost(traits["focus"])
    new_level = max(ENERGY_MIN, level - cost)
    new_tired = _apply_hysteresis(new_level, tired)
    queries.update_study_energy(conn, level=new_level, tired=int(new_tired), updated_ts=now_val)
    return new_level, new_tired, cost
