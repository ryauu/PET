-- Migration 010: event-driven positive emotions (vui, to_mo, hanh_dien, phan_khich).

CREATE TABLE IF NOT EXISTS pet_positive_emotions (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    vui REAL NOT NULL DEFAULT 0.0 CHECK (vui BETWEEN 0.0 AND 100.0),
    to_mo REAL NOT NULL DEFAULT 0.0 CHECK (to_mo BETWEEN 0.0 AND 100.0),
    hanh_dien REAL NOT NULL DEFAULT 0.0 CHECK (hanh_dien BETWEEN 0.0 AND 100.0),
    phan_khich REAL NOT NULL DEFAULT 0.0 CHECK (phan_khich BETWEEN 0.0 AND 100.0),
    updated_ts REAL NOT NULL DEFAULT 0.0,
    last_ask_word_ts REAL DEFAULT NULL
);

UPDATE schema_meta SET version = 10;
