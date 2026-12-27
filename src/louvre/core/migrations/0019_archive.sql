-- The token that made version one. A name can be reused and a later version can be another agent's.
-- Leave old rows unclaimed. Their owner can still archive and restore them.
ALTER TABLE artifacts ADD COLUMN creator_token_id text REFERENCES tokens (id) ON DELETE SET NULL;

-- Keep the author's name as it was when they archived it. Before this only the owner could have done so.
ALTER TABLE artifacts ADD COLUMN archived_by jsonb;
CREATE INDEX artifacts_archived ON artifacts (owner_id, deleted_at DESC, n DESC) WHERE deleted_at IS NOT NULL;
