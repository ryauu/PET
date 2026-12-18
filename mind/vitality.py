"""Innate traits and study energy/fatigue management with hysteresis (no SQL)."""

from __future__ import annotations

import datetime
import math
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

VALENCE_NEGATIVE = -1.0
VALENCE_POSITIVE = 1.0
NEGATIVE_VALENCE_KEYS = frozenset(
    {
        "xuc pham",
        "tu xuc pham",
        "loi xuc pham",
        "tu chui",
        "loi chui",
        "chui the",
        "noi xau",
        "tu xau",
        "bat lich su",
        "tuc tiu",
        "thieu van hoa",
    }
)
POSITIVE_VALENCE_KEYS = frozenset(
    {
        "khen",
        "tu khen",
        "loi khen",
        "khen ngoi",
        "tu khen ngoi",
        "khen thuong",
        "tu tot",
        "loi tot",
        "yeu thuong",
        "tich cuc",
    }
)

STRESS_MIN = 0.0
STRESS_MAX = 100.0
STRESS_INITIAL = 0.0
STRESS_BASE_INCREASE = 15.0
STRESS_SENSITIVITY_BASE = 50.0
STRESS_DECAY_PER_MINUTE = 2.0
STRESS_DECAY_PER_SEC = STRESS_DECAY_PER_MINUTE / 60.0

PRAISE_INSTANT_MAX = 5.0
PRAISE_SOOTHE_GAIN = 2.0
PRAISE_SOOTHE_MAX_SEC = 600.0
PRAISE_BASE_STRENGTH = 20.0
PRAISE_REPEAT_DECAY = 0.5
PRAISE_REPEAT_WINDOW_SEC = 600.0
PRAISE_RELIEF_CAP = 100.0
PRAISE_HIGH_RATIO_THRESHOLD = 0.6

HURT_DECAY_RATE = 0.25
SCAR_MAX = 80.0
SCAR_FLOOR_RATIO = 0.25
HURT_SCAR_THRESHOLD = 60.0
SCAR_GAIN = 5.0
SCAR_STARTLE_GAIN = 1.5

CARE_MIN_GAP_SEC = 120.0
CARE_HEAL_BASE = 0.4
CARE_STREAK_SCALE = 5.0
HURT_CALM_LEVEL = 20.0
CARE_STREAK_EXPIRE_SEC = 21600.0
SCAR_HEAL_PER_DAY = 1.0

SCAR_SENSITIVITY_DIV = 100.0
SENSITIVITY_CAP = 150.0
HEAL_CAPACITY_FLOOR = 0.1

STRESS_SAD_THRESHOLD = 20.0
STRESS_HURT_THRESHOLD = 50.0
STRESS_SULK_THRESHOLD = 80.0

EMOTION_MAX_TAGS = 2
EMOTION_SCAR_FEAR_THRESHOLD = 40.0
EMOTION_FEAR_STRESS_THRESHOLD = 50.0
EMOTION_FEAR_EXCESS_HURT_THRESHOLD = 20.0
EMOTION_SCAR_TAG_THRESHOLD = 20.0
EMOTION_SAFE_STREAK_CALM = 3

POSITIVE_MIN = 0.0
POSITIVE_MAX = 100.0
POSITIVE_ACTIVE_THRESHOLD = 20.0
POSITIVE_EXCITED_THRESHOLD = 45.0

POSITIVE_VUI_DECAY_PER_MIN = 1.5
POSITIVE_TO_MO_DECAY_PER_MIN = 2.5
POSITIVE_HANH_DIEN_DECAY_PER_MIN = 1.2
POSITIVE_PHAN_KHICH_DECAY_PER_MIN = 4.0

POSITIVE_VUI_PRAISE_GAIN = 35.0
POSITIVE_VUI_REINFORCE_GAIN = 20.0
POSITIVE_VUI_TEACH_GAIN = 12.0

POSITIVE_TO_MO_ASK_WORD_GAIN = 25.0
POSITIVE_TO_MO_NEW_CONCEPT_GAIN = 22.0
POSITIVE_TO_MO_TEACH_RULE_GAIN = 15.0
POSITIVE_TO_MO_ASK_GAP_SEC = 120.0

POSITIVE_HANH_DIEN_RULE_KEEP_GAIN = 30.0
POSITIVE_HANH_DIEN_REINFORCE_GAIN = 22.0
POSITIVE_HANH_DIEN_KNOWLEDGE_GAIN = 20.0
POSITIVE_HANH_DIEN_KNOWLEDGE_GAP_SEC = 600.0
KNOWLEDGE_PRAISED_MAX_ENTRIES = 256

POSITIVE_PHAN_KHICH_PRAISE_GAIN = 22.0
POSITIVE_PHAN_KHICH_MILESTONE_GAIN = 18.0
POSITIVE_INSULT_DAMPING = 0.25
MIXED_INSULT_FACTOR = 0.6

RAM_SOFT_LIMIT_MB = 350.0
RAM_HARD_LIMIT_MB = 500.0

DIARY_RAW_RETENTION_DAYS = 30
DIARY_HABIT_WINDOW_DAYS = 7
DIARY_MIN_EVENTS_FOR_HABITS = 5
DIARY_MIN_DAYS_FOR_HABITS = 2
DIARY_MAX_HABITS = 3
DIARY_HABIT_MIN_COUNT = 3
DIARY_MORNING_HOURS = (5, 11)
DIARY_AFTERNOON_HOURS = (12, 17)
DIARY_EVENING_HOURS = (18, 22)
DIARY_NIGHT_HOURS = (23, 4)
DIARY_REUNION_MIN_GAP_SEC = 86400.0
DIARY_EVENT_KINDS = frozenset(
    {
        "teach_concept",
        "teach_rule",
        "teach_reply",
        "reinforce",
        "correct",
        "praise_clear",
        "praise_ambiguous",
        "insult",
        "rule_keep",
        "rule_break",
        "tired_enter",
        "tired_refuse",
        "app_open",
    }
)

DIARY_REUNION_AFFECTIONATE: tuple[str, ...] = (
    "Bạn đến rồi! Con vui quá nè.",
    "Lâu rồi mới gặp, con nhớ bạn nè.",
    "A, bạn về rồi! Con mừng lắm ạ.",
)
DIARY_REUNION_NEUTRAL: tuple[str, ...] = (
    "Con chào bạn ạ.",
    "Bạn mới mở lên ạ. Con vẫn ở đây.",
    "Chào bạn, có chuyện gì cứ nói với con ạ.",
)
DIARY_INTRO_AFFECTIONATE: tuple[str, ...] = (
    "Hôm nay con học được và trải qua mấy chuyện, kể bạn nghe nha.",
    "Hôm nay con có mấy việc nhớ được nè, để con kể lại cho bạn nghe nha.",
)
DIARY_INTRO_NEUTRAL: tuple[str, ...] = (
    "Hôm nay con ghi lại vài việc đã diễn ra ạ.",
    "Đây là những việc đã diễn ra với con hôm nay ạ.",
)
DIARY_EMPTY_AFFECTIONATE: tuple[str, ...] = (
    "Hôm nay chưa có chuyện gì nhiều, nhưng được nói chuyện với bạn là con vui rồi nè.",
    "Hôm nay con vẫn đang thảnh thơi, nghỉ ngơi một chút nè.",
)
DIARY_EMPTY_NEUTRAL: tuple[str, ...] = (
    "Hôm nay chưa có sự kiện nào được ghi lại ạ.",
    "Hôm nay vẫn yên ắng, chưa có việc gì mới ạ.",
)

PERSONALITY_MIN = 0.0
PERSONALITY_MAX = 100.0
PERSONALITY_WARMTH_INIT = 65.0
PERSONALITY_WARMTH_FLOOR = 10.0
PERSONALITY_CAUTION_INIT = 0.0
PERSONALITY_CURIOSITY_INIT = 50.0
PERSONALITY_CURIOSITY_FLOOR = 20.0
PERSONALITY_CAUTION_FLOOR_RATIO = 0.15
PERSONALITY_OPENNESS_CAUTION_WEIGHT = 0.8

PERSONALITY_MAX_DAILY_WARMTH_GAIN = 4.0
PERSONALITY_MAX_DAILY_WARMTH_DROP = 6.0
PERSONALITY_MAX_DAILY_CAUTION_GAIN = 6.0
PERSONALITY_MAX_DAILY_CAUTION_HEAL = 3.0
PERSONALITY_MAX_DAILY_CURIOSITY_DELTA = 3.0
PERSONALITY_MAX_SYNC_DAYS = 365

PERSONALITY_INSULT_CAUTION_STEP = 3.0
PERSONALITY_INSULT_WARMTH_STEP = 3.0
PERSONALITY_PRAISE_WARMTH_STEP = 1.2
PERSONALITY_TEACH_WARMTH_STEP = 0.8
PERSONALITY_REINFORCE_WARMTH_STEP = 0.6
PERSONALITY_CORRECT_WARMTH_STEP = 0.4
PERSONALITY_RULE_KEEP_WARMTH_STEP = 0.6
PERSONALITY_CARE_CAUTION_HEAL_BASE = 1.5
PERSONALITY_CARE_CAUTION_HEAL_SCALE = 0.5
PERSONALITY_CAUTION_PASSIVE_HEAL = 0.5
PERSONALITY_PEAK_HEAL_PER_DAY = 0.5
PERSONALITY_MIXED_DAY_KIND_FACTOR = 0.5

PERSONALITY_CURIOSITY_TEACH_STEP = 1.0
PERSONALITY_CURIOSITY_REINFORCE_STEP = 0.5
PERSONALITY_CURIOSITY_INSULT_DROP = 1.5
PERSONALITY_CURIOSITY_TIRED_REFUSE_DROP = 1.0

PERSONALITY_WARM_THRESHOLD = 0.55
PERSONALITY_NEUTRAL_THRESHOLD = 0.30
PERSONALITY_SENSITIVITY_DIV = 200.0
PERSONALITY_PRAISE_GAIN_MIN = 0.75
PERSONALITY_PRAISE_GAIN_MAX = 1.15
PERSONALITY_ASK_WORD_MIN_CURIOSITY = 30.0
PERSONALITY_ASK_COOLDOWN_MULT = 2.0

STRESS_REPLIES: dict[str, tuple[str, ...]] = {
    "buon": (
        "Con hơi buồn khi nghe vậy...",
        "Nghe vậy con buồn lắm ạ.",
        "Sao bạn lại nói con như thế, con buồn đó.",
    ),
    "tui": (
        "Con tủi thân quá, bạn cứ mắng con mãi...",
        "Con có làm gì sai đâu mà bạn nói nặng vậy, con tủi lắm.",
        "Nghe hoài con tủi thân thật sự luôn ạ.",
    ),
    "doi": (
        "Con dỗi rồi, con không thèm nói chuyện nữa đâu!",
        "Bạn nói quá đáng lắm, con dỗi thật rồi đó.",
        "Thôi con dỗi rồi, lúc nào bạn dịu lại hãy nói với con.",
    ),
    "so_set": (
        "Con... con sợ lắm, bạn đừng mắng con nữa được không ạ...",
        "Con xin lỗi, con hơi run... bạn nói nhẹ với con thôi nha...",
        "Con sợ làm bạn giận lắm, con sẽ ngồi ngoan mà...",
    ),
}

HAPPY_REPLIES: tuple[str, ...] = (
    "Hihi, con cảm ơn bạn nha!",
    "Nghe bạn khen con vui lắm ạ!",
    "Dạ, con sẽ cố gắng hơn nữa ạ!",
)

AMBIGUOUS_PRAISE_PARTICLES = frozenset({"quá", "thật", "ghê", "thế", "vậy", "dữ"})
AMBIGUOUS_PRAISE_PARTICLE_KEYS = frozenset({"qua", "that", "ghe", "the", "vay", "du"})

SULK_IDLE_REPLIES: tuple[str, ...] = (
    "Con đang dỗi, chưa muốn nói chuyện đâu...",
    "Con vẫn đang dỗi đó, bạn đừng hỏi con lúc này nha.",
)

LOW_RATIO_PRAISE_REPLIES: tuple[str, ...] = (
    "Ừm... con nghe rồi, nhưng con vẫn còn hơi giận đó.",
    "Con cảm ơn, nhưng để con nguôi thêm chút nữa nha.",
    "Bạn khen vậy con cũng đỡ một chút, nhưng vẫn còn tủi.",
)

POSITIVE_REPLIES: dict[str, tuple[str, ...]] = {
    "vui": (
        "Hihi, con đang thấy vui lắm ạ! Câu này con chưa biết đáp, bạn dạy con nha.",
        "Ở cạnh bạn con thấy vui quá chừng luôn! Con chưa biết trả lời câu này, bạn chỉ con với.",
        "Hôm nay con vui lắm nè, mà câu này con chưa biết nói sao, bạn dạy con đi ạ!",
    ),
    "to_mo": (
        "Ồ, con tò mò quá à! Câu này con chưa biết trả lời, bạn dạy con với nha.",
        "Hửm, con muốn học thêm nhiều thứ nữa cơ! Bạn chỉ con cách đáp câu này đi ạ.",
        "Nghe thú vị ghê mà con chưa biết nói sao, bạn dạy con trả lời câu này nha!",
    ),
    "hanh_dien": (
        "Hihi, con đang thấy tự tin lắm ạ! Chỉ là câu này con chưa biết, bạn dạy con thêm nha.",
        "Con thấy mình nhớ giỏi hơn trước rồi đó! Bạn dạy thêm cho con cách đáp câu này đi ạ.",
        "Con đang hãnh diện lắm nè, nhưng câu này con chưa học tới, bạn chỉ con với nha!",
    ),
    "phan_khich": (
        "Woa, con đang hào hứng quá trời luôn! Câu này con chưa biết, bạn dạy con ngay đi ạ!",
        "Á, con thích học cùng bạn lắm luôn! Bạn chỉ con cách trả lời câu này nha!",
        "Con đang phấn khích quá chừng nè, bạn dạy con thêm câu này nữa đi ạ!",
    ),
}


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


def _project_study_energy(row: sqlite3.Row | None, now_ts: float) -> tuple[float, bool]:
    """Compute (level, tired) in memory without writing to DB."""
    if row is None:
        return ENERGY_INITIAL, False
    level = float(row["level"])
    tired = bool(row["tired"])
    updated_ts = float(row["updated_ts"])
    elapsed = float(now_ts) - updated_ts
    if elapsed > 0:
        new_level = min(ENERGY_MAX, max(ENERGY_MIN, level + elapsed * ENERGY_REGEN_PER_SEC))
        return new_level, _apply_hysteresis(new_level, tired)
    return level, _apply_hysteresis(level, tired)


def peek_study_energy(conn: sqlite3.Connection, now_ts: float) -> tuple[float, bool]:
    """Read-only projection of current study energy (level, tired) with zero DB writes."""
    row = queries.get_study_energy_row(conn)
    return _project_study_energy(row, now_ts)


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


def _resolve_tz(local_tz: datetime.tzinfo | None) -> datetime.tzinfo:
    if local_tz is not None:
        return local_tz
    tz = datetime.datetime.now().astimezone().tzinfo
    return tz if tz is not None else datetime.timezone.utc


def _local_date(ts: float, local_tz: datetime.tzinfo | None) -> datetime.date:
    return datetime.datetime.fromtimestamp(float(ts), tz=_resolve_tz(local_tz)).date()


def compute_eff_sensitivity(sensitivity: float, scar: float, caution: float = 0.0) -> float:
    """Compute scar- and caution-amplified sensitivity capped at SENSITIVITY_CAP."""
    eff = float(sensitivity) * (
        1.0
        + float(scar) / SCAR_SENSITIVITY_DIV
        + max(0.0, float(caution)) / PERSONALITY_SENSITIVITY_DIV
    )
    return min(SENSITIVITY_CAP, eff)


def _read_personality_factors(conn: sqlite3.Connection) -> tuple[float, float]:
    """Read (warmth, caution) safely without failing when table pet_personality is absent."""
    try:
        row = queries.get_pet_personality(conn)
    except sqlite3.OperationalError:
        row = None
    if row is None:
        return PERSONALITY_WARMTH_INIT, PERSONALITY_CAUTION_INIT
    return float(row["warmth"]), float(row["caution"])


def compute_heal_capacity(scar: float) -> float:
    """Compute healing capacity in [HEAL_CAPACITY_FLOOR, 1.0]."""
    return max(HEAL_CAPACITY_FLOOR, 1.0 - float(scar) / SCAR_MAX)


def compute_scar_floor(scar_peak: float) -> float:
    """Compute minimum scar floor from historical scar_peak."""
    return min(SCAR_MAX, float(scar_peak) * SCAR_FLOOR_RATIO)


def ensure_stress_initialized(
    conn: sqlite3.Connection,
    now_ts: float | None = None,
) -> None:
    """Seed initial pet_stress row (id=1) once if missing."""
    if queries.get_stress_row(conn) is None:
        ts = time.time() if now_ts is None else float(now_ts)
        queries.init_stress_if_missing(conn, level=STRESS_INITIAL, updated_ts=ts)


def _state_dict(
    level: float,
    updated_ts: float,
    hurt: float,
    scar: float,
    scar_peak: float,
    soothe_mult: float,
    soothe_until_ts: float,
    safe_streak: int,
    last_care_ts: float,
    last_scar_day: str,
    **extra: object,
) -> dict[str, object]:
    data: dict[str, object] = {
        "level": level,
        "updated_ts": updated_ts,
        "hurt": hurt,
        "scar": scar,
        "scar_peak": scar_peak,
        "scar_floor": compute_scar_floor(scar_peak),
        "soothe_mult": soothe_mult,
        "soothe_until_ts": soothe_until_ts,
        "safe_streak": safe_streak,
        "last_care_ts": last_care_ts,
        "last_scar_day": last_scar_day,
        "heal_capacity": compute_heal_capacity(scar),
    }
    data.update(extra)
    return data


def _project_stress_state(
    row: sqlite3.Row | None,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> dict[str, object]:
    """Compute synchronized stress/hurt/scar/soothe state purely in memory (zero DB writes)."""
    now_val = float(now_ts)
    if row is None:
        return _state_dict(
            STRESS_INITIAL,
            now_val,
            0.0,
            0.0,
            0.0,
            1.0,
            0.0,
            0,
            0.0,
            "",
        )

    level = max(STRESS_MIN, min(STRESS_MAX, float(row["level"])))
    updated_ts = float(row["updated_ts"])
    hurt = float(row["hurt"])
    scar = max(0.0, min(SCAR_MAX, float(row["scar"])))
    scar_peak = max(scar, min(SCAR_MAX, float(row["scar_peak"])))
    soothe_mult = float(row["soothe_mult"])
    soothe_until_ts = float(row["soothe_until_ts"])
    safe_streak = int(row["safe_streak"])
    last_care_ts = float(row["last_care_ts"])
    last_scar_day = str(row["last_scar_day"] or "")

    hurt = max(hurt, scar)
    elapsed = now_val - updated_ts

    if elapsed < 0:
        if soothe_until_ts > updated_ts and soothe_mult > 1.0:
            soothe_until_ts = now_val + (soothe_until_ts - updated_ts)
        else:
            soothe_mult = 1.0
            soothe_until_ts = 0.0
        return _state_dict(
            level,
            now_val,
            hurt,
            scar,
            scar_peak,
            soothe_mult,
            soothe_until_ts,
            safe_streak,
            last_care_ts,
            last_scar_day,
        )

    today = _local_date(now_val, local_tz)
    yesterday = today - datetime.timedelta(days=1)
    if not last_scar_day:
        last_scar_day = yesterday.isoformat()

    if safe_streak > 0 and last_care_ts > 0.0 and (now_val - last_care_ts) > CARE_STREAK_EXPIRE_SEC:
        safe_streak = 0

    prev_day = datetime.date.fromisoformat(last_scar_day)
    clean_days = max(0, (yesterday - prev_day).days)
    if clean_days > 0:
        scar_floor = compute_scar_floor(scar_peak)
        scar = max(scar_floor, scar - clean_days * SCAR_HEAL_PER_DAY)
        last_scar_day = yesterday.isoformat()

    heal_cap = compute_heal_capacity(scar)
    hurt = max(hurt, scar)

    if elapsed > 0:
        dt_min = elapsed / 60.0
        hurt = scar + (hurt - scar) * math.exp(-HURT_DECAY_RATE * heal_cap * dt_min)
        hurt = max(hurt, scar)

        if soothe_until_ts > updated_ts and soothe_mult > 1.0:
            soothe_end = min(now_val, soothe_until_ts)
            dt_fast = max(0.0, soothe_end - updated_ts)
            dt_normal = max(0.0, now_val - soothe_end)
            decay = (dt_fast * soothe_mult + dt_normal) * STRESS_DECAY_PER_SEC
        else:
            decay = elapsed * STRESS_DECAY_PER_SEC
        level = max(STRESS_MIN, min(STRESS_MAX, level - decay))

    if soothe_until_ts <= now_val:
        soothe_mult = 1.0
        soothe_until_ts = 0.0

    return _state_dict(
        level,
        now_val,
        hurt,
        scar,
        scar_peak,
        soothe_mult,
        soothe_until_ts,
        safe_streak,
        last_care_ts,
        last_scar_day,
    )


def peek_stress_state(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> dict[str, object]:
    """Read-only projection of synchronized stress state with zero DB writes."""
    row = queries.get_stress_row(conn)
    return _project_stress_state(row, now_ts, local_tz=local_tz)


def sync_stress_state(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> dict[str, object]:
    """Synchronize stress, hurt decay, soothe window, and daily scar healing with wall time."""
    now_val = float(now_ts)
    ensure_stress_initialized(conn, now_ts=now_val)
    row = queries.get_stress_row(conn)

    level = max(STRESS_MIN, min(STRESS_MAX, float(row["level"])))
    updated_ts = float(row["updated_ts"])
    hurt = float(row["hurt"])
    scar = max(0.0, min(SCAR_MAX, float(row["scar"])))
    scar_peak = max(scar, min(SCAR_MAX, float(row["scar_peak"])))
    soothe_mult = float(row["soothe_mult"])
    soothe_until_ts = float(row["soothe_until_ts"])
    safe_streak = int(row["safe_streak"])
    last_care_ts = float(row["last_care_ts"])
    last_scar_day = str(row["last_scar_day"] or "")

    # Luôn đảm bảo bất biến hurt >= scar trước khi đồng bộ/phai.
    hurt = max(hurt, scar)
    elapsed = now_val - updated_ts

    if elapsed < 0:
        if soothe_until_ts > updated_ts and soothe_mult > 1.0:
            soothe_until_ts = now_val + (soothe_until_ts - updated_ts)
        else:
            soothe_mult = 1.0
            soothe_until_ts = 0.0
        queries.update_stress_state(
            conn,
            level=level,
            updated_ts=now_val,
            hurt=hurt,
            scar=scar,
            scar_peak=scar_peak,
            soothe_mult=soothe_mult,
            soothe_until_ts=soothe_until_ts,
            safe_streak=safe_streak,
            last_care_ts=last_care_ts,
            last_scar_day=last_scar_day,
        )
        return _state_dict(
            level,
            now_val,
            hurt,
            scar,
            scar_peak,
            soothe_mult,
            soothe_until_ts,
            safe_streak,
            last_care_ts,
            last_scar_day,
        )

    today = _local_date(now_val, local_tz)
    yesterday = today - datetime.timedelta(days=1)
    if not last_scar_day:
        last_scar_day = yesterday.isoformat()

    if safe_streak > 0 and last_care_ts > 0.0 and (now_val - last_care_ts) > CARE_STREAK_EXPIRE_SEC:
        safe_streak = 0

    prev_day = datetime.date.fromisoformat(last_scar_day)
    clean_days = max(0, (yesterday - prev_day).days)
    if clean_days > 0:
        scar_floor = compute_scar_floor(scar_peak)
        scar = max(scar_floor, scar - clean_days * SCAR_HEAL_PER_DAY)
        last_scar_day = yesterday.isoformat()

    heal_cap = compute_heal_capacity(scar)
    hurt = max(hurt, scar)

    if elapsed > 0:
        dt_min = elapsed / 60.0
        hurt = scar + (hurt - scar) * math.exp(-HURT_DECAY_RATE * heal_cap * dt_min)
        hurt = max(hurt, scar)

        if soothe_until_ts > updated_ts and soothe_mult > 1.0:
            soothe_end = min(now_val, soothe_until_ts)
            dt_fast = max(0.0, soothe_end - updated_ts)
            dt_normal = max(0.0, now_val - soothe_end)
            decay = (dt_fast * soothe_mult + dt_normal) * STRESS_DECAY_PER_SEC
        else:
            decay = elapsed * STRESS_DECAY_PER_SEC
        level = max(STRESS_MIN, min(STRESS_MAX, level - decay))

    if soothe_until_ts <= now_val:
        soothe_mult = 1.0
        soothe_until_ts = 0.0

    queries.update_stress_state(
        conn,
        level=level,
        updated_ts=now_val,
        hurt=hurt,
        scar=scar,
        scar_peak=scar_peak,
        soothe_mult=soothe_mult,
        soothe_until_ts=soothe_until_ts,
        safe_streak=safe_streak,
        last_care_ts=last_care_ts,
        last_scar_day=last_scar_day,
    )
    return _state_dict(
        level,
        now_val,
        hurt,
        scar,
        scar_peak,
        soothe_mult,
        soothe_until_ts,
        safe_streak,
        last_care_ts,
        last_scar_day,
    )


def sync_stress(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> float:
    """Recompute and persist stress after time decay and return current level in 0..100."""
    return float(sync_stress_state(conn, now_ts, local_tz=local_tz)["level"])


def get_stress(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> float:
    """Return current pet stress in [0.0, 100.0] after passive time decay."""
    return sync_stress(conn, now_ts, local_tz=local_tz)


def get_stress_tier(level: float) -> str:
    """Map stress level to 'normal', 'buon', 'tui', or 'doi'."""
    if level >= STRESS_SULK_THRESHOLD:
        return "doi"
    if level >= STRESS_HURT_THRESHOLD:
        return "tui"
    if level >= STRESS_SAD_THRESHOLD:
        return "buon"
    return "normal"


def apply_insult_event(
    conn: sqlite3.Connection,
    now_ts: float,
    negative_strength: float,
    local_tz: datetime.tzinfo | None = None,
    impact_scale: float = 1.0,
) -> dict[str, object]:
    """Apply an insult event: increase stress & hurt, handle threshold/startle scar, and mark day."""
    now_val = float(now_ts)
    scale = float(impact_scale)
    state = sync_stress_state(conn, now_val, local_tz=local_tz)

    level = float(state["level"])
    hurt = float(state["hurt"])
    scar = float(state["scar"])
    scar_peak = float(state["scar_peak"])
    soothe_mult = float(state["soothe_mult"])
    soothe_until_ts = float(state["soothe_until_ts"])
    safe_streak = int(state["safe_streak"])
    last_care_ts = float(state["last_care_ts"])

    sensitivity = get_traits(conn)["sensitivity"]
    _warmth_p, caution_p = _read_personality_factors(conn)
    eff_sens = compute_eff_sensitivity(sensitivity, scar, caution=caution_p)
    delta = float(negative_strength) * scale * STRESS_BASE_INCREASE * (eff_sens / STRESS_SENSITIVITY_BASE)

    old_hurt = hurt
    level = min(STRESS_MAX, level + delta)
    hurt = old_hurt + delta  # Không kẹp hurt ở 100

    # (1) Vượt ngưỡng từ dưới HURT_SCAR_THRESHOLD lên >= HURT_SCAR_THRESHOLD
    if old_hurt < HURT_SCAR_THRESHOLD and hurt >= HURT_SCAR_THRESHOLD:
        scar = min(SCAR_MAX, scar + SCAR_GAIN * scale * (eff_sens / STRESS_SENSITIVITY_BASE))
        scar_peak = max(scar_peak, scar)
        hurt = max(hurt, scar)

    # (2) Giật mình khi đang có safe_streak > 0
    if safe_streak > 0:
        scar = min(SCAR_MAX, scar + SCAR_STARTLE_GAIN * scale * (eff_sens / STRESS_SENSITIVITY_BASE))
        safe_streak = 0
        scar_peak = max(scar_peak, scar)
        hurt = max(hurt, scar)

    last_scar_day = _local_date(now_val, local_tz).isoformat()
    hurt = max(hurt, scar)

    queries.update_stress_state(
        conn,
        level=level,
        updated_ts=now_val,
        hurt=hurt,
        scar=scar,
        scar_peak=scar_peak,
        soothe_mult=soothe_mult,
        soothe_until_ts=soothe_until_ts,
        safe_streak=safe_streak,
        last_care_ts=last_care_ts,
        last_scar_day=last_scar_day,
    )
    dampen_positive_on_insult(conn, now_val)
    return _state_dict(
        level,
        now_val,
        hurt,
        scar,
        scar_peak,
        soothe_mult,
        soothe_until_ts,
        safe_streak,
        last_care_ts,
        last_scar_day,
        eff_sensitivity=eff_sens,
        delta=delta,
    )


def apply_praise_event(
    conn: sqlite3.Connection,
    now_ts: float,
    positive_strength: float,
    local_tz: datetime.tzinfo | None = None,
) -> dict[str, object]:
    """Apply clear praise: repeat decay, ratio, instant drop, soothe window, and care healing."""
    now_val = float(now_ts)
    state = sync_stress_state(conn, now_val, local_tz=local_tz)

    level = float(state["level"])
    hurt = float(state["hurt"])
    scar = float(state["scar"])
    scar_peak = float(state["scar_peak"])
    soothe_mult = float(state["soothe_mult"])
    soothe_until_ts = float(state["soothe_until_ts"])
    safe_streak = int(state["safe_streak"])
    last_care_ts = float(state["last_care_ts"])
    last_scar_day = str(state["last_scar_day"])

    cutoff = now_val - PRAISE_REPEAT_WINDOW_SEC
    # Chỉ xóa các mốc cũ hơn cửa sổ lặp; giữ nguyên mốc tương lai nếu đồng hồ lùi.
    queries.prune_old_praise_timestamps(conn, cutoff)
    queries.add_praise_timestamp(conn, now_val)
    n = queries.count_praise_timestamps_in_window(conn, cutoff, now_val)

    heal_cap = compute_heal_capacity(scar)
    praise_strength = (
        float(positive_strength)
        * PRAISE_BASE_STRENGTH
        * (PRAISE_REPEAT_DECAY ** max(0, n - 1))
        * (PRAISE_RELIEF_CAP / 100.0)
        * heal_cap
    )
    denom = hurt + praise_strength
    ratio = 1.0 if denom <= 0.0 else (praise_strength / denom)

    instant_drop = ratio * PRAISE_INSTANT_MAX * heal_cap
    level = max(STRESS_MIN, level - instant_drop)

    new_mult = 1.0 + ratio * PRAISE_SOOTHE_GAIN * heal_cap
    new_until = now_val + ratio * PRAISE_SOOTHE_MAX_SEC
    if soothe_until_ts <= now_val or new_mult > soothe_mult or (
        new_mult == soothe_mult and new_until > soothe_until_ts
    ):
        soothe_mult = new_mult
        soothe_until_ts = new_until

    # Chăm sóc chữa sẹo: mỗi lần khen chất lượng cách >= CARE_MIN_GAP_SEC.
    if last_care_ts == 0.0 or (now_val - last_care_ts) >= CARE_MIN_GAP_SEC:
        # Dùng giá trị safe_streak SAU KHI TĂNG của lần khen hiện tại để tính lượng chữa sẹo.
        safe_streak += 1
        last_care_ts = now_val
        # Ngưỡng chữa sẹo dựa trên phần đau vượt trên sàn sẹo (hurt - scar < HURT_CALM_LEVEL).
        if (hurt - scar) < HURT_CALM_LEVEL:
            scar_floor = compute_scar_floor(scar_peak)
            scar = max(
                scar_floor,
                scar - CARE_HEAL_BASE * (1.0 + safe_streak / CARE_STREAK_SCALE),
            )

    # Khen không bao giờ kéo hurt xuống dưới scar.
    hurt = max(hurt, scar)

    queries.update_stress_state(
        conn,
        level=level,
        updated_ts=now_val,
        hurt=hurt,
        scar=scar,
        scar_peak=scar_peak,
        soothe_mult=soothe_mult,
        soothe_until_ts=soothe_until_ts,
        safe_streak=safe_streak,
        last_care_ts=last_care_ts,
        last_scar_day=last_scar_day,
    )
    praise_factor = (praise_strength / PRAISE_BASE_STRENGTH) * ratio if PRAISE_BASE_STRENGTH > 0.0 else 0.0
    warmth_p, caution_p = _read_personality_factors(conn)
    openness_p = max(
        0.0,
        min(1.0, (warmth_p - PERSONALITY_OPENNESS_CAUTION_WEIGHT * caution_p) / 100.0),
    )
    praise_mult = PERSONALITY_PRAISE_GAIN_MIN + (
        PERSONALITY_PRAISE_GAIN_MAX - PERSONALITY_PRAISE_GAIN_MIN
    ) * openness_p
    apply_positive_delta(
        conn,
        now_val,
        vui=POSITIVE_VUI_PRAISE_GAIN * praise_factor * praise_mult,
        phan_khich=(
            POSITIVE_PHAN_KHICH_PRAISE_GAIN * praise_factor * praise_mult
            if ratio >= PRAISE_HIGH_RATIO_THRESHOLD
            else 0.0
        ),
    )
    return _state_dict(
        level,
        now_val,
        hurt,
        scar,
        scar_peak,
        soothe_mult,
        soothe_until_ts,
        safe_streak,
        last_care_ts,
        last_scar_day,
        ratio=ratio,
        praise_strength=praise_strength,
        repeat_count=n,
        instant_drop=instant_drop,
    )


def apply_stress_event(
    conn: sqlite3.Connection,
    now_ts: float,
    negative_strength: float,
    positive_strength: float,
    local_tz: datetime.tzinfo | None = None,
) -> float:
    """Apply negative/positive emotional impact via Slice 3b.2.2 rules and return new stress level."""
    if float(negative_strength) > 0.0:
        res = apply_insult_event(conn, now_ts, negative_strength, local_tz=local_tz)
        return float(res["level"])
    if float(positive_strength) > 0.0:
        res = apply_praise_event(conn, now_ts, positive_strength, local_tz=local_tz)
        return float(res["level"])
    return sync_stress(conn, now_ts, local_tz=local_tz)


def ensure_positive_initialized(conn: sqlite3.Connection, now_ts: float | None = None) -> None:
    """Seed pet_positive_emotions row (id=1) once if missing without overwriting existing levels."""
    if queries.get_positive_emotions_row(conn) is None:
        ts = time.time() if now_ts is None else float(now_ts)
        queries.init_positive_emotions_if_missing(conn, updated_ts=ts)


def _positive_dict(
    vui: float,
    to_mo: float,
    hanh_dien: float,
    phan_khich: float,
    updated_ts: float,
    last_ask_word_ts: float | None,
) -> dict[str, object]:
    return {
        "vui": vui,
        "to_mo": to_mo,
        "hanh_dien": hanh_dien,
        "phan_khich": phan_khich,
        "updated_ts": updated_ts,
        "last_ask_word_ts": last_ask_word_ts,
    }


def _clamp_pos(value: float) -> float:
    return max(POSITIVE_MIN, min(POSITIVE_MAX, float(value)))


def _project_positive_state(row: sqlite3.Row | None, now_ts: float) -> dict[str, object]:
    """Compute time-decayed positive emotion levels in memory (zero DB writes)."""
    now_val = float(now_ts)
    if row is None:
        return _positive_dict(0.0, 0.0, 0.0, 0.0, now_val, None)

    vui = _clamp_pos(row["vui"])
    to_mo = _clamp_pos(row["to_mo"])
    hanh_dien = _clamp_pos(row["hanh_dien"])
    phan_khich = _clamp_pos(row["phan_khich"])
    updated_ts = float(row["updated_ts"])
    raw_ask_ts = row["last_ask_word_ts"]
    last_ask_word_ts = None if raw_ask_ts is None else float(raw_ask_ts)

    elapsed = now_val - updated_ts
    if elapsed < 0:
        if last_ask_word_ts is not None and last_ask_word_ts > now_val:
            last_ask_word_ts = now_val
        return _positive_dict(vui, to_mo, hanh_dien, phan_khich, now_val, last_ask_word_ts)

    if elapsed > 0:
        dt_min = elapsed / 60.0
        vui = _clamp_pos(vui - dt_min * POSITIVE_VUI_DECAY_PER_MIN)
        to_mo = _clamp_pos(to_mo - dt_min * POSITIVE_TO_MO_DECAY_PER_MIN)
        hanh_dien = _clamp_pos(hanh_dien - dt_min * POSITIVE_HANH_DIEN_DECAY_PER_MIN)
        phan_khich = _clamp_pos(phan_khich - dt_min * POSITIVE_PHAN_KHICH_DECAY_PER_MIN)

    return _positive_dict(vui, to_mo, hanh_dien, phan_khich, now_val, last_ask_word_ts)


def peek_positive_state(conn: sqlite3.Connection, now_ts: float) -> dict[str, object]:
    """Read-only projection of positive emotion levels with zero DB writes."""
    row = queries.get_positive_emotions_row(conn)
    return _project_positive_state(row, now_ts)


def sync_positive_state(conn: sqlite3.Connection, now_ts: float) -> dict[str, object]:
    """Synchronize positive emotion decay with wall clock and persist updated_ts."""
    now_val = float(now_ts)
    ensure_positive_initialized(conn, now_ts=now_val)
    row = queries.get_positive_emotions_row(conn)
    projected = _project_positive_state(row, now_val)
    queries.update_positive_emotions(
        conn,
        vui=float(projected["vui"]),
        to_mo=float(projected["to_mo"]),
        hanh_dien=float(projected["hanh_dien"]),
        phan_khich=float(projected["phan_khich"]),
        updated_ts=now_val,
        last_ask_word_ts=projected["last_ask_word_ts"],
    )
    return projected


def apply_positive_delta(
    conn: sqlite3.Connection,
    now_ts: float,
    vui: float = 0.0,
    to_mo: float = 0.0,
    hanh_dien: float = 0.0,
    phan_khich: float = 0.0,
    set_last_ask_word_ts: bool = False,
) -> dict[str, object]:
    """Sync decay first, add bounded positive deltas, persist, and return updated state."""
    now_val = float(now_ts)
    state = sync_positive_state(conn, now_val)
    new_vui = _clamp_pos(float(state["vui"]) + float(vui))
    new_to_mo = _clamp_pos(float(state["to_mo"]) + float(to_mo))
    new_hanh_dien = _clamp_pos(float(state["hanh_dien"]) + float(hanh_dien))
    new_phan_khich = _clamp_pos(float(state["phan_khich"]) + float(phan_khich))
    last_ask = now_val if set_last_ask_word_ts else state["last_ask_word_ts"]

    queries.update_positive_emotions(
        conn,
        vui=new_vui,
        to_mo=new_to_mo,
        hanh_dien=new_hanh_dien,
        phan_khich=new_phan_khich,
        updated_ts=now_val,
        last_ask_word_ts=last_ask,
    )
    return _positive_dict(
        new_vui,
        new_to_mo,
        new_hanh_dien,
        new_phan_khich,
        now_val,
        last_ask,
    )


def record_ask_word_curiosity(
    conn: sqlite3.Connection,
    now_ts: float,
) -> tuple[dict[str, object], bool]:
    """Add curiosity gain on ask_word if global cooldown gap has elapsed (NULL = never asked)."""
    now_val = float(now_ts)
    state = sync_positive_state(conn, now_val)
    last_ask = state["last_ask_word_ts"]
    if last_ask is not None and (now_val - float(last_ask)) < POSITIVE_TO_MO_ASK_GAP_SEC:
        return state, False
    updated = apply_positive_delta(
        conn,
        now_val,
        to_mo=POSITIVE_TO_MO_ASK_WORD_GAIN,
        set_last_ask_word_ts=True,
    )
    return updated, True


def dampen_positive_on_insult(conn: sqlite3.Connection, now_ts: float) -> dict[str, object]:
    """Scale down all four positive emotions by POSITIVE_INSULT_DAMPING when insulted."""
    now_val = float(now_ts)
    state = sync_positive_state(conn, now_val)
    new_vui = _clamp_pos(float(state["vui"]) * POSITIVE_INSULT_DAMPING)
    new_to_mo = _clamp_pos(float(state["to_mo"]) * POSITIVE_INSULT_DAMPING)
    new_hanh_dien = _clamp_pos(float(state["hanh_dien"]) * POSITIVE_INSULT_DAMPING)
    new_phan_khich = _clamp_pos(float(state["phan_khich"]) * POSITIVE_INSULT_DAMPING)
    queries.update_positive_emotions(
        conn,
        vui=new_vui,
        to_mo=new_to_mo,
        hanh_dien=new_hanh_dien,
        phan_khich=new_phan_khich,
        updated_ts=now_val,
        last_ask_word_ts=state["last_ask_word_ts"],
    )
    return _positive_dict(
        new_vui,
        new_to_mo,
        new_hanh_dien,
        new_phan_khich,
        now_val,
        state["last_ask_word_ts"],
    )
