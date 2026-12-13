"""Read every word of a file's page into its search vector (RUG-91).

Postgres's text parser takes ``<script`` and ``<style`` in a page's text for
the start of an HTML element and reads no word until its end, and it stops at
a tag with a quote that never closes. Word search did not find those words.

``file_pages.search_vector`` is now built from the text with a space behind
every ``<``, so the parser never starts a tag. ``engrams`` and ``attachments``
keep their expression: a count in production found the fault in pages only.

One statement changes the generated column's expression. Postgres rewrites
``file_pages`` and its indexes, and builds every page's vector again, under
an ACCESS EXCLUSIVE lock: until it commits, nobody reads or writes a page, so
a search that looks in files and the worker that stores pages wait. No other
table is locked. Measured on the test machine with made-up pages of 3,000
characters: 1.4 seconds for 3,000 pages and 4.8 seconds for 10,000. The time
follows the amount of text: 10,000 pages of 6,000 characters took 10 seconds.
It waits at most five seconds to get the lock, and fails without changing
anything when it does not get it.

The alternative, a second column filled in batches and swapped in, holds the
lock for milliseconds. A generated column cannot be added without the same
rewrite, so that column would be an ordinary one kept by a trigger, filled
by a job that row security does not stop. That is not worth it for a few
seconds on a table this size.

The column keeps its name, type, place and grants, so the previous release
keeps working against it if a deploy is rolled back. Running it twice only
builds the same vectors again. The SQL is fixed text: :data:`STATEMENTS`
holds ``reef.search.PAGE_VECTOR`` as it was on the day this was written.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-13T15:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "file pages: every word in the search vector"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE file_pages ALTER COLUMN search_vector SET EXPRESSION AS (setweight(to_tsvector('english', coalesce(NULL, '')), 'A') || setweight(to_tsvector('english', replace(left(coalesce(text, ''), 200000), '<', '< ')), 'B') || setweight(to_tsvector('dutch', coalesce(NULL, '')), 'A') || setweight(to_tsvector('dutch', replace(left(coalesce(text, ''), 200000), '<', '< ')), 'B'))",
]

#: The expression of ``2026-11-21T12:00:00``, for the way back. The same
#: rewrite under the same lock.
BACKWARDS = [
    "SET LOCAL lock_timeout = '5s'",
    "ALTER TABLE file_pages ALTER COLUMN search_vector SET EXPRESSION AS (setweight(to_tsvector('english', coalesce(NULL, '')), 'A') || setweight(to_tsvector('english', left(coalesce(text, ''), 200000)), 'B') || setweight(to_tsvector('dutch', coalesce(NULL, '')), 'A') || setweight(to_tsvector('dutch', left(coalesce(text, ''), 200000)), 'B'))",
]


async def forwards() -> MigrationManager:
    """Change the expression, and with it every stored vector.

    :returns: configured migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def run() -> None:
        """Apply the fixed statements in one transaction."""
        await run_ddl_atomically(STATEMENTS)

    async def run_backwards() -> None:
        """Put the previous expression back, in one transaction."""
        await run_ddl_atomically(BACKWARDS)

    manager.add_raw(run)
    manager.add_raw_backwards(run_backwards)
    return manager
