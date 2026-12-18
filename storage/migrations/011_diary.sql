-- Migration 011: behavioral diary events and daily rollup summaries (no chat text).

CREATE TABLE IF NOT EXISTS diary_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    ts_utc REAL NOT NULL,
    local_date TEXT NOT NULL,
    local_hour INTEGER NOT NULL CHECK (local_hour BETWEEN 0 AND 23),
    num_value REAL DEFAULT NULL
);

CREATE INDEX IF NOT EXISTS idx_diary_events_date_kind
    ON diary_events (local_date, kind);

CREATE INDEX IF NOT EXISTS idx_diary_events_ts
    ON diary_events (ts_utc);

CREATE TABLE IF NOT EXISTS diary_daily_summary (
    local_date TEXT NOT NULL,
    kind TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    last_ts_utc REAL DEFAULT NULL,
    PRIMARY KEY (local_date, kind)
);

UPDATE schema_meta SET version = 11;
