"""All Slice 1 SQL queries for concepts and semantic links."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable

ALLOWED_RELATIONS = ("is_a", "causes", "opposite_of", "part_of")


def _table_has_column(conn: sqlite3.Connection, table_name: str, column_name: str) -> bool:
    cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(str(col["name"]) == column_name for col in cols)


def upsert_concept(
    conn: sqlite3.Connection,
    key: str,
    display: str,
    norm_key: str | None = None,
) -> int:
    """Insert a concept or increment times_taught if norm_key (or key on <v9) already exists.

    Keeps the existing display unless it is empty/whitespace.
    """
    if not _table_has_column(conn, "concepts", "norm_key"):
        with conn:
            conn.execute(
                """
                INSERT INTO concepts (key, display)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    times_taught = concepts.times_taught + 1,
                    display = CASE
                        WHEN TRIM(concepts.display) = '' THEN excluded.display
                        ELSE concepts.display
                    END,
                    updated_at = datetime('now')
                """,
                (key, display),
            )
            row = conn.execute(
                "SELECT id FROM concepts WHERE key = ?",
                (key,),
            ).fetchone()
        return int(row["id"])

    if norm_key is None:
        from core import text_norm

        resolved_norm = text_norm.normalize_text(display) or text_norm.normalize_text(key)
    else:
        resolved_norm = norm_key

    with conn:
        conn.execute(
            """
            INSERT INTO concepts (key, norm_key, display)
            VALUES (?, ?, ?)
            ON CONFLICT(norm_key) DO UPDATE SET
                times_taught = concepts.times_taught + 1,
                display = CASE
                    WHEN TRIM(concepts.display) = '' THEN excluded.display
                    ELSE concepts.display
                END,
                updated_at = datetime('now')
            """,
            (key, resolved_norm, display),
        )
        row = conn.execute(
            "SELECT id FROM concepts WHERE norm_key = ?",
            (resolved_norm,),
        ).fetchone()
    return int(row["id"])


def get_concept_id(conn: sqlite3.Connection, key: str) -> int | None:
    """Return concept id for normalized accentless key (first match if multiple), or None."""
    row = conn.execute(
        "SELECT id FROM concepts WHERE key = ? ORDER BY id ASC LIMIT 1",
        (key,),
    ).fetchone()
    if row is None:
        return None
    return int(row["id"])


def get_concept_id_by_norm_key(conn: sqlite3.Connection, norm_key: str) -> int | None:
    """Return concept id for exact norm_key (or accentless key on pre-v9 schemas), or None."""
    if not _table_has_column(conn, "concepts", "norm_key"):
        from core import text_norm

        return get_concept_id(conn, text_norm.strip_accents(norm_key))
    row = conn.execute(
        "SELECT id FROM concepts WHERE norm_key = ?",
        (norm_key,),
    ).fetchone()
    if row is None:
        return None
    return int(row["id"])


def get_concept_by_key(conn: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    """Return full concept row for key (first match if multiple), or None."""
    return conn.execute(
        "SELECT * FROM concepts WHERE key = ? ORDER BY id ASC LIMIT 1",
        (key,),
    ).fetchone()


def get_concept_by_norm_key(conn: sqlite3.Connection, norm_key: str) -> sqlite3.Row | None:
    """Return full concept row for exact norm_key (or accentless key on pre-v9 schemas)."""
    if not _table_has_column(conn, "concepts", "norm_key"):
        from core import text_norm

        return get_concept_by_key(conn, text_norm.strip_accents(norm_key))
    return conn.execute(
        "SELECT * FROM concepts WHERE norm_key = ?",
        (norm_key,),
    ).fetchone()


def get_concepts_by_key(conn: sqlite3.Connection, key: str) -> list[sqlite3.Row]:
    """Return all concept rows matching accent-free key."""
    return list(
        conn.execute(
            "SELECT * FROM concepts WHERE key = ? ORDER BY id ASC",
            (key,),
        ).fetchall()
    )


def count_concepts(conn: sqlite3.Connection) -> int:
    """Return total number of rows in concepts."""
    row = conn.execute("SELECT COUNT(*) AS cnt FROM concepts").fetchone()
    return int(row["cnt"])


def get_link(
    conn: sqlite3.Connection,
    src_id: int,
    dst_id: int,
    relation: str = "is_a",
) -> sqlite3.Row | None:
    """Return link row for (src_id, dst_id, relation), or None."""
    return conn.execute(
        """
        SELECT * FROM concept_links
        WHERE src_id = ? AND dst_id = ? AND relation = ?
        """,
        (src_id, dst_id, relation),
    ).fetchone()


def upsert_link(
    conn: sqlite3.Connection,
    src_id: int,
    dst_id: int,
    relation: str = "is_a",
) -> int:
    """Insert or reinforce a directed concept link."""
    if src_id == dst_id:
        raise ValueError("Cannot link a concept to itself.")
    if relation not in ALLOWED_RELATIONS:
        raise ValueError(f"Unsupported relation: {relation}")

    with conn:
        conn.execute(
            """
            INSERT INTO concept_links (src_id, dst_id, relation)
            VALUES (?, ?, ?)
            ON CONFLICT(src_id, dst_id, relation) DO UPDATE SET
                times_taught = concept_links.times_taught + 1,
                confidence = MIN(1.0, concept_links.confidence + 0.1)
            """,
            (src_id, dst_id, relation),
        )
        row = conn.execute(
            """
            SELECT id FROM concept_links
            WHERE src_id = ? AND dst_id = ? AND relation = ?
            """,
            (src_id, dst_id, relation),
        ).fetchone()
    return int(row["id"])


def find_ancestors(
    conn: sqlite3.Connection,
    concept_id: int,
    relation: str = "is_a",
    max_depth: int = 5,
) -> list[tuple[str, int]]:
    """Find reachable ancestors via outgoing links with cycle prevention.

    Returns a list of (display, min_depth) ordered by depth ascending.
    """
    if max_depth <= 0:
        return []

    rows = conn.execute(
        """
        WITH RECURSIVE ancestors(concept_id, depth, path) AS (
            SELECT
                cl.dst_id,
                1,
                ',' || ? || ',' || cl.dst_id || ','
            FROM concept_links cl
            WHERE cl.src_id = ?
              AND cl.relation = ?
              AND cl.dst_id <> ?

            UNION ALL

            SELECT
                cl.dst_id,
                a.depth + 1,
                a.path || cl.dst_id || ','
            FROM ancestors a
            JOIN concept_links cl
              ON cl.src_id = a.concept_id
             AND cl.relation = ?
            WHERE a.depth < ?
              AND cl.dst_id <> ?
              AND INSTR(a.path, ',' || cl.dst_id || ',') = 0
        )
        SELECT c.display, MIN(a.depth) AS min_depth
        FROM ancestors a
        JOIN concepts c ON c.id = a.concept_id
        GROUP BY a.concept_id, c.display
        ORDER BY min_depth ASC, c.display ASC
        """,
        (
            concept_id,
            concept_id,
            relation,
            concept_id,
            relation,
            max_depth,
            concept_id,
        ),
    ).fetchall()
    return [(str(row["display"]), int(row["min_depth"])) for row in rows]


def find_ancestor_edges(
    conn: sqlite3.Connection,
    concept_id: int,
    relation: str = "is_a",
    max_depth: int = 5,
) -> list[tuple[int, str, int, str, int]]:
    """Find directed ancestor edges (src_id, src_display, dst_id, dst_display, min_depth) with cycle prevention."""
    if max_depth <= 0:
        return []

    rows = conn.execute(
        """
        WITH RECURSIVE edges(src_id, dst_id, depth, path) AS (
            SELECT
                cl.src_id,
                cl.dst_id,
                1,
                ',' || ? || ',' || cl.dst_id || ','
            FROM concept_links cl
            WHERE cl.src_id = ?
              AND cl.relation = ?
              AND cl.dst_id <> ?

            UNION ALL

            SELECT
                cl.src_id,
                cl.dst_id,
                e.depth + 1,
                e.path || cl.dst_id || ','
            FROM edges e
            JOIN concept_links cl
              ON cl.src_id = e.dst_id
             AND cl.relation = ?
            WHERE e.depth < ?
              AND cl.dst_id <> ?
              AND INSTR(e.path, ',' || cl.dst_id || ',') = 0
        )
        SELECT
            e.src_id,
            cs.display AS src_display,
            e.dst_id,
            cd.display AS dst_display,
            MIN(e.depth) AS min_depth
        FROM edges e
        JOIN concepts cs ON cs.id = e.src_id
        JOIN concepts cd ON cd.id = e.dst_id
        GROUP BY e.src_id, cs.display, e.dst_id, cd.display
        ORDER BY min_depth ASC, cd.display ASC, cs.display ASC
        """,
        (
            concept_id,
            concept_id,
            relation,
            concept_id,
            relation,
            max_depth,
            concept_id,
        ),
    ).fetchall()
    return [
        (
            int(row["src_id"]),
            str(row["src_display"]),
            int(row["dst_id"]),
            str(row["dst_display"]),
            int(row["min_depth"]),
        )
        for row in rows
    ]


def find_descendants(
    conn: sqlite3.Connection,
    concept_id: int,
    relation: str = "is_a",
    max_depth: int = 5,
) -> list[tuple[str, int]]:
    """Find reachable descendants via incoming links with cycle prevention.

    Returns a list of (display, min_depth) ordered by depth ascending.
    """
    if max_depth <= 0:
        return []

    rows = conn.execute(
        """
        WITH RECURSIVE descendants(concept_id, depth, path) AS (
            SELECT
                cl.src_id,
                1,
                ',' || ? || ',' || cl.src_id || ','
            FROM concept_links cl
            WHERE cl.dst_id = ?
              AND cl.relation = ?
              AND cl.src_id <> ?

            UNION ALL

            SELECT
                cl.src_id,
                d.depth + 1,
                d.path || cl.src_id || ','
            FROM descendants d
            JOIN concept_links cl
              ON cl.dst_id = d.concept_id
             AND cl.relation = ?
            WHERE d.depth < ?
              AND cl.src_id <> ?
              AND INSTR(d.path, ',' || cl.src_id || ',') = 0
        )
        SELECT c.display, MIN(d.depth) AS min_depth
        FROM descendants d
        JOIN concepts c ON c.id = d.concept_id
        GROUP BY d.concept_id, c.display
        ORDER BY min_depth ASC, c.display ASC
        """,
        (
            concept_id,
            concept_id,
            relation,
            concept_id,
            relation,
            max_depth,
            concept_id,
        ),
    ).fetchall()
    return [(str(row["display"]), int(row["min_depth"])) for row in rows]


def bump_phrase(
    conn: sqlite3.Connection,
    context_key: str,
    next_token: str,
    delta: int = 1,
) -> None:
    """Insert a phrase transition or increment its count by delta."""
    with conn:
        conn.execute(
            """
            INSERT INTO phrase_memory (context_key, next_token, count, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(context_key, next_token) DO UPDATE SET
                count = phrase_memory.count + excluded.count,
                updated_at = datetime('now')
            """,
            (context_key, next_token, delta),
        )


def get_phrase_candidates(
    conn: sqlite3.Connection,
    context_key: str,
) -> list[tuple[str, int, int]]:
    """Return [(next_token, count, inhibited), ...] for a given context_key."""
    rows = conn.execute(
        """
        SELECT next_token, count, inhibited
        FROM phrase_memory
        WHERE context_key = ?
        """,
        (context_key,),
    ).fetchall()
    return [
        (str(row["next_token"]), int(row["count"]), int(row["inhibited"]))
        for row in rows
    ]


def inhibit_phrase(
    conn: sqlite3.Connection,
    context_key: str,
    next_token: str,
) -> None:
    """Increment inhibited count for a (context_key, next_token) pair without deleting it."""
    with conn:
        conn.execute(
            """
            UPDATE phrase_memory
            SET inhibited = inhibited + 1,
                updated_at = datetime('now')
            WHERE context_key = ? AND next_token = ?
            """,
            (context_key, next_token),
        )


def count_phrases(conn: sqlite3.Connection) -> int:
    """Return total number of rows in phrase_memory."""
    row = conn.execute("SELECT COUNT(*) AS cnt FROM phrase_memory").fetchone()
    return int(row["cnt"])


def get_phrase(
    conn: sqlite3.Connection,
    context_key: str,
    next_token: str,
) -> sqlite3.Row | None:
    """Return the phrase_memory row for (context_key, next_token), or None."""
    return conn.execute(
        """
        SELECT * FROM phrase_memory
        WHERE context_key = ? AND next_token = ?
        """,
        (context_key, next_token),
    ).fetchone()


def add_rejected_phrase(conn: sqlite3.Connection, sentence: str) -> None:
    """Record a tokenized sentence in phrase_rejected."""
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO phrase_rejected (sentence) VALUES (?)",
            (sentence,),
        )


def remove_rejected_phrase(conn: sqlite3.Connection, sentence: str) -> None:
    """Remove a tokenized sentence from phrase_rejected if present."""
    with conn:
        conn.execute(
            "DELETE FROM phrase_rejected WHERE sentence = ?",
            (sentence,),
        )


def is_phrase_rejected(conn: sqlite3.Connection, sentence: str) -> bool:
    """Return True if sentence is currently in phrase_rejected."""
    row = conn.execute(
        "SELECT 1 FROM phrase_rejected WHERE sentence = ?",
        (sentence,),
    ).fetchone()
    return row is not None


def get_rejected_phrases(conn: sqlite3.Connection) -> set[str]:
    """Return all rejected tokenized sentences."""
    rows = conn.execute("SELECT sentence FROM phrase_rejected").fetchall()
    return {str(row["sentence"]) for row in rows}


def upsert_rule(
    conn: sqlite3.Connection,
    if_text: str,
    then_text: str,
    because_text: str | None,
    severity: float | None,
    if_key: str,
    then_key: str,
    initial_internalized: float = 0.2,
) -> sqlite3.Row:
    """Insert a new learned rule or preserve existing reason/severity when omitted on re-teach."""
    insert_reason = because_text if because_text else ""
    insert_severity = 1.0 if severity is None else severity
    update_reason = because_text if because_text else None
    with conn:
        conn.execute(
            """
            INSERT INTO learned_rules (
                if_text, then_text, because_text, internalized, severity, if_key, then_key
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(if_key, then_key) DO UPDATE SET
                because_text = COALESCE(?, learned_rules.because_text),
                severity = COALESCE(?, learned_rules.severity)
            """,
            (
                if_text,
                then_text,
                insert_reason,
                initial_internalized,
                insert_severity,
                if_key,
                then_key,
                update_reason,
                severity,
            ),
        )
        row = conn.execute(
            "SELECT * FROM learned_rules WHERE if_key = ? AND then_key = ?",
            (if_key, then_key),
        ).fetchone()
    return row


def get_rule_by_id(conn: sqlite3.Connection, rule_id: int) -> sqlite3.Row | None:
    """Return a learned_rules row by id, or None."""
    return conn.execute(
        "SELECT * FROM learned_rules WHERE id = ?",
        (rule_id,),
    ).fetchone()


def get_rules_by_if_key(conn: sqlite3.Connection, if_key: str) -> list[sqlite3.Row]:
    """Return all learned_rules matching if_key."""
    return conn.execute(
        "SELECT * FROM learned_rules WHERE if_key = ? ORDER BY id ASC",
        (if_key,),
    ).fetchall()


def get_all_rules(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Return all learned_rules ordered by id."""
    return conn.execute(
        "SELECT * FROM learned_rules ORDER BY id ASC"
    ).fetchall()


def update_rule_stats(
    conn: sqlite3.Connection,
    rule_id: int,
    times_kept: int,
    times_broken: int,
    internalized: float,
    break_streak: int,
    keep_run: int,
) -> None:
    """Persist updated rule counters and internalization score."""
    with conn:
        conn.execute(
            """
            UPDATE learned_rules
            SET times_kept = ?,
                times_broken_by_user = ?,
                internalized = ?,
                break_streak = ?,
                keep_run = ?
            WHERE id = ?
            """,
            (times_kept, times_broken, internalized, break_streak, keep_run, rule_id),
        )


def get_vital_state(conn: sqlite3.Connection) -> sqlite3.Row:
    """Return the single vital_state row (id=1)."""
    return conn.execute("SELECT * FROM vital_state WHERE id = 1").fetchone()


def update_vital_state(
    conn: sqlite3.Connection,
    hunger: float,
    energy: float,
    irritation: float,
) -> None:
    """Update hunger, energy, and irritation in vital_state (id=1)."""
    with conn:
        conn.execute(
            """
            UPDATE vital_state
            SET hunger = ?,
                energy = ?,
                irritation = ?,
                updated_at = datetime('now')
            WHERE id = 1
            """,
            (hunger, energy, irritation),
        )


def log_activity(conn: sqlite3.Connection, kind: str, detail: str) -> None:
    """Insert an entry into activity_log."""
    with conn:
        conn.execute(
            "INSERT INTO activity_log (kind, detail) VALUES (?, ?)",
            (kind, detail),
        )


def log_outcome(
    conn: sqlite3.Connection,
    situation: str,
    action: str,
    outcome: str,
    valence: float,
) -> None:
    """Insert an entry into outcome_log."""
    with conn:
        conn.execute(
            """
            INSERT INTO outcome_log (situation, action, outcome, valence)
            VALUES (?, ?, ?, ?)
            """,
            (situation, action, outcome, valence),
        )


def delete_links_from_concept(
    conn: sqlite3.Connection,
    src_id: int,
    relation: str = "is_a",
) -> int:
    """Delete outgoing links from src_id for relation and return deleted row count."""
    with conn:
        cursor = conn.execute(
            "DELETE FROM concept_links WHERE src_id = ? AND relation = ?",
            (src_id, relation),
        )
    return int(cursor.rowcount)


def get_outgoing_link_target_keys(
    conn: sqlite3.Connection,
    src_id: int,
    relation: str = "is_a",
) -> set[str]:
    """Return distinct accent-free target keys (concepts.key) for outgoing links from src_id."""
    rows = conn.execute(
        """
        SELECT DISTINCT c.key
        FROM concept_links cl
        JOIN concepts c ON c.id = cl.dst_id
        WHERE cl.src_id = ? AND cl.relation = ?
        """,
        (src_id, relation),
    ).fetchall()
    return {str(row["key"]) for row in rows}


def delete_link(
    conn: sqlite3.Connection,
    src_id: int,
    dst_id: int,
    relation: str = "is_a",
) -> int:
    """Delete a single directed link (src_id, dst_id, relation) and return deleted row count."""
    with conn:
        cursor = conn.execute(
            "DELETE FROM concept_links WHERE src_id = ? AND dst_id = ? AND relation = ?",
            (src_id, dst_id, relation),
        )
    return int(cursor.rowcount)


def delete_links_to_target_keys(
    conn: sqlite3.Connection,
    src_id: int,
    target_keys: Iterable[str],
    relation: str = "is_a",
) -> int:
    """Delete outgoing links from src_id whose target concept.key is in target_keys."""
    keys = [str(k) for k in target_keys if k]
    if not keys:
        return 0
    placeholders = ", ".join("?" for _ in keys)
    with conn:
        cursor = conn.execute(
            f"""
            DELETE FROM concept_links
            WHERE src_id = ? AND relation = ?
              AND dst_id IN (SELECT id FROM concepts WHERE key IN ({placeholders}))
            """,
            (src_id, relation, *keys),
        )
    return int(cursor.rowcount)


def bump_reply_link(
    conn: sqlite3.Connection,
    input_key: str,
    sentence: str,
    delta: int = 1,
    input_norm: str | None = None,
) -> None:
    """Insert or increment score of a (input_norm, input_key, sentence) reply link."""
    resolved_norm = input_norm if input_norm is not None else input_key
    with conn:
        conn.execute(
            """
            INSERT INTO reply_links (input_norm, input_key, sentence, score, updated_at)
            VALUES (?, ?, ?, ?, datetime('now'))
            ON CONFLICT(input_norm, sentence) DO UPDATE SET
                score = reply_links.score + excluded.score,
                updated_at = datetime('now')
            """,
            (resolved_norm, input_key, sentence, delta),
        )


def get_best_reply_link(conn: sqlite3.Connection, input_key: str) -> str | None:
    """Return highest-scoring non-rejected reply sentence matching input_key, or None."""
    row = conn.execute(
        """
        SELECT rl.sentence
        FROM reply_links rl
        WHERE rl.input_key = ?
          AND NOT EXISTS (
              SELECT 1
              FROM reply_rejected rr
              WHERE rr.input_norm = rl.input_norm
                AND rr.sentence = rl.sentence
          )
        ORDER BY rl.score DESC, rl.sentence ASC
        LIMIT 1
        """,
        (input_key,),
    ).fetchone()
    if row is None:
        return None
    return str(row["sentence"])


def get_best_reply_link_by_norm(conn: sqlite3.Connection, input_norm: str) -> str | None:
    """Return highest-scoring non-rejected reply sentence for exact input_norm, or None."""
    row = conn.execute(
        """
        SELECT rl.sentence
        FROM reply_links rl
        WHERE rl.input_norm = ?
          AND NOT EXISTS (
              SELECT 1
              FROM reply_rejected rr
              WHERE rr.input_norm = rl.input_norm
                AND rr.sentence = rl.sentence
          )
        ORDER BY rl.score DESC, rl.sentence ASC
        LIMIT 1
        """,
        (input_norm,),
    ).fetchone()
    if row is None:
        return None
    return str(row["sentence"])


def get_non_rejected_reply_links_by_key(
    conn: sqlite3.Connection,
    input_key: str,
) -> list[tuple[str, str, int]]:
    """Return [(input_norm, sentence, score), ...] matching input_key and not rejected."""
    rows = conn.execute(
        """
        SELECT rl.input_norm, rl.sentence, rl.score
        FROM reply_links rl
        WHERE rl.input_key = ?
          AND NOT EXISTS (
              SELECT 1
              FROM reply_rejected rr
              WHERE rr.input_norm = rl.input_norm
                AND rr.sentence = rl.sentence
          )
        ORDER BY rl.score DESC, rl.sentence ASC
        """,
        (input_key,),
    ).fetchall()
    return [(str(r["input_norm"]), str(r["sentence"]), int(r["score"])) for r in rows]


def get_reply_link_score(
    conn: sqlite3.Connection,
    input_key: str,
    sentence: str,
    input_norm: str | None = None,
) -> int | None:
    """Return score of (input_norm or input_key, sentence) in reply_links, or None."""
    if input_norm is not None:
        row = conn.execute(
            "SELECT score FROM reply_links WHERE input_norm = ? AND sentence = ?",
            (input_norm, sentence),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT score FROM reply_links WHERE input_key = ? AND sentence = ? ORDER BY score DESC LIMIT 1",
            (input_key, sentence),
        ).fetchone()
    if row is None:
        return None
    return int(row["score"])


def add_reply_rejected(
    conn: sqlite3.Connection,
    input_key: str,
    sentence: str,
    input_norm: str | None = None,
) -> None:
    """Mark sentence as rejected for (input_norm, input_key)."""
    resolved_norm = input_norm if input_norm is not None else input_key
    with conn:
        conn.execute(
            "INSERT OR IGNORE INTO reply_rejected (input_norm, input_key, sentence) VALUES (?, ?, ?)",
            (resolved_norm, input_key, sentence),
        )


def remove_reply_rejected(
    conn: sqlite3.Connection,
    input_key: str,
    sentence: str,
    input_norm: str | None = None,
) -> None:
    """Unmark sentence from reply_rejected for input_norm."""
    resolved_norm = input_norm if input_norm is not None else input_key
    with conn:
        conn.execute(
            "DELETE FROM reply_rejected WHERE input_norm = ? AND sentence = ?",
            (resolved_norm, sentence),
        )


def is_reply_rejected(
    conn: sqlite3.Connection,
    input_key: str,
    sentence: str,
    input_norm: str | None = None,
) -> bool:
    """Return True if sentence is rejected for input_norm (or input_key if input_norm is None)."""
    if input_norm is not None:
        row = conn.execute(
            "SELECT 1 FROM reply_rejected WHERE input_norm = ? AND sentence = ?",
            (input_norm, sentence),
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT 1 FROM reply_rejected WHERE input_key = ? AND sentence = ? LIMIT 1",
            (input_key, sentence),
        ).fetchone()
    return row is not None


def get_reply_rejected(conn: sqlite3.Connection, input_key: str) -> set[str]:
    """Return all sentences rejected matching input_key."""
    rows = conn.execute(
        "SELECT sentence FROM reply_rejected WHERE input_key = ?",
        (input_key,),
    ).fetchall()
    return {str(row["sentence"]) for row in rows}


def get_reply_rejected_by_norm(conn: sqlite3.Connection, input_norm: str) -> set[str]:
    """Return all sentences rejected for exact input_norm."""
    rows = conn.execute(
        "SELECT sentence FROM reply_rejected WHERE input_norm = ?",
        (input_norm,),
    ).fetchall()
    return {str(row["sentence"]) for row in rows}


def get_active_reply_links(conn: sqlite3.Connection) -> list[tuple[str, str, int]]:
    """Return all (input_key, sentence, score) links not rejected for their own input_norm."""
    rows = conn.execute(
        """
        SELECT rl.input_key, rl.sentence, rl.score
        FROM reply_links rl
        WHERE NOT EXISTS (
            SELECT 1
            FROM reply_rejected rr
            WHERE rr.input_norm = rl.input_norm
              AND rr.sentence = rl.sentence
        )
        ORDER BY rl.score DESC, rl.sentence ASC
        """
    ).fetchall()
    return [(str(r["input_key"]), str(r["sentence"]), int(r["score"])) for r in rows]


def get_all_active_reply_links_with_norm(
    conn: sqlite3.Connection,
) -> list[tuple[str, str, str, int]]:
    """Return all (input_norm, input_key, sentence, score) active reply links."""
    rows = conn.execute(
        """
        SELECT rl.input_norm, rl.input_key, rl.sentence, rl.score
        FROM reply_links rl
        WHERE NOT EXISTS (
            SELECT 1
            FROM reply_rejected rr
            WHERE rr.input_norm = rl.input_norm
              AND rr.sentence = rl.sentence
        )
        ORDER BY rl.score DESC, rl.sentence ASC
        """
    ).fetchall()
    return [
        (str(r["input_norm"]), str(r["input_key"]), str(r["sentence"]), int(r["score"]))
        for r in rows
    ]


def get_all_concept_keys(conn: sqlite3.Connection) -> set[str]:
    """Return all normalized accent-free concept keys stored in concepts."""
    rows = conn.execute("SELECT key FROM concepts").fetchall()
    return {str(r["key"]) for r in rows}


def get_all_concept_norm_keys_and_keys(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Return all (norm_key, key) pairs stored in concepts."""
    rows = conn.execute("SELECT norm_key, key FROM concepts").fetchall()
    return [(str(r["norm_key"]), str(r["key"])) for r in rows]


def get_all_learned_sentence_keys(conn: sqlite3.Connection) -> set[str]:
    """Return all input_key and context_key strings from reply_links and phrase_memory."""
    reply_rows = conn.execute("SELECT DISTINCT input_key FROM reply_links").fetchall()
    phrase_rows = conn.execute("SELECT DISTINCT context_key FROM phrase_memory").fetchall()
    keys = {str(r["input_key"]) for r in reply_rows}
    keys.update(str(r["context_key"]) for r in phrase_rows)
    return keys


def get_all_reply_input_pairs(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    """Return distinct (input_norm, input_key) pairs from reply_links."""
    rows = conn.execute("SELECT DISTINCT input_norm, input_key FROM reply_links").fetchall()
    return [(str(r["input_norm"]), str(r["input_key"])) for r in rows]


def get_all_phrase_context_keys(conn: sqlite3.Connection) -> set[str]:
    """Return distinct context_key values from phrase_memory."""
    rows = conn.execute("SELECT DISTINCT context_key FROM phrase_memory").fetchall()
    return {str(r["context_key"]) for r in rows}


def get_all_phrase_next_tokens(conn: sqlite3.Connection) -> set[str]:
    """Return distinct next_token values from phrase_memory (excluding EOS)."""
    rows = conn.execute(
        "SELECT DISTINCT next_token FROM phrase_memory WHERE next_token <> '</s>'"
    ).fetchall()
    return {str(r["next_token"]) for r in rows}


def get_pet_traits(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Return the single innate traits row (id=1), or None if not initialized."""
    return conn.execute("SELECT * FROM pet_traits WHERE id = 1").fetchone()


def init_pet_traits_if_missing(
    conn: sqlite3.Connection,
    memory: float,
    focus: float,
    stubbornness: float,
    sensitivity: float,
) -> sqlite3.Row:
    """Insert innate traits row (id=1) once if missing and return it."""
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO pet_traits (id, memory, focus, stubbornness, sensitivity)
            VALUES (1, ?, ?, ?, ?)
            """,
            (memory, focus, stubbornness, sensitivity),
        )
    return get_pet_traits(conn)


def get_study_energy_row(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Return the single study energy row (id=1), or None if not initialized."""
    return conn.execute("SELECT * FROM pet_study_energy WHERE id = 1").fetchone()


def init_study_energy_if_missing(
    conn: sqlite3.Connection,
    level: float,
    tired: int,
    updated_ts: float,
) -> sqlite3.Row:
    """Insert study energy row (id=1) once if missing and return it."""
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO pet_study_energy (id, level, tired, updated_ts)
            VALUES (1, ?, ?, ?)
            """,
            (level, tired, updated_ts),
        )
    return get_study_energy_row(conn)


def update_study_energy(
    conn: sqlite3.Connection,
    level: float,
    tired: int,
    updated_ts: float,
) -> None:
    """Update study energy level, tired flag, and updated_ts for id=1."""
    with conn:
        conn.execute(
            """
            UPDATE pet_study_energy
            SET level = ?,
                tired = ?,
                updated_ts = ?
            WHERE id = 1
            """,
            (level, tired, updated_ts),
        )


def set_concept_valence(
    conn: sqlite3.Connection,
    concept_id: int,
    valence: float,
) -> None:
    """Set concepts.valence for concept_id."""
    with conn:
        conn.execute(
            """
            UPDATE concepts
            SET valence = ?,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (valence, concept_id),
        )


def get_valenced_concepts(conn: sqlite3.Connection) -> list[tuple[str, str, float]]:
    """Return [(key, display, valence), ...] for concepts with non-zero valence, longest first."""
    rows = conn.execute(
        """
        SELECT key, display, valence
        FROM concepts
        WHERE valence <> 0.0
        ORDER BY LENGTH(display) DESC, key ASC
        """
    ).fetchall()
    return [(str(r["key"]), str(r["display"]), float(r["valence"])) for r in rows]


def get_all_concepts_for_matching(
    conn: sqlite3.Connection,
) -> list[tuple[str, str, str, float]]:
    """Return [(norm_key, key, display, valence), ...] for all concepts, longest first."""
    rows = conn.execute(
        """
        SELECT norm_key, key, display, valence
        FROM concepts
        ORDER BY LENGTH(display) DESC, norm_key ASC
        """
    ).fetchall()
    return [
        (str(r["norm_key"]), str(r["key"]), str(r["display"]), float(r["valence"]))
        for r in rows
    ]


def get_stress_row(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Return the single pet_stress row (id=1), or None if not initialized."""
    return conn.execute("SELECT * FROM pet_stress WHERE id = 1").fetchone()


def init_stress_if_missing(
    conn: sqlite3.Connection,
    level: float,
    updated_ts: float,
) -> sqlite3.Row:
    """Insert pet_stress row (id=1) once if missing and return it."""
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO pet_stress (id, level, updated_ts)
            VALUES (1, ?, ?)
            """,
            (level, updated_ts),
        )
    return get_stress_row(conn)


def update_stress(
    conn: sqlite3.Connection,
    level: float,
    updated_ts: float,
) -> None:
    """Update pet_stress level and updated_ts for id=1."""
    with conn:
        conn.execute(
            """
            UPDATE pet_stress
            SET level = ?,
                updated_ts = ?
            WHERE id = 1
            """,
            (level, updated_ts),
        )


def update_stress_state(
    conn: sqlite3.Connection,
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
) -> None:
    """Persist all pet_stress state fields for id=1."""
    with conn:
        conn.execute(
            """
            UPDATE pet_stress
            SET level = ?,
                updated_ts = ?,
                hurt = ?,
                scar = ?,
                scar_peak = ?,
                soothe_mult = ?,
                soothe_until_ts = ?,
                safe_streak = ?,
                last_care_ts = ?,
                last_scar_day = ?
            WHERE id = 1
            """,
            (
                level,
                updated_ts,
                hurt,
                scar,
                scar_peak,
                soothe_mult,
                soothe_until_ts,
                safe_streak,
                last_care_ts,
                last_scar_day,
            ),
        )


def prune_old_praise_timestamps(conn: sqlite3.Connection, cutoff_ts: float) -> None:
    """Delete praise timestamps strictly at or before cutoff_ts without removing future timestamps."""
    with conn:
        conn.execute("DELETE FROM praise_timestamps WHERE ts <= ?", (cutoff_ts,))


def add_praise_timestamp(conn: sqlite3.Connection, ts: float) -> None:
    """Record a clear praise timestamp in praise_timestamps."""
    with conn:
        conn.execute("INSERT INTO praise_timestamps (ts) VALUES (?)", (ts,))


def count_praise_timestamps_in_window(
    conn: sqlite3.Connection,
    start_exclusive: float,
    end_inclusive: float,
) -> int:
    """Count praise timestamps with start_exclusive < ts <= end_inclusive."""
    row = conn.execute(
        """
        SELECT COUNT(*) AS cnt
        FROM praise_timestamps
        WHERE ts > ? AND ts <= ?
        """,
        (start_exclusive, end_inclusive),
    ).fetchone()
    return int(row["cnt"])


def get_rule_by_keys(
    conn: sqlite3.Connection,
    if_key: str,
    then_key: str,
) -> sqlite3.Row | None:
    """Return learned_rules row matching (if_key, then_key), or None if absent."""
    return conn.execute(
        "SELECT * FROM learned_rules WHERE if_key = ? AND then_key = ?",
        (if_key, then_key),
    ).fetchone()


def get_positive_emotions_row(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Return the single pet_positive_emotions row (id=1), or None if missing."""
    return conn.execute("SELECT * FROM pet_positive_emotions WHERE id = 1").fetchone()


def init_positive_emotions_if_missing(
    conn: sqlite3.Connection,
    updated_ts: float,
) -> sqlite3.Row:
    """Insert pet_positive_emotions row (id=1) once if missing (idempotent) and return it."""
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO pet_positive_emotions (id, updated_ts, last_ask_word_ts)
            VALUES (1, ?, NULL)
            """,
            (updated_ts,),
        )
    return get_positive_emotions_row(conn)


def update_positive_emotions(
    conn: sqlite3.Connection,
    vui: float,
    to_mo: float,
    hanh_dien: float,
    phan_khich: float,
    updated_ts: float,
    last_ask_word_ts: float | None,
) -> None:
    """Persist all pet_positive_emotions fields for id=1."""
    with conn:
        conn.execute(
            """
            UPDATE pet_positive_emotions
            SET vui = ?,
                to_mo = ?,
                hanh_dien = ?,
                phan_khich = ?,
                updated_ts = ?,
                last_ask_word_ts = ?
            WHERE id = 1
            """,
            (vui, to_mo, hanh_dien, phan_khich, updated_ts, last_ask_word_ts),
        )


def insert_diary_event(
    conn: sqlite3.Connection,
    kind: str,
    ts_utc: float,
    local_date: str,
    local_hour: int,
    num_value: float | None = None,
) -> int:
    """Insert one behavioral diary event (without chat text) and return row id."""
    with conn:
        cur = conn.execute(
            """
            INSERT INTO diary_events (kind, ts_utc, local_date, local_hour, num_value)
            VALUES (?, ?, ?, ?, ?)
            """,
            (kind, float(ts_utc), local_date, int(local_hour), num_value),
        )
        return int(cur.lastrowid)


def get_latest_diary_event_ts(conn: sqlite3.Connection) -> float | None:
    """Return latest ts_utc from diary_events, or None when empty."""
    row = conn.execute("SELECT MAX(ts_utc) AS max_ts FROM diary_events").fetchone()
    if row is None or row["max_ts"] is None:
        return None
    return float(row["max_ts"])


def get_latest_diary_summary_ts(conn: sqlite3.Connection) -> float | None:
    """Return latest last_ts_utc from diary_daily_summary, or None when empty."""
    row = conn.execute("SELECT MAX(last_ts_utc) AS max_ts FROM diary_daily_summary").fetchone()
    if row is None or row["max_ts"] is None:
        return None
    return float(row["max_ts"])


def compact_diary_events_before(conn: sqlite3.Connection, cutoff_local_date: str) -> int:
    """Atomically fold diary_events older than cutoff_local_date into diary_daily_summary."""
    with conn:
        conn.execute(
            """
            INSERT INTO diary_daily_summary (local_date, kind, count, last_ts_utc)
            SELECT local_date, kind, COUNT(*), MAX(ts_utc)
            FROM diary_events
            WHERE local_date < ?
            GROUP BY local_date, kind
            ON CONFLICT(local_date, kind) DO UPDATE SET
                count = diary_daily_summary.count + excluded.count,
                last_ts_utc = CASE
                    WHEN diary_daily_summary.last_ts_utc IS NULL THEN excluded.last_ts_utc
                    WHEN excluded.last_ts_utc IS NULL THEN diary_daily_summary.last_ts_utc
                    WHEN excluded.last_ts_utc > diary_daily_summary.last_ts_utc THEN excluded.last_ts_utc
                    ELSE diary_daily_summary.last_ts_utc
                END
            """,
            (cutoff_local_date,),
        )
        cur = conn.execute(
            "DELETE FROM diary_events WHERE local_date < ?",
            (cutoff_local_date,),
        )
        return int(cur.rowcount)


def get_diary_counts_in_range(
    conn: sqlite3.Connection,
    start_date: str,
    end_date: str,
) -> dict[str, int]:
    """Return summed counts per event kind across raw events and daily summaries in range."""
    counts: dict[str, int] = {}
    raw_rows = conn.execute(
        """
        SELECT kind, COUNT(*) AS cnt
        FROM diary_events
        WHERE local_date BETWEEN ? AND ?
        GROUP BY kind
        """,
        (start_date, end_date),
    ).fetchall()
    for row in raw_rows:
        k = str(row["kind"])
        counts[k] = counts.get(k, 0) + int(row["cnt"])

    sum_rows = conn.execute(
        """
        SELECT kind, COALESCE(SUM(count), 0) AS cnt
        FROM diary_daily_summary
        WHERE local_date BETWEEN ? AND ?
        GROUP BY kind
        """,
        (start_date, end_date),
    ).fetchall()
    for row in sum_rows:
        k = str(row["kind"])
        counts[k] = counts.get(k, 0) + int(row["cnt"])
    return counts


def get_diary_active_days_in_range(
    conn: sqlite3.Connection,
    start_date: str,
    end_date: str,
    exclude_kinds: tuple[str, ...] = ("app_open",),
) -> int:
    """Return number of distinct local_date values in range excluding exclude_kinds."""
    if exclude_kinds:
        placeholders = ", ".join("?" for _ in exclude_kinds)
        sql = f"""
            SELECT COUNT(*) AS cnt FROM (
                SELECT local_date FROM diary_events
                WHERE local_date BETWEEN ? AND ? AND kind NOT IN ({placeholders})
                UNION
                SELECT local_date FROM diary_daily_summary
                WHERE local_date BETWEEN ? AND ? AND kind NOT IN ({placeholders})
            )
        """
        params: tuple[object, ...] = (start_date, end_date, *exclude_kinds, start_date, end_date, *exclude_kinds)
    else:
        sql = """
            SELECT COUNT(*) AS cnt FROM (
                SELECT local_date FROM diary_events WHERE local_date BETWEEN ? AND ?
                UNION
                SELECT local_date FROM diary_daily_summary WHERE local_date BETWEEN ? AND ?
            )
        """
        params = (start_date, end_date, start_date, end_date)
    row = conn.execute(sql, params).fetchone()
    return int(row["cnt"]) if row is not None else 0


def get_diary_hours_in_range(
    conn: sqlite3.Connection,
    start_date: str,
    end_date: str,
    exclude_kinds: tuple[str, ...] = ("app_open",),
) -> list[int]:
    """Return raw local_hour values recorded in range excluding exclude_kinds."""
    if exclude_kinds:
        placeholders = ", ".join("?" for _ in exclude_kinds)
        rows = conn.execute(
            f"""
            SELECT local_hour FROM diary_events
            WHERE local_date BETWEEN ? AND ? AND kind NOT IN ({placeholders})
            ORDER BY ts_utc ASC
            """,
            (start_date, end_date, *exclude_kinds),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT local_hour FROM diary_events
            WHERE local_date BETWEEN ? AND ?
            ORDER BY ts_utc ASC
            """,
            (start_date, end_date),
        ).fetchall()
    return [int(row["local_hour"]) for row in rows]


def get_diary_event_count(conn: sqlite3.Connection, kind: str | None = None) -> int:
    """Return total row count in diary_events (optionally filtered by kind)."""
    if kind is None:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM diary_events").fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM diary_events WHERE kind = ?",
            (kind,),
        ).fetchone()
    return int(row["cnt"]) if row is not None else 0


def get_pet_personality(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """Return the single pet_personality row (id=1), or None if missing."""
    return conn.execute("SELECT * FROM pet_personality WHERE id = 1").fetchone()


def init_pet_personality_if_missing(
    conn: sqlite3.Connection,
    warmth: float,
    caution: float,
    caution_peak: float,
    curiosity_habit: float,
    last_synced_date: str,
    updated_ts: float,
) -> sqlite3.Row | None:
    """Insert default pet_personality row (id=1) once if missing and return it."""
    with conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO pet_personality (
                id, warmth, caution, caution_peak, curiosity_habit, last_synced_date, updated_ts
            ) VALUES (1, ?, ?, ?, ?, ?, ?)
            """,
            (
                float(warmth),
                float(caution),
                float(caution_peak),
                float(curiosity_habit),
                str(last_synced_date),
                float(updated_ts),
            ),
        )
    return get_pet_personality(conn)


def update_pet_personality(
    conn: sqlite3.Connection,
    warmth: float,
    caution: float,
    caution_peak: float,
    curiosity_habit: float,
    last_synced_date: str,
    updated_ts: float,
) -> None:
    """Persist all pet_personality fields for id=1."""
    with conn:
        conn.execute(
            """
            UPDATE pet_personality
            SET warmth = ?,
                caution = ?,
                caution_peak = ?,
                curiosity_habit = ?,
                last_synced_date = ?,
                updated_ts = ?
            WHERE id = 1
            """,
            (
                float(warmth),
                float(caution),
                float(caution_peak),
                float(curiosity_habit),
                str(last_synced_date),
                float(updated_ts),
            ),
        )


def get_diary_day_counts_by_date(
    conn: sqlite3.Connection,
    start_date: str,
    end_date: str,
) -> dict[str, dict[str, int]]:
    """Return {local_date: {kind: count}} using max(raw, summary) to avoid double counting."""
    merged: dict[str, dict[str, int]] = {}
    raw_rows = conn.execute(
        """
        SELECT local_date, kind, COUNT(*) AS cnt
        FROM diary_events
        WHERE local_date BETWEEN ? AND ?
        GROUP BY local_date, kind
        """,
        (start_date, end_date),
    ).fetchall()
    for row in raw_rows:
        d = str(row["local_date"])
        k = str(row["kind"])
        cnt = int(row["cnt"])
        bucket = merged.setdefault(d, {})
        bucket[k] = max(bucket.get(k, 0), cnt)

    sum_rows = conn.execute(
        """
        SELECT local_date, kind, COALESCE(SUM(count), 0) AS cnt
        FROM diary_daily_summary
        WHERE local_date BETWEEN ? AND ?
        GROUP BY local_date, kind
        """,
        (start_date, end_date),
    ).fetchall()
    for row in sum_rows:
        d = str(row["local_date"])
        k = str(row["kind"])
        cnt = int(row["cnt"])
        bucket = merged.setdefault(d, {})
        bucket[k] = max(bucket.get(k, 0), cnt)
    return merged
