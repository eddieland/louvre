-- What a version's page threw, or was refused, as it ran in a reader's browser, each once, and when an agent last read
-- it (louvre.core.page_errors, REQUIREMENTS U21). Never edit a migration that has shipped.
CREATE TABLE page_errors (
  n bigserial PRIMARY KEY,
  artifact_id text NOT NULL,
  version integer NOT NULL,
  kind text NOT NULL CHECK (kind IN ('error', 'rejection', 'refused')),
  message text NOT NULL,
  location text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  told_at timestamptz,
  FOREIGN KEY (artifact_id, version) REFERENCES versions (artifact_id, n) ON DELETE CASCADE,
  UNIQUE (artifact_id, version, kind, message, location)
);
