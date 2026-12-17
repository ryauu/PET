-- Slice 3b.1: innate traits (write-once) and study energy with fatigue hysteresis.

CREATE TABLE IF NOT EXISTS pet_traits (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    memory REAL NOT NULL CHECK (memory BETWEEN 0.0 AND 100.0),
    focus REAL NOT NULL CHECK (focus BETWEEN 0.0 AND 100.0),
    stubbornness REAL NOT NULL CHECK (stubbornness BETWEEN 0.0 AND 100.0),
    sensitivity REAL NOT NULL CHECK (sensitivity BETWEEN 0.0 AND 100.0),
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS pet_study_energy (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    level REAL NOT NULL DEFAULT 100.0 CHECK (level BETWEEN 0.0 AND 100.0),
    tired INTEGER NOT NULL DEFAULT 0 CHECK (tired IN (0, 1)),
    updated_ts REAL NOT NULL
);

UPDATE schema_meta SET version = 6;
