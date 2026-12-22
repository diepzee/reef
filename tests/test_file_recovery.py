"""Rehearse file loss through Reef's real metadata and S3 adapter."""

import sys
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from reef.access import Principal
from reef.attachments import (
    OLD_COPIES,
    S3ObjectStore,
    add_attachment,
    delete_attachment,
)
from reef.recovery import GRACE_DAYS, MARKERS, copy_key, repair_live, sync

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import recover_file

NOW = datetime(2026, 12, 22, 3, tzinfo=UTC)


class Bucket(dict):
    """An in-memory bucket with the S3 calls the recovery code uses."""

    def __init__(self):
        super().__init__()
        self.now = NOW
        self.written = {}

    def head_object(self, *, Bucket, Key):
        if Key not in self:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self[Key])}

    def get_object(self, *, Bucket, Key):
        return {"Body": BytesIO(self[Key])}

    def put_object(self, *, Bucket, Key, Body, ContentType=None, IfNoneMatch=None):
        if IfNoneMatch:
            assert IfNoneMatch == "*" and Key not in self
        self[Key] = Body
        self.written[Key] = self.now

    def delete_object(self, *, Bucket, Key):
        self.pop(Key, None)

    def list_objects_v2(self, *, Bucket, Prefix, ContinuationToken=None):
        keys = sorted(key for key in self if key.startswith(Prefix))
        start = int(ContinuationToken or 0)
        page = {
            "Contents": [
                {"Key": key, "LastModified": self.written[key]}
                for key in keys[start : start + 2]
            ],
            "IsTruncated": start + 2 < len(keys),
        }
        if page["IsTruncated"]:
            page["NextContinuationToken"] = str(start + 2)
        return page


@pytest.fixture
def buckets(monkeypatch):
    """The files bucket behind the app's store, and the backups bucket."""
    files, backups = Bucket(), Bucket()
    monkeypatch.setattr("reef.attachments.boto3.client", lambda *a, **kw: files)
    return files, backups, S3ObjectStore()


async def ready(seed):
    """Read the ready files the way the nightly job does."""
    return await seed.fetch(
        "SELECT id, object_key, byte_size, mime FROM attachments WHERE status='ready'"
    )


async def test_a_lost_file_comes_back_from_the_backups_bucket(household, seed, buckets):
    files, backups, store = buckets
    person = household["wouter"]
    me = Principal(person_id=person.id, email=person.email)
    data = b"synthetic recovery drill"
    file = await add_attachment(
        me, "personal", data, "text/plain", description="drill", store=store
    )
    key = file.object_key
    assert list(files) == [key]

    def run(now=NOW):
        return sync(rows, files, "reef", backups, "reef-backups", now)

    async def restore():
        return await repair_live(seed, files, "reef", backups, "reef-backups", file.id)

    rows = await ready(seed)
    assert run()["copied"] == 1
    assert backups == {copy_key(key): data}
    assert not run()
    assert await restore() == "present"

    files.clear()
    backups[copy_key(key)] = b"x" * len(data)
    with pytest.raises(ValueError, match="does not match"):
        await restore()
    assert not files
    backups[copy_key(key)] = data
    assert await restore() == "copied"
    assert await store.get(key) == data


async def test_a_forgotten_files_copy_goes_after_the_grace_period(
    household, seed, buckets
):
    files, backups, store = buckets
    person = household["wouter"]
    me = Principal(person_id=person.id, email=person.email)
    file = await add_attachment(
        me, "personal", b"forget me", "text/plain", description="drill", store=store
    )
    key = file.object_key
    kept = await ready(seed)
    sync(kept, files, "reef", backups, "reef-backups", NOW)
    assert await delete_attachment(me, "personal", key, store=store)
    assert not files

    def run(days, rows=()):
        backups.now = NOW + timedelta(days=days)
        return sync(rows, files, "reef", backups, "reef-backups", backups.now)

    assert run(1) == {"marked": 1}
    assert not run(GRACE_DAYS)
    assert set(backups) == {copy_key(key), MARKERS + key}
    assert await repair_live(seed, files, "reef", backups, "reef-backups", file.id) == (
        "absent"
    )
    assert not files
    # A row that is back, as after restoring a dump, keeps its copy.
    assert run(GRACE_DAYS + 1, kept) == {"unmarked": 1}
    assert run(GRACE_DAYS + 2) == {"marked": 1}
    assert run(2 * GRACE_DAYS + 2) == {"deleted": 1}
    assert not backups


def test_one_bad_file_is_named_and_does_not_stop_the_rest(capsys):
    files, backups = Bucket(), Bucket()
    good = "attachments/" + "a" * 32 + "-9f86d081884c7d65"
    bad = "attachments/" + "b" * 32 + "-9f86d081884c7d65"
    files[good] = b"test"
    files[bad] = b"torn"
    rows = [
        {"id": name, "object_key": key, "byte_size": 4, "mime": "text/plain"}
        for name, key in (("bad-id", bad), ("good-id", good))
    ]
    assert sync(rows, files, "reef", backups, "reef-backups", NOW) == {
        "copied": 1,
        "failed": 1,
    }
    assert list(backups) == [copy_key(good)]
    assert "bad-id" in capsys.readouterr().out


async def test_old_same_bucket_copies_are_forgotten_and_purged(buckets):
    files, _, store = buckets
    for name in ("one", "two", "three"):
        files.put_object(Bucket="reef", Key=f"attachments/{name}", Body=b"data")
        files.put_object(
            Bucket="reef", Key=f"{OLD_COPIES}attachments/{name}", Body=b"data"
        )
    await store.put("attachments/new", b"data", "text/plain")
    assert f"{OLD_COPIES}attachments/new" not in files
    await store.delete("attachments/one")
    assert not [key for key in files if key.endswith("/one")]
    assert recover_file.purge_old_copies(files, "reef") == 2
    assert sorted(files) == [
        "attachments/new",
        "attachments/three",
        "attachments/two",
    ]
