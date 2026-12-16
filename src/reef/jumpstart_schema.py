"""Row security and constraints for private Jumpstart batches."""

from reef.rls import PRINCIPAL, _for_authz, _function_ddl


def statements() -> list[str]:
    """Return idempotent guards for the current schema.

    :returns: SQL to apply after creating the tables
    """
    own = "person_id = NULLIF(current_setting('app.person_id', true), '')::uuid"
    result = [
        "CREATE INDEX IF NOT EXISTS jumpstart_batches_person_id ON jumpstart_batches (person_id)",
        "ALTER TABLE jumpstart_embedding_slots ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE jumpstart_embedding_slots FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS jumpstart_slot_owner ON jumpstart_embedding_slots",
        "CREATE POLICY jumpstart_slot_owner ON jumpstart_embedding_slots USING (batch_id IN (SELECT id FROM jumpstart_batches)) WITH CHECK (batch_id IN (SELECT id FROM jumpstart_batches))",
        "CREATE UNIQUE INDEX IF NOT EXISTS jumpstart_embedding_slot ON jumpstart_embedding_slots (batch_id, item)",
        "ALTER TABLE jumpstart_batches ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE jumpstart_batches FORCE ROW LEVEL SECURITY",
        "DROP POLICY IF EXISTS jumpstart_owner ON jumpstart_batches",
        f"CREATE POLICY jumpstart_owner ON jumpstart_batches USING ({own}) WITH CHECK ({own})",
        "CREATE UNIQUE INDEX IF NOT EXISTS jumpstart_attachment_item ON attachments (jumpstart_batch, jumpstart_item) WHERE jumpstart_batch IS NOT NULL",
        "ALTER TABLE jumpstart_batches DROP CONSTRAINT IF EXISTS jumpstart_bonus_sane",
        "ALTER TABLE jumpstart_batches ADD CONSTRAINT jumpstart_bonus_sane CHECK (bonus_pages BETWEEN 0 AND 10000)",
    ]
    for role in ("reef_app", "reef", "reef_probe", "rif_app", "rif", "rif_probe"):
        result.append(
            f"DO $do$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON jumpstart_batches TO {role}; "
            f"GRANT SELECT, INSERT ON jumpstart_embedding_slots TO {role}; "
            f"REVOKE UPDATE (jumpstart_first_batch) ON persons FROM {role}; END IF; END $do$"
        )
    # Like joined_open_door, the claim is not a self-editable person column.
    result += [
        _for_authz("GRANT UPDATE (jumpstart_first_batch) ON persons TO %I"),
        _for_authz("GRANT UPDATE ON jumpstart_batches TO %I"),
        _for_authz("GRANT SELECT, DELETE ON jumpstart_embedding_slots TO %I"),
    ]
    result += _function_ddl(
        "reef_claim_jumpstart(p_file uuid)",
        f"""
DECLARE
    batch uuid;
    slot integer;
BEGIN
    SELECT b.id, a.jumpstart_item INTO batch, slot
      FROM public.attachments a
      JOIN public.jumpstart_batches b ON b.id = a.jumpstart_batch
      JOIN public.spaces s ON s.id = a.space_id
     WHERE a.id = p_file AND a.status = 'ready'
       AND b.person_id = {PRINCIPAL} AND b.removed_at IS NULL
       AND s.kind = 'personal' AND s.owner_person_id = {PRINCIPAL}
     FOR NO KEY UPDATE OF b;
    IF batch IS NULL THEN
        RAISE EXCEPTION 'not an owned ready drop file' USING ERRCODE = '42501';
    END IF;
    UPDATE public.persons SET jumpstart_first_batch = batch
     WHERE id = {PRINCIPAL} AND jumpstart_first_batch IS NULL;
    UPDATE public.jumpstart_batches SET uploaded_items = array_append(uploaded_items, slot)
     WHERE id = batch AND NOT slot = ANY(uploaded_items);
END
""",
        returns="void",
        reads=("persons", "attachments", "spaces", "jumpstart_batches"),
        volatility="VOLATILE",
        language="plpgsql",
    )
    result += _function_ddl(
        "reef_jumpstart_test_reset()",
        f"""
DECLARE stamp timestamptz;
BEGIN
    stamp := public.reef_test_account_reset();
    UPDATE public.persons SET jumpstart_first_batch = NULL WHERE id = {PRINCIPAL};
    UPDATE public.jumpstart_batches
       SET bonus_pages = 0, uploaded_items = '{{}}',
           removed_at = LOCALTIMESTAMP, manifest = '[]'
     WHERE person_id = {PRINCIPAL};
    DELETE FROM public.jumpstart_embedding_slots
     WHERE batch_id IN (SELECT id FROM public.jumpstart_batches WHERE person_id = {PRINCIPAL});
    RETURN stamp;
END
""",
        returns="timestamptz",
        reads=("persons", "jumpstart_batches"),
        volatility="VOLATILE",
        language="plpgsql",
    )
    return result
