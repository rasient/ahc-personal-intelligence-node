ALTER TABLE links ADD COLUMN version INTEGER NOT NULL DEFAULT 1 CHECK(version>=1);
ALTER TABLE bundle_versions ADD COLUMN digest TEXT;
CREATE TABLE bundle_undo_baseline (message TEXT NOT NULL REFERENCES device_inbox(message), kind TEXT NOT NULL, local_id TEXT NOT NULL, version INTEGER NOT NULL, PRIMARY KEY(message,kind,local_id));
