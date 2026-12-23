"""Rehearse the latest R2 backup in an isolated, memory-backed Postgres."""

import argparse
import re
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from backup import MIN_PLAUSIBLE_BYTES, storage


def check_window(objects, day):
    """Audit the independent bucket clock, including nights the cron never ran."""
    due = datetime(day.year, day.month, day.day, 3, tzinfo=UTC)
    for item in objects:
        if due <= item["LastModified"] < due + timedelta(hours=1):
            print(f"{day}: scheduled object present")
            return
    sys.exit(f"{day}: missing scheduled backup")


def main():
    start = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check-date",
        type=date.fromisoformat,
        help="Only audit the 03:00–04:00 UTC dump window on YYYY-MM-DD",
    )
    args = parser.parse_args()
    client, bucket = storage()
    pages = client.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix="backups/reef-"
    )
    objects = [
        item
        for page in pages
        for item in page.get("Contents", [])
        if re.fullmatch(r"backups/reef-\d{8}T\d{6}Z\.dump", item["Key"])
        and item["Size"] >= MIN_PLAUSIBLE_BYTES
    ]
    if args.check_date:
        check_window(objects, args.check_date)
        return
    if not objects:
        sys.exit("No plausible dumps found")
    key = max(item["Key"] for item in objects)
    print(key, flush=True)
    data = client.get_object(Bucket=bucket, Key=key)["Body"].read()
    name = "reef-drill-" + uuid4().hex

    def docker(*args, body=None):
        return subprocess.run(
            ["docker", *args], input=body, capture_output=True, check=True
        ).stdout

    def sql(body):
        return docker(
            "exec",
            "-i",
            name,
            "psql",
            "-XAt",
            "-U",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            body=body,
        )

    try:
        docker(
            "run",
            "--rm",
            "-d",
            "--network=none",
            "--log-driver=none",
            "--name",
            name,
            "--tmpfs",
            "/var/lib/postgresql:rw,size=2g",
            "-e",
            "POSTGRES_HOST_AUTH_METHOD=trust",
            "pgvector/pgvector:pg18",
        )
        for _ in range(60):
            try:
                docker("exec", name, "pg_isready", "-U", "postgres", "-h", "127.0.0.1")
                break
            except subprocess.CalledProcessError:
                time.sleep(1)
        else:
            raise TimeoutError("scratch Postgres did not start")
        # Dumps from before RUG-209 grant to rif_app, later ones to reef_app.
        sql(
            b"CREATE ROLE rif_app; CREATE ROLE reef_app; "
            b"CREATE ROLE reef_authz NOLOGIN BYPASSRLS;"
        )
        docker(
            "exec",
            "-i",
            name,
            "pg_restore",
            "--exit-on-error",
            "-U",
            "postgres",
            "-d",
            "postgres",
            body=data,
        )
        # Count COPY records independently of the restored tables. PostgreSQL
        # escapes embedded newlines in text COPY. Never log the COPY data.
        for table in ("persons", "memberships", "engrams", "attachments"):
            stream = docker(
                "exec",
                "-i",
                name,
                "pg_restore",
                "-a",
                "-t",
                table,
                "-f",
                "-",
                body=data,
            )
            rows = (
                stream.split(b" FROM stdin;\n", 1)[1].split(b"\\.\n", 1)[0].count(b"\n")
            )
            actual = sql(f"SELECT count(*) FROM {table};".encode())
            if not rows or int(actual) != rows:
                sys.exit(f"{table} empty or count mismatch")
        print(sql(Path(__file__).with_suffix(".sql").read_bytes()).decode())
    finally:
        docker("rm", "-f", name)
    print(f"Drill completed in {time.monotonic() - start:.1f}s")


if __name__ == "__main__":
    main()
