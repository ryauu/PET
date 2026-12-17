CREATE TABLE IF NOT EXISTS phrase_rejected (
    sentence TEXT PRIMARY KEY
);

UPDATE schema_meta SET version = 3;
