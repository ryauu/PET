"""Slow-drifting formed personality (Layer 0) computed from behavioral diary (no SQL)."""

from __future__ import annotations

import datetime
import sqlite3

from mind import vitality
from storage import queries


def compute_openness(warmth: float, caution: float) -> float:
    """Return continuous openness in [0.0, 1.0] from warmth and caution."""
    raw = (
        float(warmth) - vitality.PERSONALITY_OPENNESS_CAUTION_WEIGHT * float(caution)
    ) / 100.0
    return max(0.0, min(1.0, raw))


def compute_caution_floor(caution_peak: float) -> float:
    """Return minimum caution floor derived from historical caution_peak."""
    return max(
        vitality.PERSONALITY_MIN,
        min(
            vitality.PERSONALITY_MAX,
            float(caution_peak) * vitality.PERSONALITY_CAUTION_FLOOR_RATIO,
        ),
    )


def compute_praise_gain_multiplier(openness: float) -> float:
    """Map openness in [0, 1] linearly to [PRAISE_GAIN_MIN, PRAISE_GAIN_MAX]."""
    clamped = max(0.0, min(1.0, float(openness)))
    span = vitality.PERSONALITY_PRAISE_GAIN_MAX - vitality.PERSONALITY_PRAISE_GAIN_MIN
    return vitality.PERSONALITY_PRAISE_GAIN_MIN + span * clamped


def is_guarded(openness: float, curiosity_habit: float) -> bool:
    """Return True when pet is in guarded/low-curiosity state (reduces initiative)."""
    return (
        float(openness) < vitality.PERSONALITY_NEUTRAL_THRESHOLD
        or float(curiosity_habit) < vitality.PERSONALITY_ASK_WORD_MIN_CURIOSITY
    )


def _personality_dict(
    warmth: float,
    caution: float,
    caution_peak: float,
    curiosity_habit: float,
    last_synced_date: str,
    updated_ts: float,
) -> dict[str, object]:
    w = float(warmth)
    c = float(caution)
    cp = float(caution_peak)
    cur = float(curiosity_habit)
    return {
        "warmth": w,
        "caution": c,
        "caution_peak": cp,
        "caution_floor": compute_caution_floor(cp),
        "curiosity_habit": cur,
        "openness": compute_openness(w, c),
        "last_synced_date": str(last_synced_date),
        "updated_ts": float(updated_ts),
    }


def ensure_personality_initialized(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> dict[str, object]:
    """Initialize single personality row with yesterday's date (Q5: never replay old diary)."""
    now_val = float(now_ts)
    yesterday = (vitality._local_date(now_val, local_tz) - datetime.timedelta(days=1)).isoformat()
    row = queries.init_pet_personality_if_missing(
        conn,
        warmth=vitality.PERSONALITY_WARMTH_INIT,
        caution=vitality.PERSONALITY_CAUTION_INIT,
        caution_peak=vitality.PERSONALITY_CAUTION_INIT,
        curiosity_habit=vitality.PERSONALITY_CURIOSITY_INIT,
        last_synced_date=yesterday,
        updated_ts=now_val,
    )
    if row is None:
        return _personality_dict(
            vitality.PERSONALITY_WARMTH_INIT,
            vitality.PERSONALITY_CAUTION_INIT,
            vitality.PERSONALITY_CAUTION_INIT,
            vitality.PERSONALITY_CURIOSITY_INIT,
            yesterday,
            now_val,
        )
    return _personality_dict(
        float(row["warmth"]),
        float(row["caution"]),
        float(row["caution_peak"]),
        float(row["curiosity_habit"]),
        str(row["last_synced_date"]),
        float(row["updated_ts"]),
    )


def peek_personality(conn: sqlite3.Connection) -> dict[str, object]:
    """Pure read-only getter returning current persisted personality state (0 DB writes)."""
    try:
        row = queries.get_pet_personality(conn)
    except sqlite3.OperationalError:
        row = None
    if row is None:
        return _personality_dict(
            vitality.PERSONALITY_WARMTH_INIT,
            vitality.PERSONALITY_CAUTION_INIT,
            vitality.PERSONALITY_CAUTION_INIT,
            vitality.PERSONALITY_CURIOSITY_INIT,
            "",
            0.0,
        )
    return _personality_dict(
        float(row["warmth"]),
        float(row["caution"]),
        float(row["caution_peak"]),
        float(row["curiosity_habit"]),
        str(row["last_synced_date"]),
        float(row["updated_ts"]),
    )


def apply_single_day(
    warmth: float,
    caution: float,
    caution_peak: float,
    curiosity_habit: float,
    day_counts: dict[str, int],
) -> tuple[float, float, float, float]:
    """Apply one completed local day's events (no replay of rule_break/app_open)."""
    insult = int(day_counts.get("insult", 0))
    praise = int(day_counts.get("praise_clear", 0))
    teach = (
        int(day_counts.get("teach_concept", 0))
        + int(day_counts.get("teach_rule", 0))
        + int(day_counts.get("teach_reply", 0))
    )
    reinforce = int(day_counts.get("reinforce", 0))
    correct = int(day_counts.get("correct", 0))
    rule_keep = int(day_counts.get("rule_keep", 0))
    tired_refuse = int(day_counts.get("tired_refuse", 0))

    kind_raw = (
        praise * vitality.PERSONALITY_PRAISE_WARMTH_STEP
        + teach * vitality.PERSONALITY_TEACH_WARMTH_STEP
        + reinforce * vitality.PERSONALITY_REINFORCE_WARMTH_STEP
        + correct * vitality.PERSONALITY_CORRECT_WARMTH_STEP
        + rule_keep * vitality.PERSONALITY_RULE_KEEP_WARMTH_STEP
    )

    if insult == 0 and kind_raw <= 0.0:
        # Clean day with no kind interactions (absent day or app_open/tired_*/ambiguous/rule_break only):
        # never penalize warmth or curiosity; heal caution passively toward floor and slowly heal peak.
        floor = compute_caution_floor(caution_peak)
        caution = max(floor, caution - vitality.PERSONALITY_CAUTION_PASSIVE_HEAL)
        if caution <= floor + 1e-9 and caution_peak > 0.0:
            caution_peak = max(0.0, caution_peak - vitality.PERSONALITY_PEAK_HEAL_PER_DAY)
            caution = min(caution, compute_caution_floor(caution_peak))
        return warmth, caution, caution_peak, curiosity_habit

    if insult == 0:
        # Clean day with kind events
        warmth_gain = min(vitality.PERSONALITY_MAX_DAILY_WARMTH_GAIN, kind_raw)
        warmth = min(
            vitality.PERSONALITY_MAX,
            max(vitality.PERSONALITY_WARMTH_FLOOR, warmth + warmth_gain),
        )
        floor = compute_caution_floor(caution_peak)
        care_heal = min(
            vitality.PERSONALITY_MAX_DAILY_CAUTION_HEAL,
            vitality.PERSONALITY_CARE_CAUTION_HEAL_BASE
            + vitality.PERSONALITY_CARE_CAUTION_HEAL_SCALE * kind_raw,
        )
        caution = max(floor, caution - care_heal)
        if caution <= floor + 1e-9 and caution_peak > 0.0:
            caution_peak = max(0.0, caution_peak - vitality.PERSONALITY_PEAK_HEAL_PER_DAY)
            caution = min(caution, compute_caution_floor(caution_peak))

        cur_gain = min(
            vitality.PERSONALITY_MAX_DAILY_CURIOSITY_DELTA,
            teach * vitality.PERSONALITY_CURIOSITY_TEACH_STEP
            + (reinforce + rule_keep) * vitality.PERSONALITY_CURIOSITY_REINFORCE_STEP,
        )
        cur_drop = min(
            vitality.PERSONALITY_MAX_DAILY_CURIOSITY_DELTA,
            tired_refuse * vitality.PERSONALITY_CURIOSITY_TIRED_REFUSE_DROP,
        )
        curiosity_habit = min(
            vitality.PERSONALITY_MAX,
            max(vitality.PERSONALITY_CURIOSITY_FLOOR, curiosity_habit + cur_gain - cur_drop),
        )
        return warmth, caution, caution_peak, curiosity_habit

    # Insult day (pure or mixed with kind events: kind part scaled by PERSONALITY_MIXED_DAY_KIND_FACTOR)
    warmth_drop = min(
        vitality.PERSONALITY_MAX_DAILY_WARMTH_DROP,
        insult * vitality.PERSONALITY_INSULT_WARMTH_STEP,
    )
    warmth_gain = (
        min(
            vitality.PERSONALITY_MAX_DAILY_WARMTH_GAIN,
            kind_raw * vitality.PERSONALITY_MIXED_DAY_KIND_FACTOR,
        )
        if kind_raw > 0.0
        else 0.0
    )
    warmth = min(
        vitality.PERSONALITY_MAX,
        max(vitality.PERSONALITY_WARMTH_FLOOR, warmth + warmth_gain - warmth_drop),
    )

    caution_gain = min(
        vitality.PERSONALITY_MAX_DAILY_CAUTION_GAIN,
        insult * vitality.PERSONALITY_INSULT_CAUTION_STEP,
    )
    caution = min(vitality.PERSONALITY_MAX, caution + caution_gain)
    caution_peak = max(caution_peak, caution)

    cur_pos_raw = (
        teach * vitality.PERSONALITY_CURIOSITY_TEACH_STEP
        + (reinforce + rule_keep) * vitality.PERSONALITY_CURIOSITY_REINFORCE_STEP
    ) * vitality.PERSONALITY_MIXED_DAY_KIND_FACTOR
    cur_gain = min(vitality.PERSONALITY_MAX_DAILY_CURIOSITY_DELTA, cur_pos_raw)
    cur_drop = min(
        vitality.PERSONALITY_MAX_DAILY_CURIOSITY_DELTA,
        insult * vitality.PERSONALITY_CURIOSITY_INSULT_DROP
        + tired_refuse * vitality.PERSONALITY_CURIOSITY_TIRED_REFUSE_DROP,
    )
    curiosity_habit = min(
        vitality.PERSONALITY_MAX,
        max(vitality.PERSONALITY_CURIOSITY_FLOOR, curiosity_habit + cur_gain - cur_drop),
    )
    return warmth, caution, caution_peak, curiosity_habit


def sync_personality(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> dict[str, object]:
    """Synchronize formed personality strictly for completed local days up to yesterday."""
    now_val = float(now_ts)
    ensure_personality_initialized(conn, now_val, local_tz=local_tz)
    row = queries.get_pet_personality(conn)
    assert row is not None

    warmth = float(row["warmth"])
    caution = float(row["caution"])
    caution_peak = float(row["caution_peak"])
    curiosity_habit = float(row["curiosity_habit"])
    last_str = str(row["last_synced_date"] or "")
    updated_ts = float(row["updated_ts"])

    if now_val < updated_ts:
        queries.update_pet_personality(
            conn,
            warmth=warmth,
            caution=caution,
            caution_peak=caution_peak,
            curiosity_habit=curiosity_habit,
            last_synced_date=last_str,
            updated_ts=now_val,
        )
        return _personality_dict(warmth, caution, caution_peak, curiosity_habit, last_str, now_val)

    today = vitality._local_date(now_val, local_tz)
    yesterday = today - datetime.timedelta(days=1)

    if not last_str:
        yest_str = yesterday.isoformat()
        queries.update_pet_personality(
            conn,
            warmth=warmth,
            caution=caution,
            caution_peak=caution_peak,
            curiosity_habit=curiosity_habit,
            last_synced_date=yest_str,
            updated_ts=now_val,
        )
        return _personality_dict(warmth, caution, caution_peak, curiosity_habit, yest_str, now_val)

    last_date = datetime.date.fromisoformat(last_str)
    if yesterday <= last_date:
        return _personality_dict(warmth, caution, caution_peak, curiosity_habit, last_str, updated_ts)

    start_date = last_date + datetime.timedelta(days=1)
    total_days = (yesterday - start_date).days + 1
    if total_days > vitality.PERSONALITY_MAX_SYNC_DAYS:
        start_date = yesterday - datetime.timedelta(days=vitality.PERSONALITY_MAX_SYNC_DAYS - 1)
        total_days = vitality.PERSONALITY_MAX_SYNC_DAYS

    counts_by_date = queries.get_diary_day_counts_by_date(
        conn,
        start_date.isoformat(),
        yesterday.isoformat(),
    )
    for offset in range(total_days):
        day_str = (start_date + datetime.timedelta(days=offset)).isoformat()
        warmth, caution, caution_peak, curiosity_habit = apply_single_day(
            warmth,
            caution,
            caution_peak,
            curiosity_habit,
            counts_by_date.get(day_str, {}),
        )

    yest_str = yesterday.isoformat()
    queries.update_pet_personality(
        conn,
        warmth=warmth,
        caution=caution,
        caution_peak=caution_peak,
        curiosity_habit=curiosity_habit,
        last_synced_date=yest_str,
        updated_ts=now_val,
    )
    return _personality_dict(warmth, caution, caution_peak, curiosity_habit, yest_str, now_val)


def reset_personality(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> dict[str, object]:
    """Reset formed personality back to initial defaults while preserving diary and scar."""
    now_val = float(now_ts)
    ensure_personality_initialized(conn, now_val, local_tz=local_tz)
    yesterday = (vitality._local_date(now_val, local_tz) - datetime.timedelta(days=1)).isoformat()
    queries.update_pet_personality(
        conn,
        warmth=vitality.PERSONALITY_WARMTH_INIT,
        caution=vitality.PERSONALITY_CAUTION_INIT,
        caution_peak=vitality.PERSONALITY_CAUTION_INIT,
        curiosity_habit=vitality.PERSONALITY_CURIOSITY_INIT,
        last_synced_date=yesterday,
        updated_ts=now_val,
    )
    return _personality_dict(
        vitality.PERSONALITY_WARMTH_INIT,
        vitality.PERSONALITY_CAUTION_INIT,
        vitality.PERSONALITY_CAUTION_INIT,
        vitality.PERSONALITY_CURIOSITY_INIT,
        yesterday,
        now_val,
    )
