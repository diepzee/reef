"""Reserve thumbnail jobs for the app, which can write to storage."""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-19T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "route thumbnail jobs to the app"

STATEMENTS = [
    """CREATE OR REPLACE FUNCTION public.reef_claim_job(worker text) RETURNS TABLE(job_id uuid, job_kind text, job_person_id uuid, job_subject_ids uuid[], job_attempts integer) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
    -- A job whose worker died on its last allowed attempt would otherwise
    -- stay 'running' forever: nothing may claim it again, and the worker
    -- that would have recorded the failure is gone.
    UPDATE public.jobs SET status = 'failed', error = 'LeaseExpired',
        locked_by = NULL, locked_at = NULL, finished_at = LOCALTIMESTAMP
    WHERE id IN (
        SELECT d.id FROM public.jobs d
        WHERE d.status = 'running'
          AND d.attempts >= 5
          AND d.locked_at < LOCALTIMESTAMP - interval '300 seconds'
        FOR UPDATE SKIP LOCKED
    );
    RETURN QUERY
    UPDATE public.jobs j SET status = 'running', attempts = j.attempts + 1,
        locked_by = left(worker, 255), locked_at = LOCALTIMESTAMP
    WHERE j.id = (
        SELECT c.id FROM public.jobs c
        WHERE (worker LIKE 'thumbnail:%') = (c.kind = 'make_thumbnail')
          AND ((c.status = 'queued' AND c.run_after <= LOCALTIMESTAMP)
           OR (c.status = 'running' AND c.locked_at
               < LOCALTIMESTAMP - interval '300 seconds'))
        ORDER BY c.run_after, c.created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING j.id, j.kind::text, j.person_id, j.subject_ids, j.attempts;
END
$reef$""",
]

BACKWARDS = [
    """CREATE OR REPLACE FUNCTION public.reef_claim_job(worker text) RETURNS TABLE(job_id uuid, job_kind text, job_person_id uuid, job_subject_ids uuid[], job_attempts integer) LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $reef$
BEGIN
    -- A job whose worker died on its last allowed attempt would otherwise
    -- stay 'running' forever: nothing may claim it again, and the worker
    -- that would have recorded the failure is gone.
    UPDATE public.jobs SET status = 'failed', error = 'LeaseExpired',
        locked_by = NULL, locked_at = NULL, finished_at = LOCALTIMESTAMP
    WHERE id IN (
        SELECT d.id FROM public.jobs d
        WHERE d.status = 'running'
          AND d.attempts >= 5
          AND d.locked_at < LOCALTIMESTAMP - interval '300 seconds'
        FOR UPDATE SKIP LOCKED
    );
    RETURN QUERY
    UPDATE public.jobs j SET status = 'running', attempts = j.attempts + 1,
        locked_by = left(worker, 255), locked_at = LOCALTIMESTAMP
    WHERE j.id = (
        SELECT c.id FROM public.jobs c
        WHERE (c.status = 'queued' AND c.run_after <= LOCALTIMESTAMP)
           OR (c.status = 'running' AND c.locked_at
               < LOCALTIMESTAMP - interval '300 seconds')
        ORDER BY c.run_after, c.created_at
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    )
    RETURNING j.id, j.kind::text, j.person_id, j.subject_ids, j.attempts;
END
$reef$""",
]


async def forwards() -> MigrationManager:
    """Replace the claim function in one transaction.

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
