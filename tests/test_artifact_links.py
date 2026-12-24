"""Links to artifacts in the text of engrams: ``[title](artifact/<id>)``."""

from uuid import uuid4

import pytest
from conftest import _login, caller_for, save_as

from reef.config import get_settings
from reef.methods import find
from reef.methods.artifacts import keep_artifact
from reef.methods.connector import fetch, search
from reef.methods.find import open as open_refs
from reef.methods.maintain import forget
from reef.methods.share import share


@pytest.fixture(autouse=True)
def secret(monkeypatch) -> None:
    """Give confirmation tokens a signing secret long enough to use.

    :param monkeypatch: pytest's monkeypatch fixture
    """
    monkeypatch.setattr(get_settings().web, "session_secret", "m" * 64)


async def keep(person, space: str = "team", title: str = "Budget chart") -> str:
    """Keep an artifact as an assistant would.

    :param person: whose assistant
    :param space: the person's name for the space
    :param title: its title
    :returns: the artifact's id
    """
    kept = await keep_artifact(
        caller_for(person), "keep it", space, title, "html", "<p>rent</p>", "Spending"
    )
    return kept["artifact"]


async def read(person, ref: str, **more) -> dict:
    """Open one reference.

    :param person: the reader
    :param ref: the reference
    :param more: further arguments of ``open``
    :returns: what was read
    """
    [found] = await open_refs(caller_for(person), "look", [ref], **more)
    return found


async def test_an_engram_names_the_artifacts_it_links_to(world):
    """With a reference to open, each once, in the order of the text."""
    alice, bob, _ = world
    first, second = await keep(alice, title="First"), await keep(alice, title="Second")
    await save_as(
        caller_for(alice),
        "team",
        "money.md",
        f"See [two](artifact/{second}) and [one][1], [again](artifact/{second}).\n\n"
        f"[1]: artifact/{first.upper()}",
    )
    found = await read(bob, "team/money.md")
    assert found["artifact_links"] == [
        {"title": "Second", "ref": f"team/artifact/{second}"},
        {"title": "First", "ref": f"team/artifact/{first}"},
    ]
    assert (await read(bob, found["artifact_links"][0]["ref"]))["title"] == "Second"


async def test_a_link_to_nothing_says_so(world):
    """Deleted, or in another space: the reader cannot tell which."""
    alice, *_ = world
    gone, private = str(uuid4()), await keep(alice, "personal", "Secret plan")
    await save_as(
        caller_for(alice),
        "team",
        "money.md",
        f"[a](artifact/{gone}) [b](artifact/{private})",
    )
    assert (await read(alice, "team/money.md"))["artifact_links"] == [
        {"ref": f"team/artifact/{gone}", "missing": True},
        {"ref": f"team/artifact/{private}", "missing": True},
    ]


@pytest.mark.parametrize(
    "text",
    [
        "No link here.",
        "[a](artifact/not-an-id)",
        "[a](https://example.com/artifact/{id})",
        "[a](artifact/{id}?x) [b](artifact/{id}/..) [c](artifact/{id}#d)",
    ],
)
async def test_other_text_is_not_a_link(world, text):
    """The answer then has no extra field."""
    alice, *_ = world
    artifact = await keep(alice)
    await save_as(caller_for(alice), "team", "a.md", text.replace("{id}", artifact))
    assert "artifact_links" not in await read(alice, "team/a.md")
    assert "linked_from" not in await read(alice, f"team/artifact/{artifact}")


async def test_only_a_whole_current_engram_lists_its_links(world, monkeypatch):
    """Not one from the past, and not one whose text is withheld."""
    alice, *_ = world
    body = f"[chart](artifact/{await keep(alice)})"
    await save_as(caller_for(alice), "team", "a.md", body)
    assert "artifact_links" in await read(alice, "team/a.md")
    then = await read(alice, "team/a.md", as_of="2999-01-01T00:00:00")
    assert then["body"] == body and "artifact_links" not in then

    async def out_of_date(engrams, aliases) -> dict:
        """Mark every engram as an overview that is out of date."""
        return {engram.id: {"out_of_date": True} for engram in engrams}

    monkeypatch.setattr(find, "markings", out_of_date)
    withheld = await read(alice, "team/a.md")
    assert withheld["body"] != body and "artifact_links" not in withheld


async def test_an_artifact_names_the_engrams_that_link_to_it(world):
    """Those in its own space; the past has no links."""
    alice, bob, _ = world
    artifact = await keep(alice)
    link = f"[chart](artifact/{artifact})"
    await save_as(caller_for(alice), "team", "b.md", link, title="B")
    await save_as(caller_for(alice), "team", "a.md", f"See {link}", title="A")
    await save_as(caller_for(alice), "team", "c.md", "Nothing")
    await save_as(caller_for(alice), "personal", "mine.md", link)
    # Alice can also read her private engram; it still is not in this space.
    for reader in (alice, bob):
        found = await read(reader, f"team/artifact/{artifact}")
        assert found["linked_from"] == [
            {"space": "team", "path": "a.md", "title": "A"},
            {"space": "team", "path": "b.md", "title": "B"},
        ]
    then = await read(bob, f"team/artifact/{artifact}", as_of="2999-01-01T00:00:00")
    assert "linked_from" not in then


async def test_forget_says_what_links_to_it(world):
    """Before the yes, so the person knows which notes lose their chart."""
    alice, *_ = world
    artifact = await keep(alice)

    async def effect() -> str:
        """Stage the deletion and return what the person is told."""
        staged = await forget(caller_for(alice), "gone", "team", artifact=artifact)
        return staged["effect"]

    assert "link" not in await effect()
    link = f"[chart](artifact/{artifact})"
    await save_as(caller_for(alice), "team", "a.md", link)
    assert "1 engram links to this artifact: a.md." in await effect()
    await save_as(caller_for(alice), "team", "b.md", link)
    assert "2 engrams link to this artifact: a.md, b.md." in await effect()
    for name in "cdefg":
        await save_as(caller_for(alice), "team", f"{name}.md", link)
    assert (await effect()).endswith("a.md, b.md, c.md, d.md, e.md and 2 more.")


async def test_share_warns_that_artifacts_stay_behind(world):
    """For what is shared, not for the rest of the engram."""
    alice, *_ = world
    artifact = await keep(alice, "personal")
    body = f"# Money\n\nPlain words.\n\n[chart](artifact/{artifact})"
    await save_as(caller_for(alice), "personal", "money.md", body)
    whole = await share(caller_for(alice), "share", "money.md", "team")
    assert "artifacts it links to stay in the personal space" in whole["effect"]
    part = await share(
        caller_for(alice),
        "share",
        "money.md",
        "team",
        section="Plain words.",
        to_path="words.md",
    )
    assert "artifact" not in part["effect"]
    # A link that already leads nowhere loses nothing, and one to an artifact
    # in the shared space starts to work there.
    for name, other in (("gone", str(uuid4())), ("there", await keep(alice))):
        await save_as(
            caller_for(alice), "personal", f"{name}.md", f"[a](artifact/{other})"
        )
        staged = await share(caller_for(alice), "share", f"{name}.md", "team")
        assert "artifact" not in staged["effect"]


async def test_search_and_fetch_point_at_the_page_of_the_artifact(world):
    """The address a person can open, not only its space."""
    alice, bob, _ = world
    artifact = await keep(alice)
    page = f"/app/s/team/artifact/{artifact}"
    found = await search(caller_for(bob), "", "budget chart")
    [hit] = [hit for hit in found["results"] if hit["id"].startswith("artifact:")]
    assert hit["url"].endswith(page)
    assert (await fetch(caller_for(bob), "", hit["id"]))["url"].endswith(page)


async def test_the_website_reads_an_artifact(api, world, graph):
    """A member gets it; a stranger, a wrong id and no session do not."""
    alice, bob, _ = world
    carol = await graph.person("carol@x.com", "Carol")
    artifact = await keep(alice)
    link = f"[chart](artifact/{artifact})"
    await save_as(caller_for(alice), "team", "a.md", link, title="A")
    address = f"/api/artifacts/team/{artifact}"
    assert (await api.get(address)).status_code == 401
    _login(api, bob)
    response = await api.get(address)
    assert response.status_code == 200
    found = response.json()
    assert (found["title"], found["source"]) == ("Budget chart", "<p>rent</p>")
    assert (found["artifact_kind"], found["version"]) == ("html", 1)
    assert found["linked_from"] == [{"space": "team", "path": "a.md", "title": "A"}]
    for wrong in (f"/api/artifacts/team/{uuid4()}", "/api/artifacts/team/nonsense"):
        assert (await api.get(wrong)).status_code == 404
    _login(api, carol)
    assert (await api.get(address)).status_code == 404
