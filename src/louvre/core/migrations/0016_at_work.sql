-- What says which comments an agent is at work on (louvre.core.presence.at_work): which agent first read a thread since
-- a person last wrote in it, as the id its comments carry, NULL for a thread read before this was kept; and when an
-- agent last said what it is doing, which `since` does not say, as it keeps when it began. An agent revising may name a
-- thread now, as one replying does. Never edit a migration that has shipped.
ALTER TABLE threads ADD COLUMN seen_by text;
ALTER TABLE presence ADD COLUMN said_at timestamptz NOT NULL DEFAULT now();
