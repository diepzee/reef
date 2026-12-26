"""Finding engrams, files and artifacts by their tags.

A tag counts as a word of the title, and ``#tag`` keeps only what has exactly
that tag. See :mod:`reef.tags`.
"""

from uuid import UUID, uuid4

import pytest
from conftest import caller_for

from reef.access import Principal, arm
from reef.artifacts import get_version, save_artifact, search_artifacts
from reef.config import get_settings
from reef.engrams import save_engram
from reef.items import list_items
from reef.methods import find
from reef.models import (
    ArtifactSource,
    Attachment,
    AttachmentStatus,
    Engram,
    FilePage,
    Item,
)
from reef.search import search_engrams


async def tag(person: Principal, thing: UUID, *tags: str) -> None:
    """Give a file or an artifact its tags.

    :param person: who does it
    :param thing: the id of the file or artifact
    :param tags: the tags
    """
    await arm(person)
    await Item.update({Item.tags: list(tags)}).where(Item.id == thing)


async def engram(person: Principal, path: str, body: str, *tags: str) -> None:
    """Save an engram in the shared space.

    :param person: who saves it
    :param path: its path
    :param body: its body
    :param tags: its tags
    """
    await save_engram(
        person, "household", path, body, title=path, tags=list(tags), message="x"
    )


async def file(person: Principal, space, name: str, *tags: str) -> UUID:
    """Store a file's row, ready to be found.

    :param person: who stores it
    :param space: the space
    :param name: its filename, also its description
    :param tags: its tags
    :returns: its id
    """
    await arm(person)
    row = Attachment(
        id=uuid4(),
        space_id=space.id,
        object_key=f"k/{name}",
        filename=name,
        mime="application/pdf",
        byte_size=1,
        description=name,
        status=AttachmentStatus.READY.value,
    )
    await row.save()
    await tag(person, row.id, *tags)
    return row.id


async def artifact(person: Principal, title: str, *tags: str) -> UUID:
    """Keep an artifact in the shared space.

    :param person: who keeps it
    :param title: its title, also its description
    :param tags: its tags
    :returns: its id
    """
    saved = await save_artifact(
        person,
        "household",
        title=title,
        kind="markdown",
        source="text",
        description=title,
        message="x",
        channel="assistant",
    )
    await tag(person, saved.id, *tags)
    return saved.id


def names(hits: list[dict]) -> list[str]:
    """Name what a search found, in order.

    :param hits: the results
    :returns: the path of each engram and the filename of each file
    """
    return [hit.get("path") or hit["filename"] for hit in hits]


@pytest.fixture
def me(household) -> Principal:
    """Give the person who searches."""
    return caller_for(household["wouter"]).principal


async def test_a_word_finds_an_engram_and_a_file_by_their_tag(tx, household, me):
    """The word stands nowhere but in the tag, and a stem of it will do."""
    await engram(me, "a.md", "Papers for the car.", "insurances")
    await engram(me, "b.md", "Papers for the bike.")
    await file(me, household["shared"], "scan.pdf", "insurances")
    await file(me, household["shared"], "other.pdf")
    assert sorted(names(await search_engrams(me, "insurance"))) == ["a.md", "scan.pdf"]


async def test_a_tag_weighs_as_much_as_a_word_of_the_title(tx, me):
    """Above the same word in a body."""
    await engram(me, "body.md", "Papers about insurance.")
    await engram(me, "tag.md", "Papers about nothing.", "insurance")
    assert names(await search_engrams(me, "insurance")) == ["tag.md", "body.md"]


async def test_a_word_in_the_tag_and_one_in_the_text_make_every_word(tx, me):
    """An engram that holds both, one in each, goes first."""
    await engram(me, "both.md", "The boiler was serviced.", "insurance")
    await engram(me, "one.md", "insurance insurance insurance")
    assert names(await search_engrams(me, "boiler insurance"))[0] == "both.md"


async def test_an_excluded_word_rules_out_what_has_it_as_a_tag(tx, me):
    """As it does for a word of the title."""
    await engram(me, "old.md", "The car.", "expired")
    await engram(me, "new.md", "The car.", "current")
    assert names(await search_engrams(me, "car -expired")) == ["new.md"]


async def test_the_tag_reef_gives_logs_is_no_word(tx, me):
    """Otherwise every log would match the word."""
    await engram(me, "training.md", "Ran far.", "log")
    await engram(me, "wood.md", "A log for the fire.")
    assert names(await search_engrams(me, "log")) == ["wood.md"]
    assert names(await search_engrams(me, "#log")) == ["training.md"]


@pytest.mark.parametrize("typed", ["#insurance", "#Insurance", "#insurance?"])
async def test_a_hash_keeps_only_what_has_exactly_that_tag(tx, household, me, typed):
    """Not the word elsewhere and not a longer tag; capitals do not matter."""
    await engram(me, "tag.md", "Papers.", "Insurance", "car")
    await engram(me, "longer.md", "Papers.", "insurance-old")
    await engram(me, "body.md", "Papers about insurance.")
    await file(me, household["shared"], "tag.pdf", "insurance")
    await file(me, household["shared"], "insurance.pdf")
    assert sorted(names(await search_engrams(me, typed))) == ["tag.md", "tag.pdf"]


async def test_a_hash_and_words_must_both_hold(tx, me):
    """The words choose among what has the tag, and two tags must both be there."""
    await engram(me, "car.md", "The car.", "insurance", "current")
    await engram(me, "house.md", "The house.", "insurance")
    await engram(me, "loose.md", "The car.")
    assert names(await search_engrams(me, "#insurance car")) == ["car.md"]
    assert names(await search_engrams(me, "#insurance #current")) == ["car.md"]
    assert await search_engrams(me, "#insurance bicycle") == []


@pytest.mark.parametrize(
    "typed",
    [
        "#insurance and #current",
        "#insurance & #current",
        "#insurance en #current",
        "What do we have on #insurance, #current?",
        "#insurance #current what about the car",
    ],
)
async def test_filler_beside_a_hash_asks_for_nothing(tx, household, me, typed):
    """A common word of either language, or a sign, is in no engram to find."""
    tags = ("insurance", "current")
    await engram(me, "car.md", "Car.", *tags)
    await engram(me, "house.md", "The house and what we have on it.", "insurance")
    await file(me, household["shared"], "car papers.pdf", *tags)
    kept = await artifact(me, "Car", *tags)
    assert set(names(await search_engrams(me, typed))) == {"car.md", "car papers.pdf"}
    listed = await list_items(me, query=typed)
    assert listed["kind_counts"] == {"engram": 1, "file": 1, "artifact": 1}
    hits = await search_artifacts(me, [typed], None, [])
    assert [hit["artifact"] for hit in hits] == [str(kept)]


async def test_a_quoted_phrase_beside_a_hash_stays_whole(tx, me):
    """Also the common words in it."""
    await engram(me, "art.md", "This is state of the art.", "work")
    await engram(me, "other.md", "The state buys art.", "work")
    found = await search_engrams(me, '#work "state of the art"')
    assert names(found) == ["art.md"]


async def test_a_hash_inside_a_quoted_phrase_is_part_of_the_phrase(tx, me):
    """The phrase says exactly what must be there."""
    await engram(me, "a.md", "See policy #current terms.")
    await engram(me, "b.md", "The policy terms.", "current")
    assert names(await search_engrams(me, '"policy #current terms"')) == ["a.md"]


async def test_a_dutch_tag_is_found_by_its_stem(tx, me):
    """Both languages read a tag, as they read a title."""
    await engram(me, "a.md", "Papieren.", "verzekeringen")
    assert names(await search_engrams(me, "verzekering")) == ["a.md"]


@pytest.mark.parametrize("typed", ["insurance", "#insurance", "#insurance page"])
async def test_tags_work_with_the_text_of_files_on(
    tx, household, me, monkeypatch, typed
):
    """Production reads the text of files, through statements of its own."""
    monkeypatch.setattr(get_settings().reading, "enabled", True)
    await engram(me, "a.md", "A page.", "insurance")
    await engram(me, "b.md", "A page.")
    tagged = await file(me, household["shared"], "scan.pdf", "insurance")
    other = await file(me, household["shared"], "other.pdf")
    for thing in (tagged, other):
        await FilePage(
            attachment_id=thing, number=1, text="A page.", reader="pdf-text"
        ).save()
    assert sorted(names(await search_engrams(me, typed))) == ["a.md", "scan.pdf"]
    assert names(await search_engrams(me, typed, "personal")) == []


async def test_a_tag_of_two_words_is_typed_in_quotes(tx, me):
    """Old tags may hold a space."""
    await engram(me, "a.md", "Papers.", "home insurance")
    await engram(me, "b.md", "Papers.", "home")
    assert names(await search_engrams(me, '#"home insurance"')) == ["a.md"]


async def test_a_hash_that_is_no_tag_stays_a_word(tx, me):
    """``#345`` is more often a number somebody wrote than a tag."""
    await engram(me, "pr.md", "We merged 345 today.")
    assert names(await search_engrams(me, "#345")) == ["pr.md"]


async def test_a_tag_only_others_use_is_not_one_here(tx, household, me):
    """What the search does with ``#secret`` must not say that somebody has it."""
    partner = caller_for(household["partner"]).principal
    await save_engram(partner, "personal", "p.md", "x", tags=["secret"], message="x")
    await engram(me, "mine.md", "No secret here.")
    assert names(await search_engrams(me, "#secret")) == ["mine.md"]


async def test_a_hash_stays_inside_the_space_asked_for(tx, me):
    """The limit to one space holds with a tag too."""
    await engram(me, "shared.md", "Papers.", "insurance")
    await save_engram(
        me, "personal", "own.md", "Papers.", tags=["insurance"], message="x"
    )
    assert names(await search_engrams(me, "#insurance", "personal")) == ["own.md"]


async def test_the_website_finds_tags_the_same_way(tx, household, me):
    """By the word, by the exact tag, and with both."""
    space = household["shared"]
    await file(me, space, "scan.pdf", "insurance")
    await file(me, space, "insurance.pdf")

    async def found(query: str) -> dict:
        """Search the files.

        :param query: what is typed
        :returns: filename to where it matched
        """
        listed = await list_items(me, query=query, kind="file")
        return {row["file"]["filename"]: row["match"] for row in listed["items"]}

    assert await found("insurance") == {"scan.pdf": "tag", "insurance.pdf": "name"}
    assert await found("#insurance") == {"scan.pdf": None}
    assert await found("#insurance scan") == {"scan.pdf": "name"}
    assert await found("#insurance bicycle") == {}


async def test_artifacts_are_found_by_word_and_by_exact_tag(tx, me):
    """A tag question also leaves out artifacts that only sit beside a match."""
    tagged = await artifact(me, "Chart", "insurance")
    worded = await artifact(me, "Insurance table")

    async def found(question: str) -> set[str]:
        """Search the artifacts.

        :param question: the question
        :returns: the ids found
        """
        return {
            hit["artifact"] for hit in await search_artifacts(me, [question], None, [])
        }

    assert await found("insurance") == {str(tagged), str(worded)}
    assert await found("#insurance") == {str(tagged)}
    assert await found("#insurance chart") == {str(tagged)}
    assert await found("#insurance bicycle") == set()


async def test_recall_answers_a_tag_with_all_three_kinds(household, me):
    """The way an assistant asks."""
    from reef.db import transaction_scope

    async with transaction_scope():
        await engram(me, "a.md", "Papers.", "insurance")
        await engram(me, "b.md", "insurance")
        await file(me, household["shared"], "scan.pdf", "insurance")
        await artifact(me, "Chart", "insurance")
    found = await find.recall(caller_for(household["wouter"]), "asked", "#insurance")
    assert sorted(hit["kind"] for hit in found) == [
        "artifact",
        "engram",
        "file",
    ]


async def test_only_the_question_with_a_hash_is_held_to_the_tag(tx, me):
    """The artifact made from an engram still comes with the other question."""
    await engram(me, "car.md", "The car.")
    made = await artifact(me, "Chart")
    source = await get_version(made, 1)
    row = await Engram.select(Engram.id).where(Engram.path == "car.md").first()
    await ArtifactSource(
        artifact_version_id=source.id, engram_id=row["id"], engram_version=1
    ).save()
    tagged = await artifact(me, "Table", "insurance")
    beside = [{"space": "household", "path": "car.md", "question_indexes": [0, 1]}]
    hits = await search_artifacts(me, ["#insurance", "car"], None, beside)
    assert {hit["artifact"]: hit["question_indexes"] for hit in hits} == {
        str(tagged): [0],
        str(made): [1],
    }
