-- One private key shared by every server of this database, independent of the keys in file URLs.
CREATE TABLE content_tags (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  secret bytea NOT NULL DEFAULT uuid_send(gen_random_uuid())
);
INSERT INTO content_tags DEFAULT VALUES;
