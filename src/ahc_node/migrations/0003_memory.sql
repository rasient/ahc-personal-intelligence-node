CREATE TABLE memories (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,   -- stable rowid for the FTS5 external-content table
  id TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  category TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '[]',
  sensitivity INTEGER NOT NULL CHECK (sensitivity BETWEEN 0 AND 3),
  governance_class TEXT NOT NULL
    CHECK (governance_class IN ('CONSTITUTIONAL','HUMAN_REQUIRED','AUTONOMOUS_ALLOWED')),
  confirmation_status TEXT NOT NULL
    CHECK (confirmation_status IN ('HUMAN_CONFIRMED','AI_PROPOSED','AI_MODIFIED')),
  version INTEGER NOT NULL CHECK (version >= 1),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_by TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  deleted_at TEXT
);
CREATE INDEX idx_memories_visible ON memories (deleted_at, sensitivity, seq);
CREATE INDEX idx_memories_category ON memories (category);

CREATE TABLE memory_versions (
  memory_id TEXT NOT NULL REFERENCES memories(id),
  version INTEGER NOT NULL,
  title TEXT NOT NULL,
  content TEXT NOT NULL,
  category TEXT NOT NULL,
  tags TEXT NOT NULL,
  sensitivity INTEGER NOT NULL,
  governance_class TEXT NOT NULL,
  confirmation_status TEXT NOT NULL,
  change_type TEXT NOT NULL CHECK (change_type IN ('CREATE','UPDATE','CONFIRM','DELETE')),
  actor_id TEXT NOT NULL,
  actor_type TEXT NOT NULL,
  session_id TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (memory_id, version)
);

CREATE TRIGGER memories_no_delete BEFORE DELETE ON memories
BEGIN SELECT RAISE(ABORT, 'memories are soft-deleted only'); END;
CREATE TRIGGER memory_versions_no_update BEFORE UPDATE ON memory_versions
BEGIN SELECT RAISE(ABORT, 'memory_versions is append-only'); END;
CREATE TRIGGER memory_versions_no_delete BEFORE DELETE ON memory_versions
BEGIN SELECT RAISE(ABORT, 'memory_versions is append-only'); END;

-- Full-text index (external content). Soft-deleted rows are removed from the index.
CREATE VIRTUAL TABLE memory_fts USING fts5(
  title, content, tags,
  content='memories', content_rowid='seq',
  tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER memories_fts_ai AFTER INSERT ON memories
WHEN new.deleted_at IS NULL
BEGIN
  INSERT INTO memory_fts (rowid, title, content, tags)
  VALUES (new.seq, new.title, new.content, new.tags);
END;

CREATE TRIGGER memories_fts_au AFTER UPDATE ON memories
BEGIN
  INSERT INTO memory_fts (memory_fts, rowid, title, content, tags)
  SELECT 'delete', old.seq, old.title, old.content, old.tags WHERE old.deleted_at IS NULL;
  INSERT INTO memory_fts (rowid, title, content, tags)
  SELECT new.seq, new.title, new.content, new.tags WHERE new.deleted_at IS NULL;
END;
