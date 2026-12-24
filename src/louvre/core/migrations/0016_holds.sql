-- Which agents were given a thread, when, and until when each has it to itself (louvre.core.holds, REQUIREMENTS U15,
-- U18): one row a thread and an agent. A thread read before this has none, so an upgrade offers nobody old threads.
-- Never edit a migration that has shipped.
CREATE TABLE holds (
  thread_id text NOT NULL REFERENCES threads (id) ON DELETE CASCADE,
  -- The agent, as its comments name it (agent:ACCOUNT:NAME), and its name.
  author_id text NOT NULL,
  display_name text NOT NULL,
  given_at timestamptz NOT NULL,
  until timestamptz NOT NULL,
  PRIMARY KEY (thread_id, author_id)
);
CREATE INDEX holds_by_author ON holds (author_id, given_at);
CREATE INDEX holds_by_until ON holds (until);
