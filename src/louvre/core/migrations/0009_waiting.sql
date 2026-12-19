-- An agent present on an artifact may be waiting there for a person's comment or answer (louvre.core.wait). Never
-- edit a migration that has shipped.
ALTER TABLE presence DROP CONSTRAINT presence_activity_check;
ALTER TABLE presence ADD CONSTRAINT presence_activity_check
CHECK (activity IN ('here', 'reading', 'revising', 'replying', 'waiting'));
