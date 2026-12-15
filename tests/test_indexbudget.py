"""Budgeted indexes, folder expansion, ranking and private/shared boundaries."""

import json
from dataclasses import asdict
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from conftest import caller_for, save_as

from reef.access import arm
from reef.config import get_settings
from reef.context import build_index
from reef.db import transaction_scope
from reef.indexbudget import budget_index, rank_main_engrams
from reef.methods import MethodError, find
from reef.models import EngramAccess, Link
from reef.protocol import build_instructions


def index_only(answer: dict) -> dict:
    """Remove the protocol, which has its own size independent of the index.

    :param answer: load_index result
    :returns: the budgeted part
    """
    return {key: value for key, value in answer.items() if key != "operating_protocol"}


@pytest.fixture
async def large_memory(household, seed):
    """Seed 600 made-up engrams in nested folders across two readable spaces.

    :param household: the people and spaces
    :param seed: fixture connection
    :returns: caller owning both seeded spaces
    """
    rows = []
    for space in (household["w_personal"], household["shared"]):
        for n in range(300):
            path = f"projects/{n // 100}/entry-{n:03d}.md"
            description = "A made-up entry about one subject. " * 6
            rows.append((uuid4(), space.id, path, f"Entry {n:03d}", description))
    await seed.executemany(
        "INSERT INTO engrams (id, space_id, path, title, body, description, "
        "version, indexed_version, linked_version, size, reference_targets, "
        "updated_at) VALUES ($1, $2, $3, $4, $5, $5, 1, 1, 1, 204, '{}', "
        "'2026-11-01')",
        rows,
    )
    return caller_for(household["wouter"])


@pytest.mark.parametrize("with_files", [False, True])
@pytest.mark.parametrize("scope", [None, "personal"])
async def test_small_index_keeps_its_shape_and_current_protocol(
    household, monkeypatch, seed, with_files, scope
):
    """Keep the old index shape with the corrected protocol, even at the boundary."""
    me = caller_for(household["wouter"])
    await save_as(me, "personal", "notes/a.md", "An opening.", title="A", tags=["one"])
    await save_as(me, "household", "b.md", "Shared opening.", title="B")
    if with_files:
        await seed.execute(
            "INSERT INTO attachments (id, space_id, engram_id, object_key, mime, "
            "byte_size, description, status) SELECT $1, space_id, id, 'fixture.pdf', "
            "'application/pdf', 4, 'Made-up file', 'ready' FROM engrams "
            "WHERE space_id = $2 AND path = 'notes/a.md'",
            uuid4(),
            household["w_personal"].id,
        )
    async with transaction_scope():
        protocol = await build_instructions(me.principal)
    expected = {
        "operating_protocol": protocol,
        "spaces": [
            {
                "alias": "personal",
                "role": "owner",
                "owner": "Wouter",
                "members": ["Wouter"],
                "files": 0,
                "engrams": ["notes/a.md | A | An opening. #one"],
            },
            {
                "alias": "household",
                "role": "owner",
                "owner": "Wouter",
                "members": ["Partner", "Wouter"],
                "files": 0,
                "engrams": ["b.md | B | Shared opening."],
            },
        ],
    }
    if with_files:
        expected["spaces"][0]["files"] = 1
        expected["spaces"][0]["engrams"][0] += " (1 files)"
    if scope:
        expected["spaces"] = [s for s in expected["spaces"] if s["alias"] == scope]
    assert "copy `next`" in protocol
    assert await find.load_index(me, "", space=scope) == expected
    # Exactly on the boundary is still the complete, unchanged answer.
    size = len(json.dumps(index_only(expected)))
    monkeypatch.setattr(get_settings().index, "budget_chars", size)
    assert await find.load_index(me, "", space=scope) == expected
    monkeypatch.setattr(get_settings().index, "budget_chars", size - 1)
    degraded = await find.load_index(me, "", space=scope)
    assert degraded["operating_protocol"] == protocol
    assert "omitted" in degraded["notice"]


async def test_600_engrams_and_every_expansion_fit(large_memory):
    """Every level fits, including a flat folder that is still too large."""
    me = large_memory
    await save_as(
        me, "personal", "meta/persona.md", "Speak plainly.", allow_protected=True
    )
    answer = await find.load_index(me, "")
    assert len(json.dumps(index_only(answer))) <= 16_000
    assert sum(len(s["engrams"]) for s in answer["spaces"]) == 11
    assert any(
        line.startswith("meta/persona.md |")
        for s in answer["spaces"]
        for line in s["engrams"]
    )
    for alias in ("personal", "household"):
        for folder in ("", "projects/", "projects/0/", "projects/1/", "projects/2/"):
            expanded = await find.load_index(me, "", space=alias, folder=folder)
            assert len(json.dumps(index_only(expanded))) <= 16_000
            assert [s["alias"] for s in expanded["spaces"]] == [alias]
            assert all(
                line.startswith(folder) for line in expanded["spaces"][0]["engrams"]
            )
            if folder.count("/") == 2:
                assert expanded["spaces"][0]["folders"] == []
                assert expanded["remaining"] > 0
                assert "next" in expanded
                assert "recall" in expanded["notice"]
                assert "operating_protocol" not in expanded
    # A missing folder and a sibling with the same prefix disclose nothing.
    for folder in ("absent", "project", "projects/00"):
        answer = await find.load_index(me, "", space="personal", folder=folder)
        assert answer["spaces"][0]["engrams"] == []


async def test_folder_lines_count_remaining_rows_and_rank_their_titles(large_memory):
    """Each immediate child summarizes only engrams not listed separately."""
    answer = await find.load_index(
        large_memory, "", space="personal", folder="projects"
    )
    space = answer["spaces"][0]
    assert space["folders"] == [
        "projects/0/ | 90 engrams | latest 2026-11-01 | Entry 010; Entry 011; Entry 012",
        "projects/1/ | 100 engrams | latest 2026-11-01 | Entry 100; Entry 101; Entry 102",
        "projects/2/ | 100 engrams | latest 2026-11-01 | Entry 200; Entry 201; Entry 202",
    ]


async def test_main_ranking_uses_distinct_links_then_90_day_use_then_update(
    household, seed
):
    """Duplicate relation kinds count once, and old use cannot beat recency."""
    me = caller_for(household["wouter"])
    rows = [
        await save_as(me, "personal", f"{name}.md", "Text.")
        for name in ("linked", "used", "new", "old", "source")
    ]
    await seed.execute("DELETE FROM engram_access")
    for n, row in enumerate(rows):
        await seed.execute(
            "UPDATE engrams SET updated_at = $1 WHERE id = $2",
            datetime(2026, 11, 1 + n, tzinfo=UTC).replace(tzinfo=None),
            row.id,
        )
    async with transaction_scope():
        await arm(me.principal)
        for kind in ("references", "about"):
            await Link(
                from_engram_id=rows[4].id,
                to_engram_id=rows[0].id,
                kind=kind,
                author_id=me.principal.person_id,
            ).save()
        for _ in range(3):
            await EngramAccess(
                person_id=me.principal.person_id, engram_id=rows[1].id
            ).save()
        await EngramAccess(
            person_id=me.principal.person_id,
            engram_id=rows[3].id,
            accessed_at=datetime(2000, 1, 1, tzinfo=UTC).replace(tzinfo=None),
            weight=3,
        ).save()
        index = asdict(await build_index(me.principal))
        ranked = await rank_main_engrams(me.principal, index["spaces"])
    assert [(row["path"], row["inbound"]) for _, row in ranked] == [
        ("linked.md", 1),
        ("used.md", 0),
        ("source.md", 0),
        ("old.md", 0),
        ("new.md", 0),
    ]


async def test_private_rows_and_other_members_use_cannot_change_the_view(
    large_memory, household, seed
):
    """Unreadable link sources, titles, counts and another member's uses stay private."""
    me = large_memory
    other = caller_for(household["partner"])
    before = await find.load_index(me, "", space="household")
    target = await seed.fetchval(
        "SELECT id FROM engrams WHERE space_id = $1 AND path = 'projects/2/entry-299.md'",
        household["shared"].id,
    )
    hidden = await save_as(
        other, "personal", "secret/hidden.md", "Hidden text.", title="PRIVATE TITLE"
    )
    async with transaction_scope():
        await arm(other.principal)
        await Link(
            from_engram_id=hidden.id,
            to_engram_id=target,
            author_id=other.principal.person_id,
        ).save()
        for _ in range(12):
            await EngramAccess(
                person_id=other.principal.person_id, engram_id=target
            ).save()
    after = await find.load_index(me, "", space="household")
    assert after == before
    whole = await find.load_index(me, "")
    assert "PRIVATE TITLE" not in json.dumps(whole)
    assert "secret/" not in json.dumps(whole)
    # The other member does see their own use in this same shared space.
    theirs = await find.load_index(other, "", space="household")
    assert theirs["spaces"][0]["engrams"][0].startswith("projects/2/entry-299.md |")
    assert theirs["spaces"][0]["role"] == "member"
    # Expanding another person's personal-space slug is unknown, just like absence.
    for alias in (household["p_personal"].slug, "absent"):
        with pytest.raises(MethodError) as error:
            await find.load_index(me, "", space=alias, folder="secret/")
        assert error.value.code == "unknown_space"


@pytest.mark.parametrize(
    "folder", ["../", "/", "/notes", "notes//child", "notes/./child"]
)
async def test_invalid_folders_are_refused(household, folder):
    """Folder names cannot escape or blur the requested prefix."""
    with pytest.raises(MethodError) as error:
        await find.load_index(
            caller_for(household["wouter"]), "", space="personal", folder=folder
        )
    assert error.value.code == "invalid_path"


async def test_folder_requires_a_space(household):
    """A folder expansion always names which space it belongs to."""
    with pytest.raises(MethodError) as error:
        await find.load_index(caller_for(household["wouter"]), "", folder="notes")
    assert error.value.code == "invalid_path"


async def test_shared_viewer_gets_the_same_folders_with_their_own_role(
    large_memory, household, graph, seed
):
    """Collapsing keeps the membership and write-permission information."""
    viewer = await graph.person("viewer@example.test", "Viewer")
    await graph.personal_space(viewer)
    await graph.add_membership(viewer, household["shared"], "viewer", alias="team")
    before = await seed.fetchval("SELECT count(*) FROM engram_access")
    answer = await find.load_index(
        caller_for(viewer), "", space="team", folder="projects"
    )
    space = answer["spaces"][0]
    assert space["alias"] == "team"
    assert space["role"] == "viewer"
    assert space["owner"] == "Wouter"
    assert space["members"] == ["Partner", "Viewer", "Wouter"]
    assert len(space["folders"]) == 3
    assert len(json.dumps(index_only(answer))) <= 16_000
    assert await seed.fetchval("SELECT count(*) FROM engram_access") == before


@pytest.mark.parametrize("budget", [256, 500, 16_000])
def test_extreme_lines_folders_and_rosters_still_fit(budget):
    """Whole rows may be omitted, but no path or consent roster is cut."""
    ranked = [
        (
            "personal",
            {
                "path": f"folder-{n}/a.md",
                "title": '😀\\"' * 100,
                "updated": "2026-11-01",
                "inbound": 0,
            },
        )
        for n in range(500)
    ]
    shaped = [
        {
            "alias": "personal",
            "role": "owner",
            "owner": "A",
            "members": ["A"],
            "files": 0,
            "engrams": [f"{r['path']} | {r['title']}" for _, r in ranked],
        }
    ]
    answer = budget_index(shaped, ranked, "", budget)
    assert len(json.dumps(answer)) <= budget
    shaped[0]["members"] = ["A" * 20_000]
    answer = budget_index(shaped, ranked, "", budget)
    assert answer["spaces"] == []
    assert len(json.dumps(answer)) <= budget


async def test_small_folder_with_descendants_returns_every_line(household):
    """A complete filtered view still fits without child-folder collapsing."""
    me = caller_for(household["wouter"])
    paths = ["notes/a.md", "notes/sub/b.md"] + [
        f"notes/sub/deep/{n:02d}.md" for n in range(12)
    ]
    for path in paths:
        await save_as(me, "personal", path, "Fiction.", title="Note")
    first = await find.load_index(me, "", space="personal", folder="notes")
    assert first["spaces"][0]["engrams"] == [
        f"{path} | Note | Fiction." for path in paths
    ]
    assert not first["spaces"][0].get("folders")
    assert "next" not in first
    assert "operating_protocol" not in first
    assert "Protocol and persona omitted" in first["notice"]
