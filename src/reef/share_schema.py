"""Narrow database grants for sharing one artifact, never its space."""

from reef.rls import HELPER_SEARCH_PATH, PRINCIPAL, _for_authz, _function_ddl

ROLES = ("reef_app", "reef_probe")
SHARE_COLUMNS = "id, artifact_id, recipient_email, level, version, expires_at, created_by, created_at, stopped_at, shows_data"
PAYLOAD = "title text, description text, kind text, source text, version integer, created_at timestamp, level text, keeps_data boolean"
NAMED_PAYLOAD = "share_id uuid, " + PAYLOAD
SUMMARY_PAYLOAD = NAMED_PAYLOAD.replace("source text, ", "")
KNOWN_MAKER = f"""EXISTS (SELECT 1 FROM public.memberships maker
    JOIN public.memberships reader ON reader.space_id = maker.space_id
    WHERE maker.person_id = s.created_by AND reader.person_id = {PRINCIPAL})"""
ACTIVE = """
    s.stopped_at IS NULL
    AND (s.expires_at IS NULL OR s.expires_at > clock_timestamp() AT TIME ZONE 'UTC')
    AND a.shares_blocked_at IS NULL
    AND EXISTS (SELECT 1 FROM public.memberships m
        WHERE m.person_id = s.created_by AND m.space_id = a.space_id
        AND m.role = 'member')
"""
NAMED = f"""s.recipient_email = (
    SELECT lower(p.email) FROM public.persons p WHERE p.id = {PRINCIPAL})"""
FROM_VERSION = """FROM public.artifact_shares s
    JOIN public.artifacts a ON a.id = s.artifact_id
    JOIN public.artifact_versions v ON v.artifact_id = a.id
        AND v.number = COALESCE(s.version, a.version)"""
FIELDS = "v.title::text, v.description::text, a.kind::text, v.source::text, v.number, v.created_at, s.level::text, v.keeps_data"
SUMMARY_FIELDS = FIELDS.replace("v.source::text, ", "")
# The characters removed by Python's str.strip, also enforced by the SQL editor.
WHITESPACE = r"U&'\0009\000a\000b\000c\000d\001c\001d\001e\001f\0020\0085\00a0\1680\2000\2001\2002\2003\2004\2005\2006\2007\2008\2009\200a\2028\2029\202f\205f\3000'"


def _trigger(name: str, body: str, *, definer: bool = True) -> list[str]:
    """Close a trigger function to direct callers and fix its search path.

    :param name: the function name
    :param body: its PL/pgSQL body
    :param definer: whether it needs the helper owner's table rights
    :returns: the statements that create and close the function
    """
    return [
        f"CREATE OR REPLACE FUNCTION public.{name}() RETURNS trigger LANGUAGE plpgsql SECURITY {'DEFINER' if definer else 'INVOKER'} SET search_path = {HELPER_SEARCH_PATH} AS $reef${body}$reef$",
        _for_authz(f"ALTER FUNCTION public.{name}() OWNER TO %I"),
        f"REVOKE ALL ON FUNCTION public.{name}() FROM PUBLIC",
    ]


def share_statements() -> list[str]:
    """Return the policies, narrow functions and lifecycle guards.

    Artifact and version policies remain member-only. A named recipient
    can reach only the projection these functions return, never raw rows.

    :returns: idempotent DDL, applied after the tables and member policies
    """
    statements = [
        "ALTER TABLE artifact_shares ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE artifact_shares FORCE ROW LEVEL SECURITY",
        "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_target",
        "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_target CHECK ((recipient_email IS NULL) <> (token_hash IS NULL))",
        "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_email",
        "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_email CHECK (recipient_email IS NULL OR (recipient_email = lower(btrim(recipient_email)) AND recipient_email ~ '^[^[:space:]@]+@[^[:space:]@]+$'))",
        "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_hash",
        "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_hash CHECK (token_hash IS NULL OR token_hash ~ '^[0-9a-f]{64}$')",
        "CREATE UNIQUE INDEX IF NOT EXISTS artifact_shares_token_hash ON artifact_shares (token_hash) WHERE token_hash IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS artifact_shares_recipient ON artifact_shares (recipient_email) WHERE recipient_email IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS artifact_shares_artifact ON artifact_shares (artifact_id)",
        "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_level",
        "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_level CHECK (level IN ('view', 'comment', 'edit', 'contribute') AND (token_hash IS NULL OR level = 'view') AND (level NOT IN ('edit','contribute') OR version IS NULL) AND (NOT shows_data OR token_hash IS NOT NULL))",
        "ALTER TABLE artifact_shares DROP CONSTRAINT IF EXISTS artifact_share_version",
        "ALTER TABLE artifact_shares ADD CONSTRAINT artifact_share_version FOREIGN KEY (artifact_id, version) REFERENCES artifact_versions (artifact_id, number) ON DELETE CASCADE",
        "DROP POLICY IF EXISTS artifact_shares_select ON artifact_shares",
        "CREATE POLICY artifact_shares_select ON artifact_shares FOR SELECT USING (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_space_ids())))",
        "DROP POLICY IF EXISTS artifact_shares_insert ON artifact_shares",
        f"CREATE POLICY artifact_shares_insert ON artifact_shares FOR INSERT WITH CHECK (created_by = {PRINCIPAL} AND stopped_at IS NULL AND artifact_id IN (SELECT id FROM artifacts WHERE shares_blocked_at IS NULL AND space_id IN (SELECT reef_member_space_ids())))",
        "DROP POLICY IF EXISTS artifact_shares_update ON artifact_shares",
        "CREATE POLICY artifact_shares_update ON artifact_shares FOR UPDATE USING (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_member_space_ids()))) WITH CHECK (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_member_space_ids())))",
    ]
    for role in ROLES:
        statements.append(
            f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN "
            f"REVOKE ALL ON artifact_shares FROM {role}; "
            f"GRANT SELECT ({SHARE_COLUMNS}), INSERT, UPDATE (stopped_at) ON artifact_shares TO {role}; END IF; END $do$"
        )
    statements += [
        _for_authz("GRANT SELECT, DELETE ON artifact_shares TO %I"),
        _for_authz("GRANT UPDATE (stopped_at) ON artifact_shares TO %I"),
        _for_authz(
            "GRANT SELECT ON artifacts, artifact_versions, artifact_sources, memberships, persons TO %I"
        ),
        _for_authz(
            "GRANT UPDATE (title, description, version, updated_at) ON artifacts TO %I"
        ),
        _for_authz("GRANT INSERT ON artifact_versions, artifact_sources TO %I"),
        _for_authz("GRANT UPDATE (version) ON spaces TO %I"),
        *_function_ddl(
            "reef_link_artifact(p_hash text)",
            f"SELECT {FIELDS}, s.shows_data {FROM_VERSION} WHERE s.token_hash = p_hash AND {ACTIVE}",
            returns=f"TABLE ({PAYLOAD}, shows_data boolean)",
            volatility="VOLATILE",
        ),
        *_function_ddl(
            "reef_shared_artifact(p_share uuid)",
            f"SELECT s.id, {FIELDS} {FROM_VERSION} WHERE s.id = p_share AND {NAMED} AND {ACTIVE}",
            returns=f"TABLE ({NAMED_PAYLOAD})",
            volatility="VOLATILE",
        ),
        "DROP FUNCTION IF EXISTS public.reef_shared_artifacts()",
        *_function_ddl(
            "reef_shared_artifacts()",
            f"SELECT s.id, {SUMMARY_FIELDS}, {KNOWN_MAKER} AS known_maker {FROM_VERSION} WHERE {NAMED} AND {ACTIVE} ORDER BY known_maker DESC, s.created_at DESC, s.id LIMIT 200",
            returns=f"TABLE ({SUMMARY_PAYLOAD}, known_maker boolean)",
            volatility="VOLATILE",
        ),
        *_function_ddl(
            "reef_shared_index()",
            f"""WITH live AS MATERIALIZED (
                SELECT s.id, v.title, s.created_at, {KNOWN_MAKER} AS known_maker
                {FROM_VERSION} WHERE {NAMED} AND {ACTIVE}
            ), known AS (
                SELECT id, title, created_at FROM live WHERE known_maker
                ORDER BY created_at DESC, id LIMIT 10
            ) SELECT known.id, known.title::text, others.total
                FROM (SELECT count(*) AS total FROM live WHERE NOT known_maker) others
                LEFT JOIN known ON true ORDER BY known.created_at DESC, known.id""",
            returns="TABLE (share_id uuid, title text, other_count bigint)",
            volatility="VOLATILE",
        ),
        *_function_ddl(
            "reef_shared_export_ids()",
            f"SELECT s.id FROM public.artifact_shares s JOIN public.artifacts a ON a.id=s.artifact_id WHERE {NAMED} AND {ACTIVE} ORDER BY s.created_at, s.id",
            returns="TABLE (share_id uuid)",
            volatility="VOLATILE",
        ),
        *_function_ddl(
            "reef_dismiss_shared_artifact(p_share uuid)",
            f"UPDATE public.artifact_shares s SET stopped_at=clock_timestamp() AT TIME ZONE 'UTC' WHERE s.id=p_share AND {NAMED} AND s.stopped_at IS NULL RETURNING s.id",
            returns="TABLE (share_id uuid)",
            volatility="VOLATILE",
        ),
        *_function_ddl(
            "reef_edit_shared_artifact(p_share uuid, p_expected integer, p_title text, p_description text, p_source text)",
            EDIT_BODY,
            returns=f"TABLE ({NAMED_PAYLOAD})",
            volatility="VOLATILE",
            language="plpgsql",
        ),
        *_trigger(
            "reef_share_limit",
            f"""BEGIN
                IF NEW.created_by IS DISTINCT FROM {PRINCIPAL} OR NOT EXISTS (
                    SELECT 1 FROM public.memberships m JOIN public.artifacts a ON a.space_id=m.space_id
                    WHERE a.id=NEW.artifact_id AND m.person_id={PRINCIPAL} AND m.role='member'
                ) THEN RETURN NEW; END IF;
                PERFORM 1 FROM public.artifacts WHERE id=NEW.artifact_id FOR UPDATE;
                IF NEW.level='contribute' AND NOT EXISTS(SELECT 1 FROM public.artifacts a
                    JOIN public.artifact_versions v ON v.artifact_id=a.id AND v.number=a.version
                    WHERE a.id=NEW.artifact_id AND v.keeps_data) THEN
                    RAISE EXCEPTION 'share_data' USING ERRCODE='P0001';
                END IF;
                IF (SELECT count(*) FROM public.artifact_shares s JOIN public.artifacts a ON a.id=s.artifact_id
                    WHERE s.artifact_id=NEW.artifact_id AND {ACTIVE}) >= 100 THEN
                    RAISE EXCEPTION 'share_limit' USING ERRCODE='P0001';
                END IF;
                RETURN NEW;
            END""",
        ),
        "DROP TRIGGER IF EXISTS share_limit ON artifact_shares",
        "CREATE TRIGGER share_limit BEFORE INSERT ON artifact_shares FOR EACH ROW EXECUTE FUNCTION reef_share_limit()",
        *_trigger(
            "reef_artifact_block_guard",
            """
        BEGIN
            IF ((TG_OP = 'INSERT' AND NEW.shares_blocked_at IS NOT NULL)
                OR (TG_OP = 'UPDATE' AND NEW.shares_blocked_at IS DISTINCT FROM OLD.shares_blocked_at))
                AND NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = current_user AND (rolbypassrls OR rolsuper)) THEN
                RAISE EXCEPTION 'Only the operator can change sharing blocks' USING ERRCODE = '42501';
            END IF;
            RETURN NEW;
        END
        """,
            definer=False,
        ),
        "DROP TRIGGER IF EXISTS artifact_block_guard ON artifacts",
        "CREATE TRIGGER artifact_block_guard BEFORE INSERT OR UPDATE OF shares_blocked_at ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_artifact_block_guard()",
        *_trigger(
            "reef_share_stop_guard",
            """
        BEGIN
            IF OLD.stopped_at IS NOT NULL AND NEW.stopped_at IS DISTINCT FROM OLD.stopped_at THEN
                RAISE EXCEPTION 'A stopped share stays stopped' USING ERRCODE = '42501';
            END IF;
            RETURN NEW;
        END
        """,
            definer=False,
        ),
        "DROP TRIGGER IF EXISTS share_stop_guard ON artifact_shares",
        "CREATE TRIGGER share_stop_guard BEFORE UPDATE ON artifact_shares FOR EACH ROW EXECUTE FUNCTION reef_share_stop_guard()",
        *_trigger(
            "reef_erase_person_shares",
            """
        BEGIN
            DELETE FROM public.artifact_shares WHERE created_by = OLD.id OR recipient_email = lower(OLD.email);
            RETURN OLD;
        END
        """,
        ),
        "DROP TRIGGER IF EXISTS erase_person_shares ON persons",
        "CREATE TRIGGER erase_person_shares BEFORE DELETE ON persons FOR EACH ROW EXECUTE FUNCTION reef_erase_person_shares()",
        *_trigger(
            "reef_stop_departed_shares",
            """
        BEGIN
            IF TG_OP = 'DELETE' OR (OLD.role = 'member' AND
                (NEW.role <> 'member' OR NEW.person_id <> OLD.person_id OR NEW.space_id <> OLD.space_id)) THEN
                UPDATE public.artifact_shares s SET stopped_at = clock_timestamp() AT TIME ZONE 'UTC'
                FROM public.artifacts a WHERE s.artifact_id = a.id AND a.space_id = OLD.space_id
                    AND s.created_by = OLD.person_id AND s.stopped_at IS NULL;
            END IF;
            RETURN NULL;
        END
        """,
        ),
        "DROP TRIGGER IF EXISTS stop_departed_shares ON memberships",
        "CREATE TRIGGER stop_departed_shares AFTER DELETE OR UPDATE ON memberships FOR EACH ROW EXECUTE FUNCTION reef_stop_departed_shares()",
    ]
    return statements


EDIT_BODY = f"""
DECLARE
    grant_row public.artifact_shares%ROWTYPE;
    item public.artifacts%ROWTYPE;
    previous_id uuid;
    next_id uuid := gen_random_uuid();
    at_time timestamp;
BEGIN
    SELECT s.* INTO grant_row FROM public.artifact_shares s
        JOIN public.artifacts a ON a.id=s.artifact_id
        WHERE s.id = p_share AND {NAMED} AND {ACTIVE}
            AND s.level = 'edit' AND s.version IS NULL FOR UPDATE OF s;
    IF NOT FOUND THEN RETURN; END IF;
    SELECT * INTO item FROM public.artifacts WHERE id = grant_row.artifact_id FOR UPDATE;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM public.artifact_shares s JOIN public.artifacts a ON a.id = s.artifact_id
        WHERE s.id = p_share AND {NAMED} AND {ACTIVE} AND s.level = 'edit' AND s.version IS NULL
    ) THEN RETURN; END IF;
    IF p_expected IS DISTINCT FROM item.version THEN
        RAISE EXCEPTION 'version_conflict' USING ERRCODE = 'P0001';
    END IF;
    IF p_title IS NULL OR length(btrim(p_title, {WHITESPACE})) = 0 OR length(p_title) > 200 THEN
        RAISE EXCEPTION 'artifact_title' USING ERRCODE = 'P0001';
    END IF;
    IF p_description IS NULL OR length(btrim(p_description, {WHITESPACE})) = 0 OR length(p_description) > 2000 THEN
        RAISE EXCEPTION 'artifact_description' USING ERRCODE = 'P0001';
    END IF;
    IF p_source IS NULL OR length(btrim(p_source, {WHITESPACE})) = 0 OR length(p_source) > 100000 THEN
        RAISE EXCEPTION 'artifact_source' USING ERRCODE = 'P0001';
    END IF;
    SELECT v.id INTO previous_id FROM public.artifact_versions v WHERE v.artifact_id = item.id AND v.number = item.version;
    at_time := clock_timestamp() AT TIME ZONE 'UTC';
    UPDATE public.artifacts SET title=p_title, description=p_description, version=item.version+1, updated_at=at_time WHERE id=item.id;
    INSERT INTO public.artifact_versions (id, artifact_id, number, title, description, source, message, author_id, channel, created_at, keeps_data)
        VALUES (next_id, item.id, item.version+1, p_title, p_description, p_source, 'Edited through a share', {PRINCIPAL}, 'share', at_time, (SELECT v.keeps_data FROM public.artifact_versions v WHERE v.id=previous_id));
    INSERT INTO public.artifact_sources (id, artifact_version_id, engram_id, engram_version)
        SELECT gen_random_uuid(), next_id, engram_id, engram_version FROM public.artifact_sources WHERE artifact_version_id = previous_id;
    UPDATE public.spaces SET version = public.spaces.version + 1 WHERE id = item.space_id;
    RETURN QUERY SELECT * FROM public.reef_shared_artifact(p_share);
END
"""


def drop_share_functions() -> list[str]:
    """Remove only this feature's functions and their triggers.

    :returns: rollback and test-cleanup statements
    """
    return [
        f"DROP FUNCTION IF EXISTS public.{name} CASCADE"
        for name in (
            "reef_report_artifact(text, uuid)",
            "reef_link_artifact(text)",
            "reef_shared_artifact(uuid)",
            "reef_shared_artifacts()",
            "reef_shared_index()",
            "reef_shared_export_ids()",
            "reef_dismiss_shared_artifact(uuid)",
            "reef_edit_shared_artifact(uuid, integer, text, text, text)",
            "reef_artifact_block_guard()",
            "reef_share_stop_guard()",
            "reef_share_limit()",
            "reef_erase_person_shares()",
            "reef_stop_departed_shares()",
        )
    ]


def report_statements() -> list[str]:
    """Resolve live grants for the operator event, never for a visitor response.

    :returns: the fixed-path reporting helper and its narrow execute grants
    """
    return _function_ddl(
        "reef_report_artifact(p_hash text, p_share uuid)",
        f"SELECT a.id, CASE WHEN s.token_hash IS NULL THEN 'named' ELSE 'link' END::text FROM public.artifact_shares s JOIN public.artifacts a ON a.id=s.artifact_id WHERE {ACTIVE} AND ((p_hash IS NOT NULL AND p_share IS NULL AND s.token_hash=p_hash) OR (p_hash IS NULL AND p_share=s.id AND {NAMED}))",
        returns="TABLE (artifact_id uuid, share_kind text)",
        volatility="VOLATILE",
    )
