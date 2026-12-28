"""Home: news from others, what is used most, the conversations and two numbers."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from conftest import _login, caller_for, save_as
from test_one_list import artifact, engram, file, names

from reef.home import group

NOON = datetime(2026, 12, 27, 12, tzinfo=UTC).replace(tzinfo=None)


@pytest.fixture
def log(seed):
    """Give a way to write rows in the use log.

    :param seed: a connection past the policies
    :returns: an async function that logs one or more uses
    """

    async def write(
        person,
        thing,
        session: str | None = "s1",
        *,
        via: str = "read",
        ago: str = "1 hour",
        client: str | None = "claude",
        times: int = 1,
        column: str = "engram_id",
    ) -> None:
        """Log uses of one thing.

        :param person: who used it
        :param thing: its id
        :param session: the conversation
        :param via: how
        :param ago: how long ago
        :param client: the assistant
        :param times: how many uses
        :param column: the column of its kind
        """
        for _ in range(times):
            await seed.execute(
                f"INSERT INTO engram_access (id, person_id, {column}, via, weight, "
                "session_id, client, accessed_at) VALUES ($1, $2, $3, $4, 1, $5, $6, "
                f"LOCALTIMESTAMP - interval '{ago}')",
                uuid4(),
                person.id,
                thing,
                via,
                session,
                client,
            )

    return write


@pytest.fixture
def forget(seed):
    """Give a way to empty the use log, which also notes what tests store.

    :param seed: a connection past the policies
    :returns: an async function
    """

    async def empty() -> None:
        """Empty the use log."""
        await seed.execute("DELETE FROM engram_access")

    return empty


async def shown(api, person, since: datetime | None = None) -> dict:
    """Ask for Home.

    :param api: the web client
    :param person: who is signed in
    :param since: from when something is news; yesterday if None
    :returns: the answer
    """
    _login(api, person)
    since = since or datetime.now(UTC) - timedelta(days=1)
    answer = await api.get("/api/home", params={"since": since.isoformat()})
    assert answer.status_code == 200, answer.text
    return answer.json()


def titles(things: list[dict]) -> list[str]:
    """Name some things.

    :param things: as the answer has them
    :returns: their names
    """
    return [thing.get("title") or thing["filename"] for thing in things]


# --- conversations --------------------------------------------------------------


def use(minute: int, label: str, subject: str = "x", client=None, changed=False):
    """Make one row as the query gives it.

    :param minute: minutes past noon
    :param label: of the chat or the connection
    :param subject: what was used
    :param client: the assistant
    :param changed: whether this use changed it
    :returns: the row
    """
    return {
        "session_id": label,
        "client": client,
        "subject_id": subject,
        "accessed_at": NOON + timedelta(minutes=minute),
        "changed": changed,
    }


def subjects(uses: list[dict]) -> list[list[str]]:
    """Group uses and keep what each conversation used.

    :param uses: the rows, the oldest first
    :returns: the sorted subjects, conversation by conversation
    """
    return [
        sorted(thing["subject_id"] for thing in thread["things"])
        for thread in group(uses)
    ]


def test_a_conversation_has_its_changes_first():
    """Then what was only read, and both with the latest first."""
    [thread] = group(
        [
            use(1, "chat-a", "read early"),
            use(2, "chat-a", "changed early", changed=True),
            use(30, "chat-a", "changed late", changed=True),
            use(40, "chat-a", "read late", "claude"),
            use(50, "chat-a", "changed early"),
        ]
    )
    assert [thing["subject_id"] for thing in thread["things"]] == [
        "changed late",
        "changed early",
        "read late",
        "read early",
    ]
    assert thread["client"] == "claude"
    assert thread["at"] == NOON + timedelta(minutes=50)


def test_a_chat_with_its_own_id_stays_apart_and_whole():
    """Also when it overlaps another in time, and after a pause of days."""
    assert subjects(
        [
            use(0, "chat-a", "a1", "codex"),
            use(1, "chat-b", "b1", "codex"),
            use(2, "connection", "c1", "codex"),
            use(3, "chat-a", "a2", "codex"),
            use(4, "chat-b", "b2", "codex"),
            use(5000, "chat-a", "a3", "codex"),
        ]
    ) == [["a1", "a2", "a3"], ["b1", "b2"], ["c1"]]


def test_a_connection_for_every_call_is_one_conversation():
    """Until there are 30 minutes between one use and the next."""
    calls = [(0, "1"), (29, "2"), (58, "3"), (88, "4"), (90, "5")]
    rows = [use(at, f"label {name}", name, "chatgpt") for at, name in calls]
    assert subjects(rows) == [["4", "5"], ["1", "2", "3"]]
    older = [row | {"client": None} for row in rows]
    assert subjects(older) == [["4", "5"], ["1", "2", "3"]]


def test_different_assistants_do_not_mix():
    """Two of them at the same time are two conversations."""
    assert subjects(
        [
            use(0, "p", "1", "claude"),
            use(1, "q", "2", "chatgpt"),
            use(2, "r", "3", "claude"),
            use(3, "s", "4"),
        ]
    ) == [["4"], ["1", "3"], ["2"]]


def test_one_connection_is_one_conversation():
    """However long the pause, and with everything that joined either end."""
    assert subjects(
        [
            use(0, "p", "1"),
            use(5, "q", "2"),
            use(300, "r", "3"),
            use(310, "p", "4"),
            use(900, "s", "5"),
        ]
    ) == [["5"], ["1", "2", "3", "4"]]
    assert group([]) == []


async def test_conversations_tell_what_was_changed_and_read(
    api, world, seed, log, forget
):
    """With the link of each kind; use on the website and old use stay out."""
    alice, _, _ = world
    tram = await engram(alice, "tram.md", title="Trams")
    old = await engram(alice, "old.md", title="Old")
    times = await file(alice, "times.txt")
    chart = UUID(await artifact(alice, "Chart"))
    await forget()
    await seed.execute(
        "UPDATE engrams SET created_at = LOCALTIMESTAMP - interval '90 days'"
    )
    await seed.execute(
        "UPDATE artifacts SET created_at = LOCALTIMESTAMP - interval '1 hour'"
    )
    await log(alice, chart, via="write", column="artifact_id")
    await log(alice, tram.id, via="correct", ago="2 hours")
    await log(alice, times.id, column="attachment_id", times=3)
    await log(alice, old.id, "s2", ago="15 days")
    await log(alice, old.id, None, via="web", client=None)
    await log(alice, old.id, "s3", ago="3 days", client=None)
    first, second = (await shown(api, alice))["threads"]
    assert first["client"] == "claude"
    assert first["items"] == [
        {
            "kind": "artifact",
            "space": "team",
            "id": str(chart),
            "title": "Chart",
            "artifact_kind": "html",
            "change": "new",
        },
        {
            "kind": "engram",
            "space": "team",
            "path": "tram.md",
            "title": "Trams",
            "change": "changed",
        },
        {
            "kind": "file",
            "space": "team",
            "key": times.object_key,
            "filename": "times.txt",
            "mime": "text/plain",
            "change": None,
        },
    ]
    assert second["client"] is None
    assert titles(second["items"]) == ["Old"]


async def test_a_changed_artifact_has_the_version_of_then(
    api, world, seed, log, forget
):
    """Not the version it has by now."""
    alice, _, _ = world
    chart = UUID(await artifact(alice, "Chart"))
    await forget()
    await seed.execute("UPDATE artifacts SET created_at = '2026-01-01'")
    await seed.execute("UPDATE artifact_versions SET created_at = '2026-01-01'")
    for number, ago in ((2, "5 hours"), (3, "1 hour")):
        await seed.execute(
            "INSERT INTO artifact_versions (id, artifact_id, number, title, "
            "description, source, message, created_at) VALUES ($1, $2, $3, 'Chart', "
            f"'-', 'x', 'm', LOCALTIMESTAMP - interval '{ago}')",
            uuid4(),
            chart,
            number,
        )
    await log(alice, chart, "a", via="write", ago="5 hours", column="artifact_id")
    await log(alice, chart, "b", via="write", ago="1 hour", column="artifact_id")
    threads = (await shown(api, alice))["threads"]
    assert [thread["items"][0]["change"] for thread in threads] == [
        "version 3",
        "version 2",
    ]


async def test_a_version_made_just_after_belongs_to_another(
    api, world, seed, log, forget
):
    """Two chats can save versions of one artifact in the same minute."""
    alice, _, _ = world
    chart = UUID(await artifact(alice, "Chart"))
    await forget()
    await seed.execute("UPDATE artifacts SET created_at = '2026-01-01'")
    await seed.execute(
        "UPDATE artifact_versions "
        "SET created_at = LOCALTIMESTAMP - interval '3600 seconds'"
    )
    await seed.execute(
        "INSERT INTO artifact_versions (id, artifact_id, number, title, "
        "description, source, message, created_at) VALUES ($1, $2, 2, 'Chart', "
        "'-', 'x', 'm', LOCALTIMESTAMP - interval '3560 seconds')",
        uuid4(),
        chart,
    )
    await log(alice, chart, "a", via="write", ago="3600 seconds", column="artifact_id")
    [thread] = (await shown(api, alice))["threads"]
    assert thread["items"][0]["change"] == "version 1"


async def test_use_on_the_website_is_not_a_conversation(api, world, log, forget):
    """Even when it has a session."""
    alice, _, _ = world
    made = await engram(alice, "a.md", title="A")
    await forget()
    await log(alice, made.id, "browser", via="web", client=None)
    assert (await shown(api, alice))["threads"] == []


async def test_reefs_own_engrams_are_not_a_conversation(api, world, log, forget):
    """An assistant reads the persona in every one of them."""
    alice, _, _ = world
    persona = await save_as(
        caller_for(alice), "personal", "meta/x.md", "x", allow_protected=True
    )
    await forget()
    await log(alice, persona.id, times=4)
    found = await shown(api, alice)
    assert found["threads"] == found["often"] == []
    assert found["counts"] == {"total": 0, "new": 0, "unused": 0}


# --- used most ------------------------------------------------------------------


async def test_the_most_used_things_have_plain_counts(api, world, log, forget):
    """Five at most, of 30 days, and only what somebody came back to."""
    alice, _, _ = world
    for number in range(1, 8):
        made = await engram(alice, f"{number}.md", title=f"Used {number}")
        if number == 1:
            await forget()
            once = made
        for hours in range(1, number):
            await log(alice, made.id, via="web", session=None, ago=f"{hours} hours")
    for days in range(31, 40):
        await log(alice, once.id, ago=f"{days} days")
    often = (await shown(api, alice))["often"]
    # Storing the others also counts as a use of each.
    assert [(thing["title"], thing["uses"]) for thing in often] == [
        (f"Used {number}", number) for number in (7, 6, 5, 4, 3)
    ]


async def test_reading_something_in_pieces_is_one_time(api, world, log, forget):
    """An assistant opens a long file page by page; the person came back once."""
    alice, _, _ = world
    long = await engram(alice, "long.md", title="Long")
    again = await engram(alice, "again.md", title="Again")
    await forget()
    for minute in range(60, 110, 10):
        await log(alice, long.id, ago=f"{minute} minutes")
        await log(alice, again.id, ago=f"{minute} minutes")
    await log(alice, again.id, ago="2 days")
    often = (await shown(api, alice))["often"]
    assert [(thing["title"], thing["uses"]) for thing in often] == [("Again", 2)]


# --- news -----------------------------------------------------------------------


async def test_news_is_what_other_people_changed(api, world):
    """One's own changes are not news, and neither is what came before."""
    alice, bob, _ = world
    await engram(alice, "own.md", title="Own")
    for number in range(1, 5):
        await engram(bob, f"{number}.md", title=f"Note {number}")
    await artifact(bob, "Chart")
    await engram(bob, "private.md", space="personal", title="Private")
    news = (await shown(api, alice))["news"]
    [change] = news["changes"]
    assert (change["author"], change["space"]) == ("Bob", "team")
    assert titles(change["things"]) == ["Chart", "Note 4"]
    assert change["more"] == 3
    assert (news["more"], news["dreams"], news["week"]) == (0, None, False)
    later = await shown(api, alice, datetime.now(UTC) + timedelta(days=7))
    assert later["news"] == {"changes": [], "more": 0, "dreams": None, "week": True}


async def test_without_news_since_yesterday_the_week_is_told(api, world, seed):
    """A change of today hides the older ones; nothing older than a week counts."""
    alice, bob, _ = world
    await engram(bob, "older.md", title="Older")
    await seed.execute(
        "UPDATE revisions SET created_at = created_at - interval '5 days'"
    )
    await engram(alice, "own.md", title="Own")
    news = (await shown(api, alice))["news"]
    assert news["week"] is True
    assert titles(news["changes"][0]["things"]) == ["Older"]
    await engram(bob, "new.md", title="New")
    news = (await shown(api, alice))["news"]
    assert news["week"] is False
    assert titles(news["changes"][0]["things"]) == ["New"]
    await seed.execute(
        "UPDATE revisions SET created_at = created_at - interval '8 days'"
    )
    assert (await shown(api, alice))["news"]["changes"] == []


async def test_two_people_with_one_name_are_two(api, graph, world):
    """Who changed something is a matter of the account, not of the name."""
    alice, bob, _ = world
    other = await graph.person("alice2@x.com", "Alice")
    await graph.personal_space(other)
    await graph.shared_space("club", alice, other)
    await engram(other, "a.md", space="club", title="From the other")
    [change] = (await shown(api, alice))["news"]["changes"]
    assert change["author"] == "Alice"
    assert (await shown(api, bob))["news"]["changes"] == []


@pytest.mark.parametrize("channel", ["dream", "system"])
async def test_what_no_person_did_is_not_a_persons_news(api, world, seed, channel):
    """A dream writes in somebody's name."""
    alice, bob, _ = world
    await engram(bob, "a.md")
    await seed.execute("UPDATE revisions SET channel = $1", channel)
    assert (await shown(api, alice))["news"]["changes"] == []


async def test_dreams_are_told_by_what_they_did(api, world, seed):
    """Without what was undone, and only in one's own spaces."""
    alice, bob, team = world
    dream = uuid4()
    await seed.execute(
        "INSERT INTO dreams (id, person_id, status) VALUES ($1, $2, 'applied')",
        dream,
        bob.id,
    )
    personal = await seed.fetchval(
        "SELECT space_id FROM memberships WHERE person_id = $1 AND space_id <> $2",
        bob.id,
        team.id,
    )
    actions = (
        ("rewrite", team.id, None),
        ("link", team.id, None),
        ("link", team.id, None),
        ("create", team.id, datetime.now().astimezone().replace(tzinfo=None)),
        ("create", personal, None),
    )
    for position, (kind, space, undone) in enumerate(actions):
        await seed.execute(
            "INSERT INTO dream_actions (id, dream_id, position, kind, space_id, "
            "source_ids, undone_at) VALUES ($1, $2, $6, $3, $4, '{}', $5)",
            uuid4(),
            dream,
            kind,
            space,
            undone,
            position,
        )
    assert (await shown(api, alice))["news"]["dreams"] == {
        "count": 1,
        "changes": {"rewrite": 1, "link": 2},
    }


# --- numbers --------------------------------------------------------------------


async def test_the_numbers_open_the_lists_they_count(api, world, seed, log, forget):
    """One's own use decides what is unused; what is young is not."""
    alice, bob, _ = world
    unused = await engram(alice, "unused.md", title="Unused")
    used = await engram(alice, "used.md", title="Used")
    await engram(alice, "young.md", title="Young")
    await file(alice, "times.txt")
    await forget()
    await seed.execute(
        "UPDATE engrams SET created_at = LOCALTIMESTAMP - interval '31 days' "
        "WHERE path <> 'young.md'"
    )
    await seed.execute(
        "UPDATE attachments SET created_at = LOCALTIMESTAMP - interval '90 days'"
    )
    await log(alice, used.id, None, via="web", ago="29 days")
    await log(alice, unused.id, ago="31 days")
    await log(bob, unused.id)
    found = await shown(api, alice)
    assert found["counts"] == {"total": 4, "new": 1, "unused": 1}
    assert await names(api, only="new") == ["Young"]
    assert await names(api, only="unused") == ["Unused"]
    assert await names(api, only="unused", q="nothing") == []
    assert (await api.get("/api/items", params={"only": "x"})).status_code == 400


# --- the request ----------------------------------------------------------------


async def test_home_is_private(api, world, log):
    """Another member of the space sees nothing of somebody's use."""
    alice, bob, _ = world
    tram = await engram(alice, "tram.md")
    await log(alice, tram.id, times=3)
    found = await shown(api, bob)
    assert found["threads"] == found["often"] == []


async def test_what_is_out_of_reach_is_gone(api, world, seed, log):
    """Also when the person used it a lot."""
    alice, bob, team = world
    tram = await engram(alice, "tram.md")
    for ago in ("1 hour", "2 hours"):
        await log(bob, tram.id, ago=ago)
    assert (await shown(api, bob))["often"]
    await seed.execute(
        "DELETE FROM memberships WHERE person_id = $1 AND space_id = $2",
        bob.id,
        team.id,
    )
    found = await shown(api, bob)
    assert found["threads"] == found["often"] == found["news"]["changes"] == []
    assert found["counts"]["total"] == 0


@pytest.mark.parametrize(
    "since", ["", "yesterday", "2026-12-26T00:00:00", "0001-01-01T00:00:00+14:00"]
)
async def test_a_bad_time_is_refused(api, world, since):
    """With a message, not an error of the server."""
    _login(api, world[0])
    assert (await api.get("/api/home", params={"since": since})).status_code == 400


async def test_it_needs_a_sign_in(api, world):
    """Like everything else about a person."""
    assert (await api.get("/api/home")).status_code == 401
