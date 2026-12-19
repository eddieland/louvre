-- What an agent said it was changing as it revised an artifact, kept on the version it then published
-- (louvre.core.presence, REQUIREMENTS U17); empty for a version published without one. Never edit a migration that
-- has shipped.
ALTER TABLE versions ADD COLUMN note text NOT NULL DEFAULT '';
