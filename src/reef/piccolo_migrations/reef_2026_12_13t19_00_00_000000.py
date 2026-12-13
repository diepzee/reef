"""Prevent deleting an owner from cascading into their spaces.

``NO ACTION`` checks the reference at statement end. The constraint remains
non-deferrable: callers must delete sole-member spaces or transfer shared
spaces before deleting their owner. Account deletion already does both.

The constraint name comes from the November 20 rename migration. Replacing
it takes an exclusive table lock; a five-second timeout leaves the old
constraint intact if the lock is unavailable. Backwards restores CASCADE.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-13T19:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "deleting a space owner no longer deletes their spaces"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE public.spaces DROP CONSTRAINT spaces_owner_person_id_fkey",
    (
        "ALTER TABLE public.spaces ADD CONSTRAINT spaces_owner_person_id_fkey "
        "FOREIGN KEY (owner_person_id) REFERENCES public.persons(id) "
        "ON UPDATE CASCADE ON DELETE NO ACTION"
    ),
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE public.spaces DROP CONSTRAINT spaces_owner_person_id_fkey",
    (
        "ALTER TABLE public.spaces ADD CONSTRAINT spaces_owner_person_id_fkey "
        "FOREIGN KEY (owner_person_id) REFERENCES public.persons(id) "
        "ON UPDATE CASCADE ON DELETE CASCADE"
    ),
]


async def forwards() -> MigrationManager:
    """Configure the reversible constraint replacement.

    :returns: the migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Replace the constraint in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Restore cascading owner deletion in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
