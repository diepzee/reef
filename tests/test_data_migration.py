"""Frozen storage rules must match the production-role schema used by tests."""


def test_data_migration_freezes_the_current_rules():
    """The migration contains the exact locked helpers, never runtime imports."""
    from reef.data_schema import data_statements
    from reef.piccolo_migrations.reef_2026_12_25t02_00_00_000000 import STATEMENTS

    assert all(statement in STATEMENTS for statement in data_statements())
