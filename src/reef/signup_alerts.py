"""Anonymous owner notifications for completed first sign-ins.

This is operational telemetry, independent of optional onboarding analytics.
Only the two successful first-sign-in paths call it, while their transaction
and principal are still active. Nothing is exported until that transaction
commits. The event has no account identifier or customer-supplied fields.
"""

import logfire

from reef.access import Principal
from reef.db import DB, after_commit
from reef.models import TestAccount
from reef.telemetry import is_configured

EVENT = "reef.signup.completed"


async def after_signup(principal: Principal) -> None:
    """Queue one event for a first sign-in, excluding flagged test accounts.

    The caller must be armed as this principal, inside transaction_scope.
    The existing self-only test-account policy supplies the exclusion without
    changing permissions or exporting the identity used to check it.
    """
    if not is_configured():
        return
    # Monitoring must not prevent signup. A savepoint also keeps a failed
    # exclusion query from poisoning the enclosing authentication transaction.
    point = await DB.current_transaction.get().savepoint()
    try:
        excluded = await TestAccount.exists().where(
            TestAccount.person_id == principal.person_id
        )
    except Exception:  # noqa: BLE001
        await point.rollback_to()
        # Fail closed for notification if we cannot establish eligibility.
        after_commit(lambda: logfire.warning("reef.signup.notification_skipped"))
        return
    finally:
        await point.release()
    if excluded:
        return
    after_commit(_record)


def _record() -> None:
    """Use the event timestamp as the signup time; export no custom fields."""
    logfire.info(EVENT)
