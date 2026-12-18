-- Migration 012: slow-drifting formed personality state (1 row, no chat text).

CREATE TABLE IF NOT EXISTS pet_personality (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    warmth REAL NOT NULL DEFAULT 65.0 CHECK (warmth BETWEEN 0.0 AND 100.0),
    caution REAL NOT NULL DEFAULT 0.0 CHECK (caution BETWEEN 0.0 AND 100.0),
    caution_peak REAL NOT NULL DEFAULT 0.0 CHECK (caution_peak BETWEEN 0.0 AND 100.0),
    curiosity_habit REAL NOT NULL DEFAULT 50.0 CHECK (curiosity_habit BETWEEN 0.0 AND 100.0),
    last_synced_date TEXT NOT NULL DEFAULT '',
    updated_ts REAL NOT NULL DEFAULT 0.0
);

UPDATE schema_meta SET version = 12;
