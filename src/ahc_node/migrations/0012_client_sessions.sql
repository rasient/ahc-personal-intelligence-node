CREATE TABLE client_sessions (
 id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, peer TEXT NOT NULL,
 resource TEXT NOT NULL CHECK(resource IN ('memory','task','project','decision')),
 created_at TEXT NOT NULL, expires_at TEXT NOT NULL, revoked_at TEXT
);
