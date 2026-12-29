-- 0.2.0 writes a timestamp on both insert and conflict. Accept the write during rollback, but keep only the
-- version and feed position, as in 0018. New servers omit the field and never call this function.
CREATE FUNCTION discard_read_time() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.read_at := NULL;
  RETURN NEW;
END;
$$;

CREATE TRIGGER discard_read_time BEFORE INSERT OR UPDATE OF read_at ON reads
  FOR EACH ROW WHEN (NEW.read_at IS NOT NULL) EXECUTE FUNCTION discard_read_time();

-- Also cover an instance rolled back between 0024 and this migration.
UPDATE reads SET read_at = NULL WHERE read_at IS NOT NULL;
ALTER TABLE reads ADD CONSTRAINT reads_untimed CHECK (read_at IS NULL);
