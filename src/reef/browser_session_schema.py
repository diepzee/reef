"""Owner-only policies for browser sign-ins, separate from assistant tokens."""


def statements() -> list[str]:
    """Return the policies for the current model, also used by the test schema."""
    own = "person_id = NULLIF(current_setting('app.person_id', true), '')::uuid"
    result = [
        "ALTER TABLE browser_sessions ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE browser_sessions FORCE ROW LEVEL SECURITY",
        f"CREATE POLICY browser_sessions_own ON browser_sessions USING ({own}) WITH CHECK ({own})",
        "CREATE INDEX browser_sessions_person ON browser_sessions (person_id)",
    ]
    for role in ("reef_app", "reef_probe"):
        result.append(
            f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') "
            f"THEN GRANT SELECT, INSERT, UPDATE, DELETE ON browser_sessions TO {role}; "
            "END IF; END $$"
        )
    return result
