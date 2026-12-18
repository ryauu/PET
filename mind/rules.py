"""Learned rules management, keep/break updates, and vital_state effects (no SQL)."""

from __future__ import annotations

import re
import sqlite3

from core import text_norm
from mind import will
from storage import queries

SEVERITY_MAP = {
    "nhe": 0.5,
    "vua": 1.0,
    "nang": 1.5,
}
SEVERITY_LABELS = {
    0.5: "nhẹ",
    1.0: "vừa",
    1.5: "nặng",
}

INITIAL_INTERNALIZED = 0.2
KEEP_DELTA = 0.15
KEEP_RUN_FOR_HEAL = 3
BREAK_PENALTIES = (0.05, 0.2, 0.35, 0.5)

_TRAILING_PUNCT_RE = re.compile(r"[\s.!?…]+$")
_SEVERITY_TAG_RE = re.compile(r"\[\s*([^\[\]]+?)\s*\][\s.!?…]*$")
_IF_THEN_RE = re.compile(r"^nếu\s+(.+?)\s+thì\s+(.+)$", re.IGNORECASE)
_BECAUSE_SPLIT_RE = re.compile(r"\s+vì\s+", re.IGNORECASE)
_EDGE_PUNCT_RE = re.compile(r"^[\W_]+|[\W_]+$", flags=re.UNICODE)


def _clamp(value: float) -> float:
    """Clamp numeric state values into [0.0, 1.0]."""
    return max(0.0, min(1.0, value))


def _has_exact_word(text: str, target_word: str) -> bool:
    """Check accent-preserving whole-word presence in lowercase normalized text."""
    normalized = text_norm.normalize_text(text)
    for tok in normalized.split():
        cleaned = _EDGE_PUNCT_RE.sub("", tok)
        if cleaned == target_word:
            return True
    return False


def parse_rule(text: str) -> tuple[str, str, str | None, float | None] | None:
    """Parse 'nếu A thì B [vì C] [[nhẹ|vừa|nặng]]' into (A, B, C|None, severity|None)."""
    cleaned = text_norm.clean_display(text)
    if not cleaned:
        return None

    severity: float | None = None
    sev_match = _SEVERITY_TAG_RE.search(cleaned)
    if sev_match:
        sev_key = text_norm.make_key(sev_match.group(1))
        if sev_key not in SEVERITY_MAP:
            return None
        severity = SEVERITY_MAP[sev_key]
        cleaned = cleaned[: sev_match.start()].strip()

    cleaned = _TRAILING_PUNCT_RE.sub("", cleaned).strip()
    if_then_match = _IF_THEN_RE.match(cleaned)
    if not if_then_match:
        return None

    if_text = if_then_match.group(1).strip()
    rest = if_then_match.group(2).strip()
    if not if_text or not rest:
        return None

    because_parts = _BECAUSE_SPLIT_RE.split(rest, maxsplit=1)
    then_text = because_parts[0].strip()
    because_text: str | None = because_parts[1].strip() if len(because_parts) == 2 else None

    if not then_text:
        return None

    return if_text, then_text, because_text, severity


def rule_exists(conn: sqlite3.Connection, text: str) -> bool:
    """Return True if rule (if_key, then_key) already exists in learned_rules."""
    parsed = parse_rule(text)
    if parsed is None:
        return False
    if_text, then_text, _, _ = parsed
    if_key = text_norm.make_key(if_text)
    then_key = text_norm.make_key(then_text)
    if not if_key or not then_key:
        return False
    return queries.get_rule_by_keys(conn, if_key, then_key) is not None


def teach_rule(conn: sqlite3.Connection, text: str) -> sqlite3.Row:
    """Parse and upsert a conditional rule into learned_rules."""
    parsed = parse_rule(text)
    if parsed is None:
        raise ValueError("Cú pháp luật chưa đúng: 'nếu A thì B [vì C] [nhẹ|vừa|nặng]'.")

    if_text, then_text, because_text, severity = parsed
    if_key = text_norm.make_key(if_text)
    then_key = text_norm.make_key(then_text)
    if not if_key or not then_key:
        raise ValueError("Điều kiện hoặc hành động của luật không được trống.")

    return queries.upsert_rule(
        conn=conn,
        if_text=if_text,
        then_text=then_text,
        because_text=because_text,
        severity=severity,
        if_key=if_key,
        then_key=then_key,
        initial_internalized=INITIAL_INTERNALIZED,
    )


def find_strongest_rule(conn: sqlite3.Connection, situation: str) -> sqlite3.Row | None:
    """Return the strongest rule matching situation (by accent-free if_key), or None."""
    if_key = text_norm.make_key(situation)
    if not if_key:
        return None

    candidates = queries.get_rules_by_if_key(conn, if_key)
    if not candidates:
        return None

    return max(
        candidates,
        key=lambda r: (
            will.compute_strength(r),
            float(r["internalized"]),
            float(r["severity"]),
            -int(r["id"]),
        ),
    )


def record_keep(
    conn: sqlite3.Connection,
    rule_id: int,
    situation: str,
    command_text: str,
) -> sqlite3.Row:
    """Record keeping a rule (/giu) and return the updated rule row."""
    rule = queries.get_rule_by_id(conn, rule_id)
    if rule is None:
        raise ValueError(f"Không tìm thấy luật id={rule_id}.")

    kept = int(rule["times_kept"]) + 1
    broken = int(rule["times_broken_by_user"])
    internalized = _clamp(float(rule["internalized"]) + KEEP_DELTA)
    break_streak = int(rule["break_streak"])
    keep_run = int(rule["keep_run"]) + 1

    if keep_run >= KEEP_RUN_FOR_HEAL:
        break_streak = max(0, break_streak - 1)
        keep_run = 0

    queries.update_rule_stats(
        conn=conn,
        rule_id=rule_id,
        times_kept=kept,
        times_broken=broken,
        internalized=internalized,
        break_streak=break_streak,
        keep_run=keep_run,
    )
    queries.log_activity(
        conn,
        kind="rule_keep",
        detail=f"rule_id={rule_id}; if={rule['if_text']}; then={rule['then_text']}",
    )
    queries.log_outcome(
        conn,
        situation=situation,
        action=command_text,
        outcome="kept",
        valence=0.5,
    )
    return queries.get_rule_by_id(conn, rule_id)


def record_break(
    conn: sqlite3.Connection,
    rule_id: int,
    situation: str,
    command_text: str,
) -> tuple[sqlite3.Row, float]:
    """Record breaking a rule (/chieu), apply vital penalties, and return (rule, penalty)."""
    rule = queries.get_rule_by_id(conn, rule_id)
    if rule is None:
        raise ValueError(f"Không tìm thấy luật id={rule_id}.")

    kept = int(rule["times_kept"])
    broken = int(rule["times_broken_by_user"]) + 1
    break_streak = int(rule["break_streak"]) + 1
    keep_run = 0
    severity = float(rule["severity"])

    penalty = BREAK_PENALTIES[min(break_streak, 4) - 1] * severity
    internalized = _clamp(float(rule["internalized"]) - penalty)

    queries.update_rule_stats(
        conn=conn,
        rule_id=rule_id,
        times_kept=kept,
        times_broken=broken,
        internalized=internalized,
        break_streak=break_streak,
        keep_run=keep_run,
    )

    vital = queries.get_vital_state(conn)
    irritation = _clamp(float(vital["irritation"]) + penalty)
    energy = float(vital["energy"])
    hunger = float(vital["hunger"])

    then_text = str(rule["then_text"])
    if _has_exact_word(then_text, "ngủ"):
        energy = _clamp(energy - penalty)
    if _has_exact_word(then_text, "ăn"):
        hunger = _clamp(hunger + penalty)

    queries.update_vital_state(conn, hunger=hunger, energy=energy, irritation=irritation)
    queries.log_activity(
        conn,
        kind="rule_break",
        detail=(
            f"rule_id={rule_id}; if={rule['if_text']}; then={then_text}; "
            f"penalty={penalty:.3f}"
        ),
    )
    queries.log_outcome(
        conn,
        situation=situation,
        action=command_text,
        outcome="broken",
        valence=-_clamp(penalty),
    )
    return queries.get_rule_by_id(conn, rule_id), penalty


def list_rules(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Return all learned rules."""
    return queries.get_all_rules(conn)


def severity_label(severity: float) -> str:
    """Return Vietnamese label for numeric severity."""
    return SEVERITY_LABELS.get(float(severity), f"{severity:.1f}")
