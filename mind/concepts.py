"""Concept memory operations (no raw SQL in this module)."""

from __future__ import annotations

import sqlite3

from core import text_norm
from mind import vitality
from storage import queries


def recompute_valence(
    conn: sqlite3.Connection,
    concept_id: int,
) -> tuple[float, bool]:
    """Recompute concepts.valence from remaining outgoing is_a links; return (valence, is_ambiguous)."""
    target_keys = queries.get_outgoing_link_target_keys(conn, concept_id, relation="is_a")
    has_pos = bool(target_keys & vitality.POSITIVE_VALENCE_KEYS)
    has_neg = bool(target_keys & vitality.NEGATIVE_VALENCE_KEYS)
    if has_pos and has_neg:
        new_val, ambiguous = 0.0, True
    elif has_pos:
        new_val, ambiguous = vitality.VALENCE_POSITIVE, False
    elif has_neg:
        new_val, ambiguous = vitality.VALENCE_NEGATIVE, False
    else:
        new_val, ambiguous = 0.0, False
    queries.set_concept_valence(conn, concept_id, new_val)
    return new_val, ambiguous


def teach(
    conn: sqlite3.Connection,
    a_text: str,
    b_text: str,
    *,
    override_valence: bool = False,
) -> dict[str, object]:
    """Teach an 'A is_a B' relation by upserting both concepts (by norm_key) and their link.

    When override_valence=True (explicit /khen or /chui intent), conflicting opposite-valence
    is_a links are removed and valence is overwritten. Otherwise (plain 'A là B'), having both
    positive and negative valence links makes valence neutral (0.0) and sets valence_ambiguous=True.
    """
    a_display = text_norm.clean_display(a_text)
    b_display = text_norm.clean_display(b_text)
    a_norm = text_norm.normalize_text(a_display)
    b_norm = text_norm.normalize_text(b_display)
    a_key = text_norm.make_key(a_display)
    b_key = text_norm.make_key(b_display)

    if not a_key or not b_key:
        raise ValueError("Khái niệm không được để trống.")
    if a_norm == b_norm:
        raise ValueError("Không thể dạy khái niệm là chính nó.")

    is_new_concept = (
        queries.get_concept_id_by_norm_key(conn, a_norm) is None
        or queries.get_concept_id_by_norm_key(conn, b_norm) is None
    )

    src_id = queries.upsert_concept(conn, a_key, a_display, norm_key=a_norm)
    dst_id = queries.upsert_concept(conn, b_key, b_display, norm_key=b_norm)

    if override_valence:
        if b_key in vitality.POSITIVE_VALENCE_KEYS:
            queries.delete_links_to_target_keys(
                conn,
                src_id,
                vitality.NEGATIVE_VALENCE_KEYS,
                relation="is_a",
            )
        elif b_key in vitality.NEGATIVE_VALENCE_KEYS:
            queries.delete_links_to_target_keys(
                conn,
                src_id,
                vitality.POSITIVE_VALENCE_KEYS,
                relation="is_a",
            )

    queries.upsert_link(conn, src_id, dst_id, relation="is_a")

    valence_ambiguous = False
    if override_valence:
        if b_key in vitality.NEGATIVE_VALENCE_KEYS:
            queries.set_concept_valence(conn, src_id, vitality.VALENCE_NEGATIVE)
        elif b_key in vitality.POSITIVE_VALENCE_KEYS:
            queries.set_concept_valence(conn, src_id, vitality.VALENCE_POSITIVE)
    elif b_key in vitality.NEGATIVE_VALENCE_KEYS or b_key in vitality.POSITIVE_VALENCE_KEYS:
        _new_val, valence_ambiguous = recompute_valence(conn, src_id)

    return {
        "src_id": src_id,
        "dst_id": dst_id,
        "a_key": a_key,
        "b_key": b_key,
        "a_norm": a_norm,
        "b_norm": b_norm,
        "a_display": a_display,
        "b_display": b_display,
        "relation": "is_a",
        "is_new_concept": is_new_concept,
        "valence_ambiguous": valence_ambiguous,
    }


def resolve_concept(conn: sqlite3.Connection, text: str) -> sqlite3.Row | None:
    """Resolve concept using two-tier lookup (Rules 2a/2b/2c).

    2a. Exact match by norm_key (accent-preserving).
    2b. If input has NO accents and fails 2a, fallback to accent-free key ONLY if unique (len == 1).
    2c. If input HAS accents and fails 2a, never fallback to accent-free key.
    """
    norm = text_norm.normalize_text(text)
    if not norm:
        return None

    exact = queries.get_concept_by_norm_key(conn, norm)
    if exact is not None:
        return exact

    if text_norm.has_accents(norm):
        return None

    key = text_norm.strip_accents(norm)
    if not key:
        return None
    matches = queries.get_concepts_by_key(conn, key)
    if len(matches) == 1:
        return matches[0]
    return None


def ask_what_is(
    conn: sqlite3.Connection,
    a_text: str,
    max_depth: int = 5,
) -> list[tuple[str, int]]:
    """Return ancestors [(display, depth), ...] for concept a_text, or [] if unknown/ambiguous."""
    row = resolve_concept(conn, a_text)
    if row is None:
        return []

    return queries.find_ancestors(conn, int(row["id"]), relation="is_a", max_depth=max_depth)


def ask_what_is_edges(
    conn: sqlite3.Connection,
    a_text: str,
    max_depth: int = 5,
) -> tuple[int, str, list[tuple[int, str, int, str, int]]] | None:
    """Return (root_id, root_display, edges) for concept a_text, or None if unknown/empty."""
    row = resolve_concept(conn, a_text)
    if row is None:
        return None
    root_id = int(row["id"])
    edges = queries.find_ancestor_edges(conn, root_id, relation="is_a", max_depth=max_depth)
    if not edges:
        return None
    return root_id, str(row["display"]), edges


def ask_instances(
    conn: sqlite3.Connection,
    b_text: str,
    max_depth: int = 5,
) -> list[tuple[str, int]]:
    """Return descendants [(display, depth), ...] for concept b_text, or [] if unknown/ambiguous."""
    row = resolve_concept(conn, b_text)
    if row is None:
        return []

    return queries.find_descendants(conn, int(row["id"]), relation="is_a", max_depth=max_depth)


def forget(conn: sqlite3.Connection, a_text: str) -> int:
    """Delete outgoing is_a links and clear valence learned for concept a_text."""
    row = resolve_concept(conn, a_text)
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


def forget_link(
    conn: sqlite3.Connection,
    a_text: str,
    b_text: str,
) -> dict[str, object]:
    """Delete a single is_a link (a_text -> b_text) and recompute valence for a_text."""
    a_row = resolve_concept(conn, a_text)
    b_row = resolve_concept(conn, b_text)
    if a_row is None or b_row is None:
        return {
            "removed": 0,
            "a_display": text_norm.clean_display(a_text),
            "b_display": text_norm.clean_display(b_text),
            "valence": None,
        }

    src_id = int(a_row["id"])
    dst_id = int(b_row["id"])
    removed = queries.delete_link(conn, src_id, dst_id, relation="is_a")
    if removed == 0:
        return {
            "removed": 0,
            "a_display": str(a_row["display"]),
            "b_display": str(b_row["display"]),
            "valence": float(a_row["valence"]),
        }

    new_val, _ambig = recompute_valence(conn, src_id)
    return {
        "removed": removed,
        "a_display": str(a_row["display"]),
        "b_display": str(b_row["display"]),
        "valence": new_val,
    }
