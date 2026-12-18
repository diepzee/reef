"""Join one person's documents that were stored in parts, once.

Until 20 August 2026 the transport refused an upload over 4 MiB, so larger
PDFs were cut into parts before they were stored. This script repairs that
for one person: it queues a join job for each complete set of parts, and
the worker does the joining (:mod:`reef.joining`).

Run with ``python scripts/join_parts.py --email PERSON`` under the ordinary
app role to count only. Add ``--queue`` to queue the jobs. It prints one
JSON object whose leaves are numbers; no name, id or content is printed.
"""

import argparse
import asyncio
import json
import sys

from reef import joining
from reef.access import Principal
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
    args = parser.parse_args(argv)
    async with transaction_scope():
        person = await person_by_email(args.email)
        if person is None:
            sys.exit("no person has that address")
        principal = Principal(person_id=person.person_id, email=person.email)
        queued = await joining.request(principal) if args.queue else 0
        return json.dumps({"queued": queued, **await joining.summary(principal)})


if __name__ == "__main__":
    print(asyncio.run(run(sys.argv[1:])))
