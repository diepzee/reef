"""Locked storage operations that never expose rows outside one live artifact."""

from reef.rls import PRINCIPAL, _for_authz, _function_ddl
from reef.share_schema import ACTIVE, NAMED, WHITESPACE, _trigger

ACCESS = f"""
DECLARE item public.artifacts%ROWTYPE; grant_row public.artifact_shares%ROWTYPE;
    revision public.artifact_versions%ROWTYPE; member_role text;
BEGIN
    IF num_nonnulls(p_artifact,p_share,p_hash)<>1 THEN RETURN; END IF;
    IF p_artifact IS NOT NULL THEN
        SELECT a.* INTO item FROM public.artifacts a
          JOIN public.memberships m ON m.space_id=a.space_id
          WHERE a.id=p_artifact AND m.person_id={PRINCIPAL} FOR UPDATE OF a;
        IF NOT FOUND THEN RETURN; END IF;
        SELECT m.role INTO member_role FROM public.memberships m
          WHERE m.space_id=item.space_id AND m.person_id={PRINCIPAL};
        IF NOT FOUND THEN RETURN; END IF;
    ELSE
        SELECT s.* INTO grant_row FROM public.artifact_shares s
          JOIN public.artifacts a ON a.id=s.artifact_id
          WHERE ((p_share IS NOT NULL AND s.id=p_share AND {NAMED})
            OR (p_hash IS NOT NULL AND s.token_hash=p_hash AND s.shows_data))
            AND {ACTIVE} FOR UPDATE OF s;
        IF NOT FOUND THEN RETURN; END IF;
        SELECT a.* INTO item FROM public.artifacts a WHERE a.id=grant_row.artifact_id FOR UPDATE;
        IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM public.artifact_shares s
          JOIN public.artifacts a ON a.id=s.artifact_id
          WHERE s.id=grant_row.id AND {ACTIVE}) THEN RETURN; END IF;
    END IF;
    SELECT v.* INTO revision FROM public.artifact_versions v
      WHERE v.artifact_id=item.id AND v.number=COALESCE(grant_row.version,item.version);
    IF NOT FOUND THEN RETURN; END IF;
    RETURN QUERY SELECT item.id, revision.number, revision.author_id, revision.keeps_data,
      p_artifact IS NOT NULL, COALESCE(member_role='member' OR grant_row.level IN ('edit','contribute'),false),
      p_hash IS NOT NULL;
END
"""

PENDING = f"""SELECT DISTINCT v.author_id FROM public.artifact_versions v
 WHERE v.artifact_id=scope.artifact_id AND v.number<=scope.version
 AND v.author_id IS DISTINCT FROM {PRINCIPAL} AND NOT EXISTS(
 SELECT 1 FROM public.artifact_data_consents c
 WHERE c.person_id={PRINCIPAL} AND c.artifact_id=scope.artifact_id
 AND ((v.author_id IS NOT NULL AND c.author_id=v.author_id)
 OR (v.author_id IS NULL AND c.author_id IS NULL AND c.version>=v.number)))"""

ALLOWED = f"NOT EXISTS({PENDING})"

OPERATION = f"""
DECLARE scope record; bucket uuid; answer jsonb; total_bytes bigint; key_count integer;
    current_key text; current_value text; used integer; at_time timestamp:=clock_timestamp() AT TIME ZONE 'UTC';
BEGIN
    IF {PRINCIPAL} IS NULL THEN RETURN jsonb_build_object('error','not_found'); END IF;
    INSERT INTO public.artifact_data_rates AS budget(person_id,started_at,calls)
      VALUES({PRINCIPAL},at_time,1)
      ON CONFLICT(person_id) DO UPDATE SET
        calls=CASE WHEN budget.started_at<=at_time-interval '1 minute' THEN 1 ELSE least(301,budget.calls+1) END,
        started_at=CASE WHEN budget.started_at<=at_time-interval '1 minute' THEN at_time ELSE budget.started_at END
      RETURNING calls INTO used;
    IF used>300 THEN RETURN jsonb_build_object('error','rate_limited'); END IF;
    SELECT * INTO scope FROM public.reef_data_access(p_artifact,p_share,NULL);
    IF NOT FOUND OR NOT scope.keeps_data THEN RETURN jsonb_build_object('error','not_found'); END IF;
    IF p_version IS DISTINCT FROM scope.version THEN RETURN jsonb_build_object('error','version_conflict'); END IF;
    IF NOT COALESCE({ALLOWED},false) THEN RETURN jsonb_build_object('error','data_consent'); END IF;
    IF p_shared IS NULL OR p_op NOT IN ('get','set','delete','list') OR p_op IS NULL THEN RETURN jsonb_build_object('error','data_key'); END IF;
    IF p_shared AND p_op IN ('set','delete') AND NOT scope.may_write_shared THEN RETURN jsonb_build_object('error','data_read_only'); END IF;
    bucket:=CASE WHEN p_shared THEN NULL ELSE {PRINCIPAL} END;
    current_key:=CASE WHEN p_op='list' THEN COALESCE(p_prefix,'') ELSE p_key END;
    IF current_key IS NULL OR length(current_key)>200 OR (p_op<>'list' AND length(current_key)=0)
      OR translate(current_key,{WHITESPACE} || chr(47) || chr(92) || chr(34) || chr(39),'')<>current_key
      THEN RETURN jsonb_build_object('error','data_key'); END IF;
    IF p_op='set' THEN
        IF p_value IS NULL OR octet_length(p_value)>100000 THEN RETURN jsonb_build_object('error','data_value'); END IF;
        SELECT count(*)::integer, COALESCE(sum(octet_length(d.key)+octet_length(d.value)),0)
          INTO key_count,total_bytes FROM public.artifact_data d
          WHERE d.artifact_id=scope.artifact_id AND d.person_id IS NOT DISTINCT FROM bucket AND d.key<>p_key;
        IF key_count>=1000 OR total_bytes+octet_length(p_key)+octet_length(p_value)>5000000
          THEN RETURN jsonb_build_object('error','data_full'); END IF;
        INSERT INTO public.artifact_data(id,artifact_id,person_id,key,value,updated_at,written_by)
          VALUES(gen_random_uuid(),scope.artifact_id,bucket,p_key,p_value,at_time,{PRINCIPAL})
          ON CONFLICT(artifact_id,person_id,key) DO UPDATE SET value=EXCLUDED.value,updated_at=EXCLUDED.updated_at,written_by=EXCLUDED.written_by;
        answer:=jsonb_build_object('key',p_key,'value',p_value,'shared',p_shared);
    ELSIF p_op='get' THEN
        SELECT d.value INTO current_value FROM public.artifact_data d
          WHERE d.artifact_id=scope.artifact_id AND d.person_id IS NOT DISTINCT FROM bucket AND d.key=p_key;
        answer:=CASE WHEN FOUND THEN jsonb_build_object('key',p_key,'value',current_value,'shared',p_shared) ELSE NULL END;
    ELSIF p_op='delete' THEN
        DELETE FROM public.artifact_data d WHERE d.artifact_id=scope.artifact_id
          AND d.person_id IS NOT DISTINCT FROM bucket AND d.key=p_key;
        answer:=jsonb_build_object('key',p_key,'deleted',FOUND,'shared',p_shared);
    ELSE
        SELECT jsonb_build_object('keys',COALESCE(jsonb_agg(d.key ORDER BY d.key),'[]'::jsonb),'prefix',current_key,'shared',p_shared)
          INTO answer FROM public.artifact_data d WHERE d.artifact_id=scope.artifact_id
          AND d.person_id IS NOT DISTINCT FROM bucket AND starts_with(d.key,current_key);
    END IF;
    RETURN jsonb_build_object('result',answer);
END
"""

CONTROL = f"""
DECLARE scope record;
BEGIN
    SELECT * INTO scope FROM public.reef_data_access(p_artifact,p_share,NULL);
    IF NOT FOUND THEN RETURN jsonb_build_object('error','not_found'); END IF;
    IF p_action='allow' THEN
        IF NOT scope.keeps_data THEN RETURN jsonb_build_object('error','not_found'); END IF;
        IF p_version IS DISTINCT FROM scope.version THEN RETURN jsonb_build_object('error','version_conflict'); END IF;
        INSERT INTO public.artifact_data_consents(id,person_id,artifact_id,author_id,version)
          SELECT gen_random_uuid(),{PRINCIPAL},scope.artifact_id,authors.author_id,
            CASE WHEN authors.author_id IS NULL THEN scope.version ELSE NULL END
          FROM (SELECT DISTINCT v.author_id FROM public.artifact_versions v
            WHERE v.artifact_id=scope.artifact_id AND v.number<=scope.version
            AND v.author_id IS DISTINCT FROM {PRINCIPAL}) authors ON CONFLICT DO NOTHING;
    ELSIF p_action='revoke' THEN
        DELETE FROM public.artifact_data_consents WHERE person_id={PRINCIPAL} AND artifact_id=scope.artifact_id;
    ELSIF p_action='erase' THEN
        IF p_shared IS NULL OR (p_shared AND NOT scope.may_write_shared) THEN RETURN jsonb_build_object('error','data_read_only'); END IF;
        DELETE FROM public.artifact_data WHERE artifact_id=scope.artifact_id
          AND person_id IS NOT DISTINCT FROM CASE WHEN p_shared THEN NULL ELSE {PRINCIPAL} END;
    ELSE RETURN jsonb_build_object('error','not_found'); END IF;
    RETURN '{{}}'::jsonb;
END
"""

METADATA = f"""
DECLARE scope record;
BEGIN
    SELECT * INTO scope FROM public.reef_data_access(p_artifact,p_share,NULL);
    IF NOT FOUND THEN RETURN jsonb_build_object('error','not_found'); END IF;
    IF NOT scope.keeps_data AND NOT EXISTS(
      SELECT 1 FROM public.artifact_data d WHERE d.artifact_id=scope.artifact_id
        AND (d.person_id={PRINCIPAL} OR (d.person_id IS NULL AND scope.may_write_shared)))
      AND NOT EXISTS(SELECT 1 FROM public.artifact_data_consents c
        WHERE c.artifact_id=scope.artifact_id AND c.person_id={PRINCIPAL}) THEN RETURN NULL; END IF;
    RETURN jsonb_build_object('consent',CASE WHEN NOT scope.keeps_data THEN 'off'
      WHEN NOT EXISTS(SELECT 1 FROM public.artifact_versions v
        WHERE v.artifact_id=scope.artifact_id AND v.number<=scope.version
        AND v.author_id IS DISTINCT FROM {PRINCIPAL}) THEN 'own'
      WHEN {ALLOWED} THEN 'allowed' ELSE 'ask' END,
      'may_write_shared',scope.may_write_shared,
      'authors',CASE WHEN scope.is_member THEN
        (SELECT COALESCE(jsonb_agg(left(who.display_name,200) ORDER BY who.display_name,pending.author_id),'[]'::jsonb)
         FROM ({PENDING}) pending LEFT JOIN public.persons who ON who.id=pending.author_id)
        ELSE NULL END);
END
"""

LINK = """
DECLARE scope record; answer jsonb;
BEGIN
    SELECT * INTO scope FROM public.reef_data_access(NULL,NULL,p_hash);
    IF NOT FOUND OR NOT scope.keeps_data THEN RETURN jsonb_build_object('error','not_found'); END IF;
    IF p_version IS DISTINCT FROM scope.version THEN RETURN jsonb_build_object('error','version_conflict'); END IF;
    SELECT COALESCE(jsonb_object_agg(d.key,d.value),'{}'::jsonb) INTO answer
      FROM public.artifact_data d WHERE d.artifact_id=scope.artifact_id AND d.person_id IS NULL;
    RETURN jsonb_build_object('items',answer);
END
"""

EXPORT = f"""
BEGIN
    RETURN COALESCE((SELECT jsonb_agg(jsonb_build_object('artifact',d.artifact_id,
      'shared',d.person_id IS NULL,'key',d.key,'value',d.value,
      'updated_at',to_char(d.updated_at,'YYYY-MM-DD"T"HH24:MI:SS.US') || '+00:00') ORDER BY d.artifact_id,d.person_id NULLS FIRST,d.key)
      FROM public.artifact_data d JOIN public.artifacts a ON a.id=d.artifact_id
      WHERE (d.person_id={PRINCIPAL} AND (p_personal OR a.space_id=ANY(p_spaces))) OR
        (d.person_id IS NULL AND a.space_id=ANY(p_spaces) AND EXISTS(
          SELECT 1 FROM public.memberships m WHERE m.space_id=a.space_id AND m.person_id={PRINCIPAL}))), '[]'::jsonb);
END
"""

RESET = f"""
BEGIN
    IF NOT EXISTS(SELECT 1 FROM public.test_accounts WHERE person_id={PRINCIPAL}) THEN
        RAISE EXCEPTION 'not_a_test_account' USING ERRCODE='42501';
    END IF;
    DELETE FROM public.artifact_data WHERE person_id={PRINCIPAL};
    DELETE FROM public.artifact_data_consents WHERE person_id={PRINCIPAL};
    DELETE FROM public.artifact_data_rates WHERE person_id={PRINCIPAL};
END
"""

FUNCTIONS = (
    ("reef_data_export(p_spaces uuid[],p_personal boolean)", EXPORT, "jsonb", True),
    ("reef_data_reset()", RESET, "void", True),
    (
        "reef_data_access(p_artifact uuid,p_share uuid,p_hash text)",
        ACCESS,
        "TABLE(artifact_id uuid,version integer,author_id uuid,keeps_data boolean,is_member boolean,may_write_shared boolean,anonymous boolean)",
        False,
    ),
    (
        "reef_data_operation(p_artifact uuid,p_share uuid,p_version integer,p_op text,p_key text,p_value text,p_prefix text,p_shared boolean)",
        OPERATION,
        "jsonb",
        True,
    ),
    (
        "reef_data_control(p_artifact uuid,p_share uuid,p_version integer,p_action text,p_shared boolean)",
        CONTROL,
        "jsonb",
        True,
    ),
    ("reef_data_metadata(p_artifact uuid,p_share uuid)", METADATA, "jsonb", True),
    ("reef_link_data(p_hash text,p_version integer)", LINK, "jsonb", True),
)


def data_statements() -> list[str]:
    """Install closed tables and narrow operations with fixed search paths.

    :returns: idempotent database rules after all storage tables exist
    """
    statements = [
        _for_authz("GRANT SELECT ON test_accounts TO %I"),
        "CREATE UNIQUE INDEX IF NOT EXISTS artifact_data_bucket_key ON artifact_data(artifact_id,person_id,key) NULLS NOT DISTINCT",
        "CREATE UNIQUE INDEX IF NOT EXISTS artifact_data_consent_identity ON artifact_data_consents(person_id,artifact_id,author_id,version) NULLS NOT DISTINCT",
        "ALTER TABLE artifact_data_consents DROP CONSTRAINT IF EXISTS artifact_data_consent_target",
        "ALTER TABLE artifact_data_consents ADD CONSTRAINT artifact_data_consent_target CHECK((author_id IS NULL)<>(version IS NULL))",
    ]
    statements += _trigger(
        "reef_data_kind_guard",
        """
    BEGIN
        IF TG_TABLE_NAME='artifact_versions' THEN
            IF NEW.keeps_data AND NOT EXISTS(SELECT 1 FROM public.artifacts WHERE id=NEW.artifact_id AND kind IN ('html','react')) THEN
                RAISE EXCEPTION 'artifact_data_kind' USING ERRCODE='P0001';
            END IF;
        ELSIF NEW.kind NOT IN ('html','react') AND EXISTS(SELECT 1 FROM public.artifact_versions WHERE artifact_id=NEW.id AND keeps_data) THEN
            RAISE EXCEPTION 'artifact_data_kind' USING ERRCODE='P0001';
        END IF;
        RETURN NEW;
    END""",
    )
    statements += [
        "DROP TRIGGER IF EXISTS data_kind_guard ON artifact_versions",
        "CREATE TRIGGER data_kind_guard BEFORE INSERT OR UPDATE OF keeps_data ON artifact_versions FOR EACH ROW EXECUTE FUNCTION reef_data_kind_guard()",
        "DROP TRIGGER IF EXISTS data_kind_guard ON artifacts",
        "CREATE TRIGGER data_kind_guard BEFORE UPDATE OF kind ON artifacts FOR EACH ROW EXECUTE FUNCTION reef_data_kind_guard()",
    ]
    statements += _trigger(
        "reef_data_author_erasure",
        """
    BEGIN
        PERFORM a.id FROM public.artifacts a WHERE EXISTS(
          SELECT 1 FROM public.artifact_versions v WHERE v.artifact_id=a.id AND v.author_id=OLD.id)
          ORDER BY a.id FOR UPDATE;
        DELETE FROM public.artifact_data_consents c WHERE c.author_id IS NULL AND EXISTS(
          SELECT 1 FROM public.artifact_versions v WHERE v.artifact_id=c.artifact_id AND v.author_id=OLD.id);
        RETURN OLD;
    END""",
    )
    statements += [
        "DROP TRIGGER IF EXISTS data_author_erasure ON persons",
        "CREATE TRIGGER data_author_erasure BEFORE DELETE ON persons FOR EACH ROW EXECUTE FUNCTION reef_data_author_erasure()",
    ]
    for table in ("artifact_data", "artifact_data_consents", "artifact_data_rates"):
        statements += [
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY",
            _for_authz(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO %I"),
        ]
        for role in ("reef_app", "reef_probe"):
            statements.append(
                f"DO $do$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON {table} FROM {role}; END IF; END $do$"
            )
    for signature, body, returns, public in FUNCTIONS:
        declarations = _function_ddl(
            signature, body, returns=returns, language="plpgsql", volatility="VOLATILE"
        )
        statements += declarations if public else declarations[:3]
    return statements


def drop_data_functions() -> list[str]:
    """Remove storage helpers after their tables for isolated test teardown.

    :returns: cleanup statements without leaving functions in older worktrees
    """
    return [
        f"DROP FUNCTION IF EXISTS public.{signature}"
        for signature, *_ in reversed(FUNCTIONS)
    ] + [
        "DROP FUNCTION IF EXISTS public.reef_data_kind_guard() CASCADE",
        "DROP FUNCTION IF EXISTS public.reef_data_author_erasure() CASCADE",
    ]
