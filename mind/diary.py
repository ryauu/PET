"""Behavioral diary and 7-day habit observations for my_pet (no SQL)."""

from __future__ import annotations

import datetime
import sqlite3

from mind import personality, vitality
from storage import queries


def local_date_and_hour(
    ts_utc: float,
    local_tz: datetime.tzinfo | None = None,
) -> tuple[str, int]:
    """Convert UTC epoch seconds to (YYYY-MM-DD, hour 0..23) in local timezone."""
    tz = vitality._resolve_tz(local_tz)
    dt = datetime.datetime.fromtimestamp(float(ts_utc), tz=tz)
    return dt.date().isoformat(), int(dt.hour)


def classify_hour_slot(hour: int) -> str:
    """Map hour (0..23) into closed-bound time-of-day label."""
    h = int(hour)
    if vitality.DIARY_MORNING_HOURS[0] <= h <= vitality.DIARY_MORNING_HOURS[1]:
        return "sáng"
    if vitality.DIARY_AFTERNOON_HOURS[0] <= h <= vitality.DIARY_AFTERNOON_HOURS[1]:
        return "chiều"
    if vitality.DIARY_EVENING_HOURS[0] <= h <= vitality.DIARY_EVENING_HOURS[1]:
        return "tối"
    return "khuya"


def record_event(
    conn: sqlite3.Connection,
    kind: str,
    ts_utc: float,
    local_tz: datetime.tzinfo | None = None,
    num_value: float | None = None,
) -> int:
    """Validate and record one behavioral diary event (zero chat content stored)."""
    if kind not in vitality.DIARY_EVENT_KINDS:
        raise ValueError(f"Unknown diary event kind: {kind!r}")
    local_date, local_hour = local_date_and_hour(ts_utc, local_tz=local_tz)
    return queries.insert_diary_event(
        conn,
        kind=kind,
        ts_utc=float(ts_utc),
        local_date=local_date,
        local_hour=local_hour,
        num_value=num_value,
    )


def compute_last_gap_seconds(conn: sqlite3.Connection, now_ts: float) -> float | None:
    """Compute seconds since latest diary timestamp, falling back to daily summaries."""
    last_ts = queries.get_latest_diary_event_ts(conn)
    if last_ts is None:
        last_ts = queries.get_latest_diary_summary_ts(conn)
    if last_ts is None:
        return None
    return max(0.0, float(now_ts) - float(last_ts))


def compact_old_events(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> int:
    """Fold raw events older than DIARY_RAW_RETENTION_DAYS into diary_daily_summary."""
    today_str, _ = local_date_and_hour(now_ts, local_tz=local_tz)
    today = datetime.date.fromisoformat(today_str)
    cutoff = (today - datetime.timedelta(days=vitality.DIARY_RAW_RETENTION_DAYS)).isoformat()
    return queries.compact_diary_events_before(conn, cutoff)


def get_today_insult_count(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> int:
    """Return 'insult' count for today without double counting raw vs summary."""
    today_str, _ = local_date_and_hour(now_ts, local_tz=local_tz)
    try:
        by_day = queries.get_diary_day_counts_by_date(conn, today_str, today_str)
    except sqlite3.OperationalError:
        return 0
    return int(by_day.get(today_str, {}).get("insult", 0))


def is_affectionate_tone(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> bool:
    """Warm tone only when openness >= threshold AND no insult occurred today (read-only)."""
    pers = personality.peek_personality(conn)
    if float(pers["openness"]) < vitality.PERSONALITY_WARM_THRESHOLD:
        return False
    return get_today_insult_count(conn, now_ts, local_tz=local_tz) == 0


def pick_reunion_greeting(
    gap_seconds: float | None,
    affectionate: bool,
    seed_idx: int = 0,
) -> str | None:
    """Return warm or neutral startup greeting when absent >= DIARY_REUNION_MIN_GAP_SEC."""
    if gap_seconds is None or float(gap_seconds) < vitality.DIARY_REUNION_MIN_GAP_SEC:
        return None
    pool = (
        vitality.DIARY_REUNION_AFFECTIONATE
        if affectionate
        else vitality.DIARY_REUNION_NEUTRAL
    )
    return pool[seed_idx % len(pool)]


def record_session_open(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
) -> tuple[float | None, str | None]:
    """Compute gap before compaction, sync personality, compact old events, log app_open, pick greeting."""
    gap_seconds = compute_last_gap_seconds(conn, now_ts)
    try:
        personality.sync_personality(conn, now_ts, local_tz=local_tz)
    except Exception:
        pass
    affectionate = is_affectionate_tone(conn, now_ts, local_tz=local_tz)
    compact_old_events(conn, now_ts, local_tz=local_tz)
    record_event(conn, "app_open", now_ts, local_tz=local_tz, num_value=gap_seconds)
    today_str, _ = local_date_and_hour(now_ts, local_tz=local_tz)
    seed_idx = datetime.date.fromisoformat(today_str).toordinal()
    greeting = pick_reunion_greeting(gap_seconds, affectionate, seed_idx=seed_idx)
    return gap_seconds, greeting


def format_diary_report(
    conn: sqlite3.Connection,
    now_ts: float,
    local_tz: datetime.tzinfo | None = None,
    debug: bool = False,
) -> str:
    """Read-only report of today's summary (3-5 sentences) and up to 3 7-day habits."""
    today_str, _ = local_date_and_hour(now_ts, local_tz=local_tz)
    today = datetime.date.fromisoformat(today_str)
    start_str = (today - datetime.timedelta(days=vitality.DIARY_HABIT_WINDOW_DAYS - 1)).isoformat()

    today_counts = queries.get_diary_counts_in_range(conn, today_str, today_str)
    week_counts = queries.get_diary_counts_in_range(conn, start_str, today_str)
    active_days = queries.get_diary_active_days_in_range(conn, start_str, today_str)
    week_hours = queries.get_diary_hours_in_range(conn, start_str, today_str)

    recent_insults = int(week_counts.get("insult", 0))
    affectionate = is_affectionate_tone(conn, now_ts, local_tz=local_tz)
    seed_idx = today.toordinal()

    today_teach = (
        int(today_counts.get("teach_concept", 0))
        + int(today_counts.get("teach_rule", 0))
        + int(today_counts.get("teach_reply", 0))
    )
    today_praise = int(today_counts.get("praise_clear", 0))
    today_insult = int(today_counts.get("insult", 0))
    today_reinforce = int(today_counts.get("reinforce", 0))
    today_correct = int(today_counts.get("correct", 0))
    today_keep = int(today_counts.get("rule_keep", 0))
    today_break = int(today_counts.get("rule_break", 0))
    today_tired_enter = int(today_counts.get("tired_enter", 0))
    today_tired_refuse = int(today_counts.get("tired_refuse", 0))
    today_open = int(today_counts.get("app_open", 0))

    today_interactions = sum(v for k, v in today_counts.items() if k != "app_open")

    sentences: list[str] = []
    if today_interactions == 0:
        empty_pool = (
            vitality.DIARY_EMPTY_AFFECTIONATE if affectionate else vitality.DIARY_EMPTY_NEUTRAL
        )
        sentences.append(empty_pool[seed_idx % len(empty_pool)])
    else:
        intro_pool = (
            vitality.DIARY_INTRO_AFFECTIONATE if affectionate else vitality.DIARY_INTRO_NEUTRAL
        )
        sentences.append(intro_pool[seed_idx % len(intro_pool)])

        body_candidates: list[str] = []
        if today_teach > 0:
            if affectionate:
                body_candidates.append(f"Hôm nay con học được {today_teach} điều mới, thích lắm nè.")
            else:
                body_candidates.append(f"Hôm nay con được dạy {today_teach} điều mới.")
        if today_praise > 0:
            if affectionate:
                body_candidates.append(f"Con được khen {today_praise} lần, nghe xong con vui lắm ạ.")
            else:
                body_candidates.append(f"Hôm nay con nhận được {today_praise} lời khen.")
        if today_insult > 0:
            body_candidates.append(f"Hôm nay con bị nặng lời {today_insult} lần.")
        if today_reinforce > 0 and today_correct > 0:
            body_candidates.append(
                f"Hôm nay con được xác nhận đúng {today_reinforce} lần "
                f"và được chỉnh lại câu trả lời {today_correct} lần."
            )
        elif today_reinforce > 0:
            body_candidates.append(f"Hôm nay con được xác nhận đúng {today_reinforce} lần.")
        elif today_correct > 0:
            body_candidates.append(f"Hôm nay con được chỉnh lại câu trả lời {today_correct} lần.")

        if today_keep > 0 and today_break > 0:
            body_candidates.append(
                f"Về luật, con giữ luật {today_keep} lần và chiều theo {today_break} lần."
            )
        elif today_keep > 0:
            body_candidates.append(f"Về luật, hôm nay con giữ luật {today_keep} lần.")
        elif today_break > 0:
            body_candidates.append(f"Về luật, hôm nay con chiều theo {today_break} lần.")

        if today_tired_enter > 0 and today_tired_refuse > 0:
            body_candidates.append(
                f"Hôm nay con bị mệt {today_tired_enter} lần "
                f"và phải xin nghỉ không học thêm {today_tired_refuse} lần."
            )
        elif today_tired_enter > 0:
            body_candidates.append(f"Hôm nay con bị mệt {today_tired_enter} lần.")
        elif today_tired_refuse > 0:
            body_candidates.append(
                f"Hôm nay con đang mệt nên xin nghỉ không học thêm {today_tired_refuse} lần."
            )

        sentences.extend(body_candidates[:4])

    week_interactions = sum(v for k, v in week_counts.items() if k != "app_open")
    habit_lines: list[str] = []
    if (
        week_interactions >= vitality.DIARY_MIN_EVENTS_FOR_HABITS
        and active_days >= vitality.DIARY_MIN_DAYS_FOR_HABITS
    ):
        slot_counts: dict[str, int] = {}
        for h in week_hours:
            slot = classify_hour_slot(h)
            slot_counts[slot] = slot_counts.get(slot, 0) + 1
        if slot_counts:
            top_slot = max(
                slot_counts,
                key=lambda s: (slot_counts[s], ["khuya", "tối", "chiều", "sáng"].index(s)),
            )
            top_slot_count = slot_counts[top_slot]
            if top_slot_count >= vitality.DIARY_HABIT_MIN_COUNT:
                habit_lines.append(
                    f"Trong 7 ngày gần đây, con hay trò chuyện vào buổi {top_slot} ({top_slot_count} lượt)."
                )

        week_teach = (
            int(week_counts.get("teach_concept", 0))
            + int(week_counts.get("teach_rule", 0))
            + int(week_counts.get("teach_reply", 0))
        )
        week_praise = int(week_counts.get("praise_clear", 0))
        week_insult = int(week_counts.get("insult", 0))
        week_keep = int(week_counts.get("rule_keep", 0))
        week_break = int(week_counts.get("rule_break", 0))
        week_tired = int(week_counts.get("tired_enter", 0)) + int(
            week_counts.get("tired_refuse", 0)
        )

        metric_candidates = [
            (week_teach, f"7 ngày qua con được dạy thêm {week_teach} lần."),
            (week_praise, f"7 ngày qua con nhận được {week_praise} lời khen."),
            (week_insult, f"7 ngày qua con bị nặng lời {week_insult} lần."),
            (week_keep, f"7 ngày qua con giữ luật {week_keep} lần."),
            (week_break, f"7 ngày qua con chiều theo lệnh {week_break} lần."),
            (week_tired, f"7 ngày qua con bị mệt {week_tired} lần."),
        ]
        metric_candidates.sort(key=lambda item: item[0], reverse=True)
        for cnt, text in metric_candidates:
            if len(habit_lines) >= vitality.DIARY_MAX_HABITS:
                break
            if cnt >= vitality.DIARY_HABIT_MIN_COUNT:
                habit_lines.append(text)

    if not habit_lines:
        habits_para = "Gần đây con chưa có đủ dữ liệu trong 7 ngày để rút ra thói quen."
    else:
        habits_para = " ".join(habit_lines[: vitality.DIARY_MAX_HABITS])

    report = " ".join(sentences) + "\n" + habits_para
    if debug:
        report += (
            f"\n[Nhật ký debug | hôm nay: dạy={today_teach}, khen={today_praise}, "
            f"mắng={today_insult}, sửa={today_correct}, đúng={today_reinforce}, "
            f"luật={today_keep}/{today_break}, mệt={today_tired_enter}/{today_tired_refuse}, "
            f"mở={today_open} | 7 ngày: tổng={week_interactions}, "
            f"ngày={active_days}, mắng={recent_insults}]"
        )
    return report
