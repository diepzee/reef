-- Take away the app role's right to make temporary tables.
--
-- Run once per database, as the role that owns the database or as a
-- superuser. Nobody else can change a privilege on a database: for any other
-- role the REVOKE below changes nothing, and the check after it then fails.
-- Idempotent, and it reads and writes no table.
--
--     psql "$OWNER_DATABASE_URL" -v ON_ERROR_STOP=1 \
--       -f scripts/provision_temp_right.sql
--
-- Why PUBLIC: Postgres gives every role the right to make temporary tables
-- in a new database, through a grant to PUBLIC. The app role holds no grant
-- of its own, so revoking from the app role alone changes nothing.
--
-- Nothing is granted back, because nothing needs it. Reef's code, its
-- migrations, Piccolo, asyncpg and pg_dump make no temporary tables. The
-- database's owner and superusers keep the right without a grant. The helper
-- owner (reef_authz) loses it with everybody else, and no helper makes a
-- temporary table.
--
-- A privilege on a database is not part of a pg_dump of that database. Run
-- this again on a database that was restored or created anew.
--
-- To undo:  GRANT TEMPORARY ON DATABASE <name> TO PUBLIC;
--
-- See docs/runbook.md, "No temporary tables for the app role".

DO $$
BEGIN
  EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database());
END
$$;

-- Fails loudly if the end state is wrong, rather than leaving the right in
-- place behind a warning nobody reads.
DO $$
DECLARE
  holder text;
BEGIN
  IF EXISTS (
    SELECT 1
    FROM pg_database d,
         aclexplode(COALESCE(d.datacl, acldefault('d', d.datdba))) a
    WHERE d.datname = current_database()
      AND a.grantee = 0
      AND a.privilege_type = 'TEMPORARY'
  ) THEN
    RAISE EXCEPTION
      'PUBLIC still holds TEMPORARY on %: run this as the database owner or a superuser',
      current_database();
  END IF;
  FOR holder IN
    SELECT rolname FROM pg_roles
    WHERE rolname IN ('reef_app', 'rif_app', 'reef_probe', 'rif_probe')
      AND has_database_privilege(rolname, current_database(), 'TEMPORARY')
  LOOP
    RAISE EXCEPTION '% can still make temporary tables in %: it owns the database, is a superuser, or holds a grant of its own',
      holder, current_database();
  END LOOP;
  RAISE NOTICE 'verified: no app role can make temporary tables in %', current_database();
END
$$;
