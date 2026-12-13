"""Count possible duplication and long engrams, without exporting content.

Read-only; prints one JSON object whose leaves are numbers. Run with
``python scripts/duplicate_counts.py --email PERSON`` under the ordinary app
role. RLS restricts this to the person's readable spaces, including shared
spaces. No address, id, path, title, body or vector is printed.

The cosine bands are for looking, not duplicate thresholds. Similarity
cannot distinguish a duplicate from the same topic with different facts.
Each engram counts once in a band, using its nearest other engram in the
same space with the configured model and matching dimensions. Missing
vectors and no comparable neighbour are separate counts. Zero vectors have
no cosine direction and do not supply a comparable neighbour. The title and
exact-copy views restrict neighbours to that category; their unordered
pair counts also include engrams without vectors. Titles are lowercased
and whitespace collapsed; bodies have whitespace collapsed, preserving case.
Empty titles and bodies do not establish matching pairs.

Database-wide totals are deliberately unsupported: FORCE RLS also constrains
the table owner, and the app role cannot see all people. The NOLOGIN
``reef_authz`` role owns narrow helper functions, not a reporting interface.
Do not use a superuser or bypass RLS to run this script. No small-group
operator breakdown is exposed because there is no operator mode.
"""

import argparse
import asyncio
import json
import sys

from reef.access import Principal, arm
from reef.config import get_settings
from reef.db import transaction_scope
from reef.identity import person_by_email
from reef.models import Engram
from reef.sections import headings

_NORMAL = "trim(regexp_replace(coalesce({column}, ''), '\\s+', ' ', 'g'))"
_TITLE = _NORMAL.format(column="lower(e.title)")
_BODY = _NORMAL.format(column="e.body")
_CATEGORIES = {
    "all": "true",
    "same_title": "a.title <> '' AND a.title = b.title",
    "exact_body": "a.body <> '' AND a.body = b.body",
}
_BANDS = {
    "at_least_095": "similarity >= 0.95",
    "090_to_095": "similarity >= 0.90 AND similarity < 0.95",
    "085_to_090": "similarity >= 0.85 AND similarity < 0.90",
    "080_to_085": "similarity >= 0.80 AND similarity < 0.85",
    "below_080": "similarity < 0.80",
    "no_comparable_neighbour": "similarity IS NULL",
}


async def count(principal: Principal) -> dict:
    """Aggregate readable engrams and stored vectors without content output.

    Exact pair scans avoid approximate vector-index sampling. Work is
    quadratic within each space; run off peak for large personal memories.

    :param principal: the person whose readable memory is counted
    :returns: aggregate counts only, split by personal and shared spaces
    """
    await arm(principal)
    result = {}
    for kind in ("personal", "shared"):
        lengths = await Engram.raw(
            "SELECT count(*) AS engrams, "
            "count(*) FILTER (WHERE length(body)>1500) AS over_1500_chars, "
            "count(*) FILTER (WHERE length(body)>6000) AS over_6000_chars, "
            "count(*) FILTER (WHERE length(body)>20000) AS over_20000_chars "
            "FROM engrams WHERE space_id IN "
            "(SELECT id FROM spaces WHERE kind={})",
            kind,
        )
        spaces = await Engram.raw(
            "SELECT count(*) AS spaces FROM spaces WHERE kind={}", kind
        )
        group = {**lengths[0], **spaces[0]}
        # Use the product's Markdown parser so fenced code is not a heading.
        bodies = await Engram.raw(
            "SELECT body FROM engrams WHERE space_id IN "
            "(SELECT id FROM spaces WHERE kind={})",
            kind,
        )
        # Match the product's line handling, including CR-only and CRLF text.
        group["over_80_lines"] = sum(
            len(row["body"].splitlines()) > 80 for row in bodies
        )
        group["at_least_5_h2"] = sum(
            sum(level == 2 for _, level, _ in headings(row["body"])) >= 5
            for row in bodies
        )
        for category, condition in _CATEGORIES.items():
            bands = ", ".join(
                f'count(*) FILTER (WHERE {where}) AS "{name}"'
                for name, where in _BANDS.items()
            )
            rows = await Engram.raw(
                f"""WITH items AS MATERIALIZED (
                    SELECT e.id, e.space_id, {_TITLE} AS title,
                           {_BODY} AS body, v.embedding, v.dims
                    FROM engrams e JOIN spaces s ON s.id=e.space_id
                    LEFT JOIN engram_embeddings v ON v.engram_id=e.id
                        AND v.section_anchor IS NULL AND v.model_id={{}}
                    WHERE s.kind={{}}
                ), nearest AS (
                    SELECT a.id, a.embedding IS NULL AS missing_vector,
                      (SELECT max(NULLIF(1-(a.embedding <=> b.embedding),
                                         'NaN'::float8))
                       FROM items b WHERE a.space_id=b.space_id AND a.id<>b.id
                       AND a.dims=b.dims AND {condition}) AS similarity,
                      (SELECT count(*) FROM items b
                       WHERE a.space_id=b.space_id AND a.id<b.id
                       AND {condition}) AS pairs
                    FROM items a
                ) SELECT {bands}, coalesce(sum(pairs),0)::bigint AS pairs,
                    count(*) FILTER (WHERE missing_vector) AS missing_vectors
                  FROM nearest""",
                get_settings().embedding.model,
                kind,
            )
            group[category] = rows[0]
        result[kind] = group
    result["engrams"] = sum(result[k]["engrams"] for k in ("personal", "shared"))
    result["spaces"] = sum(result[k]["spaces"] for k in ("personal", "shared"))
    return result


async def run(argv: list[str]) -> str:
    """Read one person's counts with no content output or writes.

    :param argv: command-line arguments
    :returns: a single JSON object with numeric leaves
    :raises SystemExit: for an unknown person or privileged database role
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True)
    args = parser.parse_args(argv)
    async with transaction_scope():
        await Engram.raw("SET TRANSACTION READ ONLY")
        roles = await Engram.raw(
            "SELECT rolsuper OR rolbypassrls AS privileged FROM pg_roles "
            "WHERE rolname=current_user"
        )
        if roles[0]["privileged"]:
            sys.exit("use the ordinary RLS-constrained app role")
        person = await person_by_email(args.email)
        if person is None:
            sys.exit("no person has that address")
        principal = Principal(person_id=person.person_id, email=person.email)
        return json.dumps(await count(principal))


if __name__ == "__main__":
    print(asyncio.run(run(sys.argv[1:])))
