"""Artifacts beside memory: recall, search, fetch, the index and catch_up."""

import json
from datetime import timedelta

import pytest
from conftest import caller_for, save_as, store_as

from reef import activity
from reef.config import get_settings
from reef.db import transaction_scope
from reef.indexbudget import index_chars
from reef.methods import connector, find
from reef.methods.artifacts import keep_artifact
from reef.methods.connector import fetch, search
from reef.methods.maintain import correct


async def keep(person, title: str, description: str = "A chart", **changes) -> dict:
    """Keep an artifact in the team space, as an assistant would.

    :param person: whose assistant
    :param title: its title
    :param description: what it shows
    :param changes: further arguments of the method
    :returns: the method's answer
    """
    arguments = {"space": "team", "kind": "html", "source": "<p>x</p>"} | changes
    return await keep_artifact(
        caller_for(person),
        "keep it",
        title=title,
        description=description,
        **arguments,
    )


async def recall(person, question: str | None = None, **more) -> list[dict]:
    """Ask a question.

    :param person: who asks
    :param question: the question
    :param more: further arguments of ``recall``
    :returns: the answer
    """
    return await find.recall(caller_for(person), "asked", question, **more)


def titles(found: list[dict]) -> list[str]:
    """Name the artifacts in an answer, in order.

    :param found: what ``recall`` returned
    :returns: their titles
    """
    return [hit["title"] for hit in found if hit["kind"] == "artifact"]


# --- recall ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "title"),
    [
        ("mortgage", "Mortgage chart"),
        ("Which chart compares lenders?", "Mortgage chart"),
        ("verbouwingen", "Planning van de verbouwing"),
        ("Waar staan de tegels?", "Planning van de verbouwing"),
    ],
)
async def test_found_by_title_and_by_description(world, question, title):
    """In English and in Dutch, whatever form the word takes."""
    alice, bob, _ = world
    await keep(alice, "Mortgage chart", "Compares three lenders")
    await keep(alice, "Planning van de verbouwing", "Leidingen, tegel en sanitair")
    assert titles(await recall(bob, question)) == [title]


async def test_what_a_found_artifact_says(world):
    """It names itself, its description, who changed it last and its reference."""
    alice, bob, _ = world
    kept = await keep(alice, "Mortgage chart", "Compares lenders")
    await correct(
        caller_for(bob), "x", "team", None, "x", "y", "m", artifact=kept["artifact"]
    )
    [hit] = await recall(alice, "mortgage")
    assert hit.pop("updated_at")
    assert hit == {
        "kind": "artifact",
        "space": "team",
        "engram": None,
        "title": "Mortgage chart",
        "passage": "Compares lenders",
        "author": "Bob",
        "ref": kept["ref"],
    }


async def test_a_word_only_in_the_source_finds_nothing(world):
    """The source is never searched."""
    alice, _, _ = world
    await keep(alice, "Chart", source="<p>zebrafish</p>")
    assert await recall(alice, "zebrafish") == []


async def test_ordinary_results_do_not_change(world):
    """Five better matching artifacts move nothing, and three of them follow."""
    alice, _, _ = world
    me = caller_for(alice)
    for n in range(6):
        await save_as(me, "team", f"car-{n}.md", f"The car, note {n}. " * (n + 1))
    for n in range(2):
        await store_as(me, "team", f"car-{n}.txt", b"x", "text/plain", "About the car")
    ask = {"limit": 4}
    before = await recall(alice, "car insurance", **ask)
    listed = await search(me, "", "car insurance")
    assert len(before) == 4
    for n in range(5):
        await keep(alice, f"Car insurance {n}", "Car insurance, car insurance")
    after = await recall(alice, "car insurance", **ask)
    assert after[:4] == before
    assert [hit["kind"] for hit in after[4:]] == ["artifact"] * 3
    again = await search(me, "", "car insurance")
    assert again["results"][: len(listed["results"])] == listed["results"]
    assert len(again["results"]) == len(listed["results"]) + 3


async def test_every_word_goes_before_some(world):
    """An artifact with both words comes before a newer one with a single word."""
    alice, _, _ = world
    await keep(alice, "Boiler service plan")
    await keep(alice, "Boiler boiler boiler")
    found = titles(await recall(alice, "boiler service"))
    assert found == ["Boiler service plan", "Boiler boiler boiler"]


async def test_a_found_engram_brings_its_artifact(world):
    """A question that only the engram answers leads to what was made from it."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "rent.md", "The landlord raised it.")
    await keep(alice, "Overview", based_on=[{"engram": "rent.md"}])
    await keep(alice, "Unrelated")
    found = await recall(alice, "landlord")
    assert [hit["kind"] for hit in found] == ["engram", "artifact"]
    assert titles(found) == ["Overview"]


async def test_own_words_go_first(world):
    """Three that match themselves leave no room; one comes only once."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "rent.md", "The landlord raised it.")
    based = {"based_on": [{"engram": "rent.md"}]}
    await keep(alice, "Landlord 1", **based)
    await keep(alice, "Overview", **based)
    assert titles(await recall(alice, "landlord")) == ["Landlord 1", "Overview"]
    await keep(alice, "Landlord 2")
    await keep(alice, "Landlord 3")
    found = titles(await recall(alice, "landlord"))
    assert len(found) == 3
    assert "Overview" not in found


async def test_several_questions_name_theirs(world):
    """One artifact, one place, with the questions it answers."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "rent.md", "The landlord raised it.")
    await keep(alice, "Boiler plan", "Solar panels too")
    await keep(alice, "Overview", based_on=[{"engram": "rent.md"}])
    found = await recall(alice, questions=["boiler", "landlord", "solar", "boiler"])
    indexes = {
        hit["title"]: hit["question_indexes"]
        for hit in found
        if hit["kind"] == "artifact"
    }
    assert indexes == {"Boiler plan": [0, 2, 3], "Overview": [1]}


@pytest.mark.parametrize(
    ("question", "related"),
    [
        ("What did the landlord say about the rent?", ["Overview"]),
        ("When is the dentist?", []),
        ("Wat zei de landlord over de huur van een huis?", ["Overview"]),
        ("Wanneer is de tandarts?", []),
    ],
)
async def test_common_words_are_no_match(world, question, related):
    """Sharing "the" or "de" says nothing, in whichever language."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "rent.md", "Landlord raised it.")
    await keep(alice, "Overview", based_on=[{"engram": "rent.md"}])
    for description in (
        "Shows what the budget is for, per month",
        "Compares the lenders when and where they differ",
        "Plan van de verhuis, over een week",
        "Wat er is voor de tuin",
    ):
        await keep(alice, "Chart", description)
    found = await recall(alice, question)
    assert titles(found) == related
    listed = (await search(caller_for(alice), "", question))["results"]
    assert [r["title"] for r in listed if r["id"].startswith("artifact:")] == related


@pytest.mark.parametrize(
    "question", ["\0", "?!", "the", '"budget chart"', "budget -chart", "budget\0", "'"]
)
async def test_an_odd_question_gets_an_ordinary_answer(world, question, caplog):
    """No odd question makes the search for artifacts fail."""
    alice, _, _ = world
    await keep(alice, "Budget chart")
    await recall(alice, question)
    assert "artifact search failed" not in caplog.text


async def test_quotes_and_exclusions_keep_their_meaning(world):
    """As in the search for engrams."""
    alice, _, _ = world
    await keep(alice, "Budget chart")
    await keep(alice, "Chart of the budget")
    assert titles(await recall(alice, '"budget chart"')) == ["Budget chart"]
    await keep(alice, "Budget table", "Rows of numbers")
    assert titles(await recall(alice, "budget -chart")) == ["Budget table"]


async def test_a_question_at_the_start_brings_artifacts_too(world):
    """The passages that load_index returns are those of recall."""
    alice, _, _ = world
    await keep(alice, "Boiler plan")
    answer = await find.load_index(caller_for(alice), "", question="boiler")
    assert titles(answer["recall"]) == ["Boiler plan"]


async def test_only_the_space_asked_for(world):
    """Naming a space leaves the artifacts of the others out."""
    alice, _, _ = world
    await keep(alice, "Boiler in the team space")
    await keep(alice, "Boiler at home", space="personal")
    assert titles(await recall(alice, "boiler", space="personal")) == ["Boiler at home"]
    assert len(titles(await recall(alice, "boiler"))) == 2


async def test_an_outsider_finds_nothing(world, graph):
    """Neither by its words, nor through the index or what changed."""
    alice, _, _ = world
    carol = await graph.person("carol@x.com", "Carol")
    await graph.personal_space(carol)
    await keep(alice, "Boiler plan")
    assert await recall(carol, "boiler") == []
    assert "artifacts" not in await find.load_index(caller_for(carol), "")
    assert (await find.catch_up(caller_for(carol), ""))["events"] == []


async def test_a_failing_artifact_search_keeps_the_answer(world, monkeypatch, caplog):
    """The passages still come, and the log names the class of error only."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "boiler.md", "The boiler is new.")
    before = await recall(alice, "boiler")
    await keep(alice, "Boiler plan")

    async def fail(*_args, **_kwargs):
        """Fail as a database might, quoting what was asked."""
        raise RuntimeError("boiler secret")

    listed = await search(caller_for(alice), "", "boiler")
    for module in (find, connector):
        monkeypatch.setattr(module, "search_artifacts", fail)
    assert await recall(alice, "boiler") == before
    again = await search(caller_for(alice), "", "boiler")
    assert again["results"] == listed["results"][:-1]
    assert caplog.text.count("RuntimeError") == 2
    assert "boiler secret" not in caplog.text


async def test_brief_ignores_artifacts(world):
    """A brief stays engrams only."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "boiler.md", "The boiler is new.")
    before = await find.brief(caller_for(alice), "", "boiler")
    await keep(alice, "Boiler plan", based_on=[{"engram": "boiler.md"}])
    assert await find.brief(caller_for(alice), "", "boiler") == before


# --- the connector pair ----------------------------------------------------------


async def test_the_connector_finds_and_fetches_one(world, graph):
    """ChatGPT's two tools reach the exact source; an outsider's do not."""
    alice, bob, _ = world
    source = "<b>a</b> \r\n\n"
    kept = await keep(alice, "Boiler plan", "How it is serviced", source=source)
    _, hit = (await search(caller_for(bob), "", "boiler"))["results"]
    assert hit["id"] == f"artifact:team/{kept['artifact']}"
    assert hit["title"] == "Boiler plan"
    found = await fetch(caller_for(bob), "", hit["id"])
    assert found == {
        "id": hit["id"],
        "title": "Boiler plan",
        "text": source,
        "url": hit["url"],
        "metadata": {
            "space": "team",
            "kind": "artifact",
            "artifact_kind": "html",
            "description": "How it is serviced",
            "version": 1,
        },
    }
    carol = await graph.person("carol@x.com", "Carol")
    await graph.personal_space(carol)
    missing = {"error": "not_found"}
    assert await fetch(caller_for(carol), "", hit["id"]) == missing
    assert await fetch(caller_for(bob), "", "artifact:team/nonsense") == missing


# --- the index -------------------------------------------------------------------


async def test_the_index_lists_the_ten_latest(world, seed):
    """Per space the newest ten by title and reference, with the total."""
    alice, bob, _ = world
    kept = [await keep(alice, f"Chart {n}") for n in range(12)]
    mine = await keep(alice, "Mine", space="personal")
    changed = kept[0]["artifact"]
    await correct(caller_for(bob), "x", "team", None, "x", "y", "m", artifact=changed)
    listed = (await find.load_index(caller_for(alice), ""))["artifacts"]
    team = next(space for space in listed if space["space"] == "team")
    assert team["total"] == 12
    wanted = ["Chart 0", *(f"Chart {n}" for n in range(11, 2, -1))]
    assert [item["title"] for item in team["latest"]] == wanted
    assert team["latest"][0]["ref"] == kept[0]["ref"]
    assert {
        "space": "personal",
        "total": 1,
        "latest": [{"title": "Mine", "ref": mine["ref"]}],
    } in listed
    [only] = (await find.load_index(caller_for(alice), "", space="personal"))[
        "artifacts"
    ]
    assert only["space"] == "personal"


async def test_no_artifacts_no_field(world):
    """Someone without any gets the answer as it was."""
    alice, _, _ = world
    answer = await find.load_index(caller_for(alice), "")
    assert list(answer) == ["operating_protocol", "spaces"]


async def test_artifacts_do_not_shrink_the_index(world, monkeypatch):
    """At a budget the index only just fits, no engram makes way."""
    alice, _, _ = world
    for n in range(12):
        await save_as(caller_for(alice), "team", f"n/{n}.md", f"Note {n}")
    before = await find.load_index(caller_for(alice), "")
    size = index_chars({"spaces": before["spaces"]})
    monkeypatch.setattr(get_settings().index, "budget_chars", size)
    for n in range(12):
        await keep(alice, f"Chart {n}")
    after = await find.load_index(caller_for(alice), "")
    assert after["spaces"] == before["spaces"]
    assert "remaining" not in after


async def test_a_failing_list_keeps_the_index(world, monkeypatch, caplog):
    """The protocol and the index come first; the list is an extra."""
    alice, _, _ = world
    await keep(alice, "Chart")

    async def fail(*_args, **_kwargs):
        """Fail as a database might."""
        raise RuntimeError("Chart secret")

    monkeypatch.setattr(find, "latest_artifacts", fail)
    answer = await find.load_index(caller_for(alice), "")
    assert list(answer) == ["operating_protocol", "spaces"]
    assert "RuntimeError" in caplog.text
    assert "secret" not in caplog.text


async def test_a_folder_page_leaves_them_out(world):
    """Only the first answer of a conversation lists them."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "n/1.md", "Note")
    await keep(alice, "Chart")
    page = await find.load_index(caller_for(alice), "", space="team", folder="n/")
    assert "artifacts" not in page


# --- what changed ----------------------------------------------------------------


async def test_catch_up_names_who_changed_it(world, seed):
    """One event per version, with who and why, and nothing from the source."""
    alice, bob, _ = world
    kept = await keep(alice, "Chart", message="First", source="<p>zebrafish x</p>")
    await seed.execute(
        "UPDATE artifact_versions SET created_at = created_at - $1::interval",
        timedelta(days=1),
    )
    await correct(
        caller_for(bob),
        "x",
        "team",
        None,
        " x",
        " y",
        "Newer",
        artifact=kept["artifact"],
    )
    events = (await find.catch_up(caller_for(alice), ""))["events"]
    assert "zebrafish" not in json.dumps(events)
    assert all(event.pop("at") for event in events)
    common = {
        "kind": "artifact",
        "space": "team",
        "ref": kept["ref"],
        "title": "Chart",
    }
    assert events == [
        common | {"message": "Newer", "author": "Bob"},
        common | {"message": "First", "author": "Alice"},
    ]
    recent = await find.catch_up(
        caller_for(alice), "", since=(await _hour_ago(seed)).isoformat()
    )
    assert [event["message"] for event in recent["events"]] == ["Newer"]


async def test_many_changes_push_out_no_engram(world, monkeypatch):
    """Artifacts have places of their own in what changed."""
    alice, _, _ = world
    await save_as(caller_for(alice), "team", "a.md", "one")
    monkeypatch.setattr(activity, "_MAX_ARTIFACT_EVENTS", 2)
    kept = await keep(alice, "Chart")
    for old, new in (("x", "y"), ("y", "z"), ("z", "q")):
        await correct(
            caller_for(alice),
            "x",
            "team",
            None,
            f"<p>{old}",
            f"<p>{new}",
            new,
            artifact=kept["artifact"],
        )
    async with transaction_scope():
        events = await activity.whats_new(caller_for(alice).principal, limit=1)
    assert [event.get("message") for event in events] == ["q", "z", "x"]
    assert [event["kind"] for event in events] == ["artifact", "artifact", "engram"]


async def _hour_ago(seed):
    """Read the moment an hour ago from the database's clock.

    :param seed: the unrestricted connection
    :returns: the moment, with its time zone
    """
    return await seed.fetchval("SELECT now() - interval '1 hour'")
