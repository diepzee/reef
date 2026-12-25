"""Log the use of files and artifacts beside that of engrams (RUG-216).

A row in ``engram_access`` is now about exactly one engram, file or artifact.
Existing rows and their activation stay as they are. Leaving a space also
erases the person's uses of its files and artifacts. A search is still only
missed when an *engram* was opened after it.

The previous release keeps working: it writes and reads rows about engrams only.
Its activation job fails while there are rows about anything else, and runs
again with this release.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-25T14:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Use of files and artifacts"

STATEMENTS = [
    ("SET LOCAL lock_timeout = '5s'"),
    (
        "ALTER TABLE engram_access ADD COLUMN IF NOT EXISTS attachment_id U"
        "UID DEFAULT NULL REFERENCES attachments(id) ON DELETE CASCADE ON U"
        "PDATE CASCADE"
    ),
    (
        "ALTER TABLE engram_access ADD COLUMN IF NOT EXISTS artifact_id UUI"
        "D DEFAULT NULL REFERENCES artifacts(id) ON DELETE CASCADE ON UPDAT"
        "E CASCADE"
    ),
    ("ALTER TABLE engram_access ALTER COLUMN engram_id DROP NOT NULL"),
    ("ALTER TABLE engram_access DROP CONSTRAINT IF EXISTS engram_access_one_subject"),
    (
        "ALTER TABLE engram_access ADD CONSTRAINT engram_access_one_subject"
        " CHECK (num_nonnulls(engram_id, attachment_id, artifact_id) = 1)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS engram_access_attachment ON engram_acce"
        "ss (attachment_id, person_id, accessed_at DESC) WHERE attachment_i"
        "d IS NOT NULL"
    ),
    (
        "CREATE INDEX IF NOT EXISTS engram_access_artifact ON engram_access"
        " (artifact_id, person_id, accessed_at DESC) WHERE artifact_id IS N"
        "OT NULL"
    ),
    ("DROP POLICY IF EXISTS engram_access_select ON engram_access"),
    ("DROP POLICY IF EXISTS engram_access_insert ON engram_access"),
    (
        "CREATE POLICY engram_access_select ON engram_access FOR SELECT USI"
        "NG (person_id = NULLIF(current_setting('app.person_id', true), '')"
        "::uuid AND (engram_id IN (SELECT id FROM engrams) OR attachment_id"
        " IN (SELECT id FROM attachments) OR artifact_id IN (SELECT id FROM"
        " artifacts)))"
    ),
    (
        "CREATE POLICY engram_access_insert ON engram_access FOR INSERT WIT"
        "H CHECK (person_id = NULLIF(current_setting('app.person_id', true)"
        ", '')::uuid AND (engram_id IN (SELECT id FROM engrams) OR attachme"
        "nt_id IN (SELECT id FROM attachments) OR artifact_id IN (SELECT id"
        " FROM artifacts)))"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_"
        "roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles"
        " WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format"
        "('GRANT SELECT ON attachments TO %I', authz); END $authz$"
    ),
    (
        "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_"
        "roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles"
        " WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format"
        "('GRANT SELECT ON artifacts TO %I', authz); END $authz$"
    ),
    """CREATE OR REPLACE FUNCTION public.reef_remove_member(p_space uuid, p_person uuid, OUT removed boolean, OUT person_erased boolean) RETURNS record LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
  affected int;
BEGIN
  removed := false;
  person_erased := false;
  -- Wait for an ownership change before deciding who may leave.
  PERFORM 1 FROM public.spaces WHERE id = p_space FOR UPDATE;
  -- A member may leave, or the owner may remove them. The current owner
  -- must hand ownership on before leaving.
  IF NULLIF(current_setting('app.person_id', true), '')::uuid IS NULL OR
     (p_person IS DISTINCT FROM NULLIF(current_setting('app.person_id', true), '')::uuid AND
      NOT EXISTS (SELECT 1 FROM public.spaces WHERE id = p_space
                  AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)) THEN
    RETURN;
  END IF;
  IF EXISTS (SELECT 1 FROM public.spaces WHERE id = p_space
             AND owner_person_id = p_person) THEN
    RETURN;
  END IF;
  DELETE FROM public.memberships WHERE space_id = p_space AND person_id = p_person;
  GET DIAGNOSTICS affected = ROW_COUNT;
  IF affected = 0 THEN
    RETURN;
  END IF;
  removed := true;
  DELETE FROM public.engram_access a USING public.engrams e
   WHERE a.engram_id = e.id AND e.space_id = p_space
     AND a.person_id = p_person;
  DELETE FROM public.engram_access a USING public.attachments f
   WHERE a.attachment_id = f.id AND f.space_id = p_space
     AND a.person_id = p_person;
  DELETE FROM public.engram_access a USING public.artifacts r
   WHERE a.artifact_id = r.id AND r.space_id = p_space
     AND a.person_id = p_person;
  DELETE FROM public.engram_heat h USING public.engrams e
   WHERE h.engram_id = e.id AND e.space_id = p_space
     AND h.person_id = p_person;
  -- An invitation that was never taken up: no provider subject bound, and
  -- now no membership anywhere. Erasing it is the typo-repair path. The
  -- person is locked first: an admission into another space, or a first
  -- sign-in, that is under way then finishes before the checks below, and
  -- one that starts later waits and finds the person gone.
  PERFORM 1 FROM public.persons WHERE id = p_person AND subject IS NULL FOR UPDATE;
  IF FOUND
     AND NOT EXISTS (SELECT 1 FROM public.memberships WHERE person_id = p_person) THEN
    DELETE FROM public.persons WHERE id = p_person;
    person_erased := true;
  END IF;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_search_log_totals(p_days integer) RETURNS TABLE(searches bigint, misses bigint) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
    IF p_days IS NULL
       OR p_days NOT BETWEEN 7 AND 89 THEN
        RAISE EXCEPTION 'search log totals take 7 to 89 days'
            USING ERRCODE = 'invalid_parameter_value';
    END IF;
    RETURN QUERY
    SELECT count(*), count(*) FILTER (WHERE EXISTS (
        SELECT 1 FROM public.engram_access a
        WHERE a.person_id = s.person_id AND a.session_id = s.session_id
          AND a.via = 'read' AND a.accessed_at >= s.searched_at
          AND a.accessed_at < s.searched_at + interval '1 hour'
          AND a.accessed_at < date_trunc('day', now() AT TIME ZONE 'UTC')
          AND a.engram_id IS NOT NULL
          AND NOT (a.engram_id = ANY (s.engram_ids))
    ))
    FROM public.search_log s
    WHERE s.searched_at >= date_trunc('day', now() AT TIME ZONE 'UTC') - make_interval(days => p_days)
      AND s.searched_at < date_trunc('day', now() AT TIME ZONE 'UTC')
      AND NOT EXISTS (SELECT 1 FROM public.test_accounts t WHERE t.person_id = s.person_id);
END
$reef$""",
]

BACKWARDS = [
    ("SET LOCAL lock_timeout = '5s'"),
    """CREATE OR REPLACE FUNCTION public.reef_remove_member(p_space uuid, p_person uuid, OUT removed boolean, OUT person_erased boolean) RETURNS record LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
  affected int;
BEGIN
  removed := false;
  person_erased := false;
  -- Wait for an ownership change before deciding who may leave.
  PERFORM 1 FROM public.spaces WHERE id = p_space FOR UPDATE;
  -- A member may leave, or the owner may remove them. The current owner
  -- must hand ownership on before leaving.
  IF NULLIF(current_setting('app.person_id', true), '')::uuid IS NULL OR
     (p_person IS DISTINCT FROM NULLIF(current_setting('app.person_id', true), '')::uuid AND
      NOT EXISTS (SELECT 1 FROM public.spaces WHERE id = p_space
                  AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)) THEN
    RETURN;
  END IF;
  IF EXISTS (SELECT 1 FROM public.spaces WHERE id = p_space
             AND owner_person_id = p_person) THEN
    RETURN;
  END IF;
  DELETE FROM public.memberships WHERE space_id = p_space AND person_id = p_person;
  GET DIAGNOSTICS affected = ROW_COUNT;
  IF affected = 0 THEN
    RETURN;
  END IF;
  removed := true;
  DELETE FROM public.engram_access a USING public.engrams e
   WHERE a.engram_id = e.id AND e.space_id = p_space
     AND a.person_id = p_person;
  DELETE FROM public.engram_heat h USING public.engrams e
   WHERE h.engram_id = e.id AND e.space_id = p_space
     AND h.person_id = p_person;
  -- An invitation that was never taken up: no provider subject bound, and
  -- now no membership anywhere. Erasing it is the typo-repair path. The
  -- person is locked first: an admission into another space, or a first
  -- sign-in, that is under way then finishes before the checks below, and
  -- one that starts later waits and finds the person gone.
  PERFORM 1 FROM public.persons WHERE id = p_person AND subject IS NULL FOR UPDATE;
  IF FOUND
     AND NOT EXISTS (SELECT 1 FROM public.memberships WHERE person_id = p_person) THEN
    DELETE FROM public.persons WHERE id = p_person;
    person_erased := true;
  END IF;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_search_log_totals(p_days integer) RETURNS TABLE(searches bigint, misses bigint) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
    IF p_days IS NULL
       OR p_days NOT BETWEEN 7 AND 89 THEN
        RAISE EXCEPTION 'search log totals take 7 to 89 days'
            USING ERRCODE = 'invalid_parameter_value';
    END IF;
    RETURN QUERY
    SELECT count(*), count(*) FILTER (WHERE EXISTS (
        SELECT 1 FROM public.engram_access a
        WHERE a.person_id = s.person_id AND a.session_id = s.session_id
          AND a.via = 'read' AND a.accessed_at >= s.searched_at
          AND a.accessed_at < s.searched_at + interval '1 hour'
          AND a.accessed_at < date_trunc('day', now() AT TIME ZONE 'UTC')
          AND NOT (a.engram_id = ANY (s.engram_ids))
    ))
    FROM public.search_log s
    WHERE s.searched_at >= date_trunc('day', now() AT TIME ZONE 'UTC') - make_interval(days => p_days)
      AND s.searched_at < date_trunc('day', now() AT TIME ZONE 'UTC')
      AND NOT EXISTS (SELECT 1 FROM public.test_accounts t WHERE t.person_id = s.person_id);
END
$reef$""",
    ("DROP POLICY engram_access_select ON engram_access"),
    ("DROP POLICY engram_access_insert ON engram_access"),
    ("ALTER TABLE engram_access NO FORCE ROW LEVEL SECURITY"),
    ("DELETE FROM engram_access WHERE engram_id IS NULL"),
    ("ALTER TABLE engram_access FORCE ROW LEVEL SECURITY"),
    ("ALTER TABLE engram_access DROP COLUMN attachment_id, DROP COLUMN artifact_id"),
    ("ALTER TABLE engram_access ALTER COLUMN engram_id SET NOT NULL"),
    (
        "CREATE POLICY engram_access_select ON engram_access FOR SELECT USI"
        "NG (person_id = NULLIF(current_setting('app.person_id', true), '')"
        "::uuid AND engram_id IN (SELECT id FROM engrams))"
    ),
    (
        "CREATE POLICY engram_access_insert ON engram_access FOR INSERT WIT"
        "H CHECK (person_id = NULLIF(current_setting('app.person_id', true)"
        ", '')::uuid AND engram_id IN (SELECT id FROM engrams))"
    ),
]


async def forwards() -> MigrationManager:
    """Let the usage log hold files and artifacts.

    :returns: the reversible migration; a rollback forgets their uses only
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Change the table, its rules and the removal of a member together."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Forget the uses of files and artifacts and restore the old rules."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
