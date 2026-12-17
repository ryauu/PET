-- Slice 3b.2: persistent pet stress (0..100), separate from vital_state.irritation.

CREATE TABLE IF NOT EXISTS pet_stress (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    level REAL NOT NULL DEFAULT 0.0 CHECK (level BETWEEN 0.0 AND 100.0),
    updated_ts REAL NOT NULL
);

UPDATE schema_meta SET version = 7;
