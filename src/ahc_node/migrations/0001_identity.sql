-- Identity, tokens, grants. Default deny: an actor without a grants row can do nothing.
CREATE TABLE actors (
  id TEXT PRIMARY KEY,
  actor_type TEXT NOT NULL CHECK (actor_type IN ('HUMAN','AI','SYSTEM')),
  name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','DISABLED')),
  created_at TEXT NOT NULL,
  created_by TEXT
);

CREATE TABLE tokens (
  token_hash TEXT PRIMARY KEY,           -- SHA-256 of the bearer token; plaintext is never stored
  actor_id TEXT NOT NULL REFERENCES actors(id),
  created_at TEXT NOT NULL,
  revoked_at TEXT
);
CREATE INDEX idx_tokens_actor ON tokens(actor_id);

CREATE TABLE grants (
  actor_id TEXT NOT NULL REFERENCES actors(id),
  resource TEXT NOT NULL,
  action TEXT NOT NULL,
  max_sensitivity INTEGER NOT NULL DEFAULT 0 CHECK (max_sensitivity BETWEEN 0 AND 3),
  granted_by TEXT NOT NULL,
  granted_at TEXT NOT NULL,
  PRIMARY KEY (actor_id, resource, action)
);

-- Internal actor for CLI / system events. Disabled, has no tokens, cannot authenticate.
INSERT INTO actors (id, actor_type, name, status, created_at, created_by)
VALUES ('system', 'SYSTEM', 'system', 'DISABLED', '1970-01-01T00:00:00.000000Z', NULL);
