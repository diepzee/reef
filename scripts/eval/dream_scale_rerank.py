"""Compare two local rerankers on the frozen fictional probe, without a judge."""

import argparse
import asyncio
import time
from pathlib import Path
from urllib.parse import urlsplit

import dream_scale as scale

from reef.rerank import HttpReranker


async def probe(args: argparse.Namespace) -> None:
    """Keep every score and timeout from both local services.

    :param args: local service URLs and artifact path
    """
    rows = scale.read(scale.ROOT / "eval/dream/scale/rerank-probe.json")
    if args.output.exists():
        raise scale.PilotError("Preserve the completed frozen comparison")
    for url in (args.production, args.reference):
        if urlsplit(url).hostname not in scale.LOCAL:
            raise scale.PilotError("Reranker comparison is local only")
    results = []
    for item in rows:
        row = {"id": item["id"], "input": item}
        for name, url in [
            ("production", args.production),
            ("reference", args.reference),
        ]:
            started = time.perf_counter()
            try:
                scores = await HttpReranker(url, "bge-reranker-v2-m3", 5).score(
                    item["query"], item["documents"]
                )
                result = {
                    "scores": scores,
                    "seconds": time.perf_counter() - started,
                    "fallback": False,
                }
            except Exception as error:  # noqa: BLE001
                result = {
                    "seconds": time.perf_counter() - started,
                    "fallback": True,
                    "error": type(error).__name__,
                }
                diagnostic = time.perf_counter()
                try:
                    result["scores"] = await HttpReranker(
                        url, "bge-reranker-v2-m3", 60
                    ).score(item["query"], item["documents"])
                except Exception as second:  # noqa: BLE001
                    result["diagnostic_error"] = type(second).__name__
                result["diagnostic_seconds"] = time.perf_counter() - diagnostic
            if "scores" in result:
                result["order"] = sorted(
                    range(len(result["scores"])), key=lambda i: -result["scores"][i]
                )
            row[name] = result
        if all("order" in row[n] for n in ("production", "reference")):
            a, b = row["production"]["order"], row["reference"]["order"]
            row.update(
                top5_set_equal=set(a[:5]) == set(b[:5]),
                top5_order_equal=a[:5] == b[:5],
                top5_overlap=len(set(a[:5]) & set(b[:5])),
                max_score_difference=max(
                    abs(x - y)
                    for x, y in zip(
                        row["production"]["scores"], row["reference"]["scores"]
                    )
                ),
            )
        results.append(row)
        scale.write(args.output.with_suffix(".partial.json"), results)
        print(item["id"], row.get("top5_set_equal"), flush=True)
    scale.write(args.output, {"fixture_hash": scale.digest(rows), "rows": results})


def main() -> None:
    """Compare only explicitly supplied local rerank services."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--production", default="http://127.0.0.1:18787")
    parser.add_argument("--reference", default="http://127.0.0.1:18788")
    parser.add_argument("--output", type=Path, required=True)
    asyncio.run(probe(parser.parse_args()))


if __name__ == "__main__":
    main()
