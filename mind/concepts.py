"""Concept memory operations (no raw SQL in this module)."""

from __future__ import annotations

import sqlite3

from core import text_norm
from mind import vitality
from storage import queries


def teach(conn: sqlite3.Connection, a_text: str, b_text: str) -> dict[str, object]:
    """Teach an 'A is_a B' relation by upserting both concepts and their link."""
    a_display = text_norm.clean_display(a_text)
    b_display = text_norm.clean_display(b_text)
    a_key = text_norm.make_key(a_display)
    b_key = text_norm.make_key(b_display)

    if not a_key or not b_key:
        raise ValueError("Khái niệm không được để trống.")
    if a_key == b_key:
        raise ValueError("Không thể dạy khái niệm là chính nó.")

    src_id = queries.upsert_concept(conn, a_key, a_display)
    dst_id = queries.upsert_concept(conn, b_key, b_display)
    queries.upsert_link(conn, src_id, dst_id, relation="is_a")

    if b_key in vitality.NEGATIVE_VALENCE_KEYS:
        queries.set_concept_valence(conn, src_id, vitality.VALENCE_NEGATIVE)
    elif b_key in vitality.POSITIVE_VALENCE_KEYS:
        queries.set_concept_valence(conn, src_id, vitality.VALENCE_POSITIVE)

    return {
        "src_id": src_id,
        "dst_id": dst_id,
        "a_key": a_key,
        "b_key": b_key,
        "a_display": a_display,
        "b_display": b_display,
        "relation": "is_a",
    }


def ask_what_is(
    conn: sqlite3.Connection,
    a_text: str,
    max_depth: int = 5,
) -> list[tuple[str, int]]:
    """Return ancestors [(display, depth), ...] for concept a_text, or [] if unknown."""
    key = text_norm.make_key(a_text)
    if not key:
        return []

    concept_id = queries.get_concept_id(conn, key)
    if concept_id is None:
        return []

    return queries.find_ancestors(conn, concept_id, relation="is_a", max_depth=max_depth)


def ask_instances(
    conn: sqlite3.Connection,
    b_text: str,
    max_depth: int = 5,
) -> list[tuple[str, int]]:
    """Return descendants [(display, depth), ...] for concept b_text, or [] if unknown."""
    key = text_norm.make_key(b_text)
    if not key:
        return []

    concept_id = queries.get_concept_id(conn, key)
    if concept_id is None:
        return []

    return queries.find_descendants(conn, concept_id, relation="is_a", max_depth=max_depth)


def forget(conn: sqlite3.Connection, a_text: str) -> int:
    """Delete outgoing is_a links and clear valence learned for concept a_text."""
    key = text_norm.make_key(a_text)
    if not key:
        return 0

    row = queries.get_concept_by_key(conn, key)
    if row is None:
        return 0

    concept_id = int(row["id"])
    had_valence = abs(float(row["valence"])) > 0.0
    removed = queries.delete_links_from_concept(conn, concept_id, relation="is_a")
    if had_valence:
        queries.set_concept_valence(conn, concept_id, 0.0)
    if removed > 0:
        return removed
    return 1 if had_valence else 0
