CREATE TABLE decisions (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  id TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL,
  rationale TEXT NOT NULL,
  category TEXT NOT NULL,
  sensitivity INTEGER NOT NULL CHECK (sensitivity BETWEEN 0 AND 3),
  decision_class TEXT NOT NULL
    CHECK (decision_class IN ('CONSTITUTIONAL','HUMAN_REQUIRED','AUTONOMOUS_ALLOWED')),
  status TEXT NOT NULL
    CHECK (status IN ('PROPOSED','APPROVED','REJECTED','WITHDRAWN','REVOKED')),
  version INTEGER NOT NULL CHECK (version >= 1),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_by TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  decided_by TEXT,
  decided_at TEXT,
  decision_note TEXT
);
CREATE INDEX idx_decisions_visible ON decisions (sensitivity, status, seq);

CREATE TABLE decision_versions (
  decision_id TEXT NOT NULL REFERENCES decisions(id),
  version INTEGER NOT NULL,
  title TEXT NOT NULL,
  rationale TEXT NOT NULL,
  category TEXT NOT NULL,
  sensitivity INTEGER NOT NULL,
  decision_class TEXT NOT NULL,
  status TEXT NOT NULL,
  change_type TEXT NOT NULL CHECK (change_type IN ('CREATE','UPDATE','TRANSITION')),
  note TEXT,
  actor_id TEXT NOT NULL,
  actor_type TEXT NOT NULL,
  session_id TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (decision_id, version)
);

-- Defence in depth: the service layer validates transitions first; these triggers are the backstop.
CREATE TRIGGER decisions_no_delete BEFORE DELETE ON decisions
BEGIN SELECT RAISE(ABORT, 'decisions are never deleted'); END;

CREATE TRIGGER decisions_closed_immutable BEFORE UPDATE ON decisions
WHEN old.status IN ('REJECTED','WITHDRAWN','REVOKED')
BEGIN SELECT RAISE(ABORT, 'closed decision is immutable'); END;

CREATE TRIGGER decisions_status_guard BEFORE UPDATE OF status ON decisions
WHEN new.status <> old.status AND NOT (
  (old.status = 'PROPOSED' AND new.status IN ('APPROVED','REJECTED','WITHDRAWN')) OR
  (old.status = 'APPROVED' AND new.status = 'REVOKED')
)
BEGIN SELECT RAISE(ABORT, 'invalid decision transition'); END;

CREATE TRIGGER decisions_approved_content_frozen BEFORE UPDATE ON decisions
WHEN old.status = 'APPROVED' AND (
  new.title <> old.title OR new.rationale <> old.rationale OR new.category <> old.category
  OR new.sensitivity <> old.sensitivity OR new.decision_class <> old.decision_class
)
BEGIN SELECT RAISE(ABORT, 'approved decision content is frozen'); END;

CREATE TRIGGER decision_versions_no_update BEFORE UPDATE ON decision_versions
BEGIN SELECT RAISE(ABORT, 'decision_versions is append-only'); END;
CREATE TRIGGER decision_versions_no_delete BEFORE DELETE ON decision_versions
BEGIN SELECT RAISE(ABORT, 'decision_versions is append-only'); END;
