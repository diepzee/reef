"""Space-scoped history and suppression for generated overviews."""


def gather_statements() -> list[str]:
    """Protect provenance and retain a unique record for each generated version.

    :returns: idempotent DDL, after the separate table exists
    """
    read = "space_id IN (SELECT reef_space_ids())"
    write = "space_id IN (SELECT reef_member_space_ids())"
    statements = [
        "ALTER TABLE gather_provenance ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE gather_provenance FORCE ROW LEVEL SECURITY",
        "CREATE UNIQUE INDEX IF NOT EXISTS gather_provenance_version ON gather_provenance (engram_id, version)",
    ]
    for action in ("select", "insert", "update", "delete"):
        statements.append(
            f"DROP POLICY IF EXISTS gather_provenance_{action} ON gather_provenance"
        )
        predicate = (
            f"USING ({read})"
            if action == "select"
            else f"WITH CHECK ({write})"
            if action == "insert"
            else f"USING ({write}) WITH CHECK ({write})"
            if action == "update"
            else f"USING ({write})"
        )
        statements.append(
            f"CREATE POLICY gather_provenance_{action} ON gather_provenance FOR {action.upper()} {predicate}"
        )
    for role in ("reef_app", "reef", "reef_probe", "rif_app", "rif", "rif_probe"):
        statements.append(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON gather_provenance TO {role}; END IF; END $$"
        )
    return statements
