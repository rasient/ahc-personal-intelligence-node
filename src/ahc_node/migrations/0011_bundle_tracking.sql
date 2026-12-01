CREATE TABLE bundle_versions (
 sender TEXT NOT NULL REFERENCES device_peers(id), kind TEXT NOT NULL, source_id TEXT NOT NULL,
 version INTEGER NOT NULL, PRIMARY KEY(sender,kind,source_id)
);
CREATE TABLE bundle_copies (
 message TEXT NOT NULL REFERENCES device_inbox(message), kind TEXT NOT NULL, source_id TEXT NOT NULL,
 local_id TEXT NOT NULL, PRIMARY KEY(message,kind,source_id)
);
