"""Will evaluation and fixed-template responses for rule conflicts (no SQL)."""

from __future__ import annotations

import sqlite3


def compute_strength(rule: sqlite3.Row) -> float:
    """Compute effective rule strength: internalized * kept / (kept + broken)."""
    kept = int(rule["times_kept"])
    broken = int(rule["times_broken_by_user"])
    total = kept + broken
    if total == 0:
        return 0.0
    return float(rule["internalized"]) * (kept / total)


def decide_action(rule: sqlite3.Row) -> str:
    """Return one of: 'ask_why', 'refuse', 'negotiate', 'obey'."""
    kept = int(rule["times_kept"])
    broken = int(rule["times_broken_by_user"])
    if kept + broken == 0:
        return "ask_why"

    strength = compute_strength(rule)
    if strength >= 0.6:
        return "refuse"
    if strength >= 0.2:
        return "negotiate"
    return "obey"


def format_response(action: str, rule: sqlite3.Row, command_text: str) -> str:
    """Render fixed-template Vietnamese response, citing reason C if available."""
    if_text = str(rule["if_text"])
    then_text = str(rule["then_text"])
    because_text = str(rule["because_text"] or "").strip()

    if action == "ask_why":
        if because_text:
            return (
                f"Sao lại {command_text}? Đang {if_text} mà, bạn dặn {then_text} "
                f"(vì {because_text}). Có chuyện gì à?"
            )
        return f"Sao lại {command_text}? Đang {if_text} mà, bạn dặn {then_text}. Có chuyện gì à?"

    if action == "refuse":
        if because_text:
            return (
                f"Không! Khi {if_text} thì phải {then_text} vì {because_text}, "
                f"mình không {command_text} đâu."
            )
        return f"Không! Khi {if_text} thì phải {then_text}, mình không {command_text} đâu."

    if action == "negotiate":
        if because_text:
            return (
                f"Mình hơi ngại {command_text} vì khi {if_text} nên {then_text} "
                f"(vì {because_text}). Hay thôi nhé?"
            )
        return f"Mình hơi ngại {command_text} vì khi {if_text} nên {then_text}. Hay thôi nhé?"

    # obey
    if because_text:
        return f"Ừ thôi, mình sẽ {command_text} (dù nhớ là {then_text} vì {because_text})."
    return f"Ừ thôi, mình sẽ {command_text}."


def evaluate(rule: sqlite3.Row, command_text: str) -> tuple[str, float, str]:
    """Evaluate a rule against command_text and return (action, strength, response)."""
    strength = compute_strength(rule)
    action = decide_action(rule)
    reply_text = format_response(action, rule, command_text)
    return action, strength, reply_text
