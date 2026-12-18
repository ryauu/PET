"""SQLite connection management, backup, and schema migration for my_pet."""

from __future__ import annotations

import datetime
import json
import random
import re
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_DIR / "config.json"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
BACKUPS_DIR = Path(__file__).resolve().parent / "backups"

_MIGRATION_FILE_RE = re.compile(r"^(\d{3})_.*\.sql$")


def load_config(config_path: Path | str | None = None) -> dict:
    """Load configuration dictionary from config.json."""
    cfg_file = Path(config_path) if config_path is not None else CONFIG_PATH
    with cfg_file.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_debug_flag(config_path: Path | str | None = None) -> bool:
    """Return the debug flag from config.json (defaults to True)."""
    config = load_config(config_path)
    return bool(config.get("debug", True))


def get_db_path(config_path: Path | str | None = None) -> Path:
    """Resolve the database path from config.json relative to the my_pet directory."""
    config = load_config(config_path)

    raw_path = config.get("db_path", "storage/mind.db")
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = PROJECT_DIR / db_path
    return db_path.resolve()


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a single-threaded SQLite connection with required PRAGMAs enabled."""
    if db_path is None:
        target = str(get_db_path())
    else:
        target_str = str(db_path)
        if target_str == ":memory:":
            target = target_str
        else:
            path_obj = Path(target_str)
            if not path_obj.is_absolute():
                path_obj = PROJECT_DIR / path_obj
            target = str(path_obj.resolve())

    if target != ":memory:":
        Path(target).parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(target)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA cache_size=-4000;")
    return conn


def _get_conn_db_file(conn: sqlite3.Connection) -> Path | None:
    """Return the main database file Path for a connection, or None if in-memory."""
    for row in conn.execute("PRAGMA database_list;").fetchall():
        if row["name"] == "main":
            file_path = row["file"]
            if file_path:
                return Path(file_path)
            return None
    return None


def get_schema_version(conn: sqlite3.Connection) -> int | None:
    """Return the current schema version from schema_meta, or None if uninitialized."""
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_meta'"
    ).fetchone()
    if row is None:
        return None

    version_row = conn.execute(
        "SELECT version FROM schema_meta ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    if version_row is None:
        return None
    return int(version_row["version"])


def backup_db(conn: sqlite3.Connection, dest_dir: Path | str | None = None) -> Path:
    """Create a consistent SQLite backup using Connection.backup() and return its Path."""
    target_dir = Path(dest_dir) if dest_dir is not None else BACKUPS_DIR
    if not target_dir.is_absolute():
        target_dir = PROJECT_DIR / target_dir
    target_dir.mkdir(parents=True, exist_ok=True)

    version = get_schema_version(conn)
    version_tag = f"v{version if version is not None else 0}"
    timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")

    src_file = _get_conn_db_file(conn)
    base_name = src_file.name if src_file is not None else "mind.db"

    candidate = target_dir / f"{base_name}.bak-{version_tag}-{timestamp}"
    suffix = 1
    while candidate.exists():
        candidate = target_dir / f"{base_name}.bak-{version_tag}-{timestamp}-{suffix}"
        suffix += 1

    dst_conn = sqlite3.connect(str(candidate))
    try:
        conn.backup(dst_conn)
    finally:
        dst_conn.close()

    return candidate


def _list_migrations() -> list[tuple[int, Path]]:
    """Return sorted (version_number, sql_path) pairs from storage/migrations."""
    if not MIGRATIONS_DIR.exists():
        return []

    migrations: list[tuple[int, Path]] = []
    for path in MIGRATIONS_DIR.iterdir():
        if not path.is_file():
            continue
        match = _MIGRATION_FILE_RE.match(path.name)
        if match:
            migrations.append((int(match.group(1)), path))
    migrations.sort(key=lambda item: item[0])
    return migrations


def get_latest_schema_version() -> int:
    """Return the highest migration version available (or 1 if none exist)."""
    migrations = _list_migrations()
    if not migrations:
        return 1
    return migrations[-1][0]


def _has_sql_content(chunk: str) -> bool:
    for line in chunk.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("--"):
            return True
    return False


def _split_sql_statements(sql_text: str) -> list[str]:
    """Split SQL script into individual statements for atomic execution."""
    statements: list[str] = []
    buf = ""
    for line in sql_text.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            if _has_sql_content(buf):
                statements.append(buf.strip())
            buf = ""
    if _has_sql_content(buf):
        statements.append(buf.strip())
    return statements


def apply_migration_sql(conn: sqlite3.Connection, sql_text: str) -> None:
    """Execute migration SQL atomically with FK check and rollback on error."""
    statements = _split_sql_statements(sql_text)
    if not statements:
        return

    prev_isolation = conn.isolation_level
    prev_fk = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])
    if conn.in_transaction:
        conn.commit()
    try:
        conn.isolation_level = None
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        try:
            for stmt in statements:
                conn.execute(stmt)
            fk_issues = conn.execute("PRAGMA foreign_key_check").fetchall()
            if fk_issues:
                raise sqlite3.IntegrityError(
                    f"Foreign key check failed during migration: {len(fk_issues)} violation(s)"
                )
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        else:
            if conn.in_transaction:
                conn.execute("COMMIT")
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.execute(f"PRAGMA foreign_keys = {1 if prev_fk else 0}")
        conn.isolation_level = prev_isolation


def _backfill_concepts_norm_key(conn: sqlite3.Connection) -> None:
    """Ensure concepts.norm_key uses full Unicode NFC normalization (e.g. Đ -> đ)."""
    from core import text_norm

    rows = conn.execute("SELECT id, key, norm_key, display FROM concepts").fetchall()
    updates: list[tuple[str, int]] = []
    for row in rows:
        expected = text_norm.normalize_text(row["display"]) or text_norm.normalize_text(row["key"])
        if expected and row["norm_key"] != expected:
            updates.append((expected, int(row["id"])))
    if updates:
        with conn:
            conn.executemany("UPDATE concepts SET norm_key = ? WHERE id = ?", updates)


def init_schema(
    conn: sqlite3.Connection,
    backup_dir: Path | str | None = None,
    wall_clock: Callable[[], float] | None = None,
    rng: random.Random | None = None,
    local_tz: datetime.tzinfo | None = None,
) -> int:
    """Initialize schema, run pending migrations (backing up existing DBs first), and return version."""
    version = get_schema_version(conn)
    is_new_db = version is None

    if is_new_db:
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        conn.executescript(schema_sql)
        version = get_schema_version(conn)
        if version is None:
            with conn:
                conn.execute("INSERT INTO schema_meta (version) VALUES (1)")
            version = 1

    pending = [
        (mig_ver, mig_path)
        for mig_ver, mig_path in _list_migrations()
        if mig_ver > version
    ]

    if pending and not is_new_db and version >= 1 and _get_conn_db_file(conn) is not None:
        backup_db(conn, dest_dir=backup_dir)

    for mig_ver, mig_path in pending:
        mig_sql = mig_path.read_text(encoding="utf-8")
        apply_migration_sql(conn, mig_sql)
        if mig_ver == 9:
            _backfill_concepts_norm_key(conn)
        current = get_schema_version(conn)
        if current is None or current < mig_ver:
            with conn:
                conn.execute("UPDATE schema_meta SET version = ?", (mig_ver,))

    with conn:
        conn.execute("INSERT OR IGNORE INTO vital_state (id) VALUES (1)")

    final_version = get_schema_version(conn)
    resolved_version = final_version if final_version is not None else 1
    if resolved_version >= 6:
        from mind import vitality

        now_ts = time.time() if wall_clock is None else float(wall_clock())
        vitality.ensure_initialized(conn, now_ts=now_ts, rng=rng)
        if resolved_version >= 7:
            vitality.ensure_stress_initialized(conn, now_ts=now_ts)
        if resolved_version >= 10:
            vitality.ensure_positive_initialized(conn, now_ts=now_ts)
        if resolved_version >= 12:
            from mind import personality

            personality.ensure_personality_initialized(conn, now_ts=now_ts, local_tz=local_tz)

    return resolved_version
