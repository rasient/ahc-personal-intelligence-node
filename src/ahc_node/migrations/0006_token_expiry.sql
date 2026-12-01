ALTER TABLE tokens ADD COLUMN expires_at TEXT;
UPDATE tokens SET revoked_at = COALESCE(revoked_at, strftime('%Y-%m-%dT%H:%M:%fZ','now'));
