CREATE UNIQUE INDEX IF NOT EXISTS ux_phrase_memory_ctx_tok
    ON phrase_memory(context_key, next_token);

UPDATE schema_meta SET version = 2;
