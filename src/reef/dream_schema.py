"""Row security and guards for the dream journal."""

from reef.rls import HELPER_SEARCH_PATH, PRINCIPAL, _function_ddl


def dream_statements() -> list[str]:
    """Return idempotent journal policies and transaction guards.

    :returns: SQL to apply after the journal tables exist
    """
    own = f"person_id = {PRINCIPAL}"
    read = "space_id IN (SELECT reef_space_ids())"
    write = "space_id IN (SELECT reef_member_space_ids())"
    statements = [
        "ALTER TABLE dreams ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE dreams FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS dreams_owner ON dreams",
        f"CREATE POLICY dreams_owner ON dreams USING ({own}) WITH CHECK ({own})",
        "ALTER TABLE dream_actions ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE dream_actions FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS dream_actions_read ON dream_actions",
        f"CREATE POLICY dream_actions_read ON dream_actions FOR SELECT USING ({read})",
        "DROP POLICY IF EXISTS dream_actions_insert ON dream_actions",
        (
            "CREATE POLICY dream_actions_insert ON dream_actions FOR INSERT WITH CHECK ("
            f"{write} AND dream_id IN (SELECT id FROM dreams) AND "
            "space_id IN (SELECT id FROM spaces WHERE owner_person_id = "
            f"{PRINCIPAL}))"
        ),
        "DROP POLICY IF EXISTS dream_actions_undo ON dream_actions",
        (
            f"CREATE POLICY dream_actions_undo ON dream_actions FOR UPDATE USING ({write}) "
            f"WITH CHECK ({write})"
        ),
        "CREATE UNIQUE INDEX IF NOT EXISTS dream_actions_order ON dream_actions (dream_id, position)",
        "CREATE INDEX IF NOT EXISTS dream_actions_engram_id ON dream_actions (engram_id)",
        "ALTER TABLE dream_actions DROP CONSTRAINT IF EXISTS dream_actions_kind",
        "ALTER TABLE dream_actions ADD CONSTRAINT dream_actions_kind CHECK (kind IN ('create', 'rewrite', 'link', 'unlink'))",
        "ALTER TABLE dreams DROP CONSTRAINT IF EXISTS dreams_status",
        "ALTER TABLE dreams ADD CONSTRAINT dreams_status CHECK (status IN ('planning', 'applied', 'checked', 'refused', 'undone', 'partly_undone'))",
        "ALTER TABLE revisions DROP CONSTRAINT IF EXISTS revisions_channel_known",
        "ALTER TABLE revisions ADD CONSTRAINT revisions_channel_known CHECK (channel IS NULL OR channel IN ('assistant', 'person', 'system', 'dream'))",
        # A trigger function runs with its own search path, also when the
        # write comes from inside a helper, so it names ``public`` itself.
        f"""CREATE OR REPLACE FUNCTION public.reef_dream_revision() RETURNS trigger
        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = {HELPER_SEARCH_PATH} AS $reef$
        BEGIN
          IF NULLIF(current_setting('app.dream_id', true), '') IS NOT NULL THEN
            IF NOT EXISTS (SELECT 1 FROM public.dreams WHERE id =
              current_setting('app.dream_id')::uuid AND status = 'planning') THEN
              RAISE EXCEPTION 'dream_not_planning';
            END IF;
            NEW.channel := 'dream';
          ELSIF NEW.channel = 'dream' THEN
            RAISE EXCEPTION 'dream_transaction_required';
          END IF;
          RETURN NEW;
        END $reef$""",
        "DROP TRIGGER IF EXISTS dream_revision ON revisions",
        "CREATE TRIGGER dream_revision BEFORE INSERT ON revisions FOR EACH ROW EXECUTE FUNCTION reef_dream_revision()",
        f"""CREATE OR REPLACE FUNCTION public.reef_link_version() RETURNS trigger
        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = {HELPER_SEARCH_PATH} AS $reef$
        BEGIN NEW.version := OLD.version + 1; RETURN NEW; END $reef$""",
        "DROP TRIGGER IF EXISTS link_version ON links",
        "CREATE TRIGGER link_version BEFORE UPDATE ON links FOR EACH ROW EXECUTE FUNCTION reef_link_version()",
        # Restrictive: ordinary saves keep their existing policies; a dream
        # transaction may only write the one owned target space.
        "DROP POLICY IF EXISTS dream_owner_write ON engrams",
        (
            "CREATE POLICY dream_owner_write ON engrams AS RESTRICTIVE FOR ALL USING ("
            "NULLIF(current_setting('app.dream_id', true), '') IS NULL OR "
            "(space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid AND "
            f"space_id IN (SELECT id FROM spaces WHERE owner_person_id = {PRINCIPAL})))"
        ),
        *_function_ddl(
            "reef_dream_retire_links(p_engram uuid)",
            f"""DECLARE target uuid;
            BEGIN
              target := NULLIF(current_setting('app.dream_space_id', true), '')::uuid;
              IF NOT EXISTS (SELECT 1 FROM public.dreams d JOIN public.spaces s ON s.id = target
                JOIN public.engrams e ON e.space_id = s.id WHERE e.id = p_engram
                AND d.id = NULLIF(current_setting('app.dream_id', true), '')::uuid
                AND d.person_id = {PRINCIPAL} AND s.owner_person_id = {PRINCIPAL}
                AND d.status = 'planning') THEN RAISE EXCEPTION 'dream_scope'; END IF;
              IF EXISTS (SELECT 1 FROM public.links l JOIN public.engrams e ON e.id = l.to_engram_id
                JOIN public.engrams p ON p.id = l.from_engram_id WHERE p.id = p_engram
                AND l.source = 'wikilink' AND l.status = 'active'
                AND NOT (l.target_text = ANY(COALESCE(p.reference_targets, '{{}}')))
                AND e.space_id <> target) THEN RAISE EXCEPTION USING ERRCODE = 'PDR01', MESSAGE = 'dream_link_scope'; END IF;
              RETURN QUERY UPDATE public.links l SET status = 'superseded', superseded_at = LOCALTIMESTAMP
                FROM public.engrams p WHERE p.id = p_engram AND l.from_engram_id = p.id
                AND l.source = 'wikilink' AND l.status = 'active'
                AND NOT (l.target_text = ANY(COALESCE(p.reference_targets, '{{}}')))
                AND l.to_engram_id IN (SELECT id FROM public.engrams WHERE space_id = target)
                RETURNING l.*;
            END""",
            returns="SETOF public.links",
            reads=("dreams", "spaces", "engrams"),
            writes=("links",),
            volatility="VOLATILE",
            language="plpgsql",
        ),
        *_function_ddl(
            "reef_dream_status(p_dream uuid)",
            f"""BEGIN
              IF NOT EXISTS (SELECT 1 FROM public.dream_actions WHERE dream_id = p_dream
                AND space_id IN (SELECT space_id FROM public.memberships WHERE
                  person_id = {PRINCIPAL} AND role::text = 'member'::text)) THEN RETURN; END IF;
              UPDATE public.dreams SET status = CASE WHEN EXISTS (SELECT 1 FROM public.dream_actions
                WHERE dream_id = p_dream AND undone_at IS NULL) THEN 'partly_undone'
                ELSE 'undone' END WHERE id = p_dream AND EXISTS (SELECT 1 FROM public.dream_actions
                WHERE dream_id = p_dream AND undone_at IS NOT NULL);
            END""",
            returns="void",
            reads=("dream_actions", "memberships"),
            writes=("dreams",),
            volatility="VOLATILE",
            language="plpgsql",
        ),
        *_function_ddl(
            "reef_dream_remove(p_action uuid)",
            f"""DECLARE a public.dream_actions%ROWTYPE; current_version integer;
            BEGIN
              SELECT * INTO a FROM public.dream_actions WHERE id = p_action AND kind = 'create'
                AND undone_at IS NULL AND space_id IN (SELECT space_id FROM public.memberships
                WHERE person_id = {PRINCIPAL} AND role::text = 'member'::text) FOR UPDATE;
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
                undone_by = {PRINCIPAL}, undo_note = 'undone' WHERE id = a.id;
              RETURN true;
            END""",
            returns="boolean",
            reads=("memberships", "links", "attachments"),
            writes=("dream_actions", "revisions", "engrams", "spaces"),
            volatility="VOLATILE",
            language="plpgsql",
        ),
        *_function_ddl(
            "reef_dream_link(p_action uuid, p_undo boolean)",
            f"""DECLARE a public.dream_actions%ROWTYPE; changed integer;
            BEGIN
              SELECT * INTO a FROM public.dream_actions WHERE id = p_action
                AND space_id IN (SELECT space_id FROM public.memberships WHERE
                  person_id = {PRINCIPAL} AND role::text = 'member'::text);
              IF NOT FOUND OR a.undone_at IS NOT NULL THEN RETURN false; END IF;
              IF NOT p_undo AND NOT EXISTS (SELECT 1 FROM public.dreams WHERE
                id = a.dream_id AND person_id = {PRINCIPAL} AND status = 'planning'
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
            END""",
            returns="boolean",
            reads=("dream_actions", "dreams", "memberships", "engrams"),
            writes=("links",),
            volatility="VOLATILE",
            language="plpgsql",
        ),
    ]
    for role in ("reef_app", "reef", "reef_probe", "rif_app", "rif", "rif_probe"):
        statements.append(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON dreams TO {role}; "
            f"GRANT SELECT, INSERT ON dream_actions TO {role}; "
            f"REVOKE UPDATE ON dream_actions FROM {role}; "
            f"GRANT UPDATE (undone_at, undone_by, undo_note) ON dream_actions TO {role}; "
            "END IF; END $$"
        )
    return statements + outside_model_statements() + review_statements()


def review_statements() -> list[str]:
    """Reset consent for every ownership mutation and index attempted versions.

    :returns: SQL installed after the consent and attempt columns exist
    """
    return [
        "CREATE INDEX IF NOT EXISTS dreams_attempted_versions ON dreams USING gin (attempted_versions)",
        f"""CREATE OR REPLACE FUNCTION public.reef_reset_outside_consent() RETURNS trigger
        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = {HELPER_SEARCH_PATH} AS $reef$
        BEGIN
          IF NEW.owner_person_id IS DISTINCT FROM OLD.owner_person_id THEN
            NEW.allow_outside_model := false;
          END IF;
          RETURN NEW;
        END $reef$""",
        "REVOKE ALL ON FUNCTION reef_reset_outside_consent() FROM PUBLIC",
        "DROP TRIGGER IF EXISTS spaces_reset_outside_consent ON spaces",
        "CREATE TRIGGER spaces_reset_outside_consent BEFORE UPDATE OF owner_person_id ON spaces FOR EACH ROW EXECUTE FUNCTION reef_reset_outside_consent()",
    ]


def outside_model_statements() -> list[str]:
    """Let only the current owner change a space's outside-provider consent.

    Ordinary roles retain UPDATE(version) only. The bounded helper also
    checks membership, including for the owner, before changing consent.

    :returns: SQL to install after the consent column exists
    """
    return _function_ddl(
        "reef_allow_outside_model(p_space uuid, p_allow boolean)",
        f"""UPDATE public.spaces SET allow_outside_model = p_allow
            WHERE id = p_space AND owner_person_id = {PRINCIPAL}
            AND id IN (SELECT space_id FROM public.memberships WHERE person_id = {PRINCIPAL}
              AND role::text = 'member'::text) RETURNING true""",
        returns="boolean",
        reads=("memberships",),
        writes=("spaces",),
        volatility="VOLATILE",
    )
