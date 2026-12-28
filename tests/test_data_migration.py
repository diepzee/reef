"""Frozen storage rules must match the production-role schema used by tests."""

from former_names import without_former_names


def test_data_migration_freezes_the_current_rules():
    """The migration contains the exact locked helpers, never runtime imports."""
    from reef.data_schema import data_statements
    from reef.piccolo_migrations.reef_2026_12_25t02_00_00_000000 import STATEMENTS

    frozen = without_former_names(STATEMENTS)
    assert all(statement in frozen for statement in data_statements())
