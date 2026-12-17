ALTER TABLE learned_rules ADD COLUMN severity REAL NOT NULL DEFAULT 1.0;
ALTER TABLE learned_rules ADD COLUMN break_streak INTEGER NOT NULL DEFAULT 0;
ALTER TABLE learned_rules ADD COLUMN keep_run INTEGER NOT NULL DEFAULT 0;
ALTER TABLE learned_rules ADD COLUMN if_key TEXT;
ALTER TABLE learned_rules ADD COLUMN then_key TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS ux_learned_rules_if_then
    ON learned_rules(if_key, then_key);

CREATE INDEX IF NOT EXISTS idx_learned_rules_if_key
    ON learned_rules(if_key);

UPDATE schema_meta SET version = 4;
