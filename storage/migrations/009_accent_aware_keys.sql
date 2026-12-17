-- Migration 009: accent-aware norm_key on concepts and input_norm on reply_links / reply_rejected.

CREATE TABLE concepts_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL,
    norm_key TEXT UNIQUE NOT NULL,
    display TEXT NOT NULL,
    valence REAL NOT NULL DEFAULT 0.0 CHECK (valence BETWEEN -1.0 AND 1.0),
    times_taught INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT INTO concepts_new (id, key, norm_key, display, valence, times_taught, created_at, updated_at)
SELECT
    id,
    key,
    COALESCE(NULLIF(LOWER(TRIM(display)), ''), key),
    display,
    valence,
    times_taught,
    created_at,
    updated_at
FROM concepts;

DROP TABLE concepts;
ALTER TABLE concepts_new RENAME TO concepts;

CREATE INDEX IF NOT EXISTS idx_concepts_key ON concepts(key);

CREATE TABLE reply_links_new (
    input_norm TEXT NOT NULL,
    input_key TEXT NOT NULL,
    sentence TEXT NOT NULL,
    score INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (input_norm, sentence)
);

INSERT INTO reply_links_new (input_norm, input_key, sentence, score, updated_at)
SELECT input_key, input_key, sentence, score, updated_at
FROM reply_links;

DROP TABLE reply_links;
ALTER TABLE reply_links_new RENAME TO reply_links;

CREATE INDEX IF NOT EXISTS idx_reply_links_input_norm ON reply_links(input_norm);
CREATE INDEX IF NOT EXISTS idx_reply_links_input_key ON reply_links(input_key);

CREATE TABLE reply_rejected_new (
    input_norm TEXT NOT NULL,
    input_key TEXT NOT NULL,
    sentence TEXT NOT NULL,
    PRIMARY KEY (input_norm, sentence)
);

INSERT INTO reply_rejected_new (input_norm, input_key, sentence)
SELECT input_key, input_key, sentence
FROM reply_rejected;

DROP TABLE reply_rejected;
ALTER TABLE reply_rejected_new RENAME TO reply_rejected;

CREATE INDEX IF NOT EXISTS idx_reply_rejected_input_key ON reply_rejected(input_key);

UPDATE schema_meta SET version = 9;
