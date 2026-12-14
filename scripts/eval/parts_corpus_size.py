"""Measure payload sizes without questions, a database or public source output.

See eval/dream/headroom/PARTS-PRIVATE-FROZEN.md. Exact source-bearing artifacts
are confined beneath the input export's own directory. Stdout is numbers only.
"""

import argparse
import asyncio
import hashlib
import json
import statistics
from pathlib import Path
from uuid import uuid4

from reef import parts
from reef.access import Principal
from reef.config import get_settings
from reef.methods import find


def metrics(items: list[dict]) -> dict:
    """Count literal body, metadata JSON and complete JSON separately.

    :param items: delivered payloads for one reading policy
    :returns: numeric character and open counts
    """
    return {
        "body_chars": sum(len(item.get("body", "")) for item in items),
        "metadata_chars": len(
            json.dumps(
                [
                    {key: value for key, value in item.items() if key != "body"}
                    for item in items
                ],
                ensure_ascii=False,
            )
        ),
        "delivered_chars": len(json.dumps(items, ensure_ascii=False)),
        "opens": len(items),
    }


async def measure(source: Path, output: Path) -> dict:
    """Replay product open shaping, keeping all identifying details private.

    :param source: explicitly authorized current-engram export
    :param output: fresh private output directory beneath the source directory
    :returns: aggregate numeric results, with no source identifiers or text
    """
    source, output = source.resolve(), output.resolve()
    if not output.is_relative_to(source.parent) or output.exists():
        raise ValueError("Output must be a new directory beneath the export directory.")
    output.mkdir(parents=True, mode=0o700)
    exported = json.loads(source.read_text())
    rows = []
    reader = find._read_engram
    settings = get_settings().search
    original_parts = settings.parts
    principal = Principal(uuid4(), "benchmark@example.invalid")
    try:
        for index, engram in enumerate(exported["engrams"]):
            body = engram.get("body") or ""
            if len(body) <= 6000:
                continue
            base = f"benchmark/{engram['path']}"
            payload = {
                "kind": "engram",
                "space": "benchmark",
                "engram": engram["path"],
                "title": engram["title"],
                "tags": engram["tags"],
                "body": body,
                "version": engram["version"],
                "updated_at": engram["updated_at"],
                "links": [],
                "linked_from": [],
            }

            async def authorized(*_args, current=payload, **_kwargs):
                return current.copy()

            find._read_engram = authorized
            document = await asyncio.to_thread(parts.Document, body)
            settings.parts = False
            deliveries = {"whole": [await find._open_one(principal, base, None, None)]}
            settings.parts = True
            if deliveries["whole"] != [
                await find._open_one(principal, base, None, None)
            ]:
                raise ValueError("Whole payload differs between switch off and on.")
            for name, start in (
                ("first", 0),
                ("middle", max(0, len(body) // 2 - 2500)),
                ("last", len(body) - 5000),
            ):
                ref = document.ref(base, start, start + 5000)
                deliveries[name] = [await find._open_one(principal, ref, None, None)]
            walk = []
            ref = document.ref(base, 0, 5000)
            while ref:
                item = await find._open_one(principal, ref, None, None)
                if "error" in item:
                    raise ValueError(
                        "A source could not be read; inspect private artifacts."
                    )
                walk.append(item)
                ref = item.get("read_after")
            deliveries["walk"] = walk
            row = {
                "index": index,
                "engram_chars": len(body),
                **{name: metrics(items) for name, items in deliveries.items()},
            }
            rows.append(row)
            (output / f"source-{index}.json").write_text(
                json.dumps(
                    {"deliveries": deliveries, "metrics": row}, ensure_ascii=False
                )
            )
    finally:
        find._read_engram = reader
        settings.parts = original_parts
    result = {"count": len(rows), "policies": {}}
    for policy in ("whole", "first", "middle", "last", "walk"):
        result["policies"][policy] = {
            metric: {
                "total": sum(values),
                "mean": statistics.mean(values),
                "median": statistics.median(values),
                "max": max(values),
            }
            for metric in ("body_chars", "metadata_chars", "delivered_chars", "opens")
            if (values := [row[policy][metric] for row in rows])
        }
    root = Path(__file__).resolve().parents[2]
    (output / "manifest.json").write_text(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "code_sha256": {
                    name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                    for name in (
                        "src/reef/parts.py",
                        "src/reef/methods/find.py",
                        "scripts/eval/parts_corpus_size.py",
                    )
                },
                "rows": rows,
                "aggregate": result,
            },
            indent=2,
        )
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    print(
        json.dumps(asyncio.run(measure(arguments.export, arguments.output)), indent=2)
    )
