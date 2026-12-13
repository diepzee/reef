"""Take ``public`` out of the helper functions' search path.

Replaces all 36 helper functions that run with their owner's rights, with
fixed text that never imports current code. Three things change in each:

- ``search_path`` becomes ``pg_catalog, pg_temp``. It was ``pg_catalog,
  public, pg_temp``. Postgres picks the function or operator whose argument
  types fit a call best, wherever it stands in the path, so an object in
  ``public`` that fitted more exactly than a built-in would have been called
  with the helper owner's rights. Now nothing in ``public`` is looked up.
- Every table and row type in a body is written ``public.<name>``. No body
  calls another helper or names a sequence or an extension's object.
- Three kinds of call that reached their built-in only through a cast now
  match it exactly: ``pg_advisory_xact_lock(...::bigint)``,
  ``email::text = lower(p_email)`` and ``role::text = 'member'::text``.

No helper's rule, arguments or result changes, so the previous release keeps
working against these functions if a deploy is rolled back.

CREATE OR REPLACE keeps each function's identity, owner and execution
grants. Nothing is dropped, so the policies that call ``reef_space_ids``,
``reef_member_space_ids`` and ``reef_owns_space`` stay in place; they refer
to the functions by identity, not by name. No table, index, policy, grant or
row changes. Postgres checks the 20 SQL-language bodies as it replaces them,
which takes the locks of an ordinary read or write on the tables they name
until the migration commits. Those locks do not block requests. All of it is
one transaction and is safe to run twice.

A request in flight keeps the definition it started with, and its next call
gets the new one. Both give the same answers.

Backwards restores the definitions and the search path that
``2026-12-13T10:00:00`` left, again in place.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-13T16:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "helper functions no longer look in public"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    """CREATE OR REPLACE FUNCTION public.reef_space_ids() RETURNS SETOF uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT space_id FROM public.memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_member_space_ids() RETURNS SETOF uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT space_id FROM public.memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role::text = 'member'::text$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_by_subject(p_subject text) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT p.id, p.email, p.display_name FROM public.persons p WHERE p.subject = p_subject$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_by_email(p_email text) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT p.id, p.email, p.display_name FROM public.persons p WHERE p.email::text = lower(p_email)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_bind(p_email text, p_subject text) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$UPDATE public.persons SET subject = p_subject WHERE email::text = lower(p_email) AND subject IS NULL RETURNING id, email, display_name$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_alive(p_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT EXISTS (SELECT 1 FROM public.persons WHERE id = p_id)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_roster(p_space uuid) RETURNS TABLE(person_id uuid, member_name text, member_email text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT p.id, p.display_name, CASE WHEN EXISTS (SELECT 1 FROM public.spaces s WHERE s.id = p_space AND s.owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) THEN p.email ELSE '' END FROM public.persons p WHERE p.id IN (SELECT person_id FROM public.memberships WHERE space_id = p_space) AND p_space IN (SELECT space_id FROM public.memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) ORDER BY p.display_name$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_space_owner(p_space uuid) RETURNS TABLE(owner_name text, owner_email text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT p.display_name, p.email FROM public.persons p JOIN public.spaces s ON s.owner_person_id = p.id WHERE s.id = p_space AND p_space IN (SELECT space_id FROM public.memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_display_names(p_ids uuid[]) RETURNS TABLE(person_id uuid, display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT p.id, p.display_name FROM public.persons p WHERE p.id = ANY(p_ids)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_id_by_email(p_email text) RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT id FROM public.persons WHERE email::text = lower(p_email)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_invites_minted(p_window_days int) RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT count(*) FROM public.persons WHERE invited_by_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND created_at >= LOCALTIMESTAMP - make_interval(days => p_window_days)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_oldest_invite(p_window_days int) RETURNS timestamp LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT min(created_at) FROM public.persons WHERE invited_by_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND created_at >= LOCALTIMESTAMP - make_interval(days => p_window_days)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_owns_space(p_space uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT EXISTS (SELECT 1 FROM public.spaces WHERE id = p_space AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_allowlist_person(p_email text, p_display_name text, p_window_days int, p_budget int) RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
  new_id uuid;
  spent int;
BEGIN
  -- Unarmed means nobody is accountable for the invitation, and the row
  -- would land with a NULL inviter -- indistinguishable from the founding
  -- person, and outside the budget. Refuse rather than create it.
  IF NULLIF(current_setting('app.person_id', true), '')::uuid IS NULL THEN
    RETURN NULL;
  END IF;

  -- The budget is enforced here, not by the caller. Checking it in Python
  -- and inserting afterwards is a check-then-act: two invitations racing on
  -- the last slot both see one free and both land. Locking the inviter's
  -- own row serialises those attempts, and the count and the insert then
  -- happen with nobody able to interleave.
  PERFORM 1 FROM public.persons WHERE id = NULLIF(current_setting('app.person_id', true), '')::uuid FOR UPDATE;

  -- The clock is the database's. An earlier draft took it from the caller
  -- so it would agree with Python's, which made an arbitrary timestamp part
  -- of the caller's authority: backdate a row and it never counts again.
  SELECT count(*) INTO spent FROM public.persons
   WHERE invited_by_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
     AND created_at >= LOCALTIMESTAMP - make_interval(days => p_window_days);
  IF spent >= p_budget THEN
    RETURN NULL;
  END IF;

  INSERT INTO public.persons (id, email, display_name, invited_by_person_id, created_at)
  VALUES (gen_random_uuid(), lower(p_email), p_display_name, NULLIF(current_setting('app.person_id', true), '')::uuid,
          LOCALTIMESTAMP)
  RETURNING id INTO new_id;
  RETURN new_id;
END
$reef$""",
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
    """CREATE OR REPLACE FUNCTION public.reef_transfer_space_ownership(p_space uuid, p_successor uuid) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
  -- Take the same first lock as removal, before checking the successor.
  PERFORM 1 FROM public.spaces WHERE id = p_space FOR UPDATE;
  IF NOT EXISTS (SELECT 1 FROM public.spaces WHERE id = p_space
                 AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) THEN
    RETURN false;
  END IF;
  -- The successor must already belong to the space. Without this an owner
  -- could hand a space to any uuid that satisfies the foreign key, including
  -- somebody who has never seen it.
  IF NOT EXISTS (SELECT 1 FROM public.memberships WHERE space_id = p_space
                 AND person_id = p_successor) THEN
    RETURN false;
  END IF;
  UPDATE public.memberships SET role = 'member'
   WHERE space_id = p_space AND person_id = p_successor AND role::text <> 'member'::text;
  UPDATE public.spaces SET owner_person_id = p_successor,
    allow_outside_model = CASE WHEN owner_person_id IS DISTINCT FROM p_successor
      THEN false ELSE allow_outside_model END WHERE id = p_space;
  RETURN true;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_claim_job(worker text) RETURNS TABLE(job_id uuid, job_kind text, job_person_id uuid, job_subject_ids uuid[], job_attempts integer) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
    -- A job whose worker died on its last allowed attempt would otherwise
    -- stay 'running' forever: nothing may claim it again, and the worker
    -- that would have recorded the failure is gone.
    UPDATE public.jobs SET status = 'failed', error = 'LeaseExpired',
        locked_by = NULL, locked_at = NULL, finished_at = LOCALTIMESTAMP
    WHERE id IN (
        SELECT d.id FROM public.jobs d
        WHERE d.status = 'running'
          AND d.attempts >= 5
          AND d.locked_at < LOCALTIMESTAMP - interval '300 seconds'
        FOR UPDATE SKIP LOCKED
    );
    RETURN QUERY
    UPDATE public.jobs j SET status = 'running', attempts = j.attempts + 1,
        locked_by = left(worker, 255), locked_at = LOCALTIMESTAMP
    WHERE j.id = (
        SELECT c.id FROM public.jobs c
        WHERE (c.status = 'queued' AND c.run_after <= LOCALTIMESTAMP)
           OR (c.status = 'running' AND c.locked_at
               < LOCALTIMESTAMP - interval '300 seconds')
        ORDER BY c.run_after, c.created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING j.id, j.kind::text, j.person_id, j.subject_ids, j.attempts;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_retire_links(p_engram uuid) RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
    UPDATE public.links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP
    FROM public.engrams p
    WHERE p.id = p_engram
      AND NULLIF(current_setting('app.dream_id', true), '') IS NULL
      AND l.from_engram_id = p.id
      AND p.space_id IN (
          SELECT space_id FROM public.memberships
          WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role::text = 'member'::text
      )
      AND l.source = 'wikilink'
      AND l.status = 'active'
      AND NOT (l.target_text = ANY (COALESCE(p.reference_targets, '{}')))
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
    UPDATE public.links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP
    FROM public.engrams p
    WHERE p.id = p_engram
      AND NULLIF(current_setting('app.dream_id', true), '') IS NULL
      AND l.from_engram_id = p.id
      AND p.space_id IN (
          SELECT space_id FROM public.memberships
          WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role::text = 'member'::text
      )
      AND l.source IN ('author', 'dream')
      AND l.kind = p_kind
      AND l.status = 'active'
      AND NOT (l.to_engram_id = ANY (COALESCE(p_keep, '{}'::uuid[])))
      AND l.to_engram_id IN (
          SELECT e.id FROM public.engrams e JOIN public.memberships m ON m.space_id = e.space_id
          WHERE m.person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
      )
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_purge_search_log() RETURNS integer LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
    removed integer;
BEGIN
    DELETE FROM public.search_log
    WHERE searched_at < (now() AT TIME ZONE 'UTC') - make_interval(days => 90);
    GET DIAGNOSTICS removed = ROW_COUNT;
    RETURN removed;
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
    """CREATE OR REPLACE FUNCTION public.reef_purge_call_log() RETURNS integer LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
    removed integer;
BEGIN
    DELETE FROM public.call_log
    WHERE called_at < (now() AT TIME ZONE 'UTC') - make_interval(days => 90);
    GET DIAGNOSTICS removed = ROW_COUNT;
    RETURN removed;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_call_log_totals(p_days integer) RETURNS TABLE(method text, outcome text, calls bigint, empty_reasons bigint) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
    IF p_days IS NULL
       OR p_days NOT BETWEEN 7 AND 89 THEN
        RAISE EXCEPTION 'call log totals take 7 to 89 days'
            USING ERRCODE = 'invalid_parameter_value';
    END IF;
    RETURN QUERY
    SELECT c.method::text, c.outcome::text, count(*),
           count(*) FILTER (WHERE c.reason = '')
    FROM public.call_log c
    WHERE c.called_at >= date_trunc('day', now() AT TIME ZONE 'UTC') - make_interval(days => p_days)
      AND c.called_at < date_trunc('day', now() AT TIME ZONE 'UTC')
      AND NOT EXISTS (SELECT 1 FROM public.test_accounts t WHERE t.person_id = c.person_id)
    GROUP BY c.method, c.outcome
    ORDER BY c.method, c.outcome;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_test_account_reset() RETURNS timestamptz LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
    me uuid := NULLIF(current_setting('app.person_id', true), '')::uuid;
    stamp timestamptz;
BEGIN
    IF me IS NULL OR NOT EXISTS (SELECT 1 FROM public.test_accounts WHERE person_id = me) THEN
        RAISE EXCEPTION 'not a test account'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF EXISTS (
        SELECT 1 FROM public.memberships m JOIN public.spaces s ON s.id = m.space_id
        WHERE m.person_id = me AND s.owner_person_id <> me
    ) OR EXISTS (
        SELECT 1 FROM public.memberships o JOIN public.spaces s ON s.id = o.space_id
        WHERE o.person_id <> me AND (s.owner_person_id = me
            OR s.id IN (SELECT space_id FROM public.memberships WHERE person_id = me))
    ) THEN
        RAISE EXCEPTION 'shares a space with others'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    DELETE FROM public.jobs WHERE person_id = me AND status = 'queued';
    DELETE FROM public.embedding_spend WHERE person_id = me;
    DELETE FROM public.reading_spend WHERE person_id = me;
    UPDATE public.test_accounts SET reset_at = now() WHERE person_id = me
    RETURNING reset_at INTO stamp;
    RETURN stamp;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_test_account_hurry() RETURNS integer LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
    me uuid := NULLIF(current_setting('app.person_id', true), '')::uuid;
    moved integer;
BEGIN
    IF me IS NULL OR NOT EXISTS (SELECT 1 FROM public.test_accounts WHERE person_id = me) THEN
        RETURN 0;
    END IF;
    UPDATE public.jobs SET run_after = LOCALTIMESTAMP WHERE person_id = me AND status = 'queued';
    GET DIAGNOSTICS moved = ROW_COUNT;
    RETURN moved;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_session_epoch(p_id uuid) RETURNS integer LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT session_epoch FROM public.persons WHERE id = p_id$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_admit_member(p_space uuid, p_person uuid, p_alias text, p_role text) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE
  candidate text;
  suffix int := 1;
BEGIN
  -- Take the same first lock as removal and transfer, before any check, so
  -- an admission cannot land in a space that is being deleted or handed on.
  PERFORM 1 FROM public.spaces WHERE id = p_space FOR UPDATE;
  -- Only the space's owner admits anybody, matching memberships_insert.
  IF NOT EXISTS (SELECT 1 FROM public.spaces WHERE id = p_space
                 AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) THEN
    RETURN NULL;
  END IF;
  -- The role is decided here, where the row is written, so no caller can
  -- smuggle in a third value the write policies have never heard of.
  IF p_role NOT IN ('member', 'viewer') THEN
    RETURN NULL;
  END IF;
  IF EXISTS (SELECT 1 FROM public.memberships WHERE space_id = p_space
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
  WHILE EXISTS (SELECT 1 FROM public.memberships WHERE person_id = p_person
                AND alias = candidate) LOOP
    suffix := suffix + 1;
    candidate := p_alias || '-' || suffix;
    -- A person with thousands of spaces is not a case worth looping over.
    IF suffix > 999 THEN
      RETURN NULL;
    END IF;
  END LOOP;
  INSERT INTO public.memberships (person_id, space_id, role, alias)
  VALUES (p_person, p_space, p_role, candidate);
  RETURN candidate;
END
$reef$""",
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
    """CREATE OR REPLACE FUNCTION public.reef_member_faces(p_space uuid) RETURNS TABLE(person_id uuid, avatar_len int) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT p.id, octet_length(p.avatar_bytes)::int FROM public.persons p WHERE p.id IN (SELECT person_id FROM public.memberships WHERE space_id = p_space) AND p.avatar_bytes IS NOT NULL AND p_space IN (SELECT space_id FROM public.memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_member_avatar(p_space uuid, p_person uuid) RETURNS TABLE(avatar_mime text, avatar_bytes bytea) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$SELECT p.avatar_mime, p.avatar_bytes FROM public.persons p WHERE p.id = p_person AND p.id IN (SELECT person_id FROM public.memberships WHERE space_id = p_space) AND p.avatar_bytes IS NOT NULL AND p_space IN (SELECT space_id FROM public.memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_purge_write_tokens() RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$DELETE FROM public.used_write_tokens WHERE used_at < now() - interval '24 hours'$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_retire_links(p_engram uuid) RETURNS SETOF public.links LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$DECLARE target uuid;
            BEGIN
              target := NULLIF(current_setting('app.dream_space_id', true), '')::uuid;
              IF NOT EXISTS (SELECT 1 FROM public.dreams d JOIN public.spaces s ON s.id = target
                JOIN public.engrams e ON e.space_id = s.id WHERE e.id = p_engram
                AND d.id = NULLIF(current_setting('app.dream_id', true), '')::uuid
                AND d.person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND s.owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
                AND d.status = 'planning') THEN RAISE EXCEPTION 'dream_scope'; END IF;
              IF EXISTS (SELECT 1 FROM public.links l JOIN public.engrams e ON e.id = l.to_engram_id
                JOIN public.engrams p ON p.id = l.from_engram_id WHERE p.id = p_engram
                AND l.source = 'wikilink' AND l.status = 'active'
                AND NOT (l.target_text = ANY(COALESCE(p.reference_targets, '{}')))
                AND e.space_id <> target) THEN RAISE EXCEPTION USING ERRCODE = 'PDR01', MESSAGE = 'dream_link_scope'; END IF;
              RETURN QUERY UPDATE public.links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP
                FROM public.engrams p WHERE p.id = p_engram AND l.from_engram_id = p.id
                AND l.source = 'wikilink' AND l.status = 'active'
                AND NOT (l.target_text = ANY(COALESCE(p.reference_targets, '{}')))
                AND l.to_engram_id IN (SELECT id FROM public.engrams WHERE space_id = target)
                RETURNING l.*;
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_status(p_dream uuid) RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$BEGIN
              IF NOT EXISTS (SELECT 1 FROM public.dream_actions WHERE dream_id = p_dream
                AND space_id IN (SELECT space_id FROM public.memberships WHERE
                  person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role::text = 'member'::text)) THEN RETURN; END IF;
              UPDATE public.dreams SET status = CASE WHEN EXISTS (SELECT 1 FROM public.dream_actions
                WHERE dream_id = p_dream AND undone_at IS NULL) THEN 'partly_undone'
                ELSE 'undone' END WHERE id = p_dream AND EXISTS (SELECT 1 FROM public.dream_actions
                WHERE dream_id = p_dream AND undone_at IS NOT NULL);
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_remove(p_action uuid) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$DECLARE a public.dream_actions%ROWTYPE; current_version integer;
            BEGIN
              SELECT * INTO a FROM public.dream_actions WHERE id = p_action AND kind = 'create'
                AND undone_at IS NULL AND space_id IN (SELECT space_id FROM public.memberships
                WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role::text = 'member'::text) FOR UPDATE;
              IF NOT FOUND THEN RETURN false; END IF;
              SELECT version INTO current_version FROM public.engrams
                WHERE id = a.engram_id AND space_id = a.space_id FOR UPDATE;
              IF NOT FOUND OR current_version <> a.version_after THEN RETURN false; END IF;
              IF EXISTS (SELECT 1 FROM public.links l WHERE
                  (l.from_engram_id = a.engram_id OR l.to_engram_id = a.engram_id)
                  AND (l.status = 'active' OR NOT EXISTS (SELECT 1 FROM public.dream_actions da
                    WHERE da.dream_id = a.dream_id AND da.link_id = l.id AND da.undone_at IS NOT NULL)))
                OR EXISTS (SELECT 1 FROM public.attachments WHERE engram_id = a.engram_id)
              THEN RETURN false; END IF;
              DELETE FROM public.revisions WHERE engram_id = a.engram_id;
              DELETE FROM public.engrams WHERE id = a.engram_id;
              UPDATE public.spaces SET version = version + 1 WHERE id = a.space_id;
              UPDATE public.dream_actions SET undone_at = LOCALTIMESTAMP,
                undone_by = NULLIF(current_setting('app.person_id', true), '')::uuid, undo_note = 'undone' WHERE id = a.id;
              RETURN true;
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_link(p_action uuid, p_undo boolean) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$DECLARE a public.dream_actions%ROWTYPE; changed integer;
            BEGIN
              SELECT * INTO a FROM public.dream_actions WHERE id = p_action
                AND space_id IN (SELECT space_id FROM public.memberships WHERE
                  person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role::text = 'member'::text);
              IF NOT FOUND OR a.undone_at IS NOT NULL THEN RETURN false; END IF;
              IF NOT p_undo AND NOT EXISTS (SELECT 1 FROM public.dreams WHERE
                id = a.dream_id AND person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND status = 'planning'
                AND id::text = current_setting('app.dream_id', true)
                AND a.space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid) THEN
                RETURN false;
              END IF;
              -- A row this dream inserted did not exist before it: undo
              -- removes it, so the links are exactly as before the dream.
              -- The journal keeps the action, and its link id, as history.
              IF p_undo AND a.link_status_before IS NULL THEN
                DELETE FROM public.links WHERE id = a.link_id AND version = a.version_after
                  AND from_engram_id IN (SELECT id FROM public.engrams WHERE space_id = a.space_id)
                  AND to_engram_id IN (SELECT id FROM public.engrams WHERE space_id = a.space_id);
                GET DIAGNOSTICS changed = ROW_COUNT;
                RETURN changed = 1;
              END IF;
              UPDATE public.links SET status = CASE WHEN p_undo THEN
                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END,
                superseded_at = CASE WHEN (CASE WHEN p_undo THEN
                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END)
                = 'active' THEN NULL ELSE LOCALTIMESTAMP END
              WHERE id = a.link_id AND version = CASE WHEN p_undo THEN
                a.version_after ELSE a.version_before END
                AND from_engram_id IN (SELECT id FROM public.engrams WHERE space_id = a.space_id)
                AND to_engram_id IN (SELECT id FROM public.engrams WHERE space_id = a.space_id);
              GET DIAGNOSTICS changed = ROW_COUNT;
              RETURN changed = 1;
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_allow_outside_model(p_space uuid, p_allow boolean) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$UPDATE public.spaces SET allow_outside_model = p_allow
            WHERE id = p_space AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
            AND id IN (SELECT space_id FROM public.memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
              AND role::text = 'member'::text) RETURNING true$reef$""",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    """CREATE OR REPLACE FUNCTION public.reef_space_ids() RETURNS SETOF uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_member_space_ids() RETURNS SETOF uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = 'member'$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_by_subject(p_subject text) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT p.id, p.email, p.display_name FROM persons p WHERE p.subject = p_subject$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_by_email(p_email text) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT p.id, p.email, p.display_name FROM persons p WHERE p.email = lower(p_email)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_bind(p_email text, p_subject text) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$UPDATE persons SET subject = p_subject WHERE email = lower(p_email) AND subject IS NULL RETURNING id, email, display_name$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_alive(p_id uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT EXISTS (SELECT 1 FROM persons WHERE id = p_id)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_roster(p_space uuid) RETURNS TABLE(person_id uuid, member_name text, member_email text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT p.id, p.display_name, CASE WHEN EXISTS (SELECT 1 FROM spaces s WHERE s.id = p_space AND s.owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) THEN p.email ELSE '' END FROM persons p WHERE p.id IN (SELECT person_id FROM memberships WHERE space_id = p_space) AND p_space IN (SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) ORDER BY p.display_name$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_space_owner(p_space uuid) RETURNS TABLE(owner_name text, owner_email text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT p.display_name, p.email FROM persons p JOIN spaces s ON s.owner_person_id = p.id WHERE s.id = p_space AND p_space IN (SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_display_names(p_ids uuid[]) RETURNS TABLE(person_id uuid, display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT p.id, p.display_name FROM persons p WHERE p.id = ANY(p_ids)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_id_by_email(p_email text) RETURNS uuid LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT id FROM persons WHERE email = lower(p_email)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_invites_minted(p_window_days int) RETURNS bigint LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT count(*) FROM persons WHERE invited_by_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND created_at >= LOCALTIMESTAMP - make_interval(days => p_window_days)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_oldest_invite(p_window_days int) RETURNS timestamp LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT min(created_at) FROM persons WHERE invited_by_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND created_at >= LOCALTIMESTAMP - make_interval(days => p_window_days)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_owns_space(p_space uuid) RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT EXISTS (SELECT 1 FROM spaces WHERE id = p_space AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_allowlist_person(p_email text, p_display_name text, p_window_days int, p_budget int) RETURNS uuid LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
DECLARE
  new_id uuid;
  spent int;
BEGIN
  -- Unarmed means nobody is accountable for the invitation, and the row
  -- would land with a NULL inviter -- indistinguishable from the founding
  -- person, and outside the budget. Refuse rather than create it.
  IF NULLIF(current_setting('app.person_id', true), '')::uuid IS NULL THEN
    RETURN NULL;
  END IF;

  -- The budget is enforced here, not by the caller. Checking it in Python
  -- and inserting afterwards is a check-then-act: two invitations racing on
  -- the last slot both see one free and both land. Locking the inviter's
  -- own row serialises those attempts, and the count and the insert then
  -- happen with nobody able to interleave.
  PERFORM 1 FROM persons WHERE id = NULLIF(current_setting('app.person_id', true), '')::uuid FOR UPDATE;

  -- The clock is the database's. An earlier draft took it from the caller
  -- so it would agree with Python's, which made an arbitrary timestamp part
  -- of the caller's authority: backdate a row and it never counts again.
  SELECT count(*) INTO spent FROM persons
   WHERE invited_by_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
     AND created_at >= LOCALTIMESTAMP - make_interval(days => p_window_days);
  IF spent >= p_budget THEN
    RETURN NULL;
  END IF;

  INSERT INTO persons (id, email, display_name, invited_by_person_id, created_at)
  VALUES (gen_random_uuid(), lower(p_email), p_display_name, NULLIF(current_setting('app.person_id', true), '')::uuid,
          LOCALTIMESTAMP)
  RETURNING id INTO new_id;
  RETURN new_id;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_remove_member(p_space uuid, p_person uuid, OUT removed boolean, OUT person_erased boolean) RETURNS record LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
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
    """CREATE OR REPLACE FUNCTION public.reef_transfer_space_ownership(p_space uuid, p_successor uuid) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
BEGIN
  -- Take the same first lock as removal, before checking the successor.
  PERFORM 1 FROM spaces WHERE id = p_space FOR UPDATE;
  IF NOT EXISTS (SELECT 1 FROM spaces WHERE id = p_space
                 AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) THEN
    RETURN false;
  END IF;
  -- The successor must already belong to the space. Without this an owner
  -- could hand a space to any uuid that satisfies the foreign key, including
  -- somebody who has never seen it.
  IF NOT EXISTS (SELECT 1 FROM memberships WHERE space_id = p_space
                 AND person_id = p_successor) THEN
    RETURN false;
  END IF;
  UPDATE memberships SET role = 'member'
   WHERE space_id = p_space AND person_id = p_successor AND role <> 'member';
  UPDATE spaces SET owner_person_id = p_successor,
    allow_outside_model = CASE WHEN owner_person_id IS DISTINCT FROM p_successor
      THEN false ELSE allow_outside_model END WHERE id = p_space;
  RETURN true;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_claim_job(worker text) RETURNS TABLE(job_id uuid, job_kind text, job_person_id uuid, job_subject_ids uuid[], job_attempts integer) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
BEGIN
    -- A job whose worker died on its last allowed attempt would otherwise
    -- stay 'running' forever: nothing may claim it again, and the worker
    -- that would have recorded the failure is gone.
    UPDATE jobs SET status = 'failed', error = 'LeaseExpired',
        locked_by = NULL, locked_at = NULL, finished_at = LOCALTIMESTAMP
    WHERE id IN (
        SELECT d.id FROM jobs d
        WHERE d.status = 'running'
          AND d.attempts >= 5
          AND d.locked_at < LOCALTIMESTAMP - interval '300 seconds'
        FOR UPDATE SKIP LOCKED
    );
    RETURN QUERY
    UPDATE jobs j SET status = 'running', attempts = j.attempts + 1,
        locked_by = left(worker, 255), locked_at = LOCALTIMESTAMP
    WHERE j.id = (
        SELECT c.id FROM jobs c
        WHERE (c.status = 'queued' AND c.run_after <= LOCALTIMESTAMP)
           OR (c.status = 'running' AND c.locked_at
               < LOCALTIMESTAMP - interval '300 seconds')
        ORDER BY c.run_after, c.created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING j.id, j.kind::text, j.person_id, j.subject_ids, j.attempts;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_retire_links(p_engram uuid) RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
    UPDATE links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP
    FROM engrams p
    WHERE p.id = p_engram
      AND NULLIF(current_setting('app.dream_id', true), '') IS NULL
      AND l.from_engram_id = p.id
      AND p.space_id IN (
          SELECT space_id FROM memberships
          WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = 'member'
      )
      AND l.source = 'wikilink'
      AND l.status = 'active'
      AND NOT (l.target_text = ANY (COALESCE(p.reference_targets, '{}')))
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_retire_typed_links(p_engram uuid, p_kind text, p_keep uuid[]) RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
    UPDATE links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP
    FROM engrams p
    WHERE p.id = p_engram
      AND NULLIF(current_setting('app.dream_id', true), '') IS NULL
      AND l.from_engram_id = p.id
      AND p.space_id IN (
          SELECT space_id FROM memberships
          WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = 'member'
      )
      AND l.source IN ('author', 'dream')
      AND l.kind = p_kind
      AND l.status = 'active'
      AND NOT (l.to_engram_id = ANY (COALESCE(p_keep, '{}'::uuid[])))
      AND l.to_engram_id IN (
          SELECT e.id FROM engrams e JOIN memberships m ON m.space_id = e.space_id
          WHERE m.person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
      )
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_purge_search_log() RETURNS integer LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
DECLARE
    removed integer;
BEGIN
    DELETE FROM search_log
    WHERE searched_at < (now() AT TIME ZONE 'UTC') - make_interval(days => 90);
    GET DIAGNOSTICS removed = ROW_COUNT;
    RETURN removed;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_search_log_totals(p_days integer) RETURNS TABLE(searches bigint, misses bigint) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
BEGIN
    IF p_days IS NULL
       OR p_days NOT BETWEEN 7 AND 89 THEN
        RAISE EXCEPTION 'search log totals take 7 to 89 days'
            USING ERRCODE = 'invalid_parameter_value';
    END IF;
    RETURN QUERY
    SELECT count(*), count(*) FILTER (WHERE EXISTS (
        SELECT 1 FROM engram_access a
        WHERE a.person_id = s.person_id AND a.session_id = s.session_id
          AND a.via = 'read' AND a.accessed_at >= s.searched_at
          AND a.accessed_at < s.searched_at + interval '1 hour'
          AND a.accessed_at < date_trunc('day', now() AT TIME ZONE 'UTC')
          AND NOT (a.engram_id = ANY (s.engram_ids))
    ))
    FROM search_log s
    WHERE s.searched_at >= date_trunc('day', now() AT TIME ZONE 'UTC') - make_interval(days => p_days)
      AND s.searched_at < date_trunc('day', now() AT TIME ZONE 'UTC')
      AND NOT EXISTS (SELECT 1 FROM test_accounts t WHERE t.person_id = s.person_id);
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_purge_call_log() RETURNS integer LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
DECLARE
    removed integer;
BEGIN
    DELETE FROM call_log
    WHERE called_at < (now() AT TIME ZONE 'UTC') - make_interval(days => 90);
    GET DIAGNOSTICS removed = ROW_COUNT;
    RETURN removed;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_call_log_totals(p_days integer) RETURNS TABLE(method text, outcome text, calls bigint, empty_reasons bigint) LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
BEGIN
    IF p_days IS NULL
       OR p_days NOT BETWEEN 7 AND 89 THEN
        RAISE EXCEPTION 'call log totals take 7 to 89 days'
            USING ERRCODE = 'invalid_parameter_value';
    END IF;
    RETURN QUERY
    SELECT c.method::text, c.outcome::text, count(*),
           count(*) FILTER (WHERE c.reason = '')
    FROM call_log c
    WHERE c.called_at >= date_trunc('day', now() AT TIME ZONE 'UTC') - make_interval(days => p_days)
      AND c.called_at < date_trunc('day', now() AT TIME ZONE 'UTC')
      AND NOT EXISTS (SELECT 1 FROM test_accounts t WHERE t.person_id = c.person_id)
    GROUP BY c.method, c.outcome
    ORDER BY c.method, c.outcome;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_test_account_reset() RETURNS timestamptz LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
DECLARE
    me uuid := NULLIF(current_setting('app.person_id', true), '')::uuid;
    stamp timestamptz;
BEGIN
    IF me IS NULL OR NOT EXISTS (SELECT 1 FROM test_accounts WHERE person_id = me) THEN
        RAISE EXCEPTION 'not a test account'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF EXISTS (
        SELECT 1 FROM memberships m JOIN spaces s ON s.id = m.space_id
        WHERE m.person_id = me AND s.owner_person_id <> me
    ) OR EXISTS (
        SELECT 1 FROM memberships o JOIN spaces s ON s.id = o.space_id
        WHERE o.person_id <> me AND (s.owner_person_id = me
            OR s.id IN (SELECT space_id FROM memberships WHERE person_id = me))
    ) THEN
        RAISE EXCEPTION 'shares a space with others'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    DELETE FROM jobs WHERE person_id = me AND status = 'queued';
    DELETE FROM embedding_spend WHERE person_id = me;
    DELETE FROM reading_spend WHERE person_id = me;
    UPDATE test_accounts SET reset_at = now() WHERE person_id = me
    RETURNING reset_at INTO stamp;
    RETURN stamp;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_test_account_hurry() RETURNS integer LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
DECLARE
    me uuid := NULLIF(current_setting('app.person_id', true), '')::uuid;
    moved integer;
BEGIN
    IF me IS NULL OR NOT EXISTS (SELECT 1 FROM test_accounts WHERE person_id = me) THEN
        RETURN 0;
    END IF;
    UPDATE jobs SET run_after = LOCALTIMESTAMP WHERE person_id = me AND status = 'queued';
    GET DIAGNOSTICS moved = ROW_COUNT;
    RETURN moved;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_person_session_epoch(p_id uuid) RETURNS integer LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT session_epoch FROM persons WHERE id = p_id$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_admit_member(p_space uuid, p_person uuid, p_alias text, p_role text) RETURNS text LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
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
    """CREATE OR REPLACE FUNCTION public.reef_open_door_admit(p_email text, p_subject text, p_display_name text, p_seats int) RETURNS TABLE(person_id uuid, person_email text, person_display_name text) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$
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
  PERFORM pg_advisory_xact_lock(231738832);

  -- An address already on the allowlist is somebody a member invited for
  -- real, possibly in the seconds between the callback and the click.
  -- Binding it is right; spending a launch seat on it is not, because the
  -- ceiling exists to bound strangers.
  --
  -- ``subject IS NULL`` is the same rule reef_person_bind enforces, and it
  -- is load-bearing rather than tidy: without it, anybody able to prove
  -- control of an address a member already signed in with would be handed
  -- that member's account.
  UPDATE persons SET subject = p_subject
   WHERE email = lower(p_email) AND subject IS NULL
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
  IF EXISTS (SELECT 1 FROM persons WHERE email = lower(p_email)) THEN
    RETURN;
  END IF;

  SELECT count(*) INTO taken FROM persons WHERE joined_open_door;
  IF taken >= p_seats THEN
    RETURN;
  END IF;

  RETURN QUERY
  INSERT INTO persons (id, email, subject, display_name, joined_open_door,
                       created_at)
  VALUES (gen_random_uuid(), lower(p_email), p_subject, p_display_name, true,
          LOCALTIMESTAMP)
  RETURNING id, email::text, display_name::text;
END
$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_member_faces(p_space uuid) RETURNS TABLE(person_id uuid, avatar_len int) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT p.id, octet_length(p.avatar_bytes)::int FROM persons p WHERE p.id IN (SELECT person_id FROM memberships WHERE space_id = p_space) AND p.avatar_bytes IS NOT NULL AND p_space IN (SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_member_avatar(p_space uuid, p_person uuid) RETURNS TABLE(avatar_mime text, avatar_bytes bytea) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$SELECT p.avatar_mime, p.avatar_bytes FROM persons p WHERE p.id = p_person AND p.id IN (SELECT person_id FROM memberships WHERE space_id = p_space) AND p.avatar_bytes IS NOT NULL AND p_space IN (SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_purge_write_tokens() RETURNS void LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$DELETE FROM used_write_tokens WHERE used_at < now() - interval '24 hours'$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_retire_links(p_engram uuid) RETURNS SETOF links LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$DECLARE target uuid;
            BEGIN
              target := NULLIF(current_setting('app.dream_space_id', true), '')::uuid;
              IF NOT EXISTS (SELECT 1 FROM dreams d JOIN spaces s ON s.id = target
                JOIN engrams e ON e.space_id = s.id WHERE e.id = p_engram
                AND d.id = NULLIF(current_setting('app.dream_id', true), '')::uuid
                AND d.person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND s.owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
                AND d.status = 'planning') THEN RAISE EXCEPTION 'dream_scope'; END IF;
              IF EXISTS (SELECT 1 FROM links l JOIN engrams e ON e.id = l.to_engram_id
                JOIN engrams p ON p.id = l.from_engram_id WHERE p.id = p_engram
                AND l.source = 'wikilink' AND l.status = 'active'
                AND NOT (l.target_text = ANY(COALESCE(p.reference_targets, '{}')))
                AND e.space_id <> target) THEN RAISE EXCEPTION USING ERRCODE = 'PDR01', MESSAGE = 'dream_link_scope'; END IF;
              RETURN QUERY UPDATE links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP
                FROM engrams p WHERE p.id = p_engram AND l.from_engram_id = p.id
                AND l.source = 'wikilink' AND l.status = 'active'
                AND NOT (l.target_text = ANY(COALESCE(p.reference_targets, '{}')))
                AND l.to_engram_id IN (SELECT id FROM engrams WHERE space_id = target)
                RETURNING l.*;
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_status(p_dream uuid) RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$BEGIN
              IF NOT EXISTS (SELECT 1 FROM dream_actions WHERE dream_id = p_dream
                AND space_id IN (SELECT space_id FROM memberships WHERE
                  person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = 'member')) THEN RETURN; END IF;
              UPDATE dreams SET status = CASE WHEN EXISTS (SELECT 1 FROM dream_actions
                WHERE dream_id = p_dream AND undone_at IS NULL) THEN 'partly_undone'
                ELSE 'undone' END WHERE id = p_dream AND EXISTS (SELECT 1 FROM dream_actions
                WHERE dream_id = p_dream AND undone_at IS NOT NULL);
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_remove(p_action uuid) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$DECLARE a dream_actions%ROWTYPE; current_version integer;
            BEGIN
              SELECT * INTO a FROM dream_actions WHERE id = p_action AND kind = 'create'
                AND undone_at IS NULL AND space_id IN (SELECT space_id FROM memberships
                WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = 'member') FOR UPDATE;
              IF NOT FOUND THEN RETURN false; END IF;
              SELECT version INTO current_version FROM engrams
                WHERE id = a.engram_id AND space_id = a.space_id FOR UPDATE;
              IF NOT FOUND OR current_version <> a.version_after THEN RETURN false; END IF;
              IF EXISTS (SELECT 1 FROM links l WHERE
                  (l.from_engram_id = a.engram_id OR l.to_engram_id = a.engram_id)
                  AND (l.status = 'active' OR NOT EXISTS (SELECT 1 FROM dream_actions da
                    WHERE da.dream_id = a.dream_id AND da.link_id = l.id AND da.undone_at IS NOT NULL)))
                OR EXISTS (SELECT 1 FROM attachments WHERE engram_id = a.engram_id)
              THEN RETURN false; END IF;
              DELETE FROM revisions WHERE engram_id = a.engram_id;
              DELETE FROM engrams WHERE id = a.engram_id;
              UPDATE spaces SET version = version + 1 WHERE id = a.space_id;
              UPDATE dream_actions SET undone_at = LOCALTIMESTAMP,
                undone_by = NULLIF(current_setting('app.person_id', true), '')::uuid, undo_note = 'undone' WHERE id = a.id;
              RETURN true;
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_dream_link(p_action uuid, p_undo boolean) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$DECLARE a dream_actions%ROWTYPE; changed integer;
            BEGIN
              SELECT * INTO a FROM dream_actions WHERE id = p_action
                AND space_id IN (SELECT space_id FROM memberships WHERE
                  person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = 'member');
              IF NOT FOUND OR a.undone_at IS NOT NULL THEN RETURN false; END IF;
              IF NOT p_undo AND NOT EXISTS (SELECT 1 FROM dreams WHERE
                id = a.dream_id AND person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND status = 'planning'
                AND id::text = current_setting('app.dream_id', true)
                AND a.space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid) THEN
                RETURN false;
              END IF;
              -- A row this dream inserted did not exist before it: undo
              -- removes it, so the links are exactly as before the dream.
              -- The journal keeps the action, and its link id, as history.
              IF p_undo AND a.link_status_before IS NULL THEN
                DELETE FROM links WHERE id = a.link_id AND version = a.version_after
                  AND from_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id)
                  AND to_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id);
                GET DIAGNOSTICS changed = ROW_COUNT;
                RETURN changed = 1;
              END IF;
              UPDATE links SET status = CASE WHEN p_undo THEN
                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END,
                superseded_at = CASE WHEN (CASE WHEN p_undo THEN
                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END)
                = 'active' THEN NULL ELSE LOCALTIMESTAMP END
              WHERE id = a.link_id AND version = CASE WHEN p_undo THEN
                a.version_after ELSE a.version_before END
                AND from_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id)
                AND to_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id);
              GET DIAGNOSTICS changed = ROW_COUNT;
              RETURN changed = 1;
            END$reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_allow_outside_model(p_space uuid, p_allow boolean) RETURNS boolean LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$UPDATE spaces SET allow_outside_model = p_allow
            WHERE id = p_space AND owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
            AND id IN (SELECT space_id FROM memberships WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid
              AND role = 'member') RETURNING true$reef$""",
]


async def forwards() -> MigrationManager:
    """Replace every helper in one transaction.

    :returns: configured migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed statements in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Restore the previous definitions in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
