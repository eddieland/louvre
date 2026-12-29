-- A 0.2.0 server during a rollback changes only deleted_at, and only as the owner. Do not leave another
-- writer's name on its archive, or let an earlier Undo put the artifact back after a later change.
CREATE FUNCTION legacy_archive() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  person jsonb;
BEGIN
  SELECT jsonb_build_object('id', id, 'display_name', display_name, 'kind', 'person', 'on_behalf_of', NULL)
    INTO person FROM accounts WHERE id = NEW.owner_id;
  IF NEW.deleted_at IS NULL THEN
    NEW.archived_by := NULL;
    NEW.restored_by := person;
    NEW.restored_at := greatest(clock_timestamp(), OLD.deleted_at + interval '1 microsecond',
                                OLD.restored_at + interval '1 microsecond');
  ELSE
    NEW.archived_by := person;
    NEW.deleted_at := greatest(NEW.deleted_at, OLD.restored_at + interval '1 microsecond');
  END IF;
  RETURN NEW;
END;
$$;

-- Normal writes supply the name on archive and a fresh time on restore. They never call the function.
CREATE TRIGGER legacy_archive BEFORE UPDATE OF deleted_at ON artifacts
  FOR EACH ROW WHEN (
    (OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL AND NEW.archived_by IS NULL) OR
    (OLD.deleted_at IS NOT NULL AND NEW.deleted_at IS NULL AND NEW.restored_at IS NOT DISTINCT FROM OLD.restored_at)
  ) EXECUTE FUNCTION legacy_archive();
