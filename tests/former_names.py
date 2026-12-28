"""Compare migrations from before the rename with the rules of today.

Until 28 December 2026 every rule also named the roles this app had when it
was called rif. Migrations keep that text for good; the live rules do not.
"""

import re

_FORMER_ROLE = re.compile(r"rolname = 'rif(?:_app|_probe)?'")
_AUTHZ_BLOCK = re.compile(
    r"DO \$authz\$ DECLARE authz text := .*?; "
    r"BEGIN EXECUTE format\('(?P<statement>.*)', authz\); END \$authz\$",
    re.DOTALL,
)


def without_former_names(statements: list[str]) -> list[str]:
    """Rewrite frozen statements the way the live rules say them now.

    :param statements: SQL from a migration
    :returns: the same SQL without the parts for the former role names
    """
    current = []
    for statement in statements:
        if _FORMER_ROLE.search(statement) and not _AUTHZ_BLOCK.fullmatch(statement):
            continue
        if block := _AUTHZ_BLOCK.fullmatch(statement):
            statement = (
                block["statement"].replace("''", "'").replace("%I", "reef_authz")
            )
        current.append(statement)
    return current
