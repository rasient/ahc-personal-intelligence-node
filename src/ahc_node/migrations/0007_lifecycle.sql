CREATE TABLE memory_tombstones (memory_id TEXT PRIMARY KEY, purged_at TEXT NOT NULL, purged_by TEXT NOT NULL);
DROP TRIGGER memories_no_delete;
DROP TRIGGER memory_versions_no_delete;
CREATE TRIGGER memories_no_delete BEFORE DELETE ON memories WHEN NOT EXISTS (SELECT 1 FROM memory_tombstones WHERE memory_id=OLD.id) OR OLD.deleted_at IS NULL BEGIN SELECT RAISE(ABORT,'purge authorization required'); END;
CREATE TRIGGER memory_versions_no_delete BEFORE DELETE ON memory_versions WHEN NOT EXISTS (SELECT 1 FROM memory_tombstones WHERE memory_id=OLD.memory_id) BEGIN SELECT RAISE(ABORT,'purge authorization required'); END;
CREATE TABLE imported_memories (memory_id TEXT PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE, imported_at TEXT NOT NULL);
