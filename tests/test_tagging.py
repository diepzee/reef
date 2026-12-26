"""Setting the tags of engrams, files and artifacts.

See :mod:`reef.tags` for how a tag is cleaned and :mod:`reef.methods.tagging`
for the tool.
"""

# ruff: noqa: F811

import asyncio
import base64
import contextvars
import io
import json
import zipfile

import pytest
from conftest import (
    MemoryStore,
    _login,
    caller_for,
    save_as,
    things_of,
    wait_for_a_lock,
)
from test_artifact_methods import keep, read, refused
from test_artifact_shares import (  # noqa: F401
    app_role,
    make,
    read_link,
    read_named,
    shared_world,
)
from test_folders import HEADERS, store

from reef import export
from reef.access import arm
from reef.db import transaction_scope
from reef.limits import TAG_BATCH, TAG_CHARS, TAGS_MAX
from reef.methods import capture
from reef.methods.maintain import undo
from reef.methods.tagging import tag
from reef.models import Engram
from reef.search import search_engrams
from reef.tags import TagsRefused, clean_tags


async def change(person, *refs: str, add=None, remove=None) -> list[dict]:
    """Change tags as an assistant would.

    :param person: whose assistant
    :param refs: what to tag
    :param add: tags to add
    :param remove: tags to take off
    :returns: what the tool says of each
    """
    answer = await tag(caller_for(person), "tidy", list(refs), add=add, remove=remove)
    return answer["tagged"]


async def tags_now(person, ref: str) -> list[str]:
    """Read something's tags the way an assistant does.

    :param person: the reader
    :param ref: its reference
    :returns: its tags
    """
    return (await read(person, ref))["tags"]


@pytest.fixture(autouse=True)
def object_store(monkeypatch) -> None:
    """Keep the bytes of files in memory.

    :param monkeypatch: pytest's monkeypatch fixture
    """
    from reef.methods import find

    monkeypatch.setattr(capture, "S3ObjectStore", MemoryStore)
    monkeypatch.setattr(find, "S3ObjectStore", MemoryStore)


@pytest.fixture
async def reader(world, graph):
    """Give somebody who may read the team space and not change it."""
    _, bob, team = world
    await graph.set_role(bob, team, "viewer")
    return bob


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        (["#insurance", "# car"], ["insurance", "car"]),
        (["Car", "car", "CAR"], ["Car"]),
        (["", "  ", "#", "..."], []),
        (["  home \t insurance\n"], ["home insurance"]),
        (["to do, ", "done."], ["to do", "done"]),
        (['say "hi"', "a\0b"], ["say hi", "a b"]),
        (["c#", "c++", "v1.2"], ["c#", "c++", "v1.2"]),
        (["Log"], ["log"]),
        (["cafe\u0301", "caf\u00e9"], ["caf\u00e9"]),
        (["\u200bcar\ud800"], ["car"]),
        (["e\u200d\u0301"], ["\u00e9"]),
        (["x" * TAG_CHARS], ["x" * TAG_CHARS]),
    ],
)
def test_a_tag_is_kept_the_way_a_search_finds_it(given, kept):
    """No hash, no doubles, nothing empty and nothing that cannot be typed."""
    assert clean_tags(given) == kept


def test_tags_have_a_longest_length_and_a_largest_number():
    """Doubles do not count."""
    with pytest.raises(TagsRefused, match="tag_too_long"):
        clean_tags(["x" * (TAG_CHARS + 1)])
    most = [f"t{number}" for number in range(TAGS_MAX)]
    assert clean_tags([*most, "T1"]) == most
    with pytest.raises(TagsRefused, match="too_many_tags"):
        clean_tags([*most, "more"])


async def test_every_way_to_save_an_engram_cleans_its_tags(world):
    """The one place that saves them is the one place that cleans them."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "x", tags=["#Car", "car", " "])
    assert await tags_now(alice, "team/a.md") == ["Car"]
    await save_as(caller_for(alice), "team", "a.md", "y", tags=["#home"])
    assert await tags_now(alice, "team/a.md") == ["home"]
    call = capture.write(
        caller_for(alice),
        "x",
        "team",
        [{"path": "b.md", "body": "x", "tags": ["x" * (TAG_CHARS + 1)]}],
        "x",
    )
    assert await refused(call) == "tag_too_long"


@pytest.mark.parametrize("typed", ["#c#", '#"c#"', "#C#?"])
async def test_a_tag_with_a_hash_in_it_can_be_searched(world, typed):
    """The name of a language."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "Notes.", tags=["c#"])
    async with transaction_scope():
        found = await search_engrams(caller_for(alice).principal, typed)
    assert [hit["path"] for hit in found] == ["a.md"]


async def test_a_file_and_an_artifact_get_tags_when_they_are_kept(world):
    """And say so, since cleaning may have changed them."""
    alice, _, _ = world
    stored = await capture.store_file(
        caller_for(alice),
        "keep",
        "team",
        "policy.txt",
        base64.b64encode(b"policy").decode(),
        "text/plain",
        "The policy",
        tags=["#insurance", "Insurance"],
    )
    kept = await keep(alice, tags=["#insurance"])
    for thing in (stored, kept):
        assert thing["tags"] == ["insurance"]
        assert await tags_now(alice, thing["ref"]) == ["insurance"]


async def test_nothing_is_kept_when_its_tags_are_refused(world, seed):
    """Not the file, and not the artifact."""
    alice, _, _ = world
    count = "SELECT count(*) FROM items"
    before = await seed.fetchval(count)
    long = ["x" * (TAG_CHARS + 1)]
    assert await refused(keep(alice, tags=long)) == "tag_too_long"
    call = capture.store_file(
        caller_for(alice),
        "keep",
        "team",
        "a.txt",
        "eA==",
        "text/plain",
        "x",
        tags=long,
    )
    assert await refused(call) == "tag_too_long"
    assert await seed.fetchval(count) == before


async def test_a_new_version_keeps_the_tags_unless_it_brings_its_own(world):
    """Going back to an earlier version leaves them as well."""
    alice, _, _ = world
    kept = await keep(alice, tags=["budget"])
    again = {"artifact": kept["artifact"], "source": "<p>new</p>"}
    assert (await keep(alice, expected_version=1, **again))["tags"] == ["budget"]
    changed = await keep(alice, expected_version=2, tags=["money"], **again)
    assert changed["tags"] == ["money"]
    back = await undo(caller_for(alice), "x", "team", artifact=kept["artifact"])
    assert back["tags"] == ["money"]
    cleared = await keep(alice, expected_version=4, tags=[], **again)
    assert "tags" not in cleared
    assert "tags" not in await read(alice, kept["ref"])


async def test_one_call_tags_all_three_kinds(world):
    """Each keeps the tags it had."""
    alice, bob, _ = world
    await save_as(caller_for(alice), "team", "car.md", "The car.", tags=["car"])
    file = f"team/file/{(await store(alice, 'team')).object_key}"
    kept = (await keep(alice, tags=["chart"]))["ref"]
    answer = await change(bob, "team/car.md", file, kept, add=["#Insurance"])
    assert answer == [
        {"ref": "team/car.md", "tags": ["car", "Insurance"], "version": 2},
        {"ref": file, "tags": ["Insurance"]},
        {"ref": kept, "tags": ["chart", "Insurance"]},
    ]
    for line in answer:
        assert await tags_now(alice, line["ref"]) == line["tags"]


async def test_tags_come_off_whatever_their_capitals(world):
    """And a tag can be spelled anew by taking it off and adding it."""
    alice, _, _ = world
    kept = (await keep(alice, tags=["Car", "home"]))["ref"]
    [answer] = await change(alice, kept, remove=["#car", "absent"])
    assert answer["tags"] == ["home"]
    [answer] = await change(alice, kept, add=["Home"], remove=["home"])
    assert answer["tags"] == ["Home"]


async def test_a_tag_on_an_engram_is_a_change_that_can_be_undone(world, seed):
    """It stands in the history, with the same text."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "car.md", "The car.", tags=["car"])
    await change(alice, "team/car.md", add=["insurance"])
    revisions = await seed.fetch("SELECT * FROM revisions ORDER BY created_at")
    assert [(row["body"], row["tags"]) for row in revisions] == [
        ("The car.", ["car"]),
        ("The car.", ["car", "insurance"]),
    ]
    await undo(caller_for(alice), "wrong", "team", "car.md")
    assert await tags_now(alice, "team/car.md") == ["car"]


async def test_a_tag_that_is_already_there_makes_no_version(world, seed):
    """Nor does one taken off that was not there."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "car.md", "The car.", tags=["car"])
    [answer] = await change(alice, "team/car.md", add=["CAR"], remove=["home"])
    assert answer == {"ref": "team/car.md", "tags": ["car"], "version": 1}
    assert await seed.fetchval("SELECT count(*) FROM revisions") == 1


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        ("team/none.md", "not_found"),
        ("team/file/none", "not_found"),
        ("team/artifact/00000000-0000-0000-0000-000000000009", "artifact_not_found"),
        ("elsewhere/a.md", "unknown_space"),
        ("personal/meta/persona.md", "use_instruct"),
        ("team/meta/x.md", "protected_path"),
        ("share:00000000-0000-0000-0000-000000000009", "tag_refs"),
        ("nonsense", "tag_refs"),
    ],
)
async def test_one_bad_reference_stops_the_whole_call(world, bad, code):
    """And the refusal says which one."""
    alice, _, _ = world
    kept = (await keep(alice))["ref"]
    await save_as(caller_for(alice), "team", "a.md", "x")
    with pytest.raises(Exception, match="Nothing in this call was changed") as error:
        await change(alice, "team/a.md", kept, bad, add=["car"])
    assert error.value.code == code
    assert bad in error.value.message
    assert "tags" not in await read(alice, kept)
    assert await tags_now(alice, "team/a.md") == []


async def test_a_call_needs_something_to_change_and_not_too_much(world):
    """The limits are said, and the tag that makes a log is left alone."""
    alice, _, _ = world
    kept = (await keep(alice))["ref"]
    many = [f"team/{number}.md" for number in range(TAG_BATCH + 1)]
    assert await refused(change(alice, kept)) == "tags_needed"
    assert await refused(change(alice, kept, add=["#"])) == "tags_needed"
    assert await refused(change(alice, add=["car"])) == "tag_refs"
    assert await refused(change(alice, *many, add=["car"])) == "tag_refs"
    assert await refused(change(alice, kept, add=["Log"])) == "tag_log"
    assert await refused(change(alice, kept, remove=["log"])) == "tag_log"
    full = [f"t{number}" for number in range(TAGS_MAX)]
    await change(alice, kept, add=full)
    assert await refused(change(alice, kept, add=["more"])) == "too_many_tags"


async def test_only_somebody_who_may_change_the_space_sets_tags(world, reader):
    """A reader sees them, an outsider sees nothing."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "x")
    file = f"team/file/{(await store(alice, 'team')).object_key}"
    kept = (await keep(alice, tags=["car"]))["ref"]
    for ref in ("team/a.md", file, kept):
        assert await refused(change(reader, ref, add=["mine"])) == "read_only"
    assert await tags_now(reader, kept) == ["car"]
    own = (await keep(alice, "personal"))["ref"]
    assert await refused(change(reader, own, add=["x"])) == "artifact_not_found"


async def test_two_changes_at_once_both_stay(world, seed):
    """The second waits, and adds to what the first left."""
    alice, bob, _ = world
    kept = (await keep(alice))["ref"]
    async with transaction_scope():
        await change(alice, kept, add=["one"])
        # A context of its own, or it would run inside this transaction.
        second = asyncio.create_task(
            change(bob, kept, add=["two"]), context=contextvars.Context()
        )
        await wait_for_a_lock(seed)
    await second
    assert await tags_now(alice, kept) == ["one", "two"]


async def test_tagging_several_things_does_not_block_a_save_of_one(world, seed):
    """All are held before the first is saved, which holds the whole space."""
    alice, bob, _ = world
    for path in ("a.md", "b.md"):
        await save_as(caller_for(alice), "team", path, "old")
    async with transaction_scope():
        await arm(caller_for(alice).principal)
        await Engram.objects().where(Engram.path == "b.md").lock_rows()
        second = asyncio.create_task(
            change(bob, "team/a.md", "team/b.md", add=["car"]),
            context=contextvars.Context(),
        )
        await wait_for_a_lock(seed)
        await save_as(caller_for(alice), "team", "b.md", "new")
    await second
    found = await read(alice, "team/b.md")
    assert (found["body"], found["tags"]) == ("new", ["car"])


async def test_one_thing_named_twice_is_changed_once(world):
    """A long file has a reference for every page."""
    alice, _, _ = world
    file = f"team/file/{(await store(alice, 'team')).object_key}"
    answer = await change(alice, file, f"{file}#page=2", add=["car"], remove=["old"])
    assert [line["tags"] for line in answer] == [["car"], ["car"]]
    await save_as(caller_for(alice), "team", "a.md", "x")
    [answer] = await change(alice, "team/a.md", "team/a.md", add=["car"])
    assert answer["version"] == 2


async def test_an_old_tag_comes_off_as_it_would_be_written_now(world, seed):
    """Tags from before they were cleaned may still hold a hash."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "x")
    await seed.execute("UPDATE engrams SET tags = ARRAY['#car', $1]", "y" * 80)
    [answer] = await change(alice, "team/a.md", remove=["car", "y" * 80])
    assert answer["tags"] == []


async def test_the_website_tags_many_things_at_once(api, world, seed):
    """By the same references, more of them, and with its own checks."""
    alice, _, _ = world
    _login(api, alice)
    await save_as(caller_for(alice), "team", "a.md", "x")
    stored = await store(alice, "team")
    file = f"team/file/{stored.object_key}"
    kept = await keep(alice, tags=["old"])
    refs = ["team/a.md", file, kept["ref"]]

    async def post(**payload):
        """Send a change.

        :param payload: the body
        :returns: the response
        """
        return await api.post("/api/tags", headers=HEADERS, json=payload)

    changed = await post(refs=refs, add=["car"], remove=["old"])
    assert changed.status_code == 200
    assert [line["tags"] for line in changed.json()["tagged"]] == [["car"]] * 3
    [listed] = await things_of(api, "file")
    assert listed["tags"] == ["car"]
    [listed] = await things_of(api, "artifact")
    assert listed["tags"] == ["car"]
    newest = "SELECT channel FROM revisions ORDER BY created_at DESC LIMIT 1"
    assert await seed.fetchval(newest) == "person"

    assert (await post(refs="team/a.md", add=["x"])).status_code == 400
    assert (await post(refs=refs, add=[1])).status_code == 400
    assert (await post(refs=refs)).status_code == 400
    assert (await post(refs=["team/none.md"], add=["x"])).status_code == 404
    answer = await post(refs=refs, add=["x" * (TAG_CHARS + 1)])
    assert answer.status_code == 400
    assert "the person" not in answer.json()["detail"]
    engram = await api.put(
        "/api/engrams/team/a.md",
        headers=HEADERS,
        json={"body": "x", "message": "x", "tags": ["x" * (TAG_CHARS + 1)]},
    )
    assert engram.status_code == 400
    assert str(TAG_CHARS) in engram.json()["detail"]


async def test_the_website_refuses_a_reader(api, world, reader):
    """In words for a person."""
    alice, _, _ = world
    kept = await keep(alice)
    _login(api, reader)
    answer = await api.post(
        "/api/tags", headers=HEADERS, json={"refs": [kept["ref"]], "add": ["x"]}
    )
    assert answer.status_code == 403


async def test_exports_hold_the_tags(world):
    """The readable export and the complete one."""
    alice, _, _ = world
    file = f"personal/file/{(await store(alice)).object_key}"
    kept = (await keep(alice, "personal"))["ref"]
    await change(alice, file, kept, add=["car"])
    me = caller_for(alice).principal
    async with transaction_scope():
        found = json.loads(await export.build_json_export(me))
        dump = await export.build_full_dump(me, store=MemoryStore())
    [space] = [one for one in found["spaces"] if one.get("artifacts")]
    assert space["files"][0]["tags"] == ["car"]
    assert space["artifacts"][0]["tags"] == ["car"]
    with zipfile.ZipFile(io.BytesIO(dump)) as archive:
        for name in ("files", "artifacts"):
            [row] = json.loads(archive.read(f"data/{name}.json"))
            assert row["tags"] == ["car"]


async def test_a_visitor_with_a_share_does_not_see_the_tags(shared_world):
    """Tags are how the members of a space keep order in it."""
    alice, _, guest, _, ids = shared_world
    await change(alice, f"team/artifact/{ids['artifact']}", add=["members-only"])
    link = await make(alice, ids["artifact"])
    named = await make(alice, ids["artifact"], email=guest.email, level="edit")
    for seen in (await read_link(link["token"]), await read_named(guest, named["id"])):
        assert seen["title"] == "Later title"
        assert "members-only" not in str(seen)


async def test_an_editor_by_share_cannot_set_tags(world):
    """As with the folder."""
    alice, _, _ = world
    call = keep(
        alice,
        None,
        artifact="share:00000000-0000-0000-0000-000000000009",
        expected_version=1,
        tags=["x"],
    )
    assert await refused(call) == "artifact_tags_shared"


async def test_the_website_offers_the_tags_a_space_uses(api, world, reader):
    """Those of all three kinds, most used first, and only of one's own spaces."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "x", tags=["car", "Zoo"])
    await save_as(caller_for(alice), "team", "log.md", "x", tags=["log"])
    file = f"team/file/{(await store(alice, 'team')).object_key}"
    await change(alice, file, add=["Insurance", "car"])
    await keep(alice, tags=["insurance", "Car"])
    await keep(alice, tags=["insurance"])
    await keep(alice, "personal", tags=["mine"])

    async def offered(person) -> dict:
        """Ask for the tags.

        :param person: who is signed in
        :returns: the tags per space
        """
        _login(api, person)
        answer = await api.get("/api/tags")
        assert answer.status_code == 200
        return answer.json()["tags"]

    team = ["car", "insurance", "Zoo"]
    assert await offered(alice) == {"team": team, "personal": ["mine"]}
    assert await offered(reader) == {"team": team}
