-- As for artifacts, only the owner can archive a board made before we recorded the publishing token.
ALTER TABLE boards RENAME TO board_records;
ALTER TABLE board_records
  ADD COLUMN creator_token_id text REFERENCES tokens (id) ON DELETE SET NULL,
  ADD COLUMN deleted_at timestamptz,
  ADD COLUMN archived_by jsonb,
  ADD COLUMN restored_at timestamptz,
  ADD COLUMN restored_by jsonb;
CREATE INDEX boards_archived ON board_records (owner_id, deleted_at DESC, n DESC) WHERE deleted_at IS NOT NULL;

-- Even a rollback to 0.2.0 must leave archived boards out of reads and updates. This view is updatable, so
-- publishing and republishing through the old name still work. Only archive and inspection need the whole table.
CREATE VIEW boards AS SELECT * FROM board_records WHERE deleted_at IS NULL WITH LOCAL CHECK OPTION;

-- Undo of Restore must not archive an item somebody has since put away and brought back again.
ALTER TABLE artifacts ADD COLUMN restored_at timestamptz, ADD COLUMN restored_by jsonb;

-- 0.2.0 names this column when marking an inbox read. New servers neither set nor consult it (0018).
ALTER TABLE reads ADD COLUMN read_at timestamptz;
