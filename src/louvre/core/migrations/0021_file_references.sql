-- Look up the paths that still name one batch of hashes without scanning every file for every batch.
CREATE INDEX files_by_blob ON files (sha256, artifact_id);
