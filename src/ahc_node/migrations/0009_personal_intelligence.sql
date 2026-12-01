-- 0.4.0 Personal Intelligence Integration. Additive only: no existing table is altered or dropped.
CREATE TABLE projects (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  id TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK (status IN ('ACTIVE','ON_HOLD','DONE','ARCHIVED')),
  sensitivity INTEGER NOT NULL CHECK (sensitivity BETWEEN 0 AND 3),
  due_at TEXT,
  version INTEGER NOT NULL CHECK (version >= 1),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL,
  updated_by TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE tasks (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  id TEXT NOT NULL UNIQUE,
  project_id TEXT REFERENCES projects(id),
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK (status IN ('TODO','IN_PROGRESS','BLOCKED','DONE','CANCELLED')),
  priority INTEGER NOT NULL CHECK (priority BETWEEN 1 AND 4),
  due_at TEXT,
  sensitivity INTEGER NOT NULL CHECK (sensitivity BETWEEN 0 AND 3),
  confirmation_status TEXT NOT NULL CHECK (confirmation_status IN ('HUMAN_CONFIRMED','AI_PROPOSED')),
  origin TEXT NOT NULL CHECK (origin IN ('HUMAN','AI_SUGGESTED')),
  ai_source TEXT,
  version INTEGER NOT NULL CHECK (version >= 1),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL,
  updated_by TEXT NOT NULL, updated_at TEXT NOT NULL,
  completed_at TEXT
);
CREATE INDEX idx_tasks_status ON tasks (status, sensitivity, seq);
CREATE INDEX idx_tasks_project ON tasks (project_id);
CREATE TABLE task_deps (
  task_id TEXT NOT NULL REFERENCES tasks(id),
  depends_on TEXT NOT NULL REFERENCES tasks(id),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY (task_id, depends_on),
  CHECK (task_id <> depends_on)
);
-- Append-only execution history (who did what, from which session).
CREATE TABLE task_events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL REFERENCES tasks(id),
  version INTEGER NOT NULL,
  event TEXT NOT NULL CHECK (event IN ('CREATE','UPDATE','STATUS','CONFIRM','REJECT','DEPENDENCY')),
  from_status TEXT, to_status TEXT, note TEXT,
  snapshot TEXT NOT NULL,
  actor_id TEXT NOT NULL, actor_type TEXT NOT NULL, session_id TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_task_events_task ON task_events (task_id, seq);
CREATE TRIGGER task_events_no_update BEFORE UPDATE ON task_events BEGIN SELECT RAISE(ABORT,'task_events is append-only'); END;
CREATE TRIGGER task_events_no_delete BEFORE DELETE ON task_events BEGIN SELECT RAISE(ABORT,'task_events is append-only'); END;
CREATE TRIGGER tasks_no_delete BEFORE DELETE ON tasks BEGIN SELECT RAISE(ABORT,'tasks are cancelled, never deleted'); END;

-- Generic typed links between records. Endpoints are plain ids (no FK) so purging a memory never
-- breaks a link; readers resolve visibility per endpoint.
CREATE TABLE links (
  id TEXT PRIMARY KEY,
  src_kind TEXT NOT NULL CHECK (src_kind IN ('memory','task','decision','project','conversation')),
  src_id TEXT NOT NULL,
  dst_kind TEXT NOT NULL CHECK (dst_kind IN ('memory','task','decision','project','conversation')),
  dst_id TEXT NOT NULL,
  relation TEXT NOT NULL CHECK (relation IN ('source','evidence','relates','derived_from','contradicts','supersedes')),
  note TEXT,
  created_by TEXT NOT NULL, created_by_type TEXT NOT NULL, created_at TEXT NOT NULL,
  revoked_at TEXT, revoked_by TEXT,
  UNIQUE (src_kind, src_id, dst_kind, dst_id, relation)
);
CREATE INDEX idx_links_src ON links (src_kind, src_id);
CREATE INDEX idx_links_dst ON links (dst_kind, dst_id);

-- Decision intelligence
CREATE TABLE decision_options (
  id TEXT PRIMARY KEY,
  decision_id TEXT NOT NULL REFERENCES decisions(id),
  title TEXT NOT NULL, pros TEXT NOT NULL DEFAULT '', cons TEXT NOT NULL DEFAULT '',
  created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX idx_decision_options ON decision_options (decision_id);
CREATE TABLE decision_reviews (
  id TEXT PRIMARY KEY,
  decision_id TEXT NOT NULL REFERENCES decisions(id),
  kind TEXT NOT NULL CHECK (kind IN ('HUMAN','AI','RETROSPECTIVE')),
  reviewer TEXT NOT NULL,                       -- actor id, or provider:model for AI
  role TEXT,                                    -- solver | reviewer | synthesizer | NULL
  verdict TEXT NOT NULL CHECK (verdict IN ('AGREE','CONCERNS','DISAGREE','UNSPECIFIED')),
  content TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('AI_PROPOSED','HUMAN_ACKNOWLEDGED','HUMAN_AUTHORED')),
  run_id TEXT,
  created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX idx_decision_reviews ON decision_reviews (decision_id, created_at);
CREATE TRIGGER decision_reviews_no_delete BEFORE DELETE ON decision_reviews BEGIN SELECT RAISE(ABORT,'reviews are append-only'); END;
CREATE TABLE decision_followups (
  decision_id TEXT PRIMARY KEY REFERENCES decisions(id),
  review_due_at TEXT NOT NULL, set_by TEXT NOT NULL, set_at TEXT NOT NULL
);

-- Multi-AI runs: every delegated run, local-only, with every role's answer kept separately.
CREATE TABLE ai_runs (
  id TEXT PRIMARY KEY,
  target_kind TEXT NOT NULL CHECK (target_kind IN ('decision','task','memory','free')),
  target_id TEXT,
  purpose TEXT NOT NULL CHECK (purpose IN ('decision_review','task_suggestion','free')),
  roles TEXT NOT NULL,                          -- JSON {role:{provider,model}}
  results TEXT NOT NULL,                        -- JSON list of per-role results (kept verbatim)
  divergence INTEGER NOT NULL CHECK (divergence IN (0,1)),
  status TEXT NOT NULL CHECK (status IN ('AI_PROPOSED')),
  external_calls INTEGER NOT NULL CHECK (external_calls = 0),
  created_by TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TRIGGER ai_runs_no_update BEFORE UPDATE ON ai_runs BEGIN SELECT RAISE(ABORT,'ai_runs is append-only'); END;
CREATE TRIGGER ai_runs_no_delete BEFORE DELETE ON ai_runs BEGIN SELECT RAISE(ABORT,'ai_runs is append-only'); END;

-- Existing owner (if any) receives the new permissions; fresh nodes get them from bootstrap.
INSERT OR IGNORE INTO grants (actor_id, resource, action, max_sensitivity, granted_by, granted_at)
SELECT 'owner', 'task', a, 3, 'system', strftime('%Y-%m-%dT%H:%M:%fZ','now')
FROM (SELECT 'read' AS a UNION ALL SELECT 'write' UNION ALL SELECT 'confirm')
WHERE EXISTS (SELECT 1 FROM actors WHERE id = 'owner');
