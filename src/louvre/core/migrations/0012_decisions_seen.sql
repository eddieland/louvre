-- When an agent last read a decision's answers, so a later session finds those none has read (louvre.core.pending,
-- REQUIREMENTS U15). Never edit a migration that has shipped.
ALTER TABLE decisions ADD COLUMN seen_at timestamptz;
