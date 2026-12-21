-- A pairing link a personal instance's owner printed (`louvre pair`), which signs in one browser that opens it on an
-- address other than 127.0.0.1, once, before it expires. Only its sha256 is kept. Never edit a migration that has
-- shipped.
CREATE TABLE pairings (
  code_hash text PRIMARY KEY,
  account_id text NOT NULL REFERENCES accounts (id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  used_at timestamptz
);
