CREATE TABLE IF NOT EXISTS reply_links (
    input_key TEXT NOT NULL,
    sentence TEXT NOT NULL,
    score INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (input_key, sentence)
);

CREATE INDEX IF NOT EXISTS idx_reply_links_input_key
    ON reply_links(input_key);

CREATE TABLE IF NOT EXISTS reply_rejected (
    input_key TEXT NOT NULL,
    sentence TEXT NOT NULL,
    PRIMARY KEY (input_key, sentence)
);

UPDATE schema_meta SET version = 5;
