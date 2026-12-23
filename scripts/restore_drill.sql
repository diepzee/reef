-- Only run inside the disposable restored cluster.
BEGIN;
SELECT (SELECT count(*) FROM persons) AS persons,
       (SELECT count(*) FROM memberships) AS memberships,
       (SELECT count(*) FROM engrams) AS engrams,
       (SELECT count(*) FROM attachments) AS attachments;

-- Choose a principal with readable data and a populated, unrelated personal space.
SELECT m.person_id AS actor, m.space_id AS allowed, s.id AS denied
FROM memberships m CROSS JOIN spaces s
WHERE m.role = 'member' AND s.kind = 'personal'
AND EXISTS (SELECT FROM engrams WHERE space_id = m.space_id)
AND EXISTS (SELECT FROM engrams WHERE space_id = s.id)
AND NOT EXISTS (SELECT FROM memberships WHERE person_id=m.person_id AND space_id=s.id)
LIMIT 1
\gset
-- Require populated file data on both sides as well.
SELECT m.person_id AS reader, m.space_id AS own_files, s.id AS other_files
FROM memberships m CROSS JOIN spaces s
WHERE m.role = 'member' AND s.kind = 'personal'
AND EXISTS (SELECT FROM attachments WHERE space_id = m.space_id)
AND EXISTS (SELECT FROM attachments WHERE space_id = s.id)
AND NOT EXISTS (SELECT FROM memberships WHERE person_id=m.person_id AND space_id=s.id)
LIMIT 1
\gset
-- The app's login in this dump: reef_app, or rif_app before RUG-209.
SELECT CASE WHEN has_table_privilege('reef_app', 'engrams', 'SELECT')
            THEN 'reef_app' ELSE 'rif_app' END AS app_role
\gset
SET LOCAL ROLE :"app_role";
SELECT 1 / (NOT EXISTS (SELECT FROM engrams) AND NOT EXISTS (SELECT FROM memberships)
            AND NOT EXISTS (SELECT FROM attachments))::int AS anonymous_denied;
SET LOCAL app.person_id = :'actor';
SELECT 1 / (EXISTS (SELECT FROM engrams WHERE space_id=:'allowed')
            AND EXISTS (SELECT FROM memberships WHERE space_id=:'allowed')
            AND NOT EXISTS (SELECT FROM memberships WHERE space_id=:'denied')
            AND NOT EXISTS (SELECT FROM engrams WHERE space_id=:'denied'))::int AS isolated;
SET LOCAL app.person_id = :'reader';
SELECT 1 / (EXISTS (SELECT FROM attachments WHERE space_id=:'own_files')
            AND NOT EXISTS (SELECT FROM attachments WHERE space_id=:'other_files'))::int AS files_isolated;
ROLLBACK;
