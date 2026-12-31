"""Bound self-serve admissions per hour and refuse identity races safely."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-30T16:10:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Bound personal signup admission"

STATEMENTS = [
    """CREATE TABLE IF NOT EXISTS open_door_admissions (admitted_at timestamp NOT NULL)""",
    """ALTER TABLE open_door_admissions ENABLE ROW LEVEL SECURITY""",
    """ALTER TABLE open_door_admissions FORCE ROW LEVEL SECURITY""",
    # Old builds fail closed during rolling deploys and app-only rollback.
    "CREATE OR REPLACE FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT NULL::uuid, NULL::text, NULL::text WHERE false$reef$",
    "ALTER FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) FROM PUBLIC",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) TO reef_probe'; END IF; END $do$",
    """CREATE OR REPLACE FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int, p_per_hour int) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
  bound_id uuid;
  bound_email text;
  bound_name text;
  taken int;
BEGIN
  -- Serialises admissions. The ceiling is a global count, so the check and
  -- the insert have to be uninterleaved or two callers racing for the last
  -- seat both see it free and both land -- the same check-then-act
  -- reef_allowlist_person locks the inviter's row to avoid. There is no
  -- per-caller row to lock here, the counted set being every open-door row
  -- at once, so the lock is advisory and taken on a fixed key. It releases
  -- when the transaction ends, however it ends.
  PERFORM pg_advisory_xact_lock(231738832::bigint);
  IF COALESCE(p_seats, 0) <= 0 OR COALESCE(p_per_hour, 0) <= 0 OR p_subject IS NULL
     OR btrim(p_subject) = '' OR p_email IS NULL OR btrim(p_email) = '' THEN
    RETURN;
  END IF;
  -- Never copy an existing provider identity onto another email row.
  -- A spent consent must not mint another session, even after revocation.
  IF EXISTS (SELECT 1 FROM public.persons WHERE subject = p_subject) THEN
    RETURN;
  END IF;

  -- An address already on the allowlist is somebody a member invited for
  -- real, possibly in the seconds between the callback and the click.
  -- Binding it is right; spending a launch seat on it is not, because the
  -- ceiling exists to bound strangers.
  --
  -- ``subject IS NULL`` is the same rule reef_person_bind enforces, and it
  -- is load-bearing rather than tidy: without it, anybody able to prove
  -- control of an address a member already signed in with would be handed
  -- that member's account.
  UPDATE public.persons SET subject = p_subject
   WHERE email::text = lower(p_email) AND subject IS NULL
  RETURNING id, email, display_name INTO bound_id, bound_email, bound_name;
  IF FOUND THEN
    -- Cast explicitly: the columns are varchar(255) and the signature says
    -- text, which RETURN QUERY compares strictly rather than coercing.
    RETURN QUERY SELECT bound_id, bound_email::text, bound_name::text;
    RETURN;
  END IF;

  -- Nothing was bound: either no such row, or one whose subject is already
  -- set. The second case must not fall through to the insert -- the unique
  -- index on email would refuse it anyway, but as a raw driver error rather
  -- than the refusal the caller is written to expect.
  IF EXISTS (SELECT 1 FROM public.persons WHERE email::text = lower(p_email)) THEN
    RETURN;
  END IF;

  SELECT count(*) INTO taken FROM public.persons WHERE joined_open_door;
  IF taken >= p_seats THEN
    RETURN;
  END IF;

  -- Keep only anonymous recent admission timestamps. Account deletion must
  -- not reset the abuse budget; these rows deliberately have no person FK.
  DELETE FROM public.open_door_admissions
   WHERE admitted_at <= LOCALTIMESTAMP - interval '1 hour';
  SELECT count(*) INTO taken FROM public.open_door_admissions;
  IF taken >= p_per_hour THEN
    RETURN;
  END IF;

  RETURN QUERY
  INSERT INTO public.persons (id, email, subject, display_name, joined_open_door,
                       created_at)
  VALUES (gen_random_uuid(), lower(p_email), p_subject, p_display_name, true,
          LOCALTIMESTAMP)
  ON CONFLICT DO NOTHING
  RETURNING id, email::text, display_name::text;
  IF FOUND THEN
    INSERT INTO public.open_door_admissions (admitted_at) VALUES (LOCALTIMESTAMP);
  END IF;
EXCEPTION WHEN unique_violation THEN
  -- A real invitation or first sign-in may race this admission function.
  -- Roll back this attempt and refuse without changing the existing identity.
  RETURN;
END
$reef$""",
    """ALTER FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int, p_per_hour int) OWNER TO reef_authz""",
    """REVOKE ALL ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int, p_per_hour int) FROM PUBLIC""",
    """GRANT SELECT, INSERT, UPDATE, DELETE ON persons TO reef_authz""",
    """GRANT SELECT, INSERT, UPDATE, DELETE ON open_door_admissions TO reef_authz""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int, p_per_hour int) TO reef_app'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int, p_per_hour int) TO reef'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int, p_per_hour int) TO reef_probe'; END IF; END $do$""",
]

BACKWARDS = [
    """DROP FUNCTION IF EXISTS reef_open_door_admit(text, text, text, int, int)""",
    """DROP TABLE IF EXISTS open_door_admissions""",
    """CREATE OR REPLACE FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
  bound_id uuid;
  bound_email text;
  bound_name text;
  taken int;
BEGIN
  -- Serialises admissions. The ceiling is a global count, so the check and
  -- the insert have to be uninterleaved or two callers racing for the last
  -- seat both see it free and both land -- the same check-then-act
  -- reef_allowlist_person locks the inviter's row to avoid. There is no
  -- per-caller row to lock here, the counted set being every open-door row
  -- at once, so the lock is advisory and taken on a fixed key. It releases
  -- when the transaction ends, however it ends.
  PERFORM pg_advisory_xact_lock(231738832::bigint);

  -- An address already on the allowlist is somebody a member invited for
  -- real, possibly in the seconds between the callback and the click.
  -- Binding it is right; spending a launch seat on it is not, because the
  -- ceiling exists to bound strangers.
  --
  -- ``subject IS NULL`` is the same rule reef_person_bind enforces, and it
  -- is load-bearing rather than tidy: without it, anybody able to prove
  -- control of an address a member already signed in with would be handed
  -- that member's account.
  UPDATE public.persons SET subject = p_subject
   WHERE email::text = lower(p_email) AND subject IS NULL
  RETURNING id, email, display_name INTO bound_id, bound_email, bound_name;
  IF FOUND THEN
    -- Cast explicitly: the columns are varchar(255) and the signature says
    -- text, which RETURN QUERY compares strictly rather than coercing.
    RETURN QUERY SELECT bound_id, bound_email::text, bound_name::text;
    RETURN;
  END IF;

  -- Nothing was bound: either no such row, or one whose subject is already
  -- set. The second case must not fall through to the insert -- the unique
  -- index on email would refuse it anyway, but as a raw driver error rather
  -- than the refusal the caller is written to expect.
  IF EXISTS (SELECT 1 FROM public.persons WHERE email::text = lower(p_email)) THEN
    RETURN;
  END IF;

  SELECT count(*) INTO taken FROM public.persons WHERE joined_open_door;
  IF taken >= p_seats THEN
    RETURN;
  END IF;

  RETURN QUERY
  INSERT INTO public.persons (id, email, subject, display_name, joined_open_door,
                       created_at)
  VALUES (gen_random_uuid(), lower(p_email), p_subject, p_display_name, true,
          LOCALTIMESTAMP)
  RETURNING id, email::text, display_name::text;
END
$reef$""",
    """ALTER FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) OWNER TO reef_authz""",
    """REVOKE ALL ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) FROM PUBLIC""",
    """GRANT SELECT, INSERT, UPDATE, DELETE ON persons TO reef_authz""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) TO reef_app'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) TO reef'; END IF; END $do$""",
    """DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) TO reef_probe'; END IF; END $do$""",
]


async def forwards() -> MigrationManager:
    """Bound admission atomically; retain a fail-closed old-call signature."""
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def apply() -> None:
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(apply)
    manager.add_raw_backwards(undo)
    return manager
