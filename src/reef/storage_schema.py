"""Atomic owner quotas, maintained with content in the same transaction.

Each item's current payload counts once. History, extracted text and internal
copies do not count. Pending files reserve bytes before the object-store write.
Item -> space -> account updates lock real rows: concurrent writers cannot spend
the same remaining bytes. Ownership changes take the same space row lock.
"""

from reef.rls import HELPER_SEARCH_PATH, PRINCIPAL, _for_authz, _function_ddl
from reef.share_schema import _trigger

DEFAULT_LIMIT = 5_000_000_000


def _private_function(signature: str, returns: str, body: str) -> list[str]:
    """Create a helper callable only by the trigger owner, never the app."""
    return [
        f"CREATE OR REPLACE FUNCTION public.{signature} RETURNS {returns} LANGUAGE plpgsql SECURITY DEFINER SET search_path = {HELPER_SEARCH_PATH} AS $reef${body}$reef$",
        _for_authz(f"ALTER FUNCTION public.{signature} OWNER TO %I"),
        f"REVOKE ALL ON FUNCTION public.{signature} FROM PUBLIC",
    ]


def storage_statements() -> list[str]:
    """Install counters after items and all content tables exist."""
    statements = [
        "ALTER TABLE account_storage ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE account_storage FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS storage_own ON account_storage",
        f"CREATE POLICY storage_own ON account_storage FOR SELECT USING (person_id = {PRINCIPAL})",
        "ALTER TABLE account_storage DROP CONSTRAINT IF EXISTS storage_nonnegative",
        "ALTER TABLE account_storage ADD CONSTRAINT storage_nonnegative CHECK (used_bytes >= 0 AND limit_bytes >= 0)",
        _for_authz("GRANT SELECT, INSERT, UPDATE, DELETE ON account_storage TO %I"),
        _for_authz(
            "GRANT SELECT ON engrams, attachments, artifacts, artifact_versions, artifact_data, artifact_comments TO %I"
        ),
        _for_authz("GRANT SELECT, UPDATE (storage_bytes) ON spaces, items TO %I"),
        *_trigger(
            "reef_storage_guard",
            """
        BEGIN
            IF NEW.used_bytes > COALESCE(OLD.used_bytes, 0) AND NEW.used_bytes > NEW.limit_bytes THEN
                RAISE EXCEPTION 'The account that owns this space has no room for this addition. Free some storage, then try again. Existing content is still available.'
                    USING ERRCODE = '23514', CONSTRAINT = 'reef_storage_limit';
            END IF;
            RETURN NEW;
        END
        """,
        ),
        "DROP TRIGGER IF EXISTS storage_guard ON account_storage",
        "CREATE TRIGGER storage_guard BEFORE INSERT OR UPDATE OF used_bytes ON account_storage FOR EACH ROW EXECUTE FUNCTION reef_storage_guard()",
        *_private_function(
            "reef_storage_charge(p_person uuid, p_delta bigint)",
            "void",
            """
        BEGIN
            INSERT INTO public.account_storage (id, person_id, used_bytes, limit_bytes)
                VALUES (gen_random_uuid(), p_person, 0, 5000000000)
                ON CONFLICT (person_id) DO NOTHING;
            UPDATE public.account_storage SET used_bytes = used_bytes + p_delta WHERE person_id = p_person;
        END
        """,
        ),
        *_trigger(
            "reef_storage_space",
            """
        BEGIN
            IF TG_OP = 'DELETE' THEN
                PERFORM public.reef_storage_charge(OLD.owner_person_id, -OLD.storage_bytes);
                RETURN OLD;
            ELSIF TG_OP = 'INSERT' THEN
                PERFORM public.reef_storage_charge(NEW.owner_person_id, NEW.storage_bytes);
            ELSIF OLD.owner_person_id = NEW.owner_person_id THEN
                PERFORM public.reef_storage_charge(NEW.owner_person_id, NEW.storage_bytes - OLD.storage_bytes);
            ELSE
                PERFORM public.reef_storage_charge(OLD.owner_person_id, -OLD.storage_bytes);
                PERFORM public.reef_storage_charge(NEW.owner_person_id, NEW.storage_bytes);
            END IF;
            RETURN NEW;
        END
        """,
        ),
        "DROP TRIGGER IF EXISTS storage_space ON spaces",
        "CREATE TRIGGER storage_space AFTER INSERT OR UPDATE OF storage_bytes, owner_person_id ON spaces FOR EACH ROW EXECUTE FUNCTION reef_storage_space()",
        "DROP TRIGGER IF EXISTS storage_space_delete ON spaces",
        "CREATE TRIGGER storage_space_delete BEFORE DELETE ON spaces FOR EACH ROW EXECUTE FUNCTION reef_storage_space()",
        *_private_function(
            "reef_storage_size(p_id uuid, p_kind text)",
            "bigint",
            """
        DECLARE result bigint;
        BEGIN
            IF p_kind = 'file' THEN
                SELECT CASE WHEN status IN ('pending', 'ready') THEN byte_size ELSE 0 END INTO result
                    FROM public.attachments WHERE id = p_id;
            ELSIF p_kind = 'engram' THEN
                SELECT octet_length(body)::bigint INTO result FROM public.engrams WHERE id = p_id;
            ELSE
                SELECT COALESCE((SELECT octet_length(v.source)::bigint FROM public.artifact_versions v
                        WHERE v.artifact_id = a.id AND v.number <= a.version ORDER BY v.number DESC LIMIT 1), 0)
                    + COALESCE((SELECT sum(octet_length(d.key)::bigint + octet_length(d.value)) FROM public.artifact_data d WHERE d.artifact_id = a.id), 0)
                    + COALESCE((SELECT sum(octet_length(c.text)::bigint + COALESCE(octet_length(c.quote), 0)) FROM public.artifact_comments c WHERE c.artifact_id = a.id), 0)
                    INTO result FROM public.artifacts a WHERE a.id = p_id;
            END IF;
            RETURN COALESCE(result, 0);
        END
        """,
        ),
        *_trigger(
            "reef_storage_item",
            """
        BEGIN
            IF TG_OP = 'INSERT' THEN
                UPDATE public.spaces SET storage_bytes = storage_bytes + NEW.storage_bytes WHERE id = NEW.space_id;
            ELSIF TG_OP = 'DELETE' THEN
                UPDATE public.spaces SET storage_bytes = storage_bytes - OLD.storage_bytes WHERE id = OLD.space_id;
            ELSIF OLD.space_id = NEW.space_id THEN
                UPDATE public.spaces SET storage_bytes = storage_bytes + NEW.storage_bytes - OLD.storage_bytes WHERE id = NEW.space_id;
            ELSE
                UPDATE public.spaces SET storage_bytes = storage_bytes - OLD.storage_bytes WHERE id = OLD.space_id;
                UPDATE public.spaces SET storage_bytes = storage_bytes + NEW.storage_bytes WHERE id = NEW.space_id;
            END IF;
            RETURN NULL;
        END
        """,
        ),
        "DROP TRIGGER IF EXISTS storage_item ON items",
        "CREATE TRIGGER storage_item AFTER INSERT OR DELETE OR UPDATE OF storage_bytes, space_id ON items FOR EACH ROW EXECUTE FUNCTION reef_storage_item()",
        *_trigger(
            "reef_storage_content",
            """
        DECLARE target uuid; item_kind text; amount bigint;
        BEGIN
            IF TG_ARGV[0] = 'child' THEN
                IF TG_OP = 'DELETE' THEN target := OLD.artifact_id; ELSE target := NEW.artifact_id; END IF;
            ELSE
                IF TG_OP = 'DELETE' THEN target := OLD.id; ELSE target := NEW.id; END IF;
            END IF;
            SELECT kind INTO item_kind FROM public.items WHERE id = target FOR UPDATE;
            IF FOUND THEN
                amount := public.reef_storage_size(target, item_kind);
                UPDATE public.items SET storage_bytes = amount WHERE id = target AND storage_bytes <> amount;
            END IF;
            RETURN NULL;
        END
        """,
        ),
    ]
    for table, events, kind in (
        ("attachments", "INSERT OR UPDATE OF byte_size, status", "item"),
        ("engrams", "INSERT OR UPDATE OF body", "item"),
        ("artifacts", "INSERT OR UPDATE OF version", "item"),
        ("artifact_versions", "INSERT OR UPDATE OR DELETE", "child"),
        ("artifact_data", "INSERT OR UPDATE OR DELETE", "child"),
        ("artifact_comments", "INSERT OR UPDATE OR DELETE", "child"),
    ):
        # keep_item has already created the item when this trigger runs.
        statements += [
            f"DROP TRIGGER IF EXISTS zz_storage_content ON {table}",
            f"CREATE TRIGGER zz_storage_content AFTER {events} ON {table} FOR EACH ROW EXECUTE FUNCTION reef_storage_content('{kind}')",
        ]
    statements += [
        *_function_ddl(
            "reef_expire_upload_reservations()",
            """
            WITH expired AS (
                UPDATE public.attachments SET status = 'failed'
                WHERE status = 'pending' AND created_at < (clock_timestamp() AT TIME ZONE 'UTC') - interval '24 hours'
                RETURNING id
            ) SELECT count(*)::bigint FROM expired
        """,
            returns="bigint",
            volatility="VOLATILE",
        ),
        _for_authz("GRANT UPDATE (status) ON attachments TO %I"),
    ]
    for role in ("reef_app", "reef_probe"):
        statements += [
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON account_storage FROM {role}; GRANT SELECT ON account_storage TO {role}; END IF; END $$"
        ]
    return statements


def drop_storage_functions() -> list[str]:
    """Remove quota helpers from the shared test database between worktrees."""
    return [
        f"DROP FUNCTION IF EXISTS public.{signature} CASCADE"
        for signature in (
            "reef_storage_content()",
            "reef_storage_item()",
            "reef_storage_space()",
            "reef_storage_guard()",
            "reef_storage_charge(uuid, bigint)",
            "reef_storage_size(uuid, text)",
            "reef_expire_upload_reservations()",
        )
    ]
