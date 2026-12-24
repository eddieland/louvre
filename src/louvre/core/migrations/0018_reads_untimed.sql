-- When a person read an artifact is not kept: nothing used it, and their inbox needs only what they read. Never edit a
-- migration that has shipped.
ALTER TABLE reads DROP COLUMN read_at;
