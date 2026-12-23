-- What a person changed on an artifact's page, sent to its agent as one patch: the comment that says it in words
-- carries it, and it goes with that comment (louvre.core.patches, REQUIREMENTS U22). Its version is its thread's. The
-- ops are as louvre.core.edits reads them, so a new kind of op is no migration. Never edit a migration that has
-- shipped. A send_key names the person, the artifact, and the one press of Send, so a patch sent again because its
-- answer was lost is found, not kept twice.
CREATE TABLE patches (
  thread_id text PRIMARY KEY REFERENCES threads (id) ON DELETE CASCADE,
  comment_id text NOT NULL UNIQUE REFERENCES comments (id) ON DELETE CASCADE,
  note text NOT NULL,
  ops jsonb NOT NULL CHECK (jsonb_typeof(ops) = 'array'),
  send_key text UNIQUE
);
