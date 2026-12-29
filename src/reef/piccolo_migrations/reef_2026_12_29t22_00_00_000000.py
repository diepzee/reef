"""Five decimal GB per owner, across all owned spaces."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-29T22:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "Atomic storage accounting and 5 GB owner allowance"

# Frozen DDL: future runtime changes must not rewrite this migration.
STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE TABLE account_storage (id UUID PRIMARY KEY DEFAULT gen_random_uuid(), person_id UUID NOT NULL UNIQUE REFERENCES persons(id) ON DELETE CASCADE ON UPDATE CASCADE, used_bytes BIGINT NOT NULL DEFAULT 0, limit_bytes BIGINT NOT NULL DEFAULT 5000000000)",
    "ALTER TABLE spaces ADD COLUMN storage_bytes BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE items ADD COLUMN storage_bytes BIGINT NOT NULL DEFAULT 0",
    "ALTER TABLE account_storage ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE account_storage FORCE ROW LEVEL SECURITY",
    "DROP POLICY IF EXISTS storage_own ON account_storage",
    "CREATE POLICY storage_own ON account_storage FOR SELECT USING (person_id = NULLIF(current_setting('app.person_id', true), '')::uuid)",
    "ALTER TABLE account_storage DROP CONSTRAINT IF EXISTS storage_nonnegative",
    "ALTER TABLE account_storage ADD CONSTRAINT storage_nonnegative CHECK (used_bytes >= 0 AND limit_bytes >= 0)",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON account_storage TO reef_authz",
    "GRANT SELECT ON engrams, attachments, artifacts, artifact_versions, artifact_data, artifact_comments TO reef_authz",
    "GRANT SELECT, UPDATE (storage_bytes) ON spaces, items TO reef_authz",
    "CREATE OR REPLACE FUNCTION public.reef_storage_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF NEW.used_bytes > COALESCE(OLD.used_bytes, 0) AND NEW.used_bytes > NEW.limit_bytes THEN\n                RAISE EXCEPTION 'The account that owns this space has no room for this addition. Free some storage, then try again. Existing content is still available.'\n                    USING ERRCODE = '23514', CONSTRAINT = 'reef_storage_limit';\n            END IF;\n            RETURN NEW;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_storage_guard() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_storage_guard() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS storage_guard ON account_storage",
    "CREATE TRIGGER storage_guard BEFORE INSERT OR UPDATE OF used_bytes ON account_storage FOR EACH ROW EXECUTE FUNCTION reef_storage_guard()",
    "CREATE OR REPLACE FUNCTION public.reef_storage_charge(p_person uuid, p_delta bigint) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            INSERT INTO public.account_storage (id, person_id, used_bytes, limit_bytes)\n                VALUES (gen_random_uuid(), p_person, 0, 5000000000)\n                ON CONFLICT (person_id) DO NOTHING;\n            UPDATE public.account_storage SET used_bytes = used_bytes + p_delta WHERE person_id = p_person;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_storage_charge(p_person uuid, p_delta bigint) OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_storage_charge(p_person uuid, p_delta bigint) FROM PUBLIC",
    "CREATE OR REPLACE FUNCTION public.reef_storage_space() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF TG_OP = 'DELETE' THEN\n                PERFORM public.reef_storage_charge(OLD.owner_person_id, -OLD.storage_bytes);\n                RETURN OLD;\n            ELSIF TG_OP = 'INSERT' THEN\n                PERFORM public.reef_storage_charge(NEW.owner_person_id, NEW.storage_bytes);\n            ELSIF OLD.owner_person_id = NEW.owner_person_id THEN\n                PERFORM public.reef_storage_charge(NEW.owner_person_id, NEW.storage_bytes - OLD.storage_bytes);\n            ELSE\n                PERFORM public.reef_storage_charge(OLD.owner_person_id, -OLD.storage_bytes);\n                PERFORM public.reef_storage_charge(NEW.owner_person_id, NEW.storage_bytes);\n            END IF;\n            RETURN NEW;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_storage_space() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_storage_space() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS storage_space ON spaces",
    "CREATE TRIGGER storage_space AFTER INSERT OR UPDATE OF storage_bytes, owner_person_id ON spaces FOR EACH ROW EXECUTE FUNCTION reef_storage_space()",
    "DROP TRIGGER IF EXISTS storage_space_delete ON spaces",
    "CREATE TRIGGER storage_space_delete BEFORE DELETE ON spaces FOR EACH ROW EXECUTE FUNCTION reef_storage_space()",
    "CREATE OR REPLACE FUNCTION public.reef_storage_size(p_id uuid, p_kind text) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        DECLARE result bigint;\n        BEGIN\n            IF p_kind = 'file' THEN\n                SELECT CASE WHEN status IN ('pending', 'ready') THEN byte_size ELSE 0 END INTO result\n                    FROM public.attachments WHERE id = p_id;\n            ELSIF p_kind = 'engram' THEN\n                SELECT octet_length(body)::bigint INTO result FROM public.engrams WHERE id = p_id;\n            ELSE\n                SELECT COALESCE((SELECT octet_length(v.source)::bigint FROM public.artifact_versions v\n                        WHERE v.artifact_id = a.id AND v.number <= a.version ORDER BY v.number DESC LIMIT 1), 0)\n                    + COALESCE((SELECT sum(octet_length(d.key)::bigint + octet_length(d.value)) FROM public.artifact_data d WHERE d.artifact_id = a.id), 0)\n                    + COALESCE((SELECT sum(octet_length(c.text)::bigint + COALESCE(octet_length(c.quote), 0)) FROM public.artifact_comments c WHERE c.artifact_id = a.id), 0)\n                    INTO result FROM public.artifacts a WHERE a.id = p_id;\n            END IF;\n            RETURN COALESCE(result, 0);\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_storage_size(p_id uuid, p_kind text) OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_storage_size(p_id uuid, p_kind text) FROM PUBLIC",
    "CREATE OR REPLACE FUNCTION public.reef_storage_item() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n            IF TG_OP = 'INSERT' THEN\n                UPDATE public.spaces SET storage_bytes = storage_bytes + NEW.storage_bytes WHERE id = NEW.space_id;\n            ELSIF TG_OP = 'DELETE' THEN\n                UPDATE public.spaces SET storage_bytes = storage_bytes - OLD.storage_bytes WHERE id = OLD.space_id;\n            ELSIF OLD.space_id = NEW.space_id THEN\n                UPDATE public.spaces SET storage_bytes = storage_bytes + NEW.storage_bytes - OLD.storage_bytes WHERE id = NEW.space_id;\n            ELSE\n                UPDATE public.spaces SET storage_bytes = storage_bytes - OLD.storage_bytes WHERE id = OLD.space_id;\n                UPDATE public.spaces SET storage_bytes = storage_bytes + NEW.storage_bytes WHERE id = NEW.space_id;\n            END IF;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_storage_item() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_storage_item() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS storage_item ON items",
    "CREATE TRIGGER storage_item AFTER INSERT OR DELETE OR UPDATE OF storage_bytes, space_id ON items FOR EACH ROW EXECUTE FUNCTION reef_storage_item()",
    "CREATE OR REPLACE FUNCTION public.reef_storage_content() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n        DECLARE target uuid; item_kind text; amount bigint;\n        BEGIN\n            IF TG_ARGV[0] = 'child' THEN\n                IF TG_OP = 'DELETE' THEN target := OLD.artifact_id; ELSE target := NEW.artifact_id; END IF;\n            ELSE\n                IF TG_OP = 'DELETE' THEN target := OLD.id; ELSE target := NEW.id; END IF;\n            END IF;\n            SELECT kind INTO item_kind FROM public.items WHERE id = target FOR UPDATE;\n            IF FOUND THEN\n                amount := public.reef_storage_size(target, item_kind);\n                UPDATE public.items SET storage_bytes = amount WHERE id = target AND storage_bytes <> amount;\n            END IF;\n            RETURN NULL;\n        END\n        $reef$",
    "ALTER FUNCTION public.reef_storage_content() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_storage_content() FROM PUBLIC",
    "DROP TRIGGER IF EXISTS zz_storage_content ON attachments",
    "CREATE TRIGGER zz_storage_content AFTER INSERT OR UPDATE OF byte_size, status ON attachments FOR EACH ROW EXECUTE FUNCTION reef_storage_content('item')",
    "DROP TRIGGER IF EXISTS zz_storage_content ON engrams",
    "CREATE TRIGGER zz_storage_content AFTER INSERT OR UPDATE OF body ON engrams FOR EACH ROW EXECUTE FUNCTION reef_storage_content('item')",
    "DROP TRIGGER IF EXISTS zz_storage_content ON artifacts",
    "CREATE TRIGGER zz_storage_content AFTER INSERT OR UPDATE OF version ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_storage_content('item')",
    "DROP TRIGGER IF EXISTS zz_storage_content ON artifact_versions",
    "CREATE TRIGGER zz_storage_content AFTER INSERT OR UPDATE OR DELETE ON artifact_versions FOR EACH ROW EXECUTE FUNCTION reef_storage_content('child')",
    "DROP TRIGGER IF EXISTS zz_storage_content ON artifact_data",
    "CREATE TRIGGER zz_storage_content AFTER INSERT OR UPDATE OR DELETE ON artifact_data FOR EACH ROW EXECUTE FUNCTION reef_storage_content('child')",
    "DROP TRIGGER IF EXISTS zz_storage_content ON artifact_comments",
    "CREATE TRIGGER zz_storage_content AFTER INSERT OR UPDATE OR DELETE ON artifact_comments FOR EACH ROW EXECUTE FUNCTION reef_storage_content('child')",
    "CREATE OR REPLACE FUNCTION public.reef_expire_upload_reservations() RETURNS bigint LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$\n            WITH expired AS (\n                UPDATE public.attachments SET status = 'failed'\n                WHERE status = 'pending' AND created_at < (clock_timestamp() AT TIME ZONE 'UTC') - interval '24 hours'\n                RETURNING id\n            ) SELECT count(*)::bigint FROM expired\n        $reef$",
    "ALTER FUNCTION public.reef_expire_upload_reservations() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_expire_upload_reservations() FROM PUBLIC",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_app') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_expire_upload_reservations() TO reef_app'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_expire_upload_reservations() TO reef'; END IF; END $do$",
    "DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reef_probe') THEN EXECUTE 'GRANT EXECUTE ON FUNCTION public.reef_expire_upload_reservations() TO reef_probe'; END IF; END $do$",
    "GRANT UPDATE (status) ON attachments TO reef_authz",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='reef_app') THEN REVOKE ALL ON account_storage FROM reef_app; GRANT SELECT ON account_storage TO reef_app; END IF; END $$",
    "DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='reef_probe') THEN REVOKE ALL ON account_storage FROM reef_probe; GRANT SELECT ON account_storage TO reef_probe; END IF; END $$",
    "ALTER TABLE account_storage DISABLE TRIGGER storage_guard",
    "CREATE OR REPLACE FUNCTION public.reef_storage_backfill() RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$BEGIN\n    UPDATE public.attachments SET status='failed' WHERE status='pending'\n        AND created_at < (clock_timestamp() AT TIME ZONE 'UTC') - interval '24 hours';\n    INSERT INTO public.account_storage (id, person_id, used_bytes, limit_bytes)\n        SELECT gen_random_uuid(), id, 0, 5000000000 FROM public.persons ON CONFLICT (person_id) DO NOTHING;\n    UPDATE public.items SET storage_bytes=public.reef_storage_size(id, kind);\n END$reef$",
    "ALTER FUNCTION public.reef_storage_backfill() OWNER TO reef_authz",
    "REVOKE ALL ON FUNCTION public.reef_storage_backfill() FROM PUBLIC",
    "GRANT EXECUTE ON FUNCTION reef_storage_backfill() TO CURRENT_USER",
    "SELECT reef_storage_backfill()",
    "DROP FUNCTION reef_storage_backfill()",
    "ALTER TABLE account_storage ENABLE TRIGGER storage_guard",
]


BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "DROP FUNCTION reef_storage_content() CASCADE",
    "DROP FUNCTION reef_storage_item() CASCADE",
    "DROP FUNCTION reef_storage_space() CASCADE",
    "DROP FUNCTION reef_storage_guard() CASCADE",
    "DROP FUNCTION reef_storage_charge(uuid, bigint)",
    "DROP FUNCTION reef_storage_size(uuid, text)",
    "DROP FUNCTION reef_expire_upload_reservations()",
    "ALTER TABLE items DROP COLUMN storage_bytes",
    "ALTER TABLE spaces DROP COLUMN storage_bytes",
    "DROP TABLE account_storage",
]


async def forwards() -> MigrationManager:
    """Install and backfill without refusing existing over-limit accounts."""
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
