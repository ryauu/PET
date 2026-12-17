CREATE TABLE IF NOT EXISTS schema_meta (
    version INTEGER NOT NULL
);

INSERT INTO schema_meta (version)
SELECT 1
WHERE NOT EXISTS (SELECT 1 FROM schema_meta);

-- a. vital_state: single row representing core physiological/affective state
CREATE TABLE IF NOT EXISTS vital_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    hunger REAL NOT NULL DEFAULT 0.2 CHECK (hunger BETWEEN 0.0 AND 1.0),
    energy REAL NOT NULL DEFAULT 0.8 CHECK (energy BETWEEN 0.0 AND 1.0),
    comfort REAL NOT NULL DEFAULT 0.7 CHECK (comfort BETWEEN 0.0 AND 1.0),
    irritation REAL NOT NULL DEFAULT 0.0 CHECK (irritation BETWEEN 0.0 AND 1.0),
    is_sleeping INTEGER NOT NULL DEFAULT 0 CHECK (is_sleeping IN (0, 1)),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

INSERT OR IGNORE INTO vital_state (id) VALUES (1);

-- b. concepts: normalized key + user-facing display text
CREATE TABLE IF NOT EXISTS concepts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    display TEXT NOT NULL,
    valence REAL NOT NULL DEFAULT 0.0 CHECK (valence BETWEEN -1.0 AND 1.0),
    times_taught INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- c. concept_links: directed semantic links between concepts
CREATE TABLE IF NOT EXISTS concept_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    src_id INTEGER NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    dst_id INTEGER NOT NULL REFERENCES concepts(id) ON DELETE CASCADE,
    relation TEXT NOT NULL CHECK (relation IN ('is_a', 'causes', 'opposite_of', 'part_of')),
    confidence REAL NOT NULL DEFAULT 0.5 CHECK (confidence BETWEEN 0.0 AND 1.0),
    times_taught INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (src_id, dst_id, relation),
    CHECK (src_id <> dst_id)
);

-- d. learned_rules: conditional norms/rules learned over time
CREATE TABLE IF NOT EXISTS learned_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    if_text TEXT NOT NULL,
    then_text TEXT NOT NULL,
    because_text TEXT NOT NULL DEFAULT '',
    times_kept INTEGER NOT NULL DEFAULT 0,
    times_broken_by_user INTEGER NOT NULL DEFAULT 0,
    internalized REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- e. phrase_memory: contextual next-token statistics
CREATE TABLE IF NOT EXISTS phrase_memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    context_key TEXT NOT NULL,
    next_token TEXT NOT NULL,
    count INTEGER NOT NULL DEFAULT 1,
    inhibited INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- f. outcome_log: situation-action-outcome records
CREATE TABLE IF NOT EXISTS outcome_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    situation TEXT NOT NULL,
    action TEXT NOT NULL,
    outcome TEXT NOT NULL,
    valence REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- g. memories: episodic/textual memories with accent-stripped search text
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    content TEXT NOT NULL,
    search_text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- h. activity_log: general event/activity log
CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Full-text search index over memories.search_text
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    search_text,
    content='memories',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, search_text) VALUES (new.id, new.search_text);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, search_text) VALUES ('delete', old.id, old.search_text);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, search_text) VALUES ('delete', old.id, old.search_text);
    INSERT INTO memories_fts(rowid, search_text) VALUES (new.id, new.search_text);
END;

-- Indexes
CREATE INDEX IF NOT EXISTS idx_concept_links_src_id ON concept_links(src_id);
CREATE INDEX IF NOT EXISTS idx_concept_links_dst_id ON concept_links(dst_id);
CREATE INDEX IF NOT EXISTS idx_phrase_memory_context_key ON phrase_memory(context_key);
