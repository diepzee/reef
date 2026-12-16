"""Keep first-drop slot history and protect allowance claims."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-16T13:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Jumpstart retries and protected claims"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE jumpstart_batches ADD COLUMN uploaded_items INTEGER[] NOT NULL DEFAULT '{}'",
    "CREATE TABLE jumpstart_embedding_slots (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), batch_id UUID NOT NULL REFERENCES jumpstart_batches(id) ON DELETE CASCADE ON UPDATE CASCADE, item INTEGER NOT NULL)",
    # The application owner backfills every person while holding DDL locks.
    # Both RLS switches are restored before this atomic transaction commits.
    "ALTER TABLE jumpstart_batches DISABLE ROW LEVEL SECURITY",
    "ALTER TABLE attachments DISABLE ROW LEVEL SECURITY",
    "UPDATE jumpstart_batches b SET uploaded_items = ARRAY(SELECT a.jumpstart_item FROM attachments a WHERE a.jumpstart_batch = b.id AND a.status = 'ready')",
    "INSERT INTO jumpstart_embedding_slots (batch_id, item) SELECT jumpstart_batch, jumpstart_item FROM attachments WHERE jumpstart_batch IS NOT NULL AND jumpstart_embedding_spent",
    "ALTER TABLE attachments ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE jumpstart_batches ENABLE ROW LEVEL SECURITY",
    "CREATE INDEX IF NOT EXISTS jumpstart_batches_person_id ON jumpstart_batches (person_id)",
    "ALTER TABLE jumpstart_embedding_slots ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE jumpstart_embedding_slots FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS jumpstart_slot_owner ON jumpstart_embedding_slots",
    "CREATE POLICY jumpstart_slot_owner ON jumpstart_embedding_slots USING (batch_id IN (SELECT id FROM jumpstart_batches)) WITH CHECK (batch_id IN (SELECT id FROM jumpstart_batches))",
    "CREATE UNIQUE INDEX IF NOT EXISTS jumpstart_embedding_slot ON jumpstart_embedding_slots (batch_id, item)",
    "ALTER TABLE jumpstart_batches ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE jumpstart_batches FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS jumpstart_owner ON jumpstart_batches",
    "CREATE POLICY jumpstart_owner ON jumpstart_batches USING (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid) WITH CHECK (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)",
    "CREATE UNIQUE INDEX IF NOT EXISTS jumpstart_attachment_item ON attachments (jumpstart_batch, jumpstart_item) WHERE jumpstart_batch IS NOT NULL",
    "ALTER TABLE jumpstart_batches DROP CONSTRAINT IF EXISTS jumpstart_bonus_sane",
    "ALTER TABLE jumpstart_batches ADD CONSTRAINT jumpstart_bonus_sane CHECK (bonus_pages BETWEEN 0 AND 10000)",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO reef_app; GRANT SELECT, INSERT ON jumpstart_embedding_slots TO reef_app; REVOKE UPDATE (jumpstart_first_batch) ON persons FROM reef_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO reef; GRANT SELECT, INSERT ON jumpstart_embedding_slots TO reef; REVOKE UPDATE (jumpstart_first_batch) ON persons FROM reef; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO reef_probe; GRANT SELECT, INSERT ON jumpstart_embedding_slots TO reef_probe; REVOKE UPDATE (jumpstart_first_batch) ON persons FROM reef_probe; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO rif_app; GRANT SELECT, INSERT ON jumpstart_embedding_slots TO rif_app; REVOKE UPDATE (jumpstart_first_batch) ON persons FROM rif_app; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO rif; GRANT SELECT, INSERT ON jumpstart_embedding_slots TO rif; REVOKE UPDATE (jumpstart_first_batch) ON persons FROM rif; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO rif_probe; GRANT SELECT, INSERT ON jumpstart_embedding_slots TO rif_probe; REVOKE UPDATE (jumpstart_first_batch) ON persons FROM rif_probe; END IF; END $do$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT UPDATE (jumpstart_first_batch) ON persons TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT UPDATE ON jumpstart_batches TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT, DELETE ON jumpstart_embedding_slots TO %I', authz); END $authz$",
    "CREATE OR REPLACE FUNCTION public.reef_claim_jumpstart(p_file uuid) RETURNS void LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\nDECLARE\n    batch uuid;\n    slot integer;\nBEGIN\n    SELECT b.id, a.jumpstart_item INTO batch, slot\n      FROM public.attachments a\n      JOIN public.jumpstart_batches b ON b.id = a.jumpstart_batch\n      JOIN public.spaces s ON s.id = a.space_id\n     WHERE a.id = p_file AND a.status = 'ready'\n       AND b.person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND b.removed_at IS NULL\n       AND s.kind = 'personal' AND s.owner_person_id = NULLIF(current_setting('app.person_id', true), '')::uuid\n     FOR NO KEY UPDATE OF b;\n    IF batch IS NULL THEN\n        RAISE EXCEPTION 'not an owned ready drop file' USING ERRCODE = '42501';\n    END IF;\n    UPDATE public.persons SET jumpstart_first_batch = batch\n     WHERE id = NULLIF(current_setting('app.person_id', true), '')::uuid AND jumpstart_first_batch IS NULL;\n    UPDATE public.jumpstart_batches SET uploaded_items = array_append(uploaded_items, slot)\n     WHERE id = batch AND NOT slot = ANY(uploaded_items);\nEND\n$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_claim_jumpstart(p_file uuid) OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_claim_jumpstart(p_file uuid) FROM PUBLIC",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON persons TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON attachments TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON spaces TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON jumpstart_batches TO %I', authz); END $authz$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_claim_jumpstart(p_file uuid) TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_claim_jumpstart(p_file uuid) TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_claim_jumpstart(p_file uuid) TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_claim_jumpstart(p_file uuid) TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_claim_jumpstart(p_file uuid) TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_claim_jumpstart(p_file uuid) TO rif_probe'; END IF; END $do$",
    "CREATE OR REPLACE FUNCTION public.reef_jumpstart_test_reset() RETURNS timestamptz LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\nDECLARE stamp timestamptz;\nBEGIN\n    stamp := public.reef_test_account_reset();\n    UPDATE public.persons SET jumpstart_first_batch = NULL WHERE id = NULLIF(current_setting('app.person_id', true), '')::uuid;\n    UPDATE public.jumpstart_batches\n       SET bonus_pages = 0, uploaded_items = '{}',\n           removed_at = LOCALTIMESTAMP, manifest = '[]'\n     WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid;\n    DELETE FROM public.jumpstart_embedding_slots\n     WHERE batch_id IN (SELECT id FROM public.jumpstart_batches WHERE person_id = NULLIF(current_setting('app.person_id', true), '')::uuid);\n    RETURN stamp;\nEND\n$reef$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('ALTER FUNCTION public.reef_jumpstart_test_reset() OWNER TO %I', authz); END $authz$",
    "REVOKE ALL ON FUNCTION public.reef_jumpstart_test_reset() FROM PUBLIC",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON persons TO %I', authz); END $authz$",
    "DO $authz$ DECLARE authz text := COALESCE((SELECT rolname FROM pg_roles WHERE rolname = 'reef_authz'), (SELECT rolname FROM pg_roles WHERE rolname = 'rif_authz'), 'reef_authz'); BEGIN EXECUTE format('GRANT SELECT ON jumpstart_batches TO %I', authz); END $authz$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_jumpstart_test_reset() TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_jumpstart_test_reset() TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_jumpstart_test_reset() TO reef_probe'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_jumpstart_test_reset() TO rif_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_jumpstart_test_reset() TO rif'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rif_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_jumpstart_test_reset() TO rif_probe'; END IF; END $do$",
]


async def forwards() -> MigrationManager:
    """Install the frozen slot history and guarded claim helpers.

    :returns: the atomic migration
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the schema changes in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(run)
    return manager
