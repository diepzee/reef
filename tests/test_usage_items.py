"""Use of files and artifacts: logged, lifted and faded like that of engrams."""

import asyncio
import json
from io import BytesIO
from uuid import UUID
from zipfile import ZipFile

import pytest
from conftest import (
    MemoryStore,
    _login,
    caller_for,
    save_as,
    store_as,
    things_of,
    wait_for_a_lock,
)
from fastmcp import Client
from mcp.types import Implementation

from reef import searchlog, server, usage
from reef.access import arm
from reef.attachments import S3ObjectStore, delete_attachment
from reef.config import get_settings
from reef.db import transaction_scope
from reef.export import build_full_dump
from reef.methods import find
from reef.methods.artifacts import keep_artifact, undo_artifact
from reef.methods.connector import fetch, search
from reef.methods.maintain import correct, forget
from reef.models import AccessKind, Attachment
from reef.search import search_engrams


@pytest.fixture(autouse=True)
def storage(monkeypatch) -> None:
    """Hand out addresses without a real object store.

    :param monkeypatch: pytest's monkeypatch fixture
    """

    async def signed_url(self, key: str, expires_in: int, **more) -> str:
        """Give a made-up address."""
        return f"https://files.test/{key}"

    monkeypatch.setattr(S3ObjectStore, "__init__", lambda self: None)
    monkeypatch.setattr(S3ObjectStore, "signed_url", signed_url)
    monkeypatch.setattr(get_settings().web, "session_secret", "m" * 64)


@pytest.fixture
def counting(monkeypatch) -> None:
    """Let use count in search.

    :param monkeypatch: pytest's monkeypatch fixture
    """
    monkeypatch.setattr(get_settings().search, "activation", True)


async def log(seed, person) -> list[tuple[str, str, float]]:
    """Read a person's uses of files and artifacts, oldest first.

    :param seed: a connection that row security does not limit
    :param person: whose
    :returns: what each was of, how, and its weight
    """
    rows = await seed.fetch(
        "SELECT CASE WHEN attachment_id IS NULL THEN 'artifact' ELSE 'file' END AS of, "
        "via, weight FROM engram_access "
        "WHERE person_id = $1 AND engram_id IS NULL ORDER BY accessed_at",
        person.id,
    )
    return [(row["of"], row["via"], row["weight"]) for row in rows]


async def forget_use(seed) -> None:
    """Empty the usage log.

    :param seed: a connection that row security does not limit
    """
    await seed.execute("DELETE FROM engram_access")


async def age(seed, days: int) -> None:
    """Move every use into the past.

    :param seed: a connection that row security does not limit
    :param days: how far
    """
    await seed.execute(
        "UPDATE engram_access SET accessed_at = accessed_at - make_interval(days => $1)",
        days,
    )


async def use(person, kind: str, item: UUID, times: int = 1) -> None:
    """Use one thing as its reader does.

    :param person: who
    :param kind: ``engram``, ``file`` or ``artifact``
    :param item: its id
    :param times: how often
    """
    async with transaction_scope():
        for _ in range(times):
            await usage.record(
                caller_for(person).principal, item, AccessKind.READ, kind=kind
            )


async def files(person, count: int, space: str = "team") -> list[Attachment]:
    """Store files that match the word "tram" less and less.

    :param person: who stores them
    :param count: how many
    :param space: their name for the space
    :returns: the files, best match first
    """
    made = []
    for number in range(count):
        made.append(
            await store_as(
                caller_for(person),
                space,
                f"timetable-{number}.txt",
                b"x",
                "text/plain",
                "tram " * (count - number) + "word " * 30,
            )
        )
    return made


async def keep(person, title: str, description: str = "A chart", **more) -> dict:
    """Keep an artifact in the team space.

    :param person: whose assistant
    :param title: its title
    :param description: what it shows
    :param more: further arguments of the method
    :returns: the method's answer
    """
    arguments = {"kind": "html", "source": "<p>one</p>"} | more
    return await keep_artifact(
        caller_for(person),
        "",
        "team",
        title=title,
        description=description,
        **arguments,
    )


# --- what counts as use --------------------------------------------------------


async def test_storing_and_opening_a_file_are_recorded(api, world, seed):
    """Each way to open a file counts once; showing it in passing does not."""
    alice, _, _ = world
    [file] = await files(alice, 1)
    assert await log(seed, alice) == [("file", "write", 1.0)]
    await forget_use(seed)
    ref = f"team/file/{file.object_key}"
    await find.open(caller_for(alice), "", [ref])
    found = (await search(caller_for(alice), "", "tram"))["results"]
    [hit] = [hit for hit in found if "Tram" in hit["title"] or "time" in hit["title"]]
    await fetch(caller_for(alice), "", hit["id"])
    _login(api, alice)
    address = f"team/{file.object_key}"
    opened = await api.get(f"/api/files/{address}", follow_redirects=False)
    assert opened.status_code == 302
    counted = [("file", "read", 1.0), ("file", "read", 1.0), ("file", "web", 1.0)]
    assert await log(seed, alice) == counted

    await find.recall(caller_for(alice), "", "tram")
    await things_of(api, "file", q="tram")
    params = {"space": "team", "key": file.object_key}
    await api.get("/api/files/text", params=params)
    await api.get("/api/files/thumbnail", params=params)
    await api.get(f"/api/images/{address}", follow_redirects=False)
    assert await log(seed, alice) == counted


async def test_saving_and_opening_an_artifact_are_recorded(api, world, seed):
    """A correction weighs three, as for an engram; the past does not count."""
    alice, _, _ = world
    kept = await keep(alice, "Tram chart")
    artifact, ref = kept["artifact"], kept["ref"]
    await correct(
        caller_for(alice), "", "team", None, "one", "two", "fix", artifact=artifact
    )
    await undo_artifact(caller_for(alice), "team", artifact, None)
    await find.open(caller_for(alice), "", [ref])
    found = (await search(caller_for(alice), "", "tram"))["results"]
    [hit] = [hit for hit in found if "Tram" in hit["title"] or "time" in hit["title"]]
    await fetch(caller_for(alice), "", hit["id"])
    _login(api, alice)
    assert (await api.get(f"/api/artifacts/team/{artifact}")).status_code == 200
    counted = [
        ("artifact", "write", 1.0),
        ("artifact", "correct", 3.0),
        ("artifact", "write", 1.0),
        ("artifact", "read", 1.0),
        ("artifact", "read", 1.0),
        ("artifact", "web", 1.0),
    ]
    assert await log(seed, alice) == counted

    await find.recall(caller_for(alice), "", "tram")
    await things_of(api, "artifact", q="tram")
    await api.get(f"/api/artifacts/team/{artifact}/versions")
    await find.open(caller_for(alice), "", [ref], as_of="2099-01-01T00:00:00")
    assert await log(seed, alice) == counted


async def test_an_unreadable_file_or_artifact_records_nothing(world, graph, seed):
    """Recording tells an outsider nothing and does not fail."""
    alice, _, _ = world
    outsider = await graph.person("carol@x.com", "Carol")
    [file] = await files(alice, 1)
    kept = await keep(alice, "Tram chart")
    await use(outsider, "file", file.id)
    await use(outsider, "artifact", UUID(kept["artifact"]))
    assert await log(seed, outsider) == []


# --- what use does -------------------------------------------------------------


async def test_the_same_uses_give_the_same_activation(world, seed):
    """An engram, a file and an artifact follow one formula."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "tram.md", "tram")
    [file] = await files(alice, 1)
    kept = UUID((await keep(alice, "Tram chart"))["artifact"])
    engram = await seed.fetchval("SELECT id FROM engrams WHERE path = 'tram.md'")
    await forget_use(seed)
    items = {"engram": engram, "file": file.id, "artifact": kept}
    for kind, item in items.items():
        await use(alice, kind, item, 3)
    await seed.execute(
        "UPDATE engram_access SET accessed_at = LOCALTIMESTAMP - interval '5 days'"
    )
    found = []
    async with transaction_scope():
        principal = caller_for(alice).principal
        await arm(principal)
        for kind, item in items.items():
            values = await usage.current_activations(principal, [item], kind)
            found.append(values[item])
    assert found == pytest.approx([found[0]] * 3, abs=1e-6)


async def test_a_used_file_rises_and_fades(world, seed, monkeypatch):
    """Use lifts a file by the same small step as an engram, and wears off."""
    alice, bob, _ = world
    made = await files(alice, 8)
    await forget_use(seed)

    async def order(person) -> tuple[list[str], list[dict]]:
        """Search, and give the file names with the hits.

        :param person: who asks
        :returns: the names in order, and the hits
        """
        hits = await search_engrams(
            caller_for(person).principal, "tram", limit=8, semantic=False, rerank=False
        )
        return [hit["filename"] for hit in hits], hits

    by_match = (await order(alice))[0]
    sixth = next(file for file in made if file.filename == by_match[5])
    await use(alice, "file", sixth.id, 5)
    assert (await order(alice))[0] == by_match
    monkeypatch.setattr(get_settings().search, "activation", True)
    names, hits = await order(alice)
    assert names == by_match[:4] + [by_match[5], by_match[4]] + by_match[6:]
    assert hits[4]["why"] == {"place_by_match": 6, "used_before": True}
    assert (await order(bob))[0] == by_match
    await age(seed, 90)
    assert (await order(alice))[0] == by_match


async def test_a_used_file_passes_an_engram(world, seed, counting):
    """Files and engrams compete on equal terms once use counts."""
    alice, _, _ = world
    for number in range(5):
        await save_as(
            caller_for(alice),
            "team",
            f"n{number}.md",
            "tram " * (20 - number) + "word " * 9,
        )
    [file] = await files(alice, 1)
    await forget_use(seed)

    async def place() -> int:
        """Say where the file stands among the results."""
        hits = await search_engrams(
            caller_for(alice).principal, "tram", limit=8, semantic=False, rerank=False
        )
        return [hit["kind"] for hit in hits].index("file")

    before = await place()
    assert before == 5
    await use(alice, "file", file.id, 20)
    assert await place() == before - 1


async def test_a_used_artifact_rises_and_fades(world, seed, monkeypatch):
    """Among equal matches the used one comes first, even past the newest three."""
    alice, bob, _ = world
    kept = [await keep(alice, f"Tram chart {number}") for number in range(5)]
    await forget_use(seed)
    await use(alice, "artifact", UUID(kept[0]["artifact"]))

    async def order(person) -> list[str]:
        """Recall, and name the artifacts in order.

        :param person: who asks
        :returns: their titles
        """
        found = await find.recall(caller_for(person), "", "tram")
        return [hit["title"] for hit in found if hit["kind"] == "artifact"]

    newest = [f"Tram chart {number}" for number in (4, 3, 2)]
    assert await order(alice) == newest
    monkeypatch.setattr(get_settings().search, "activation", True)
    assert await order(alice) == ["Tram chart 0", *newest[:2]]
    assert await order(bob) == newest


async def test_use_never_beats_an_artifact_with_more_of_the_words(
    world, seed, counting
):
    """However often it was used, a partial match stays behind a full one."""
    alice, _, _ = world
    partial = await keep(alice, "Tram chart")
    await keep(alice, "Tram timetable", "Departures")
    await use(alice, "artifact", UUID(partial["artifact"]), 30)
    found = await find.recall(caller_for(alice), "", "tram timetable")
    titles = [hit["title"] for hit in found if hit["kind"] == "artifact"]
    assert titles == ["Tram timetable", "Tram chart"]


async def test_what_is_never_used_is_still_found(world, seed, counting):
    """Nothing that lies unused drops out of search."""
    alice, _, _ = world
    [file] = await files(alice, 1)
    await keep(alice, "Tram chart")
    await age(seed, 4000)
    found = await find.recall(caller_for(alice), "", "tram")
    assert {hit["kind"] for hit in found} == {"file", "artifact"}
    await forget_use(seed)
    found = await find.recall(caller_for(alice), "", "tram")
    assert {hit["kind"] for hit in found} == {"file", "artifact"}
    assert file.object_key in json.dumps(found)


# --- whose it is ---------------------------------------------------------------


async def test_leaving_a_space_erases_the_use_of_its_files_and_artifacts(world, seed):
    """The person who left keeps nothing; the others keep theirs."""
    alice, bob, _ = world
    [file] = await files(alice, 1)
    [own] = await files(bob, 1, "personal")
    kept = UUID((await keep(alice, "Tram chart"))["artifact"])
    for person in (alice, bob):
        await use(person, "file", file.id)
        await use(person, "artifact", kept)
    async with transaction_scope():
        await arm(caller_for(bob).principal)
        await Attachment.raw(
            "SELECT * FROM reef_remove_member({}, {})", file.space_id, bob.id
        )
    left = await seed.fetch(
        "SELECT attachment_id FROM engram_access WHERE person_id = $1", bob.id
    )
    assert [row["attachment_id"] for row in left] == [own.id]
    assert len(await log(seed, alice)) == 4


async def test_a_member_sees_only_their_own_use(world):
    """Row security hides a co-member's rows about a shared file."""
    alice, bob, _ = world
    [file] = await files(alice, 1)
    async with transaction_scope():
        await arm(caller_for(bob).principal)
        rows = await Attachment.raw("SELECT count(*) AS n FROM engram_access")
        assert rows[0]["n"] == 0
        assert not await usage.current_activations(
            caller_for(bob).principal, [file.id], "file"
        )


async def test_deleting_the_thing_erases_its_use(world, seed):
    """Its rows go with the file or the artifact."""
    alice, _, _ = world
    [file] = await files(alice, 1)
    kept = await keep(alice, "Tram chart")
    async with transaction_scope():
        await delete_attachment(
            caller_for(alice).principal, "team", file.object_key, MemoryStore()
        )
    asked = await forget(caller_for(alice), "", "team", artifact=kept["artifact"])
    await forget(
        caller_for(alice), "", "team", artifact=kept["artifact"], confirm=asked["token"]
    )
    assert await log(seed, alice) == []


async def test_the_download_names_used_files_and_artifacts(world, monkeypatch):
    """The person's own download says what each use was of."""
    alice, _, _ = world

    async def get(self, key: str) -> bytes:
        """Give made-up bytes."""
        return b"x"

    monkeypatch.setattr(S3ObjectStore, "get", get, raising=False)
    await save_as(caller_for(alice), "team", "tram.md", "tram")
    [file] = await files(alice, 1)
    kept = await keep(alice, "Tram chart")
    async with transaction_scope():
        dump = await build_full_dump(caller_for(alice).principal)
    with ZipFile(BytesIO(dump)) as archive:
        uses = json.loads(archive.read("data/usage.json"))
    named = [
        {k: v for k, v in row.items() if k in ("engram", "file", "artifact")}
        for row in uses
    ]
    assert named == [
        {"engram": {"space": "team", "path": "tram.md"}},
        {"file": {"space": "team", "key": file.object_key}},
        {"artifact": {"space": "team", "artifact": kept["artifact"]}},
    ]


async def test_opening_a_file_is_never_a_missed_search(world, seed, monkeypatch):
    """A miss is about engrams: a search that found only this file did well."""
    alice, _, _ = world
    [file] = await files(alice, 1)
    kept = UUID((await keep(alice, "Tram chart"))["artifact"])
    await forget_use(seed)
    monkeypatch.setattr(usage, "current_session_id", lambda: "s")
    await use(alice, "file", file.id)
    await use(alice, "artifact", kept)
    # Yesterday, because the totals count whole days.
    await age(seed, 1)
    await seed.execute(
        "INSERT INTO search_log (id, person_id, query, engram_ids, session_id, searched_at) "
        "SELECT gen_random_uuid(), $1, 'tram', '{}', 's', min(accessed_at) - interval '1 second' "
        "FROM engram_access",
        alice.id,
    )
    async with transaction_scope():
        assert await searchlog.misses(caller_for(alice).principal) == []
        [totals] = await Attachment.raw("SELECT * FROM reef_search_log_totals(7)")
    assert totals["misses"] == 0


@pytest.mark.parametrize("kind", ["file", "artifact"])
async def test_opening_what_is_being_deleted_does_not_fail(world, seed, kind):
    """The use is dropped, and the reader's own transaction goes on."""
    alice, bob, _ = world
    [file] = await files(alice, 1)
    kept = UUID((await keep(alice, "Tram chart"))["artifact"])
    table, item = {"file": ("attachments", file.id), "artifact": ("artifacts", kept)}[
        kind
    ]
    deleting = seed.transaction()
    await deleting.start()
    await seed.execute(f"DELETE FROM {table} WHERE id = $1", item)

    async def read() -> int:
        """Record a use, and show that the transaction still works."""
        async with transaction_scope():
            principal = caller_for(bob).principal
            await usage.record(principal, item, AccessKind.READ, kind=kind)
            return (await Attachment.raw("SELECT 1 AS alive"))[0]["alive"]

    reading = asyncio.create_task(read())
    await wait_for_a_lock(seed)
    await deleting.commit()
    assert await reading == 1
    assert await log(seed, bob) == []


@pytest.mark.parametrize("key", ["openai/session", "threadId"])
async def test_a_use_names_the_assistant_and_the_chat(world, seed, monkeypatch, key):
    """Returning to a chat makes a new connection, but it is the same chat."""
    alice, _, _ = world

    async def principal():
        """Act as Alice."""
        return caller_for(alice).principal

    monkeypatch.setattr(server, "current_principal", principal)
    for number, (chat, name) in enumerate(
        [("one", "unknown"), ("one", "openai-mcp"), ("two", "Claude")]
    ):
        info = Implementation(name=name, version="1")
        async with Client(server.mcp, client_info=info) as client:
            await client.call_tool(
                "write",
                {
                    "space": "team",
                    "engrams": [{"path": f"{number}.md", "body": "# A\n\nx"}],
                    "message": "x",
                },
                meta={key: chat},
            )
    rows = await seed.fetch(
        "SELECT client, session_id FROM engram_access ORDER BY accessed_at"
    )
    assert [row["client"] for row in rows] == [None, "chatgpt", "claude"]
    first, again, other = [row["session_id"] for row in rows]
    assert first == again != other
    assert len(first) == 32
    assert first.startswith(usage.CHAT_LABEL)
