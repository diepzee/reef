"""Artifacts through the methods an assistant calls."""

import asyncio
import contextvars
import logging
from datetime import timedelta
from uuid import uuid4

import pytest
from conftest import caller_for, save_as, wait_for_a_lock

from reef.config import get_settings
from reef.db import transaction_scope
from reef.methods import MethodError
from reef.methods.artifacts import keep_artifact
from reef.methods.find import open as open_refs
from reef.methods.maintain import correct, forget, undo

PRIVATE = (
    "The garage door code is on the back of the blue folder in the hall "
    "cupboard, next to the spare keys for the house in Ostend."
)
EXACT = "<p>caf\u00e9 \U0001f41f </p>  \r\n<script>a = [[1,2],[3,4]]</script>\r\n\t \n"


@pytest.fixture(autouse=True)
def secret(monkeypatch) -> None:
    """Give confirmation tokens a signing secret long enough to use.

    :param monkeypatch: pytest's monkeypatch fixture
    """
    monkeypatch.setattr(get_settings().web, "session_secret", "m" * 64)


async def keep(person, space: str = "team", **changes) -> dict:
    """Keep an artifact as an assistant would.

    :param person: whose assistant
    :param space: the person's name for the space
    :param changes: arguments that differ from a plain new HTML page
    :returns: the method's answer
    """
    arguments = {
        "title": "Budget chart",
        "kind": "html",
        "source": "<p>rent</p><b>food</b>",
        "description": "Spending per month",
    } | changes
    return await keep_artifact(caller_for(person), "keep it", space, **arguments)


async def read(person, ref: str, **more) -> dict:
    """Open one reference.

    :param person: the reader
    :param ref: the reference
    :param more: further arguments of ``open``
    :returns: what was read
    """
    [found] = await open_refs(caller_for(person), "look", [ref], **more)
    return found


async def change(person, artifact: str, old: str, new: str, **more) -> dict:
    """Correct one passage of an artifact in the team space.

    :param person: whose assistant
    :param artifact: its id
    :param old: the passage
    :param new: what replaces it
    :param more: further arguments of ``correct``
    :returns: the method's answer
    """
    return await correct(
        caller_for(person),
        "fix",
        "team",
        None,
        old,
        new,
        "Fixed",
        artifact=artifact,
        **more,
    )


async def refused(call) -> str:
    """Await a call that must refuse.

    :param call: the call
    :returns: the code
    """
    with pytest.raises(MethodError) as error:
        await call
    # Every refusal has a sentence of its own to pass on.
    assert error.value.message != error.value.code
    return error.value.code


async def test_another_caller_gets_the_exact_source(world):
    """Kept by one member's assistant, opened by another's."""
    alice, bob, _ = world
    kept = await keep(alice, source=EXACT)
    assert kept == {
        "space": "team",
        "artifact": kept["artifact"],
        "version": 1,
        "ref": f"team/artifact/{kept['artifact']}",
    }
    found = await read(bob, kept["ref"])
    assert found.pop("updated_at")
    assert found == {
        "ref": kept["ref"],
        "kind": "artifact",
        "space": "team",
        "artifact": kept["artifact"],
        "artifact_kind": "html",
        "title": "Budget chart",
        "description": "Spending per month",
        "source": EXACT,
        "keeps_data": False,
        "version": 1,
    }


async def test_the_answer_holds_a_working_web_address(world, monkeypatch):
    """Without one, an assistant makes up a link that leads nowhere."""
    monkeypatch.setattr(get_settings().web, "base_url", "https://reef.example/")
    alice, _, _ = world
    kept = await keep(alice)
    address = f"https://reef.example/app/s/team/artifact/{kept['artifact']}"
    assert kept["url"] == address
    assert (await read(alice, kept["ref"]))["url"] == address


async def test_a_replacement_names_the_version_it_read(world):
    """And gets the next number."""
    alice, bob, _ = world
    kept = await keep(alice)
    again = await keep(
        bob, artifact=kept["artifact"], expected_version=1, source="<p>2</p>"
    )
    assert (again["artifact"], again["version"]) == (kept["artifact"], 2)
    code = await refused(keep(alice, artifact=kept["artifact"], expected_version=1))
    assert code == "version_conflict"


async def test_react_is_kept_changed_and_reopened_exactly(world):
    """S1.7: assistants keep JSX and TSX as exact source across versions."""
    alice, bob, _ = world
    source = 'import React from "react";\r\nexport default function Chart() { return <p>café 🐟 1</p>; }  \r\n'
    kept = await keep(alice, kind="react", source=source)
    found = await read(bob, kept["ref"])
    assert found["source"] == source
    assert found["artifact_kind"] == "react"
    changed = await change(bob, kept["artifact"], "🐟 1", "🐟 2")
    assert changed["version"] == 2
    assert (await read(alice, kept["ref"]))["source"] == source.replace("🐟 1", "🐟 2")
    tsx = "export default function Chart(): React.ReactNode { return <b>3</b>; }\r\n"
    await keep(
        alice, kind="react", artifact=kept["artifact"], expected_version=2, source=tsx
    )
    assert (await read(bob, kept["ref"]))["source"] == tsx
    await undo(caller_for(bob), "restore", "team", artifact=kept["artifact"], version=1)
    assert (await read(alice, kept["ref"]))["source"] == source


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"title": ""}, "artifact_title"),
        ({"description": "x" * 2_001}, "artifact_description"),
        ({"kind": "unknown"}, "artifact_kind"),
        ({"source": "a\0b"}, "artifact_source"),
        ({"source": "x" * 100_001}, "artifact_too_large"),
        ({"artifact": str(uuid4())}, "artifact_version_required"),
        ({"artifact": "x", "expected_version": 1}, "artifact_not_found"),
        ({"based_on": [{"engram": "none.md"}]}, "artifact_source_not_found"),
        ({"based_on": [{"engram": "team/a.md"}]}, "artifact_source_not_found"),
        ({"based_on": [{"path": "a.md"}]}, "artifact_sources"),
        ({"based_on": ["a.md"]}, "artifact_sources"),
        ({"based_on": [{"engram": "a.md", "version": "1"}]}, "artifact_sources"),
        ({"based_on": [{"engram": "a.md", "version": True}]}, "artifact_sources"),
    ],
)
async def test_what_cannot_be_kept_is_explained(world, seed, changes, code):
    """Each refusal has its code and a sentence, and stores nothing."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    assert await refused(keep(alice, **changes)) == code
    assert await seed.fetchval("SELECT count(*) FROM artifacts") == 0


async def test_a_change_of_kind_is_refused(world):
    """A page stays a page."""
    alice, _, _ = world
    kept = await keep(alice)
    code = await refused(
        keep(alice, artifact=kept["artifact"], expected_version=1, kind="svg")
    )
    assert code == "artifact_kind_fixed"


async def test_private_text_is_refused_with_a_way_out(world):
    """In a new one and in a correction."""
    alice, _, _ = world
    await save_as(caller_for(alice), "personal", "house.md", f"# House\n\n{PRIVATE}")
    assert await refused(keep(alice, source=PRIVATE)) == "private_content"
    kept = await keep(alice)
    code = await refused(change(alice, kept["artifact"], "rent", PRIVATE))
    assert code == "private_content"


async def test_correct_changes_one_passage(world):
    """The rest stays, and so do the title and the sources."""
    alice, bob, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    kept = await keep(alice, based_on=[{"engram": "a.md"}])
    changed = await change(bob, kept["artifact"], "rent", "loan")
    assert changed == {**kept, "version": 2}
    found = await read(alice, kept["ref"])
    assert found["source"] == "<p>loan</p><b>food</b>"
    assert found["title"] == "Budget chart"
    assert [s["path"] for s in found["based_on"]] == ["a.md"]


@pytest.mark.parametrize(
    ("old", "code"),
    [
        ("o", "passage_ambiguous"),
        ("none", "passage_not_found"),
        ("", "passage_not_found"),
    ],
)
async def test_a_passage_must_occur_once(world, seed, old, code):
    """Otherwise nothing is stored."""
    alice, _, _ = world
    kept = await keep(alice, source="foo")
    assert await refused(change(alice, kept["artifact"], old, "x")) == code
    assert await seed.fetchval("SELECT count(*) FROM artifact_versions") == 1


async def test_a_correction_on_a_stale_version_is_refused(world):
    """When the assistant says which version it read."""
    alice, _, _ = world
    kept = await keep(alice)
    await change(alice, kept["artifact"], "rent", "loan")
    code = await refused(
        change(alice, kept["artifact"], "food", "fun", expected_version=1)
    )
    assert code == "version_conflict"


async def test_two_corrections_at_once_keep_both(world):
    """Each waits for the other and works on its result."""
    alice, bob, _ = world
    kept = await keep(alice)
    await asyncio.gather(
        *(
            asyncio.create_task(
                change(person, kept["artifact"], old, new),
                context=contextvars.Context(),
            )
            for person, old, new in ((alice, "rent", "loan"), (bob, "food", "fun"))
        )
    )
    found = await read(alice, kept["ref"])
    assert (found["version"], found["source"]) == (3, "<p>loan</p><b>fun</b>")


async def test_undo_goes_back_as_a_new_version(world):
    """With the old title, description and sources; nothing is lost."""
    alice, bob, _ = world
    for path in ("a.md", "b.md"):
        await save_as(caller_for(alice), "team", path, "one")
    kept = await keep(alice, based_on=[{"engram": "a.md"}])
    await keep(
        bob,
        artifact=kept["artifact"],
        expected_version=1,
        title="Weekly",
        description="Per week",
        source="<p>new</p>",
        based_on=[{"engram": "b.md"}],
    )
    undone = await undo(
        caller_for(alice), "back", space="team", artifact=kept["artifact"]
    )
    assert undone == {**kept, "version": 3, "restored": 1}
    found = await read(bob, kept["ref"])
    assert (found["title"], found["description"], found["source"]) == (
        "Budget chart",
        "Spending per month",
        "<p>rent</p><b>food</b>",
    )
    assert [s["path"] for s in found["based_on"]] == ["a.md"]
    forward = await undo(
        caller_for(alice), "again", space="team", artifact=kept["artifact"], version=2
    )
    assert forward["version"] == 4
    assert (await read(bob, kept["ref"]))["title"] == "Weekly"


async def test_an_undo_that_waited_does_not_undo_the_other_change(world, seed):
    """Two people take back the same mistake; the second must not restore it."""
    alice, bob, _ = world
    kept = await keep(alice)
    target = {"space": "team", "artifact": kept["artifact"]}
    await change(alice, kept["artifact"], "rent", "wrong")
    async with transaction_scope():
        await undo(caller_for(alice), "back", **target)
        # An empty context, or the task would join this transaction.
        second = asyncio.create_task(
            undo(caller_for(bob), "back", **target), context=contextvars.Context()
        )
        await wait_for_a_lock(seed)
    assert await refused(second) == "version_conflict"
    found = await read(alice, kept["ref"])
    assert (found["version"], found["source"]) == (3, "<p>rent</p><b>food</b>")


async def test_undo_brings_back_no_sources(world):
    """A version without sources is restored without them."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    kept = await keep(alice)
    await keep(
        alice,
        artifact=kept["artifact"],
        expected_version=1,
        based_on=[{"engram": "a.md"}],
    )
    await undo(caller_for(alice), "back", space="team", artifact=kept["artifact"])
    assert "based_on" not in await read(alice, kept["ref"])


@pytest.mark.parametrize(
    ("version", "code"),
    [
        (None, "nothing_to_undo"),
        (1, "nothing_to_undo"),
        (0, "no_such_version"),
        (5, "no_such_version"),
    ],
)
async def test_undo_needs_somewhere_to_go(world, version, code):
    """The same answers as for an engram."""
    alice, _, _ = world
    kept = await keep(alice)
    call = undo(
        caller_for(alice),
        "back",
        space="team",
        artifact=kept["artifact"],
        version=version,
    )
    assert await refused(call) == code


async def test_engram_and_artifact_show_each_other(world):
    """Each names the other, with a reference that opens."""
    alice, bob, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one", title="Alpha")
    kept = await keep(alice, based_on=[{"engram": "a.md", "version": 1}])
    assert (await read(bob, "team/a.md"))["artifacts"] == [
        {"title": "Budget chart", "artifact": kept["artifact"], "ref": kept["ref"]}
    ]
    assert (await read(bob, kept["ref"]))["based_on"] == [
        {"path": "a.md", "title": "Alpha", "version_used": 1, "state": "unchanged"}
    ]
    past = await read(bob, "team/a.md", as_of="2100-01-01T00:00:00")
    assert "artifacts" not in past


async def test_an_engram_without_artifacts_answers_as_before(world):
    """No empty list, no new key."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    await keep(alice)
    assert set(await read(alice, "team/a.md")) == {
        "ref",
        "kind",
        "space",
        "engram",
        "title",
        "tags",
        "body",
        "version",
        "updated_at",
        "links",
        "linked_from",
    }


async def test_open_as_of_gives_the_old_source(world, seed):
    """As it stood then, with the number that undo takes to go back to it."""
    alice, _, _ = world
    kept = await keep(alice)
    await change(alice, kept["artifact"], "rent", "loan")
    first = await seed.fetchval(
        "SELECT created_at FROM artifact_versions WHERE number = 1"
    )
    await seed.execute(
        "UPDATE artifact_versions SET created_at = $1 WHERE number = 2",
        first + timedelta(hours=2),
    )
    moment = (first + timedelta(hours=1)).isoformat()
    found = await read(alice, kept["ref"], as_of=moment)
    assert (found["source"], found["as_of"]) == ("<p>rent</p><b>food</b>", moment)
    assert "version" not in found
    assert found["version_then"] == 1
    before = (first - timedelta(hours=1)).isoformat()
    assert (await read(alice, kept["ref"], as_of=before))["error"] == "not_found"


async def test_forget_takes_two_calls(world, seed):
    """The first names what goes and deletes nothing."""
    alice, _, _ = world
    kept = await keep(alice)
    await change(alice, kept["artifact"], "rent", "loan")
    ask = await forget(caller_for(alice), "gone", "team", artifact=kept["artifact"])
    assert '"Budget chart"' in ask["effect"] and "2 versions" in ask["effect"]
    assert "Every member of the space team loses it." in ask["effect"]
    assert await seed.fetchval("SELECT count(*) FROM artifacts") == 1
    done = await forget(
        caller_for(alice),
        "gone",
        "team",
        artifact=kept["artifact"],
        confirm=ask["token"],
    )
    assert done == {"forgotten": kept["ref"]}
    assert (await read(alice, kept["ref"]))["error"] == "not_found"


async def test_a_token_for_one_artifact_does_not_delete_another(world, seed):
    """Nor an engram, and an engram's token does not delete an artifact."""
    alice, _, _ = world
    caller = caller_for(alice)
    await save_as(caller, "team", "a.md", "one")
    first, second = await keep(alice), await keep(alice)
    token = (await forget(caller, "x", "team", artifact=first["artifact"]))["token"]
    other = (await forget(caller, "x", "team", engram="a.md"))["token"]
    for target, confirm in (
        ({"artifact": second["artifact"]}, token),
        ({"engram": "a.md"}, token),
        ({"artifact": first["artifact"]}, other),
    ):
        call = forget(caller, "x", "team", **target, confirm=confirm)
        assert await refused(call) == "stale_token"
    assert await seed.fetchval("SELECT count(*) FROM artifacts") == 2


async def test_exactly_one_target(world):
    """Naming two things, or none, changes nothing."""
    alice, _, _ = world
    caller = caller_for(alice)
    await save_as(caller, "team", "a.md", "rent")
    kept = await keep(alice)
    both = {"engram": "a.md", "artifact": kept["artifact"]}
    calls = [
        forget(caller, "x", "team", **both),
        forget(caller, "x", "team"),
        undo(caller, "x", space="team", **both),
        correct(
            caller, "x", "team", "a.md", "rent", "y", "m", artifact=both["artifact"]
        ),
        correct(caller, "x", "team", None, "rent", "y", "m"),
    ]
    assert [await refused(call) for call in calls] == ["one_target"] * 5
    call = undo(caller, "x", dream=str(uuid4()), artifact=kept["artifact"])
    assert await refused(call) == "invalid_undo"


async def test_an_outsider_and_a_missing_one_get_the_same_answer(world, graph):
    """For every tool, so an id proves nothing."""
    alice, _, _ = world
    eve = await graph.person("eve@x.com", "Eve")
    await graph.personal_space(eve)
    await graph.shared_space("team", eve)
    kept = await keep(alice)
    caller = caller_for(eve)

    async def answers(artifact: str) -> list:
        """Ask every tool about one id.

        :param artifact: the id
        :returns: each answer, without the id itself
        """
        found = await read(eve, f"team/artifact/{artifact}")
        return [
            found["error"],
            await refused(change(eve, artifact, "rent", "x")),
            await refused(undo(caller, "x", space="team", artifact=artifact)),
            await refused(forget(caller, "x", "team", artifact=artifact)),
            await refused(keep(eve, artifact=artifact, expected_version=1)),
        ]

    same = ["not_found", *["artifact_not_found"] * 4]
    assert await answers(kept["artifact"]) == same
    assert await answers(str(uuid4())) == same


async def test_a_viewer_reads_and_is_told_why_not_more(world, graph):
    """Every change says the space is read-only for them."""
    alice, bob, team = world
    kept = await keep(alice)
    await graph.set_role(bob, team, "viewer")
    caller = caller_for(bob)
    assert (await read(bob, kept["ref"]))["title"] == "Budget chart"
    for call in (
        keep(bob),
        change(bob, kept["artifact"], "rent", "x"),
        undo(caller, "x", space="team", artifact=kept["artifact"]),
        forget(caller, "x", "team", artifact=kept["artifact"]),
    ):
        assert await refused(call) == "read_only"


async def test_a_path_that_looks_alike_stays_an_engram(world):
    """An engram in a folder called artifact opens as before."""
    alice, _, _ = world
    await save_as(caller_for(alice), "personal", "artifact/notes.md", "one")
    found = await read(alice, "personal/artifact/notes.md")
    assert (found["kind"], found["body"]) == ("engram", "one")
    missing = await read(alice, "personal/artifact/budget")
    assert missing["error"] == "not_found"


async def test_no_memory_is_made(world, seed):
    """Keeping, changing and restoring leaves the memory tables alone."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    tables = (
        "engrams",
        "revisions",
        "jobs",
        "engram_embeddings",
        "engram_access",
        "links",
    )

    async def counts() -> list[int]:
        """Count the rows memory is made of.

        :returns: one count per table
        """
        return [await seed.fetchval(f"SELECT count(*) FROM {t}") for t in tables]

    before = await counts()
    kept = await keep(alice, based_on=[{"engram": "a.md"}], source="[[a.md]]")
    await change(alice, kept["artifact"], "[[a.md]]", "[[a.md]] more")
    await undo(caller_for(alice), "x", space="team", artifact=kept["artifact"])
    await read(alice, kept["ref"])
    assert await counts() == before


async def test_nothing_it_says_is_logged(world, seed, caplog, monkeypatch):
    """The call log and the log lines hold no title, description or source."""
    alice, _, _ = world
    monkeypatch.setattr(get_settings().calls, "log", True)
    caplog.set_level(logging.DEBUG)
    words = {"title": "Zebrafish", "description": "Quokka", "source": "Axolotl"}
    kept = await keep(alice, **words)
    await change(alice, kept["artifact"], "Axolotl", "Axolotl Narwhal")
    await refused(change(alice, kept["artifact"], "Wombat", "x"))
    await undo(caller_for(alice), "x", space="team", artifact=kept["artifact"])
    ask = await forget(caller_for(alice), "x", "team", artifact=kept["artifact"])
    await forget(
        caller_for(alice), "x", "team", artifact=kept["artifact"], confirm=ask["token"]
    )
    rows = await seed.fetch("SELECT * FROM call_log")
    assert {row["method"] for row in rows} == {
        "keep_artifact",
        "correct",
        "undo",
        "forget",
    }
    logged = caplog.text + "".join(str(dict(row)) for row in rows)
    for word in (*words.values(), "Narwhal", "Wombat"):
        assert word not in logged
