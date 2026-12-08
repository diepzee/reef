"""Undo of a dream removes the link rows that dream added.

Frozen SQL: replaying this migration never imports current policy or model code.

Replacing the function keeps its owner and grants from 2026-12-04T10:00,
which already let the owner delete link rows.
"""

from piccolo.apps.migrations.auto.migration_manager import MigrationManager

from reef.db import run_ddl_atomically

ID = "2026-12-08T12:00:00:000000"
VERSION = "1.36.0"
DESCRIPTION = "dream undo removes links the dream added"

STATEMENTS = [
    "SET LOCAL lock_timeout = '5s'",
    "CREATE OR REPLACE FUNCTION reef_dream_link(p_action uuid, p_undo boolean) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $reef$DECLARE a dream_actions%ROWTYPE; changed integer;\n            BEGIN\n              SELECT * INTO a FROM dream_actions WHERE id = p_action\n                AND space_id IN (SELECT space_id FROM memberships WHERE\n                  person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND role = 'member');\n              IF NOT FOUND OR a.undone_at IS NOT NULL THEN RETURN false; END IF;\n              IF NOT p_undo AND NOT EXISTS (SELECT 1 FROM dreams WHERE\n                id = a.dream_id AND person_id = NULLIF(current_setting('app.person_id', true), '')::uuid AND status = 'planning'\n                AND id::text = current_setting('app.dream_id', true)\n                AND a.space_id = NULLIF(current_setting('app.dream_space_id', true), '')::uuid) THEN\n                RETURN false;\n              END IF;\n              -- A row this dream inserted did not exist before it: undo\n              -- removes it, so the links are exactly as before the dream.\n              -- The journal keeps the action, and its link id, as history.\n              IF p_undo AND a.link_status_before IS NULL THEN\n                DELETE FROM links WHERE id = a.link_id AND version = a.version_after\n                  AND from_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id)\n                  AND to_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id);\n                GET DIAGNOSTICS changed = ROW_COUNT;\n                RETURN changed = 1;\n              END IF;\n              UPDATE links SET status = CASE WHEN p_undo THEN\n                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END,\n                superseded_at = CASE WHEN (CASE WHEN p_undo THEN\n                COALESCE(a.link_status_before, 'superseded') ELSE a.link_status_after END)\n                = 'active' THEN NULL ELSE LOCALTIMESTAMP END\n              WHERE id = a.link_id AND version = CASE WHEN p_undo THEN\n                a.version_after ELSE a.version_before END\n                AND from_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id)\n                AND to_engram_id IN (SELECT id FROM engrams WHERE space_id = a.space_id);\n              GET DIAGNOSTICS changed = ROW_COUNT;\n              RETURN changed = 1;\n            END$reef$",
]


async def forwards():
    """Replace the guarded dream link helper.

    :returns: migration manager
    """
    manager = MigrationManager(
        migration_id=ID, app_name="reef", description=DESCRIPTION
    )

    async def install():
        """Apply the change atomically."""
        await run_ddl_atomically(STATEMENTS)

    manager.add_raw(install)
    return manager
