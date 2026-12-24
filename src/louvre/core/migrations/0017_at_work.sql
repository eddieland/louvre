-- Which threads an agent present on an artifact is at work on, as it stood when it last said what it is doing, and when
-- that was (louvre.core.presence): `since` keeps when it began. A presence from before this has none but the one it
-- names, until its agent says so again. An agent revising may name its thread now, as one replying does. Never edit a
-- migration that has shipped.
ALTER TABLE presence ADD COLUMN threads text[] NOT NULL DEFAULT '{}';
ALTER TABLE presence ADD COLUMN said_at timestamptz NOT NULL DEFAULT now();
