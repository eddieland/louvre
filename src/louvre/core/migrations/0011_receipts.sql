-- When an agent last read a thread, for the receipt a person's comment shows (louvre.core.receipts, REQUIREMENTS U18).
-- Never edit a migration that has shipped.
ALTER TABLE threads ADD COLUMN seen_at timestamptz;
