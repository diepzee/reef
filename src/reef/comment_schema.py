"""Comments use member row reads and narrow recipient and mutation functions."""

from reef.rls import PRINCIPAL, _for_authz, _function_ddl
from reef.share_schema import ACTIVE, NAMED, WHITESPACE, _trigger

ACCESS = f"""
DECLARE item public.artifacts%ROWTYPE; grant_row public.artifact_shares%ROWTYPE;
BEGIN
    IF p_artifact IS NOT NULL AND p_share IS NULL THEN
        SELECT a.* INTO item FROM public.artifacts a
          JOIN public.memberships m ON m.space_id=a.space_id
          WHERE a.id=p_artifact AND m.person_id={PRINCIPAL}
            AND (NOT p_write OR m.role='member');
        IF NOT FOUND THEN RETURN; END IF;
        IF p_write THEN
            SELECT a.* INTO item FROM public.artifacts a WHERE a.id=p_artifact FOR UPDATE;
            IF NOT FOUND OR NOT EXISTS (SELECT 1 FROM public.memberships m
              WHERE m.space_id=item.space_id AND m.person_id={PRINCIPAL} AND m.role='member')
            THEN RETURN; END IF;
        END IF;
        RETURN QUERY SELECT item.id, 1, NULL::integer, true, NULL::text, item.version;
    ELSIF p_artifact IS NULL AND p_share IS NOT NULL THEN
        IF p_write THEN
            SELECT s.* INTO grant_row FROM public.artifact_shares s
              JOIN public.artifacts a ON a.id=s.artifact_id
              WHERE s.id=p_share AND {NAMED} AND {ACTIVE}
                AND s.level IN ('comment','edit','contribute') FOR UPDATE OF s;
        ELSE
            SELECT s.* INTO grant_row FROM public.artifact_shares s
              JOIN public.artifacts a ON a.id=s.artifact_id
              WHERE s.id=p_share AND {NAMED} AND {ACTIVE} AND s.level IN ('comment','edit','contribute');
        END IF;
        IF NOT FOUND THEN RETURN; END IF;
        IF p_write THEN
            SELECT a.* INTO item FROM public.artifacts a WHERE a.id=grant_row.artifact_id FOR UPDATE;
        ELSE
            SELECT a.* INTO item FROM public.artifacts a WHERE a.id=grant_row.artifact_id;
        END IF;
        IF NOT FOUND OR NOT EXISTS (SELECT 1 FROM public.artifact_shares s
          JOIN public.artifacts a ON a.id=s.artifact_id
          WHERE s.id=p_share AND {NAMED} AND {ACTIVE} AND s.level IN ('comment','edit','contribute'))
        THEN RETURN; END IF;
        RETURN QUERY SELECT item.id, COALESCE(grant_row.version, grant_row.comment_from_version),
          grant_row.version, false, grant_row.recipient_email::text, item.version;
    END IF;
END
"""

ROW = f"""
SELECT jsonb_build_object(
 'id',c.id, 'thread_id',r.id, 'version',c.version, 'text',c.text, 'quote',c.quote,
 'reply_to',c.reply_to, 'created_at',to_char(c.created_at,'YYYY-MM-DD"T"HH24:MI:SS.US') || '+00:00',
 'resolved_at',to_char(r.resolved_at,'YYYY-MM-DD"T"HH24:MI:SS.US') || '+00:00',
 'state_changed_at',to_char(r.state_changed_at,'YYYY-MM-DD"T"HH24:MI:SS.US') || '+00:00',
 'is_mine',COALESCE(c.author_id={PRINCIPAL},false),
 'from_space',EXISTS(SELECT 1 FROM public.memberships m WHERE m.space_id=a.space_id AND m.person_id=c.author_id),
 'author_name',left(who.display_name,200)
) || CASE WHEN p_member THEN jsonb_build_object(
 'author_email',CASE WHEN EXISTS(SELECT 1 FROM public.memberships m WHERE m.space_id=a.space_id AND m.person_id=c.author_id) THEN NULL ELSE c.author_email END,
 'state_changed_by_name',left(resolver.display_name,200),
 'state_changed_by_email',CASE WHEN EXISTS(SELECT 1 FROM public.memberships m WHERE m.space_id=a.space_id AND m.person_id=r.state_changed_by) THEN NULL ELSE r.state_changed_email END
) ELSE '{{}}'::jsonb END
FROM public.artifact_comments c JOIN public.artifact_comments r ON r.id=COALESCE(c.root_id,c.id)
JOIN public.artifacts a ON a.id=c.artifact_id
LEFT JOIN public.persons who ON who.id=c.author_id
LEFT JOIN public.persons resolver ON resolver.id=r.state_changed_by
WHERE c.id=p_comment
"""

READ = """
DECLARE scope record; answer jsonb;
BEGIN
    SELECT * INTO scope FROM public.reef_comment_access(p_artifact,p_share,false);
    IF NOT FOUND THEN RETURN NULL; END IF;
    IF p_offset IS NULL OR p_offset<0 OR p_offset>5000 OR p_open IS NULL THEN
        RAISE EXCEPTION 'comment_cursor' USING ERRCODE='P0001';
    END IF;
    WITH visible AS MATERIALIZED (
      SELECT c.id,c.created_at FROM public.artifact_comments c
      JOIN public.artifact_comments r ON r.id=COALESCE(c.root_id,c.id)
      WHERE c.artifact_id=scope.artifact_id AND c.version>=scope.first_version
        AND (scope.fixed_version IS NULL OR c.version=scope.fixed_version)
        AND (NOT p_open OR r.resolved_at IS NULL)
    ), page AS (
      SELECT id,created_at FROM visible ORDER BY created_at,id LIMIT 100 OFFSET p_offset
    ), counts AS (SELECT count(*)::integer AS total FROM visible)
    SELECT jsonb_build_object(
      'comments',COALESCE((SELECT jsonb_agg(public.reef_comment_row(id,scope.is_member) ORDER BY created_at,id) FROM page),'[]'::jsonb),
      'remaining',greatest(0,total-p_offset-100),
      'next',CASE WHEN total>p_offset+100 THEN (p_offset+100)::text ELSE NULL END)
    INTO answer FROM counts;
    RETURN answer;
END
"""

CHANGE = f"""
DECLARE scope record; parent public.artifact_comments%ROWTYPE; root public.artifact_comments%ROWTYPE;
    chosen integer; root_key uuid; new_id uuid; source_text text; opened integer; total integer;
    at_time timestamp := clock_timestamp() AT TIME ZONE 'UTC';
BEGIN
    SELECT * INTO scope FROM public.reef_comment_access(p_artifact,p_share,true);
    IF NOT FOUND THEN RETURN NULL; END IF;
    IF p_action='add' THEN
        IF p_text IS NULL OR length(btrim(p_text,{WHITESPACE}))=0 OR length(p_text)>2000
          OR (p_quote IS NOT NULL AND (length(btrim(p_quote,{WHITESPACE}))=0 OR length(p_quote)>2000)) THEN
            RAISE EXCEPTION 'comment_text' USING ERRCODE='P0001';
        END IF;
        IF p_reply IS NOT NULL THEN
            SELECT c.* INTO parent FROM public.artifact_comments c
              WHERE c.id=p_reply AND c.artifact_id=scope.artifact_id AND c.version>=scope.first_version
                AND (scope.fixed_version IS NULL OR c.version=scope.fixed_version);
            IF NOT FOUND THEN RETURN NULL; END IF;
            chosen := parent.version; root_key := COALESCE(parent.root_id,parent.id);
            SELECT c.* INTO root FROM public.artifact_comments c WHERE c.id=root_key;
            IF p_version IS NOT NULL AND p_version<>chosen THEN
                RAISE EXCEPTION 'comment_version' USING ERRCODE='P0001';
            END IF;
        ELSE
            chosen := p_version;
            IF chosen IS NULL OR chosen<scope.first_version
              OR (scope.fixed_version IS NOT NULL AND chosen<>scope.fixed_version)
              THEN RETURN NULL; END IF;
        END IF;
        SELECT v.source INTO source_text FROM public.artifact_versions v
          WHERE v.artifact_id=scope.artifact_id AND v.number=chosen;
        IF NOT FOUND THEN RETURN NULL; END IF;
        IF p_quote IS NOT NULL AND position(p_quote IN source_text)=0 THEN
            RAISE EXCEPTION 'comment_quote' USING ERRCODE='P0001';
        END IF;
        SELECT count(*)::integer, count(*) FILTER(WHERE r.resolved_at IS NULL)::integer
          INTO total,opened FROM public.artifact_comments c
          JOIN public.artifact_comments r ON r.id=COALESCE(c.root_id,c.id)
          WHERE c.artifact_id=scope.artifact_id;
        IF total>=5000 THEN RAISE EXCEPTION 'comment_total_limit' USING ERRCODE='P0001'; END IF;
        IF (root_key IS NULL OR root.resolved_at IS NULL) AND opened>=1000 THEN
            RAISE EXCEPTION 'comment_open_limit' USING ERRCODE='P0001';
        END IF;
        IF (SELECT count(*) FROM public.artifact_comments c WHERE c.artifact_id=scope.artifact_id
            AND c.author_id={PRINCIPAL} AND c.created_at>at_time-interval '1 hour')>=60 THEN
            RAISE EXCEPTION 'comment_hourly_limit' USING ERRCODE='P0001';
        END IF;
        new_id:=gen_random_uuid();
        INSERT INTO public.artifact_comments(id,artifact_id,version,author_id,author_email,text,quote,reply_to,root_id,created_at)
          VALUES(new_id,scope.artifact_id,chosen,{PRINCIPAL},scope.recipient_email,p_text,p_quote,p_reply,root_key,at_time);
        RETURN public.reef_comment_row(new_id,scope.is_member);
    ELSIF p_action IN ('resolve','reopen') THEN
        SELECT c.* INTO parent FROM public.artifact_comments c WHERE c.id=p_comment
          AND c.artifact_id=scope.artifact_id AND c.version>=scope.first_version
          AND (scope.fixed_version IS NULL OR c.version=scope.fixed_version);
        IF NOT FOUND THEN RETURN NULL; END IF;
        root_key:=COALESCE(parent.root_id,parent.id);
        SELECT c.* INTO root FROM public.artifact_comments c WHERE c.id=root_key FOR UPDATE;
        IF (p_action='resolve')=(root.resolved_at IS NOT NULL) THEN
            RETURN public.reef_comment_row(root_key,scope.is_member);
        END IF;
        IF p_action='reopen' THEN
            SELECT count(*)::integer INTO opened FROM public.artifact_comments c
              JOIN public.artifact_comments r ON r.id=COALESCE(c.root_id,c.id)
              WHERE c.artifact_id=scope.artifact_id AND (r.resolved_at IS NULL OR r.id=root_key);
            IF opened>1000 THEN RAISE EXCEPTION 'comment_open_limit' USING ERRCODE='P0001'; END IF;
        END IF;
        UPDATE public.artifact_comments SET
          resolved_at=CASE WHEN p_action='resolve' THEN at_time ELSE NULL END,
          state_changed_at=at_time,state_changed_by={PRINCIPAL},state_changed_email=scope.recipient_email
          WHERE id=root_key;
        RETURN public.reef_comment_row(root_key,scope.is_member);
    END IF;
    RAISE EXCEPTION 'comment_action' USING ERRCODE='P0001';
END
"""

FUNCTIONS = (
    (
        "reef_comment_access(p_artifact uuid,p_share uuid,p_write boolean)",
        ACCESS,
        "TABLE(artifact_id uuid,first_version integer,fixed_version integer,is_member boolean,recipient_email text,current_version integer)",
        False,
    ),
    ("reef_comment_row(p_comment uuid,p_member boolean)", ROW, "jsonb", False),
    (
        "reef_comments(p_artifact uuid,p_share uuid,p_offset integer,p_open boolean)",
        READ,
        "jsonb",
        True,
    ),
    (
        "reef_comment_change(p_artifact uuid,p_share uuid,p_action text,p_version integer,p_text text,p_quote text,p_reply uuid,p_comment uuid)",
        CHANGE,
        "jsonb",
        True,
    ),
)


def comment_statements() -> list[str]:
    """Return comment constraints, rights and narrowly scoped functions.

    :returns: idempotent DDL after the comment table and share column exist
    """
    statements = [
        "ALTER TABLE artifact_comments ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE artifact_comments FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS artifact_comments_select ON artifact_comments",
        "CREATE POLICY artifact_comments_select ON artifact_comments FOR SELECT USING (artifact_id IN (SELECT id FROM artifacts WHERE space_id IN (SELECT reef_space_ids())))",
        "ALTER TABLE artifact_comments DROP CONSTRAINT IF EXISTS artifact_comment_version",
        "ALTER TABLE artifact_comments ADD CONSTRAINT artifact_comment_version FOREIGN KEY(artifact_id,version) REFERENCES artifact_versions(artifact_id,number) ON DELETE CASCADE",
        "ALTER TABLE artifact_comments DROP CONSTRAINT IF EXISTS artifact_comment_text",
        f"ALTER TABLE artifact_comments ADD CONSTRAINT artifact_comment_text CHECK(length(text)<=2000 AND length(btrim(text,{WHITESPACE}))>0 AND (quote IS NULL OR (length(quote)<=2000 AND length(btrim(quote,{WHITESPACE}))>0)))",
        "CREATE UNIQUE INDEX IF NOT EXISTS artifact_comments_identity ON artifact_comments(artifact_id,version,id)",
        "ALTER TABLE artifact_comments DROP CONSTRAINT IF EXISTS artifact_comment_root",
        "ALTER TABLE artifact_comments ADD CONSTRAINT artifact_comment_root FOREIGN KEY(artifact_id,version,root_id) REFERENCES artifact_comments(artifact_id,version,id) ON DELETE CASCADE",
        "ALTER TABLE artifact_comments DROP CONSTRAINT IF EXISTS artifact_comment_reply",
        "ALTER TABLE artifact_comments ADD CONSTRAINT artifact_comment_reply FOREIGN KEY(artifact_id,version,reply_to) REFERENCES artifact_comments(artifact_id,version,id) ON DELETE CASCADE",
        "CREATE INDEX IF NOT EXISTS artifact_comments_order ON artifact_comments(artifact_id,created_at,id)",
        "CREATE INDEX IF NOT EXISTS artifact_comments_author ON artifact_comments(artifact_id,author_id,created_at)",
        _for_authz("GRANT SELECT, INSERT, UPDATE ON artifact_comments TO %I"),
        _for_authz(
            "GRANT SELECT ON artifacts, artifact_versions, artifact_shares, memberships, persons TO %I"
        ),
    ]
    for role in ("reef_app", "reef_probe"):
        statements.append(
            f"DO $do$ BEGIN IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN REVOKE ALL ON artifact_comments FROM {role}; GRANT SELECT ON artifact_comments TO {role}; END IF; END $do$"
        )
    for signature, body, returns, public in FUNCTIONS:
        declarations = _function_ddl(
            signature,
            body,
            returns=returns,
            language="sql" if signature.startswith("reef_comment_row(") else "plpgsql",
            volatility="VOLATILE",
        )
        statements += declarations if public else declarations[:3]
    statements += _trigger(
        "reef_comment_floor",
        """BEGIN
        SELECT version INTO NEW.comment_from_version FROM public.artifacts WHERE id=NEW.artifact_id FOR UPDATE;
        RETURN NEW;
    END""",
    )
    statements += [
        "DROP TRIGGER IF EXISTS comment_floor ON artifact_shares",
        "CREATE TRIGGER comment_floor BEFORE INSERT ON artifact_shares FOR EACH ROW EXECUTE FUNCTION reef_comment_floor()",
        *_trigger(
            "reef_comment_author_clear",
            """BEGIN
            IF NEW.author_id IS NULL THEN NEW.author_email:=NULL; END IF;
            IF NEW.state_changed_by IS NULL THEN NEW.state_changed_email:=NULL; END IF;
            RETURN NEW;
        END""",
            definer=False,
        ),
        "DROP TRIGGER IF EXISTS comment_author_clear ON artifact_comments",
        "CREATE TRIGGER comment_author_clear BEFORE UPDATE ON artifact_comments FOR EACH ROW EXECUTE FUNCTION reef_comment_author_clear()",
    ]
    return statements


def drop_comment_functions() -> list[str]:
    """Remove comment helpers after their tables and triggers have gone.

    :returns: cleanup DDL, also used by the shared test schema
    """
    return [
        f"DROP FUNCTION IF EXISTS public.{signature}"
        for signature, *_ in reversed(FUNCTIONS)
    ] + [
        "DROP FUNCTION IF EXISTS public.reef_comment_floor()",
        "DROP FUNCTION IF EXISTS public.reef_comment_author_clear()",
    ]
