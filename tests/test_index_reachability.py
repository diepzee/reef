"""Measure what a made-up flat memory exposes through index expansion."""

import json
from uuid import uuid4

import pytest
from conftest import caller_for, save_as

from reef.config import get_settings
from reef.methods import MethodError
from reef.methods import find


@pytest.fixture
async def flat_memory(household, seed):
    """Create 1,000 fictional entries in four flat folders, plus a persona."""
    me = caller_for(household["wouter"])
    rows = []
    for folder in ("garden", "home", "projects", "travel"):
        for n in range(250):
            path = f"{folder}/entry-{n:03d}.md"
            title = f"Fictional {folder} entry {n:03d}"
            description = "A made-up record about plans, decisions and follow-up. " * 4
            rows.append((uuid4(), household["w_personal"].id, path, title, description))
    await seed.executemany(
        "INSERT INTO engrams (id, space_id, path, title, body, description, "
        "version, indexed_version, linked_version, size, reference_targets, "
        "updated_at) VALUES ($1, $2, $3, $4, $5, $5, 1, 1, 1, 216, '{}', "
        "'2026-11-01')",
        rows,
    )
    await save_as(
        me, "personal", "meta/persona.md", "Speak plainly.", allow_protected=True
    )
    return me, {row[2] for row in rows} | {"meta/persona.md"}


async def test_flat_memory_is_reachable_without_repeating_the_protocol(flat_memory):
    """Copying every continuation reaches all 1,001 refs exactly once."""
    me, expected = flat_memory
    first = await find.load_index(me, "Measure the fictional index")
    listed, calls = await walk_pages(me, first)
    first_listed = sum(len(space["engrams"]) for space in first["spaces"])
    assert first_listed == 11
    assert {path for alias, path in listed} == expected
    assert len(json.dumps(first)) <= 21_000
    folder = await find.load_index(
        me, "Inspect travel", space="personal", folder="travel/"
    )
    folder_listed, folder_calls = await walk_pages(me, folder)
    assert len(folder_listed) == 250
    assert ("personal", "travel/entry-249.md") in folder_listed
    print(
        json.dumps(
            {
                "engrams": len(expected),
                "first_listed": first_listed,
                "reachable": len(listed),
                "unreachable": len(expected) - len(listed),
                "calls_exhausting_continuations": len(calls),
                "first_index_chars": len(json.dumps(first)),
                "first_index_chars_without_protocol": len(
                    json.dumps(
                        {k: v for k, v in first.items() if k != "operating_protocol"}
                    )
                ),
                "all_calls_chars": sum(len(json.dumps(answer)) for answer in calls),
                "deepest_reachable_calls": 1 + len(folder_calls),
                "chars_to_reach_last_engram": len(json.dumps(first))
                + sum(len(json.dumps(answer)) for answer in folder_calls),
            },
            sort_keys=True,
        )
    )


def refs(answer):
    """Read the engram identities from a returned page."""
    return [
        (space["alias"], line.split(" | ", 1)[0])
        for space in answer["spaces"]
        for line in space["engrams"]
    ]


async def walk_pages(me, first):
    """Follow only returned next calls, checking progress and exact counts."""
    answer = first
    seen = []
    calls = []
    while True:
        new = refs(answer)
        assert not set(new) & set(seen)
        seen.extend(new)
        calls.append(answer)
        assert len(calls) <= 100
        assert (
            len(
                json.dumps(
                    {k: v for k, v in answer.items() if k != "operating_protocol"}
                )
            )
            <= get_settings().index.budget_chars
        )
        if "operating_protocol" not in answer:
            assert "load_index()" in answer["notice"]
            assert "Protocol and persona omitted" in answer["notice"]
        if "next" not in answer:
            assert answer["remaining"] == 0
            break
        assert answer["remaining"] > 0
        remaining = answer["remaining"]
        answer = await find.load_index(me, "Inspect what remains", **answer["next"])
        assert "operating_protocol" not in answer
        assert answer["remaining"] == remaining - len(refs(answer))
        assert refs(answer)
    return seen, calls


@pytest.mark.parametrize("change", ["insert", "delete", "edit", "rename", "access"])
async def test_changed_memory_restarts_the_folder_explicitly(
    flat_memory, household, seed, change
):
    """A stale reference returns the current first page with an explicit error."""
    me, _ = flat_memory
    first = await find.load_index(me, "", space="personal", folder="travel")
    space_id = household["w_personal"].id
    if change == "insert":
        await save_as(me, "personal", "travel/aaa.md", "A new fictional record.")
    elif change == "delete":
        await seed.execute(
            "DELETE FROM engrams WHERE space_id = $1 AND path = 'travel/entry-000.md'",
            space_id,
        )
    elif change == "edit":
        await save_as(me, "personal", "travel/entry-000.md", "Changed fictional text.")
    elif change == "rename":
        await seed.execute(
            "UPDATE engrams SET path = 'travel/aaa.md' "
            "WHERE space_id = $1 AND path = 'travel/entry-000.md'",
            space_id,
        )
    else:
        await seed.execute(
            "UPDATE persons SET display_name = 'New display name' WHERE id = $1",
            household["wouter"].id,
        )
    restarted = await find.load_index(me, "", **first["next"])
    fresh = await find.load_index(me, "", space="personal", folder="travel")
    assert restarted["error"] == "index_changed"
    assert "first page" in restarted["notice"]
    assert "operating_protocol" not in restarted
    assert refs(restarted)[0] == refs(fresh)[0]
    seen, _ = await walk_pages(me, restarted)
    fresh_seen, _ = await walk_pages(me, fresh)
    assert seen == fresh_seen


async def test_changed_overview_restarts_without_silent_duplicates(flat_memory):
    """An overview continuation also reports a restart after a write."""
    me, _ = flat_memory
    first = await find.load_index(me, "")
    await save_as(me, "personal", "new.md", "A fictional addition.")
    answer = await find.load_index(me, "", **first["next"])
    assert answer["error"] == "index_changed"
    assert "first page" in answer["notice"]
    assert "operating_protocol" not in answer
    seen, _ = await walk_pages(me, answer)
    assert len(seen) == 1002


async def test_revoked_scope_restarts_with_only_readable_spaces(
    household, seed, monkeypatch
):
    """Losing access never lets a saved continuation disclose the old rows."""
    owner = caller_for(household["wouter"])
    reader = caller_for(household["partner"])
    for n in range(10):
        await save_as(owner, "household", f"notes/{n}.md", "Shared fiction. " * 20)
    monkeypatch.setattr(get_settings().index, "budget_chars", 1_000)
    first = await find.load_index(reader, "", space="household", folder="notes")
    await seed.execute(
        "DELETE FROM memberships WHERE person_id = $1 AND space_id = $2",
        household["partner"].id,
        household["shared"].id,
    )
    answer = await find.load_index(reader, "", **first["next"])
    assert answer["error"] == "index_changed"
    assert refs(answer) == []
    assert all(s["alias"] != "household" for s in answer["spaces"])
    assert "Shared fiction" not in json.dumps(answer)


async def test_usage_changes_do_not_reorder_a_traversal(flat_memory, seed, household):
    """Initial ranked entries stay excluded even if recall changes their use."""
    me, _ = flat_memory
    first = await find.load_index(me, "")
    await seed.execute(
        "INSERT INTO engram_access (id, person_id, engram_id, accessed_at, weight) "
        "SELECT $1, $2, id, LOCALTIMESTAMP, 1 FROM engrams "
        "WHERE space_id = $3 AND path = 'travel/entry-249.md'",
        uuid4(),
        household["wouter"].id,
        household["w_personal"].id,
    )
    seen, _ = await walk_pages(me, first)
    assert len(seen) == 1001


async def test_cursor_is_copyable_scoped_and_rejects_bad_input(flat_memory, household):
    """A cursor carries its scope, cannot cross readers, and needs no editing."""
    me, _ = flat_memory
    first = await find.load_index(me, "", space="personal", folder="travel/")
    cursor = first["next"]["cursor"]
    for bad in ("", "garbage", cursor[:-1] + "!", "x" * 100_000):
        with pytest.raises(MethodError) as error:
            await find.load_index(me, "", cursor=bad)
        assert error.value.code == "invalid_index_cursor"
    with pytest.raises(MethodError) as error:
        await find.load_index(me, "", space="personal", cursor=cursor)
    assert error.value.code == "invalid_index_cursor"
    with pytest.raises(MethodError) as error:
        await find.load_index(caller_for(household["partner"]), "", cursor=cursor)
    assert error.value.code == "invalid_index_cursor"


async def test_paging_covers_omitted_folders_spaces_and_root_rows(
    household, monkeypatch
):
    """The overview fallback covers every readable ref even without folder lines."""
    me = caller_for(household["wouter"])
    for alias in ("personal", "household"):
        for n in range(25):
            await save_as(me, alias, f"folder-{n}/record.md", f"{alias} fiction. " * 20)
        await save_as(me, alias, "root.md", f"{alias} fiction. " * 20)
    monkeypatch.setattr(get_settings().index, "budget_chars", 1_000)
    first = await find.load_index(me, "")
    seen, _ = await walk_pages(me, first)
    assert len(seen) == 52
    assert ("personal", "root.md") in seen
    assert ("household", "root.md") in seen


async def test_oversize_line_keeps_its_path_and_tiny_budget_fails_clearly(
    household, monkeypatch
):
    """Never skip a row because its metadata is too large for a page."""
    me = caller_for(household["wouter"])
    await save_as(me, "personal", "huge/a.md", "Fiction. " * 100, title="😀" * 250)
    monkeypatch.setattr(get_settings().index, "budget_chars", 1_000)
    first = await find.load_index(me, "", space="personal", folder="huge")
    assert refs(first) == [("personal", "huge/a.md")]
    assert first["remaining"] == 0
    assert len(json.dumps(first)) <= 1_000
    monkeypatch.setattr(get_settings().index, "budget_chars", 256)
    with pytest.raises(MethodError) as error:
        await find.load_index(me, "", space="personal", folder="huge")
    assert error.value.code == "index_budget_too_small"
