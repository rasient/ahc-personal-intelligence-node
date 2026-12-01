CREATE TABLE ai_attempts (id TEXT PRIMARY KEY, purpose TEXT NOT NULL, actor_id TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX idx_ai_attempts_created ON ai_attempts(created_at);
CREATE TRIGGER ai_attempts_no_update BEFORE UPDATE ON ai_attempts BEGIN SELECT RAISE(ABORT,'attempts append-only'); END;
CREATE TRIGGER ai_attempts_no_delete BEFORE DELETE ON ai_attempts BEGIN SELECT RAISE(ABORT,'attempts append-only'); END;
