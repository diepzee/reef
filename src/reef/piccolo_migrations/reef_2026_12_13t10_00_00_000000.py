"""Close two races between requests that change who is in a space.

Replaces two functions, with fixed text that never imports current code:

- reef_admit_member(uuid, uuid, text, text) now locks the space's row before
  it checks the owner, as removal and ownership transfer already do. An
  admission that meets a space being deleted or handed on waits, and is then
  refused instead of failing on a foreign key.
- reef_remove_member(uuid, uuid) now locks an unbound person's row before it
  decides the person is an unused invitation to erase. An admission into
  another space, or a first sign-in, that had not committed yet is then seen.

CREATE OR REPLACE keeps each function's owner, execution grants and search
path (pg_catalog, public, pg_temp). The owner already holds the rights both
locks need: UPDATE on spaces from the transfer helper, and on persons from
removal itself. No table, index, policy or grant changes, and no data is
read or written, so this takes no table lock and is safe to run twice.

Both signatures and results are unchanged, so the previous release keeps
working against the new functions if a deploy is rolled back.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-13T10:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "space lock on admission, person lock on invitation erasure"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    """CREATE OR REPLACE FUNCTION reef_admit_member(p_space uuid, p_person uuid, p_alias text, p_role text) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
DECLARE
  candidate text;
  suffix int := 1;
BEGIN
  -- Take the same first lock as removal and transfer, before any check, so
  -- an admission cannot land in a space that is being deleted or handed on.
  PERFORM 1 FROM spaces WHERE id = p_space FOR UPDATE;
  -- Only the space's owner admits anybody, matching memberships_insert.
  IF NOT EXISTS (SELECT 1 FROM spaces WHERE id = p_space
                 AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) THEN
    RETURN NULL;
  END IF;
  -- The role is decided here, where the row is written, so no caller can
  -- smuggle in a third value the write policies have never heard of.
  IF p_role NOT IN ('member', 'viewer') THEN
    RETURN NULL;
  END IF;
  IF EXISTS (SELECT 1 FROM memberships WHERE space_id = p_space
             AND person_id = p_person) THEN
    RETURN NULL;
  END IF;
  -- The alias has to be free for the *invitee*, and the owner cannot see
  -- the invitee's other memberships -- persons are self-only and
  -- memberships are visible per space, so evaluated in Python this check
  -- would come back clear and the insert would hit the unique constraint.
  -- In here it is both correct and atomic: no window between choosing a
  -- name and taking it.
  --
  -- 'personal' is refused outright rather than suffixed. It is the one
  -- alias whose meaning is fixed for everybody, and a space admitted under
  -- it would shadow the private space in every later call.
  candidate := p_alias;
  IF candidate = 'personal' OR candidate IS NULL OR candidate = '' THEN
    candidate := 'space';
  END IF;
  WHILE EXISTS (SELECT 1 FROM memberships WHERE person_id = p_person
                AND alias = candidate) LOOP
    suffix := suffix + 1;
    candidate := p_alias || '-' || suffix;
    -- A person with thousands of spaces is not a case worth looping over.
    IF suffix > 999 THEN
      RETURN NULL;
    END IF;
  END LOOP;
  INSERT INTO memberships (person_id, space_id, role, alias)
  VALUES (p_person, p_space, p_role, candidate);
  RETURN candidate;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION reef_remove_member(p_space uuid, p_person uuid, OUT removed boolean, OUT person_erased boolean) RETURNS record LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
DECLARE
  affected int;
BEGIN
  removed := false;
  person_erased := false;
  -- Wait for an ownership change before deciding who may leave.
  PERFORM 1 FROM spaces WHERE id = p_space FOR UPDATE;
  -- A member may leave, or the owner may remove them. The current owner
  -- must hand ownership on before leaving.
  IF NULLIF(current_setting('app.person_id', true), '')::uuid IS NULL OR
     (p_person IS DISTINCT FROM NULLIF(current_setting('app.person_id', true), '')::uuid AND
      NOT EXISTS (SELECT 1 FROM spaces WHERE id = p_space
                  AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)) THEN
    RETURN;
  END IF;
  IF EXISTS (SELECT 1 FROM spaces WHERE id = p_space
             AND owner_person_id = p_person) THEN
    RETURN;
  END IF;
  DELETE FROM memberships WHERE space_id = p_space AND person_id = p_person;
  GET DIAGNOSTICS affected = ROW_COUNT;
  IF affected = 0 THEN
    RETURN;
  END IF;
  removed := true;
  DELETE FROM engram_access a USING engrams e
   WHERE a.engram_id = e.id AND e.space_id = p_space
     AND a.person_id = p_person;
  DELETE FROM engram_heat h USING engrams e
   WHERE h.engram_id = e.id AND e.space_id = p_space
     AND h.person_id = p_person;
  -- An invitation that was never taken up: no provider subject bound, and
  -- now no membership anywhere. Erasing it is the typo-repair path. The
  -- person is locked first: an admission into another space, or a first
  -- sign-in, that is under way then finishes before the checks below, and
  -- one that starts later waits and finds the person gone.
  PERFORM 1 FROM persons WHERE id = p_person AND subject IS NULL FOR UPDATE;
  IF FOUND
     AND NOT EXISTS (SELECT 1 FROM memberships WHERE person_id = p_person) THEN
    DELETE FROM persons WHERE id = p_person;
    person_erased := true;
  END IF;
END
$reef$""",
]


async def forwards() -> MigrationManager:
    """Replace both helpers in one transaction.

    :returns: configured migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed statements in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
