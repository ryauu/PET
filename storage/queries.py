"""All Slice 1 SQL queries for concepts and semantic links."""

from __future__ import annotations

import sqlite3

ALLOWED_RELATIONS = ("is_a", "causes", "opposite_of", "part_of")


def upsert_concept(conn: sqlite3.Connection, key: str, display: str) -> int:
    """Insert a concept or increment times_taught if key already exists.

    Keeps the existing display unless it is empty/whitespace.
    """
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


def get_concept_id(conn: sqlite3.Connection, key: str) -> int | None:
    """Return concept id for normalized key, or None if not found."""
    row = conn.execute(
        "SELECT id FROM concepts WHERE key = ?",
        (key,),
    ).fetchone()
    if row is None:
        return None
    return int(row["id"])


def get_concept_by_key(conn: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    """Return full concept row for key, or None if not found."""
    return conn.execute(
        "SELECT * FROM concepts WHERE key = ?",
        (key,),
    ).fetchone()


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
