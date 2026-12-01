ALTER TABLE client_sessions ADD COLUMN public_key TEXT;
CREATE TABLE client_challenges (nonce TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES client_sessions(id), expires_at TEXT NOT NULL);
