CREATE TABLE device_identity (id TEXT PRIMARY KEY, exchange_key BLOB NOT NULL, sign_key BLOB NOT NULL);
CREATE TABLE device_peers (id TEXT PRIMARY KEY, card TEXT NOT NULL, revoked INTEGER NOT NULL);
CREATE TABLE device_inbox (message TEXT PRIMARY KEY, sender TEXT NOT NULL REFERENCES device_peers(id), source_id TEXT NOT NULL, version INTEGER NOT NULL, payload TEXT NOT NULL, local_id TEXT, discarded INTEGER NOT NULL, UNIQUE(sender,source_id,version));
