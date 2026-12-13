"""Take ``public`` out of the trigger functions' search path.

Replaces the three functions that triggers call, with fixed text that never
imports current code: ``reef_dream_revision`` (on ``revisions``),
``reef_link_version`` (on ``links``) and ``reef_reset_outside_consent`` (on
``spaces``). Two things change:

- ``search_path`` becomes ``pg_catalog, pg_temp``, as for the helper
  functions. The first two had ``public, pg_catalog``, which looks in
  ``public`` before the system catalog: a function or operator made there
  with the name and argument types of a built-in was called in its place.
  The third had ``pg_catalog, public, pg_temp``.
- The one table a body names is written ``public.dreams``. Nothing else in
  the bodies comes from ``public``: they read and set fields of the row being
  written, call ``current_setting`` and ``NULLIF``, and use ``+``, ``=`` and
  ``IS DISTINCT FROM`` on built-in types.

A trigger function runs with its own search path, also when the write comes
from inside a helper function. None of the three runs with its owner's
rights, before or after. No rule changes.

CREATE OR REPLACE keeps each function's identity, owner and grants, so the
triggers keep pointing at them. No trigger is dropped or created. Language,
volatility and whose rights apply are restated as they were; everything else
was and stays at its default. Postgres does not check a plpgsql body against
the tables when it replaces the function, so this locks no table: it changes
three rows in the function catalog and nothing else. All of it is one
transaction and is safe to run twice.

Only a function's owner, a member of the owner's role or a superuser may
replace it. If the migration role is none of those for any one of the three,
the migration fails and changes nothing.

A request in flight keeps the definition it started with, and its next write
gets the new one. Both do the same.

Backwards restores the definitions and the search paths that
``2026-12-04T10:00:00`` and ``2026-12-04T15:00:00`` left, again in place.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-13T18:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "trigger functions no longer look in public"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE OR REPLACE FUNCTION public.reef_dream_revision() RETURNS trigger\n        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n          IF NULLIF(current_setting('app.dream_id', true), '') IS NOT NULL THEN\n            IF NOT EXISTS (SELECT 1 FROM public.dreams WHERE id =\n              current_setting('app.dream_id')::uuid AND status = 'planning') THEN\n              RAISE EXCEPTION 'dream_not_planning';\n            END IF;\n            NEW.channel := 'dream';\n          ELSIF NEW.channel = 'dream' THEN\n            RAISE EXCEPTION 'dream_transaction_required';\n          END IF;\n          RETURN NEW;\n        END $reef$",
    "CREATE OR REPLACE FUNCTION public.reef_link_version() RETURNS trigger\n        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN NEW.version := OLD.version + 1; RETURN NEW; END $reef$",
    "CREATE OR REPLACE FUNCTION public.reef_reset_outside_consent() RETURNS trigger\n        LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path = pg_catalog, pg_temp AS $reef$\n        BEGIN\n          IF NEW.owner_person_id IS DISTINCT FROM OLD.owner_person_id THEN\n            NEW.allow_outside_model := false;\n          END IF;\n          RETURN NEW;\n        END $reef$",
]

BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE OR REPLACE FUNCTION public.reef_dream_revision() RETURNS trigger\n        LANGUAGE plpgsql SET search_path = public, pg_catalog AS $$\n        BEGIN\n          IF NULLIF(current_setting('app.dream_id', true), '') IS NOT NULL THEN\n            IF NOT EXISTS (SELECT 1 FROM dreams WHERE id =\n              current_setting('app.dream_id')::uuid AND status = 'planning') THEN\n              RAISE EXCEPTION 'dream_not_planning';\n            END IF;\n            NEW.channel := 'dream';\n          ELSIF NEW.channel = 'dream' THEN\n            RAISE EXCEPTION 'dream_transaction_required';\n          END IF;\n          RETURN NEW;\n        END $$",
    "CREATE OR REPLACE FUNCTION public.reef_link_version() RETURNS trigger\n        LANGUAGE plpgsql SET search_path = public, pg_catalog AS $$\n        BEGIN NEW.version := OLD.version + 1; RETURN NEW; END $$",
    "CREATE OR REPLACE FUNCTION public.reef_reset_outside_consent() RETURNS trigger\n        LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $reef$\n        BEGIN\n          IF NEW.owner_person_id IS DISTINCT FROM OLD.owner_person_id THEN\n            NEW.allow_outside_model := false;\n          END IF;\n          RETURN NEW;\n        END $reef$",
]


async def forwards() -> MigrationManager:
    """Replace the three trigger functions in one transaction.

    :returns: configured migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed statements in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def undo() -> None:
        """Restore the previous definitions in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(undo)
    return manager
