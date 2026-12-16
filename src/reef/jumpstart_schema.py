"""Row security and constraints for private Jumpstart batches."""


def statements() -> list[str]:
    """Return idempotent guards for the current schema.

    :returns: SQL to apply after creating the tables
    """
    own = "person_id = NULLIF(current_setting('app.person_id', true), '')::uuid"
    result = [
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
            f"GRANT UPDATE (jumpstart_first_batch) ON persons TO {role}; END IF; END $do$"
        )
    return result
