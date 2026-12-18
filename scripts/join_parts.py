"""Join one person's documents that were stored in parts, once.

Until 20 August 2026 the transport refused an upload over 4 MiB, so larger
PDFs were cut into parts before they were stored. This script repairs that
for one person: it queues a join job for each complete set of parts, and
the worker does the joining (:mod:`reef.joining`).

Some sets need no joining: their whole document was stored again later,
beside the parts. Those parts are copies, and ``--drop-covered`` deletes them.

Run with ``python scripts/join_parts.py --email PERSON`` under the ordinary
app role to count only. Add ``--queue`` to queue the jobs, ``--drop-covered``
to delete the copies. It prints one JSON object whose leaves are numbers; no
name, id or content is printed.
"""

import argparse
import asyncio
import json
import sys

from reef import joining
from reef.access import Principal
from reef.attachments import erase_objects
from reef.db import transaction_scope
from reef.identity import person_by_email


async def run(argv: list[str]) -> str:
    """Count one person's sets of parts, and queue their joining when asked.

    :param argv: command-line arguments
    :returns: a single JSON object with numeric leaves
    :raises SystemExit: for an unknown person
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True)
    parser.add_argument("--queue", action="store_true")
    parser.add_argument("--drop-covered", action="store_true")
    args = parser.parse_args(argv)
    dropped: list[str] = []
    async with transaction_scope():
        person = await person_by_email(args.email)
        if person is None:
            sys.exit("no person has that address")
        principal = Principal(person_id=person.person_id, email=person.email)
        queued = await joining.request(principal) if args.queue else 0
        if args.drop_covered:
            dropped = await joining.drop_covered(principal)
        covered = await joining.sets(principal, covered=True)
        counts = {
            "queued": queued,
            **await joining.summary(principal),
            "covered_sets": len(covered),
            "covered_files": sum(len(one.ids) for one in covered),
            "dropped_files": len(dropped),
        }
    # The rows are gone for good now: only then may the bytes go.
    await erase_objects(dropped)
    return json.dumps(counts)


if __name__ == "__main__":
    print(asyncio.run(run(sys.argv[1:])))
