-- A restore takes one place in each feed in the same commit order as a new event. Keep the events' own seqs:
-- comments, inbox reads, receipts and clients refer to those. Events in the same restore keep their old order.
ALTER TABLE artifacts ADD COLUMN comments_returned bigint NOT NULL DEFAULT 0;
ALTER TABLE artifacts ADD COLUMN decisions_returned bigint NOT NULL DEFAULT 0;

CREATE VIEW feed_entries AS
SELECT 'comments' AS feed, c.seq, t.artifact_id, a.namespace, a.origin, a.deleted_at, a.comments_returned AS returned
FROM changes c JOIN threads t ON t.id = c.thread_id JOIN artifacts a ON a.id = t.artifact_id
UNION ALL
SELECT 'decisions', e.seq, d.artifact_id, a.namespace, a.origin, a.deleted_at, a.decisions_returned
FROM decision_events e JOIN decisions d ON d.id = e.decision_id JOIN artifacts a ON a.id = d.artifact_id;

-- On upgrade keep the former raw seq cursors usable. Reserve a separate, JSON-safe integer range for new ones
-- on an existing installation. Decide from the installation alone, even when there were no events. Every migration
-- in one run gets the same applied_at (transaction start).
CREATE TABLE feed_start (base bigint NOT NULL);
INSERT INTO feed_start
SELECT CASE WHEN min(applied_at) < now() THEN 281474976710656 ELSE 0 END FROM schema_migrations;

-- Immutable continuations. Two clients, even on one token, can pass the same event with different gaps.
-- Only the skipped seqs need remembering, as runs of integers. No feedback, authors or titles are copied.
CREATE TABLE feed_positions (
  stream bytea NOT NULL,
  position bigint NOT NULL,
  high bigint NOT NULL,
  missed int8multirange NOT NULL,
  PRIMARY KEY (stream, position)
);
CREATE INDEX feed_positions_by_high ON feed_positions (stream, high);
