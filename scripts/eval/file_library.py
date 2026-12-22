"""Load the fictional library through Reef, and measure local recall.

No Reef import happens until the explicit local database has been checked.
The reusable async load_library call takes an existing caller and space.
The CLI creates a new, empty memory for each run. No rows are reset.
"""

import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / "eval/files"
LOCAL = {"localhost", "127.0.0.1", "::1"}


def local_database(
    dsn: str, *, measurement: bool = False, jumpstart: bool = False
) -> None:
    """Refuse implicit, remote or development databases before importing Reef."""
    url = urlsplit(dsn)
    if (
        url.scheme not in {"postgres", "postgresql"}
        or url.hostname not in LOCAL
        or url.port != 5433
        or not re.fullmatch(
            r"/reef_(?:test|file_library_[a-z0-9_]+|jumpstart_125)", url.path
        )
        or (
            measurement
            and url.path
            != ("/reef_jumpstart_125" if jumpstart else "/reef_file_library_166")
        )
        or url.username != "reef"
        or url.query
        or url.fragment
        or any(key.startswith("RAILWAY_") for key in os.environ)
    ):
        raise ValueError(
            "Use an explicit local reef_test, reef_file_library_* or reef_jumpstart_125 database as reef on port 5433"
        )


def local_service(url: str) -> None:
    """Allow only an empty setting or a loopback HTTP embedding/rerank service."""
    parsed = urlsplit(url)
    if url and (
        parsed.scheme not in {"http", "https"}
        or parsed.hostname not in LOCAL
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Only local model services are allowed")


def manifest(root: Path = LIBRARY, ids: list[str] | None = None) -> list[dict]:
    """Select and check every input before any file is stored."""
    document = json.loads((root / "manifest.json").read_text())
    if document["version"] != 1:
        raise ValueError("Unsupported manifest version")
    entries = document["files"]
    known = [entry["id"] for entry in entries]
    if len(set(known)) != len(known):
        raise ValueError("Duplicate manifest ids")
    if ids is not None and (len(ids) != len(set(ids)) or set(ids) - set(known)):
        raise ValueError("Unknown or repeated file id")
    selected = [entry for entry in entries if ids is None or entry["id"] in ids]
    for entry in selected:
        path = (root / entry["path"]).resolve()
        if not path.is_relative_to(root.resolve()) or len(entry["questions"]) < 2:
            raise ValueError("Invalid manifest path or questions")
        if entry["generated"]:
            from file_library_build import generated

            generated(entry, root)
        data = path.read_bytes()
        if (
            len(data) != entry["bytes"]
            or hashlib.sha256(data).hexdigest() != entry["sha256"]
        ):
            raise ValueError(f"Fixture changed: {entry['id']}")
    return selected


class DiskStore:
    """A local ObjectStore adapter; only bytes bypass S3, never product storage logic."""

    def __init__(self, root: Path):
        self.root = root.resolve()

    def path(self, key: str) -> Path:
        """Resolve a generated product key inside this store."""
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError("Object key escapes the local store")
        return path

    async def put(self, key: str, data: bytes, mime: str) -> None:
        """Store product bytes under the product's key."""
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    async def get(self, key: str) -> bytes:
        """Read a stored object."""
        return self.path(key).read_bytes()

    async def delete(self, key: str) -> None:
        """Remove a stored object if present."""
        self.path(key).unlink(missing_ok=True)

    async def signed_url(self, key: str, expires_in: int, **kwargs) -> str:
        """Give local callers a file URI, without pretending it is a signed web URL."""
        return self.path(key).as_uri()


async def load_library(
    caller,
    space: str,
    *,
    ids=None,
    root=LIBRARY,
    store_root=None,
    through_jumpstart=False,
) -> list[dict]:
    """Store and read selected files; return refusals and reading outcomes.

    DATABASE_URL must already be pinned before the caller imports Reef.
    Reading must be enabled. Existing memories keep their content, and repeat
    calls add new copies. Run in a dedicated process: the S3 constructor is
    temporarily replaced while store_file runs; do not share it with a server.
    No facts or questions are copied into file descriptions or engrams.

    :param through_jumpstart: admit one personal batch through the product drop code
    """
    local_database(os.environ.get("DATABASE_URL", ""))
    from unittest.mock import patch

    from reef import filetext
    from reef.access import arm
    from reef.config import get_settings
    from reef.db import DB, transaction_scope
    from reef.methods import MethodError, capture
    from reef.models import Attachment, FilePage, TextStatus

    settings = get_settings()
    if (
        DB.config["dsn"] != os.environ["DATABASE_URL"]
        or settings.dsn != os.environ["DATABASE_URL"]
    ):
        raise ValueError("DATABASE_URL was changed after Reef was imported")
    if not settings.reading.enabled or settings.dream.can_run:
        raise ValueError(
            "Enable file reading and disable dreaming for this local loader"
        )
    local_service(settings.embedding.url)
    local_service(settings.rerank.url)
    entries = manifest(root, ids)
    store = DiskStore(store_root or root / "local/objects")
    batch_id = None
    if through_jumpstart:
        from reef import jumpstart

        if space != "personal":
            raise ValueError("Jumpstart loads only the personal space")
        async with transaction_scope():
            batch = await jumpstart.create(
                caller.principal,
                [
                    {
                        "name": Path(entry["path"]).name,
                        "size": entry["bytes"],
                        "mime": mimetypes.guess_type(entry["path"])[0]
                        or "application/octet-stream",
                    }
                    for entry in entries
                ],
            )
        batch_id = UUID(batch["id"])
    outcomes = []
    for item, entry in enumerate(entries):
        record = {
            "id": entry["id"],
            "kind": entry["kind"],
            "bytes": entry["bytes"],
            "expected": entry["expected"],
            "pages_read": 0,
            "nonempty_pages": 0,
        }
        data = (root / entry["path"]).read_bytes()
        try:
            # store_file validates size, then add_attachment manages its normal
            # two transactions, object write and reading queue. No raw inserts.
            if batch_id is not None:
                try:
                    stored = await jumpstart.upload(
                        caller.principal, batch_id, item, data, store
                    )
                except jumpstart.JumpstartRefused as error:
                    if len(data) > settings.files.max_bytes:
                        raise MethodError("file_too_large") from error
                    raise
                result = {
                    "key": stored.object_key,
                    "ref": f"personal/file/{stored.object_key}",
                }
                record["batch_id"] = str(batch_id)
            else:
                with patch.object(capture, "S3ObjectStore", lambda: store):
                    result = await capture.store_file(
                        caller,
                        "Load fictional library",
                        space,
                        Path(entry["path"]).name,
                        base64.b64encode(data).decode(),
                        mimetypes.guess_type(entry["path"])[0]
                        or "application/octet-stream",
                        f"Fictional file-library fixture: {entry['id']}.",
                    )
        except MethodError as error:
            record.update(status=error.code, error=error.code)
            outcomes.append(record)
            continue
        record["ref"] = result["ref"]
        async with transaction_scope():
            await arm(caller.principal)
            attachment = (
                await Attachment.objects()
                .where(Attachment.object_key == result["key"])
                .first()
            )
        if attachment is None:
            raise RuntimeError("Stored attachment could not be read back")
        # This is the worker's real reading function, in the same short
        # transactions. Scope it to our ids; never drain somebody else's jobs.
        for _ in range(settings.reading.pages_per_file + 1):
            async with transaction_scope():
                status = await filetext.read_file(
                    caller.principal, attachment.id, store
                )
            if status != TextStatus.WAITING:
                break
        else:
            raise RuntimeError("Reading made no progress")
        async with transaction_scope():
            await arm(caller.principal)
            saved = (
                await Attachment.objects().where(Attachment.id == attachment.id).first()
            )
            pages = (
                await FilePage.select(FilePage.number, FilePage.text, FilePage.reader)
                .where(FilePage.attachment_id == attachment.id)
                .order_by(FilePage.number)
            )
        record.update(
            attachment_id=str(attachment.id),
            status=saved.text_status,
            error=saved.text_error,
            total_pages=saved.pages,
            pages_read=len(pages),
            nonempty_pages=sum(bool(page["text"].strip()) for page in pages),
            readers=dict(Counter(page["reader"] for page in pages)),
        )
        outcomes.append(record)
        print(
            f"{entry['id']}: {record['status']}, {record['pages_read']} pages",
            flush=True,
        )
    return outcomes


def passage_body(hit: dict) -> str:
    """Remove chunk context; keyword-only page hits already contain bare file text."""
    passage = hit.get("passage", "")
    _, separator, body = passage.partition("\n\n")
    if separator and passage.startswith(f"{hit.get('title', '')}\n"):
        return body
    return passage if hit.get("page") is not None else ""


def score(hits: list[dict], ref: str | None, answer: str) -> dict:
    """Count a nonempty passage from the right file, then literal answer coverage."""
    found = [
        (i, passage_body(hit))
        for i, hit in enumerate(hits[:5], 1)
        if ref
        and hit.get("kind") == "file"
        and hit.get("ref", "").split("#", 1)[0] == ref
        and passage_body(hit).strip()
    ]
    normalize = lambda value: " ".join(value.casefold().split())
    return {
        "right_file_in_five": bool(found),
        "rank": found[0][0] if found else None,
        "answer_in_passage": any(
            normalize(answer) in normalize(body) for _, body in found
        ),
    }


def summarize(outcomes: list[dict], answers: list[dict], *, engrams: int = 0) -> dict:
    """Group the observed reading and recall results without setting a target."""
    by_kind = {}
    for kind in sorted({record["kind"] for record in outcomes}):
        group = [record for record in outcomes if record["kind"] == kind]
        questions = [answer for answer in answers if answer["kind"] == kind]
        by_kind[kind] = {
            "files": len(group),
            "stored": sum("attachment_id" in record for record in group),
            "fully_read": sum(record["status"] == "read" for record in group),
            "partly_read": sum(record["status"] == "partly_read" for record in group),
            "pages_read": sum(record["pages_read"] for record in group),
            "questions": len(questions),
            "right_file_in_five": sum(
                answer["right_file_in_five"] for answer in questions
            ),
            "answer_in_passage": sum(
                answer["answer_in_passage"] for answer in questions
            ),
        }
    return {
        "engrams": engrams,
        "stored_files": sum("attachment_id" in record for record in outcomes),
        "by_kind": by_kind,
        "misses": [
            answer["id"] for answer in answers if not answer["right_file_in_five"]
        ],
        "answer_misses": [
            answer["id"] for answer in answers if not answer["answer_in_passage"]
        ],
        "unexpected_outcomes": [
            r["id"] for r in outcomes if r["status"] != r["expected"]
        ],
    }


def write(path: Path, data: object) -> None:
    """Save a JSON artifact with real newlines."""
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n")


def configure(*, jumpstart: bool = False) -> None:
    """Pin all measurement settings before the first Reef import, without dotenv."""
    dsn = os.environ.get("DATABASE_URL", "")
    local_database(dsn, measurement=True, jumpstart=jumpstart)
    if any(
        name == "reef" or name.startswith("reef.") for name in __import__("sys").modules
    ):
        raise ValueError("Run the measurement in a fresh process")
    # Ignore ambient product configuration; the run uses defaults except for
    # local reading/embeddings. This does not change any product limit.
    for key in list(os.environ):
        if key.startswith(("REEF_", "RIF_")):
            del os.environ[key]
    os.environ.update(
        DATABASE_URL=dsn,
        REEF_FILE_TEXT="true",
        REEF_EMBEDDING_URL="http://localhost:11434",
        REEF_EMBEDDING_MODEL="embeddinggemma:300m",
        REEF_JUMPSTART="true" if jumpstart else "false",
    )


async def run(args) -> None:
    """Create a fresh file-only memory, load it, and record product recall."""
    configure(jumpstart=args.jumpstart)
    import asyncio
    import platform
    import subprocess
    import time
    from datetime import UTC, datetime
    from importlib.metadata import version

    from reef import embedding
    from reef.access import Principal, arm
    from reef.config import get_settings
    from reef.db import DB, transaction_scope
    from reef.methods import Caller, find
    from reef.models import (
        Attachment,
        Engram,
        JumpstartBatch,
        Membership,
        Person,
        Space,
    )
    from reef.spaces import create_space

    entries = manifest(LIBRARY, args.ids)
    database = "reef_jumpstart_125" if args.jumpstart else "reef_file_library_166"
    space_alias = "personal" if args.jumpstart else "library"
    args.output.mkdir(parents=True, exist_ok=False)
    settings = get_settings()
    write(
        args.output / "protocol.json",
        {
            "started_at": datetime.now(UTC).isoformat(),
            "database": f"localhost:5433/{database}",
            "role": "reef",
            "base_commit": (
                await asyncio.to_thread(
                    subprocess.check_output, ["git", "rev-parse", "HEAD"], text=True
                )
            ).strip(),
            "sha256": {
                str(path.relative_to(ROOT)): hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
                for path in (
                    LIBRARY / "METHOD.md",
                    LIBRARY / "SCORE-CORRECTION.md",
                    LIBRARY / "FINAL-INPUTS.md",
                    LIBRARY / "manifest.json",
                    Path(__file__),
                    ROOT / "scripts/eval/file_library_build.py",
                )
            },
            "ids": [entry["id"] for entry in entries],
            "reading": settings.reading.model_dump(),
            "jumpstart": settings.jumpstart.model_dump(),
            "search": settings.search.model_dump(),
            "embedding": settings.embedding.model_dump(),
            "upload_limit_bytes": settings.files.max_bytes,
            "rerank": settings.rerank.model_dump(),
            "dream_enabled": settings.dream.enabled,
            "python": platform.python_version(),
            "packages": {
                name: version(name)
                for name in (
                    "pillow",
                    "pypdf",
                    "pypdfium2",
                    "python-docx",
                    "openpyxl",
                    "python-pptx",
                )
            },
        },
    )
    await DB.start_connection_pool()
    try:
        async with transaction_scope():
            rows = await Person.raw(
                "SELECT current_database() AS database, current_user AS role, "
                "rolsuper OR rolbypassrls AS privileged FROM pg_roles WHERE rolname=current_user"
            )
            if rows[0] != {
                "database": database,
                "role": "reef",
                "privileged": False,
            }:
                raise ValueError("Unexpected database or privileged role")
            identifier = uuid4()
            email = f"library-{identifier}@example.test"
            principal = Principal(person_id=identifier, email=email)
            await arm(principal)
            await Person(
                id=identifier,
                email=email,
                display_name="Fictional file library",
                invited_by_person_id=identifier,
            ).save()
            if args.jumpstart:
                personal = Space(
                    slug=f"personal-{identifier.hex}",
                    kind="personal",
                    owner_person_id=identifier,
                )
                await personal.save()
                await Membership(
                    person_id=identifier, space_id=personal.id, alias="personal"
                ).save()
            else:
                await create_space(principal, "library")
        caller = Caller(principal, "system", None)
        write(
            args.output / "memory.json",
            {"person_id": str(identifier), "email": email, "space": space_alias},
        )
        started = time.monotonic()
        outcomes = await load_library(
            caller, space_alias, ids=args.ids, through_jumpstart=args.jumpstart
        )
        reading_seconds = time.monotonic() - started
        write(args.output / "files.json", outcomes)
        embedder = embedding.get_embedder()
        if embedder is None:
            raise RuntimeError("Local embeddings are required")
        vectors = {}
        for record in outcomes:
            if "attachment_id" in record:
                async with transaction_scope():
                    vectors[record["id"]] = await embedding.embed_file(
                        principal, UUID(record["attachment_id"]), embedder
                    )
        async with transaction_scope():
            await arm(principal)
            engrams = await Engram.count()
            files = await Attachment.count()
            missing = await embedding.files_lacking(principal)
        if (
            engrams
            or files != sum("attachment_id" in record for record in outcomes)
            or missing
        ):
            raise RuntimeError("Memory is not file-only or file vectors are missing")
        write(args.output / "vectors.json", vectors)
        if args.jumpstart:
            async with transaction_scope():
                await arm(principal)
                batches = await JumpstartBatch.select(
                    JumpstartBatch.id, JumpstartBatch.bonus_pages
                )
                accounting = await Attachment.raw(
                    "SELECT count(*) AS stored_files, count(*) FILTER (WHERE jumpstart_embedding_spent) AS initial_passes, "
                    "sum(jumpstart_embedding_pieces) AS initial_pieces FROM attachments"
                )
                from reef.filetext import spent_pages_today

                write(
                    args.output / "accounting.json",
                    {
                        "batches": batches,
                        **accounting[0],
                        "daily_pages": await spent_pages_today(principal),
                        "daily_embedding_pieces": await embedding.spent_today(
                            principal
                        ),
                        "reading_seconds": reading_seconds,
                        "reading_and_embedding_seconds": time.monotonic() - started,
                    },
                )
        records = {record["id"]: record for record in outcomes}
        answers = []
        for entry in entries:
            for question in entry["questions"]:
                hits = await find.recall(
                    caller,
                    "Measure fictional library recall",
                    question["question"],
                    space_alias,
                    5,
                )
                answers.append(
                    {
                        "file": entry["id"],
                        "kind": entry["kind"],
                        **question,
                        **score(
                            hits, records[entry["id"]].get("ref"), question["answer"]
                        ),
                        "hits": hits,
                    }
                )
                write(args.output / "questions.json", answers)
        summary = summarize(outcomes, answers, engrams=engrams)
        write(args.output / "summary.json", summary)
        print(json.dumps(summary, indent=2))
    finally:
        await DB.close_connection_pool()


def main():
    """Parse options, then run only against the designated measurement database."""
    import asyncio

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ids", nargs="+", help="Manifest ids; all files when omitted")
    parser.add_argument(
        "--jumpstart",
        action="store_true",
        help="Measure a personal drop in reef_jumpstart_125",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="New directory for measurement evidence",
    )
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
