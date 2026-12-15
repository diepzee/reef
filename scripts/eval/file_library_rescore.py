"""Correct the saved file-library scores offline; never rerun retrieval."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import file_library as library


def rescore(source: Path, output: Path) -> dict:
    """Keep the original responses intact and record the correction's provenance."""
    files = json.loads((source / "files.json").read_text())
    answers = json.loads((source / "questions.json").read_text())
    original = json.loads((source / "summary.json").read_text())
    refs = {record["id"]: record.get("ref") for record in files}
    output.mkdir(parents=True, exist_ok=False)
    inputs = [
        source / name for name in ("files.json", "questions.json", "summary.json")
    ]
    inputs += [
        library.LIBRARY / "SCORE-CORRECTION.md",
        Path(library.__file__),
        Path(__file__),
    ]
    library.write(
        output / "protocol.json",
        {
            "rescored_at": datetime.now(UTC).isoformat(),
            "operation": "Offline correction; no new retrieval, model or database calls",
            "sha256": {
                str(path.relative_to(library.ROOT))
                if path.is_relative_to(library.ROOT)
                else str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in inputs
            },
        },
    )
    corrected = [
        {
            **answer,
            **library.score(answer["hits"], refs[answer["file"]], answer["answer"]),
        }
        for answer in answers
    ]
    summary = library.summarize(files, corrected, engrams=original["engrams"])
    library.write(output / "questions.json", corrected)
    library.write(output / "summary.json", summary)
    return summary


def main():
    """Read an original run and write scores into a new directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(rescore(args.source.resolve(), args.output.resolve()), indent=2))


if __name__ == "__main__":
    main()
