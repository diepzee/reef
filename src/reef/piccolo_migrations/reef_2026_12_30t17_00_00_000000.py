"""Private, bounded shared-note reuse and aggregate-only reporting."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-30T17:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Explicit shared-note acceptance, weekly reuse and helpfulness"

TABLES = [
    """CREATE TABLE IF NOT EXISTS shared_invitations (
 id uuid PRIMARY KEY, person_id uuid NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
 inviter_id uuid NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
 contributor_id uuid NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
 space_id uuid NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
 note_id uuid NOT NULL REFERENCES engrams(id) ON DELETE CASCADE,
 offered timestamp NOT NULL, accepted timestamp, first_reuse timestamp, returned timestamp
)""",
    """CREATE TABLE IF NOT EXISTS shared_note_weeks (
 id uuid PRIMARY KEY, person_id uuid NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
 contributor_id uuid NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
 space_id uuid NOT NULL REFERENCES spaces(id) ON DELETE CASCADE,
 note_id uuid NOT NULL REFERENCES engrams(id) ON DELETE CASCADE,
 week timestamp NOT NULL, opened timestamp NOT NULL,
 version integer NOT NULL, confirmed timestamp, declined timestamp
)""",
]
FUNCTIONS = [
    """CREATE OR REPLACE FUNCTION public.reef_shared_offer(n uuid, recipient uuid)
RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE actor uuid := NULLIF(current_setting('app.person_id', true), '')::uuid;
 s uuid; contributor uuid;
BEGIN
 SELECT e.space_id INTO s FROM public.engrams e JOIN public.spaces sp ON sp.id=e.space_id
 WHERE e.id=n AND sp.kind='shared' AND sp.owner_person_id=actor AND e.path NOT LIKE 'meta/%';
 IF s IS NULL OR recipient=actor OR NOT EXISTS
 (SELECT 1 FROM public.memberships m WHERE m.space_id=s AND m.person_id=recipient) THEN RETURN false; END IF;
 SELECT r.author_id INTO contributor FROM public.revisions r WHERE r.engram_id=n
 ORDER BY r.created_at, r.id LIMIT 1;
 IF contributor IS NULL OR contributor=recipient OR EXISTS
 (SELECT 1 FROM public.test_accounts t WHERE t.person_id IN (actor, recipient, contributor)) THEN RETURN false; END IF;
 INSERT INTO public.shared_invitations(id,person_id,inviter_id,contributor_id,space_id,note_id,offered)
 VALUES(gen_random_uuid(),recipient,actor,contributor,s,n,clock_timestamp() AT TIME ZONE 'UTC')
 ON CONFLICT(person_id,note_id) DO NOTHING;
 RETURN true;
END $reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_shared_action(n uuid, action text, expected_version integer)
RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $reef$
DECLARE actor uuid := NULLIF(current_setting('app.person_id', true), '')::uuid;
 s uuid; contributor uuid; v integer; stamp timestamp := clock_timestamp() AT TIME ZONE 'UTC';
 changed integer;
BEGIN
 IF action NOT IN ('accept','open','helpful','not_helpful') THEN RETURN false; END IF;
 SELECT e.space_id,e.version INTO s,v FROM public.engrams e JOIN public.spaces sp ON sp.id=e.space_id
 JOIN public.memberships m ON m.space_id=sp.id AND m.person_id=actor
 WHERE e.id=n AND sp.kind='shared' AND e.path NOT LIKE 'meta/%';
 IF s IS NULL THEN RETURN false; END IF;
 SELECT r.author_id INTO contributor FROM public.revisions r WHERE r.engram_id=n
 ORDER BY r.created_at, r.id LIMIT 1;
 IF contributor IS NULL OR contributor=actor OR EXISTS
 (SELECT 1 FROM public.test_accounts t WHERE t.person_id IN (actor, contributor)) THEN RETURN false; END IF;
 IF action IN ('accept','open') THEN
   IF action='accept' THEN
     UPDATE public.shared_invitations SET accepted=coalesce(accepted,stamp)
     WHERE person_id=actor AND note_id=n AND offered >= stamp-interval '90 days';
   END IF;
   UPDATE public.shared_invitations SET
     returned=CASE WHEN stamp::date>first_reuse::date AND stamp<first_reuse+interval '28 days'
       THEN coalesce(returned,stamp) ELSE returned END,
     first_reuse=CASE WHEN stamp<offered+interval '28 days' THEN coalesce(first_reuse,stamp) ELSE first_reuse END
   WHERE person_id=actor AND note_id=n AND offered>=stamp-interval '90 days';
   INSERT INTO public.shared_note_weeks(id,person_id,contributor_id,space_id,note_id,week,opened,version)
   VALUES(gen_random_uuid(),actor,contributor,s,n,date_trunc('week',stamp),stamp,v)
   ON CONFLICT(person_id,note_id,week) DO UPDATE SET version=
     CASE WHEN shared_note_weeks.confirmed IS NULL AND shared_note_weeks.declined IS NULL
       THEN EXCLUDED.version ELSE shared_note_weeks.version END;
   RETURN true;
 END IF;
 IF expected_version IS NULL OR v<>expected_version THEN RETURN false; END IF;
 UPDATE public.shared_note_weeks SET
   confirmed=CASE WHEN action='helpful' THEN stamp ELSE confirmed END,
   declined=CASE WHEN action='not_helpful' THEN stamp ELSE declined END
 WHERE person_id=actor AND note_id=n AND week=date_trunc('week',stamp)
 AND version=expected_version AND confirmed IS NULL AND declined IS NULL;
 GET DIAGNOSTICS changed = ROW_COUNT;
 RETURN changed=1;
END $reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_purge_shared_reuse() RETURNS void
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
 DELETE FROM public.shared_note_weeks WHERE week < (now() AT TIME ZONE 'UTC')-interval '90 days';
 DELETE FROM public.shared_invitations WHERE offered < (now() AT TIME ZONE 'UTC')-interval '90 days';
END $reef$""",
    """CREATE OR REPLACE FUNCTION public.reef_shared_reuse_weeks()
RETURNS TABLE(week date, unit text, stage text, complete boolean, reached bigint,
 denominator bigint, pending bigint, pct numeric, median_seconds numeric,
 evidence text, availability text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
WITH clock AS (SELECT now() AT TIME ZONE 'UTC' AS stamp),
weeks AS (SELECT generate_series(date_trunc('week',stamp)-interval '11 weeks',
 date_trunc('week',stamp),interval '1 week')::date AS week FROM clock),
uses AS (SELECT u.* FROM public.shared_note_weeks u,clock
 WHERE u.week >= date_trunc('week',stamp)-interval '11 weeks' AND u.opened<=stamp
 AND NOT EXISTS(SELECT 1 FROM public.test_accounts t WHERE t.person_id IN (u.person_id,u.contributor_id))),
offers AS (SELECT i.* FROM public.shared_invitations i,clock
 WHERE i.offered >= date_trunc('week',stamp)-interval '11 weeks' AND i.offered<=stamp
 AND NOT EXISTS(SELECT 1 FROM public.test_accounts t WHERE t.person_id IN (i.person_id,i.inviter_id,i.contributor_id))),
cohort AS (SELECT i.*,i.first_reuse AS first_open FROM offers i),
weekly AS (SELECT w.week, count(DISTINCT (u.space_id,u.note_id)) FILTER(WHERE u.id IS NOT NULL) AS opened,
 count(DISTINCT (u.space_id,u.note_id)) FILTER(WHERE u.confirmed IS NOT NULL) AS helped,
 count(DISTINCT (u.space_id,u.note_id)) FILTER(WHERE u.declined IS NOT NULL) AS declined,
 count(u.id) AS readers,count(u.confirmed) AS confirmations,count(u.declined) AS negatives,
 count(DISTINCT u.space_id) AS spaces FROM weeks w LEFT JOIN uses u ON u.week=w.week GROUP BY w.week),
invites AS (SELECT w.week,count(c.id) AS offered,
 count(c.id) FILTER(WHERE c.accepted<c.offered+interval '28 days') AS accepted,
 count(c.first_open) AS reused,
 count(c.first_open) FILTER(WHERE c.first_open+interval '28 days'<=clock.stamp) AS matured,
 count(c.first_open) FILTER(WHERE c.first_open+interval '28 days'>clock.stamp) AS pending,
 count(c.id) FILTER(WHERE c.returned IS NOT NULL AND c.first_open+interval '28 days'<=clock.stamp) AS retained,
 round((percentile_cont(0.5) WITHIN GROUP(ORDER BY extract(epoch FROM c.first_open-c.offered)))::numeric,1) AS seconds
 FROM weeks w CROSS JOIN clock LEFT JOIN cohort c ON date_trunc('week',c.offered)=w.week GROUP BY w.week)
SELECT w.week,m.unit,m.stage, clock.stamp>=w.week+interval '7 days',
 CASE WHEN w.opened>0 THEN m.reached END, CASE WHEN w.opened>0 THEN m.denominator END,
 NULL::bigint, CASE WHEN w.opened>0 THEN round(100.0*m.reached/nullif(m.denominator,0),1) END,
 NULL::numeric,m.evidence,CASE WHEN w.opened>0 THEN 'instrumented_flow_only' ELSE 'no_observations' END
FROM weekly w CROSS JOIN clock CROSS JOIN LATERAL(VALUES
 ('shared_note_space_week','deliberate_reopen',w.opened,NULL::bigint,'explicit_open_proxy'),
 ('reader_note_week','confirmed_helpful',w.confirmations,w.readers,'explicit_self_report'),
 ('reader_note_week','not_helpful',w.negatives,w.readers,'explicit_self_report'),
 ('shared_note_space_week','notes_with_confirmation',w.helped,w.opened,'explicit_self_report'),
 ('shared_space_week','active_shared_spaces',w.spaces,NULL::bigint,'explicit_open_proxy')
) m(unit,stage,reached,denominator,evidence)
UNION ALL
SELECT i.week,'recipient_note_offer',m.stage,
 clock.stamp>=i.week+CASE WHEN m.stage='retained_recipient' THEN interval '63 days' ELSE interval '35 days' END,
 CASE WHEN i.offered>0 THEN m.reached END, CASE WHEN i.offered>0 THEN m.denominator END,
 CASE WHEN m.stage='retained_recipient' AND i.offered>0 THEN i.pending END,
 CASE WHEN i.offered>0 THEN round(100.0*m.reached/nullif(m.denominator,0),1) END,
 CASE WHEN m.stage='first_reuse' THEN i.seconds END,m.evidence,
 CASE WHEN i.offered>0 THEN 'instrumented_flow_only' ELSE 'no_observations' END
FROM invites i CROSS JOIN clock CROSS JOIN LATERAL(VALUES
 ('invitation_offered',i.offered,i.offered,'explicit_owner_confirmation'),
 ('invite_accepted',i.accepted,i.offered,'explicit_recipient_open'),
 ('first_reuse',i.reused,i.offered,'explicit_open_proxy'),
 ('retained_recipient',i.retained,i.matured,'different_utc_day_open_proxy')
) m(stage,reached,denominator,evidence)
UNION ALL SELECT w.week,'unavailable',s.stage,false,NULL::bigint,NULL::bigint,NULL::bigint,
 NULL::numeric,NULL::numeric,'unavailable','not_instrumented' FROM weeks w CROSS JOIN
 (VALUES('invitation_delivered'),('helpful_from_snippet'),('all_shared_note_navigation')) s(stage)
ORDER BY 1 DESC,2,3
$reef$""",
]
SIGNATURES = (
    "reef_shared_offer(uuid,uuid)",
    "reef_shared_action(uuid,text,integer)",
    "reef_purge_shared_reuse()",
    "reef_shared_reuse_weeks()",
)
POLICIES = [
    "CREATE UNIQUE INDEX IF NOT EXISTS shared_invitations_pair ON shared_invitations(person_id,note_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS shared_note_weeks_pair ON shared_note_weeks(person_id,note_id,week)",
    "CREATE INDEX IF NOT EXISTS shared_invitations_retention ON shared_invitations(offered)",
    "CREATE INDEX IF NOT EXISTS shared_note_weeks_retention ON shared_note_weeks(week)",
    *[
        statement
        for table in ("shared_invitations", "shared_note_weeks")
        for statement in (
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
            f"DROP POLICY IF EXISTS private_self ON {table}",
            f"CREATE POLICY private_self ON {table} FOR SELECT USING (person_id=NULLIF(current_setting('app.person_id',true),'')::uuid)",
            f"GRANT SELECT,INSERT,UPDATE,DELETE ON {table} TO reef_authz",
            *[
                f"DO $grant$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN GRANT SELECT ON {table} TO {role}; END IF; END $grant$"
                for role in ("reef_app", "reef", "reef_probe")
            ],
        )
    ],
    *[
        statement
        for signature in SIGNATURES
        for statement in (
            f"ALTER FUNCTION public.{signature} OWNER TO reef_authz",
            f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC",
            *[
                f"DO $grant$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN GRANT EXECUTE ON FUNCTION public.{signature} TO {role}; END IF; END $grant$"
                for role in ("reef_app", "reef", "reef_probe")
            ],
        )
    ],
]
STATEMENTS = ["SET LOCAL lock_timeout='5s'", *TABLES, *FUNCTIONS, *POLICIES]
BACKWARDS = [
    *[f"DROP FUNCTION IF EXISTS public.{name}" for name in SIGNATURES],
    "DROP TABLE IF EXISTS shared_note_weeks",
    "DROP TABLE IF EXISTS shared_invitations",
]


async def forwards() -> MigrationManager:
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
