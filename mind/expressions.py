"""Pure expression data table and overlay resolver for Slice 3b.4 (no Tkinter, no SQL)."""

from __future__ import annotations

from collections.abc import Sequence

from mind.vitality import EMOTION_MAX_TAGS

EMOTION_EXPRESSIONS: dict[str, dict[str, str]] = {
    "so_set": {
        "expression": "scared",
        "eyes": "wide_shaky",
        "mouth": "tremble",
        "posture": "cower",
        "brow": "raised_fear",
        "aura": "none",
    },
    "doi": {
        "expression": "sulking",
        "eyes": "glare_side",
        "mouth": "pout",
        "posture": "turned_away",
        "brow": "furrowed_angry",
        "aura": "none",
    },
    "tui": {
        "expression": "hurt",
        "eyes": "teary",
        "mouth": "frown_small",
        "posture": "hunched",
        "brow": "upturned_sad",
        "aura": "none",
    },
    "buon": {
        "expression": "sad",
        "eyes": "downcast",
        "mouth": "frown",
        "posture": "drooped",
        "brow": "drooped",
        "aura": "none",
    },
    "binh_thuong": {
        "expression": "neutral",
        "eyes": "normal",
        "mouth": "neutral",
        "posture": "upright",
        "brow": "neutral",
        "aura": "none",
    },
    "phan_khich": {
        "expression": "excited",
        "eyes": "sparkle_wide",
        "mouth": "big_grin",
        "posture": "bouncy",
        "brow": "raised_excited",
        "aura": "none",
    },
    "hanh_dien": {
        "expression": "proud",
        "eyes": "confident_smile",
        "mouth": "proud_smile",
        "posture": "chest_up",
        "brow": "confident",
        "aura": "none",
    },
    "to_mo": {
        "expression": "curious",
        "eyes": "wide_tilt",
        "mouth": "small_o",
        "posture": "lean_forward",
        "brow": "one_raised",
        "aura": "none",
    },
    "vui": {
        "expression": "happy",
        "eyes": "happy_arc",
        "mouth": "smile",
        "posture": "upright_relaxed",
        "brow": "relaxed",
        "aura": "none",
    },
}

EMOTION_TAG_OVERLAYS: dict[str, dict[str, str]] = {
    "met": {
        "eyes": "droopy",
        "posture": "slouched",
    },
    "canh_giac": {
        "brow": "wary",
        "posture": "tense",
    },
    "dang_nguoi": {
        "mouth": "soft_sigh",
    },
    "yen_tam": {
        "aura": "warm_calm",
    },
}


def get_expression(primary: str, tags: Sequence[str] = ()) -> dict[str, object]:
    """Return a pure expression dict combining EMOTION_EXPRESSIONS[primary] and tag overlays."""
    resolved_primary = primary if primary in EMOTION_EXPRESSIONS else "binh_thuong"
    merged: dict[str, object] = dict(EMOTION_EXPRESSIONS[resolved_primary])

    applied_tags: list[str] = []
    locked_fields: set[str] = set()
    for tag in tags:
        if len(applied_tags) >= EMOTION_MAX_TAGS:
            break
        overlay = EMOTION_TAG_OVERLAYS.get(tag)
        if overlay is None or tag in applied_tags:
            continue
        for field, value in overlay.items():
            if field not in locked_fields:
                merged[field] = value
                locked_fields.add(field)
        applied_tags.append(tag)

    merged["primary"] = resolved_primary
    merged["tags"] = applied_tags
    return merged
