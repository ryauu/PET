-- Slice 3b.2.2: hurt, scar, soothe effect, care streak, and praise timestamps (numbers/timestamps only).

ALTER TABLE pet_stress ADD COLUMN hurt REAL NOT NULL DEFAULT 0.0;
ALTER TABLE pet_stress ADD COLUMN scar REAL NOT NULL DEFAULT 0.0;
ALTER TABLE pet_stress ADD COLUMN scar_peak REAL NOT NULL DEFAULT 0.0;
ALTER TABLE pet_stress ADD COLUMN soothe_mult REAL NOT NULL DEFAULT 1.0;
ALTER TABLE pet_stress ADD COLUMN soothe_until_ts REAL NOT NULL DEFAULT 0.0;
ALTER TABLE pet_stress ADD COLUMN safe_streak INTEGER NOT NULL DEFAULT 0;
ALTER TABLE pet_stress ADD COLUMN last_care_ts REAL NOT NULL DEFAULT 0.0;
ALTER TABLE pet_stress ADD COLUMN last_scar_day TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS praise_timestamps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_praise_timestamps_ts ON praise_timestamps(ts);

UPDATE schema_meta SET version = 8;
