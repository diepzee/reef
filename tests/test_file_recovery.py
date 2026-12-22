"""Rehearse file loss through Reef's real metadata and S3 adapter."""

from io import BytesIO

import pytest
from botocore.exceptions import ClientError

from reef.access import Principal
from reef.attachments import S3ObjectStore, add_attachment, delete_attachment
from reef.recovery import repair_live, replica


class Bucket(dict):
    def head_object(self, *, Bucket, Key):
        if Key not in self:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {"ContentLength": len(self[Key])}

    def get_object(self, *, Bucket, Key):
        return {"Body": BytesIO(self[Key])}

    def put_object(self, *, Bucket, Key, Body, ContentType, IfNoneMatch=None):
        if IfNoneMatch:
            assert IfNoneMatch == "*" and Key not in self
        self[Key] = Body

    def delete_object(self, *, Bucket, Key):
        self.pop(Key, None)


async def test_recover_only_live_file(household, seed, monkeypatch):
    objects = Bucket()
    monkeypatch.setattr("reef.attachments.boto3.client", lambda *a, **kw: objects)
    store = S3ObjectStore()
    person = household["wouter"]
    me = Principal(person_id=person.id, email=person.email)
    data = b"synthetic recovery drill"
    file = await add_attachment(
        me, "personal", data, "text/plain", description="drill", store=store
    )
    key = file.object_key
    copy = replica(key)
    assert objects[key] == objects.pop(copy) == data

    async def run(**kwargs):
        return await repair_live(seed, objects, store._bucket, file.id, **kwargs)

    assert await run(backfill=True) == "copied"
    assert await run() == "present"
    del objects[key]
    objects[copy] = b"x" * len(data)
    with pytest.raises(ValueError, match="does not match"):
        await run()
    assert key not in objects
    objects[copy] = data
    assert await run() == "copied"
    assert await store.get(key) == data
    assert await delete_attachment(me, "personal", key, store=store)
    assert not objects
    objects[copy] = data
    assert await run() == "absent"
    assert key not in objects


async def test_replica_failure_cleans_both_objects(monkeypatch):
    objects = Bucket()
    monkeypatch.setattr("reef.attachments.boto3.client", lambda *a, **kw: objects)
    store = S3ObjectStore()
    put = objects.put_object

    def fail(**kw):
        put(**kw)
        if kw["Key"].startswith("recovery/"):
            raise TimeoutError

    monkeypatch.setattr(objects, "put_object", fail)
    await store.put("thumbnails/attachments/key", b"pic", "image/webp")
    with pytest.raises(TimeoutError):
        await store.put("attachments/key", b"data", "text/plain")
    assert objects == {"thumbnails/attachments/key": b"pic"}
