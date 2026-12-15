"""Measure what a made-up flat memory exposes through index expansion."""

import json
import statistics
import time
from uuid import uuid4

import pytest
from conftest import caller_for, save_as

from reef.config import get_settings
from reef.methods import MethodError, find


@pytest.fixture
async def flat_memory(household, seed):
    """Create 1,000 fictional entries in four flat folders, plus a persona.

    :param household: fictional people and spaces
    :param seed: fixture database connection
    :returns: caller and expected paths
    """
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
    seconds = []
    listed, calls = await walk_tree(me, first, seconds)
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
                "calls_exhausting_map": len(calls),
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
                "page_seconds_median": statistics.median(seconds),
                "page_seconds_max": max(seconds),
            },
            sort_keys=True,
        )
    )


def refs(answer):
    """Read the engram identities from a returned page.

    :param answer: index page
    :returns: alias/path pairs
    """
    return [
        (space["alias"], line.split(" | ", 1)[0])
        for space in answer["spaces"]
        for line in space["engrams"]
    ]


def listing_refs(answer):
    """Read both kinds of listing entry for checking page progress.

    :param answer: index page
    :returns: alias/path pairs, with trailing slashes on folders
    """
    return refs(answer) + [
        (space["alias"], line.split(" | ", 1)[0])
        for space in answer["spaces"]
        for line in space.get("folders", [])
    ]


async def walk_pages(me, first, seconds=None):
    """Follow returned next calls, checking progress and exact counts.

    :param me: caller
    :param first: first response of this view
    :param seconds: optional list to receive call durations
    :returns: engram identities and responses
    """
    answer = first
    seen = []
    calls = []
    while True:
        new = listing_refs(answer)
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
            assert "copy next" not in answer["notice"]
            break
        assert answer["remaining"] > 0
        remaining = answer["remaining"]
        started = time.perf_counter()
        answer = await find.load_index(me, "Inspect what remains", **answer["next"])
        if seconds is not None:
            seconds.append(time.perf_counter() - started)
        assert "operating_protocol" not in answer
        assert answer["remaining"] == remaining - len(listing_refs(answer))
        assert listing_refs(answer)
    return [ref for ref in seen if not ref[1].endswith("/")], calls


async def walk_tree(me, first, seconds=None):
    """Follow folder lines and continuations, deduplicating orientation previews.

    :param me: caller
    :param first: initial overview
    :param seconds: optional list to receive call durations
    :returns: reachable engram identities and all responses
    """
    pending = [first]
    visited = set()
    seen = set()
    calls = []
    while pending:
        found, pages = await walk_pages(me, pending.pop(0), seconds)
        seen.update(found)
        calls.extend(pages)
        for answer in pages:
            for space in answer["spaces"]:
                for line in space.get("folders", []):
                    folder = line.split(" | ", 1)[0]
                    key = (space["alias"], folder)
                    if key not in visited:
                        visited.add(key)
                        started = time.perf_counter()
                        pending.append(
                            await find.load_index(
                                me, "Inspect child", space=key[0], folder=folder
                            )
                        )
                        if seconds is not None:
                            seconds.append(time.perf_counter() - started)
    return seen, calls


@pytest.mark.parametrize("change", ["insert", "delete", "edit", "rename"])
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
    restarted = await find.load_index(me, "", **first["next"])
    fresh = await find.load_index(me, "", space="personal", folder="travel")
    assert restarted["error"] == "index_changed"
    assert "first page" in restarted["notice"]
    assert "operating_protocol" not in restarted
    assert refs(restarted)[0] == refs(fresh)[0]
    seen, _ = await walk_pages(me, restarted)
    fresh_seen, _ = await walk_pages(me, fresh)
    assert seen == fresh_seen


async def test_changed_overview_restarts_without_silent_duplicates(
    flat_memory, monkeypatch
):
    """An overview continuation also reports a restart after a write."""
    me, _ = flat_memory
    monkeypatch.setattr(get_settings().index, "budget_chars", 3_000)
    first = await find.load_index(me, "")
    await save_as(me, "personal", "new.md", "A fictional addition.")
    answer = await find.load_index(me, "", **first["next"])
    assert answer["error"] == "index_changed"
    assert "first page" in answer["notice"]
    assert "operating_protocol" not in answer
    seen, _ = await walk_tree(me, answer)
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
    assert answer["error"] == "space_unavailable"
    assert "no longer available" in answer["notice"]
    assert "overview" in answer["notice"]
    assert refs(answer) == []
    assert all(s["alias"] != "household" for s in answer["spaces"])
    assert "Shared fiction" not in json.dumps(answer)


async def test_usage_changes_do_not_reorder_a_traversal(flat_memory, seed, household):
    """Initial ranked entries stay excluded even if recall changes their use."""
    me, _ = flat_memory
    first = await find.load_index(me, "", space="personal", folder="travel")
    await seed.execute(
        "INSERT INTO engram_access (id, person_id, engram_id, accessed_at, weight) "
        "SELECT $1, $2, id, LOCALTIMESTAMP, 1 FROM engrams "
        "WHERE space_id = $3 AND path = 'travel/entry-249.md'",
        uuid4(),
        household["wouter"].id,
        household["w_personal"].id,
    )
    seen, _ = await walk_pages(me, first)
    assert len(seen) == 250


async def test_cursor_is_copyable_scoped_and_rejects_bad_input(flat_memory, household):
    """A cursor carries its scope, cannot cross readers, and needs no editing."""
    me, _ = flat_memory
    first = await find.load_index(me, "", space="personal", folder="travel/")
    cursor = first["next"]["cursor"]
    for bad in ("garbage", cursor[:-1] + "!", "x" * 100_000):
        with pytest.raises(MethodError) as error:
            await find.load_index(me, "", cursor=bad)
        assert error.value.code == "invalid_index_cursor"
    with pytest.raises(MethodError) as error:
        await find.load_index(me, "", space="personal", cursor=cursor)
    assert error.value.code == "invalid_index_cursor"
    other = await find.load_index(caller_for(household["partner"]), "", cursor=cursor)
    assert other["error"] == "index_changed"
    assert refs(other) == []
    assert "Fictional travel" not in json.dumps(other)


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
    seen, _ = await walk_tree(me, first)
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
    assert "recall" in error.value.message
    assert "REEF_" not in error.value.message
    with pytest.raises(MethodError) as error:
        await find.load_index(me, "")
    assert error.value.code == "index_budget_too_small"


@pytest.mark.parametrize("change", ["outside_edit", "backfill", "description"])
async def test_changes_outside_listing_identity_do_not_restart(
    flat_memory, household, seed, change
):
    """Unrelated writes and derived display metadata do not move page positions."""
    me, _ = flat_memory
    first = await find.load_index(me, "", space="personal", folder="travel")
    if change == "outside_edit":
        await save_as(me, "personal", "garden/entry-000.md", "An unrelated update.")
    elif change == "backfill":
        await seed.execute(
            "UPDATE engrams SET linked_version = version, reference_targets = '{garden/entry-000.md}' "
            "WHERE space_id = $1 AND path LIKE 'travel/%'",
            household["w_personal"].id,
        )
        await seed.execute(
            "INSERT INTO links (id, from_engram_id, to_engram_id, kind) "
            "SELECT $1, a.id, b.id, 'references' FROM engrams a, engrams b "
            "WHERE a.space_id = $2 AND b.space_id = $2 "
            "AND a.path = 'garden/entry-000.md' AND b.path = 'travel/entry-249.md'",
            uuid4(),
            household["w_personal"].id,
        )
    else:
        await seed.execute(
            "UPDATE engrams SET description = 'Derived display text changed' "
            "WHERE space_id = $1 AND path = 'travel/entry-249.md'",
            household["w_personal"].id,
        )
    following = await find.load_index(me, "", **first["next"])
    assert "error" not in following
    assert not set(refs(first)) & set(refs(following))
    all_refs, _ = await walk_pages(me, first)
    assert len(all_refs) == 250


async def test_overview_cursor_after_revocation_uses_row_security(
    household, seed, monkeypatch
):
    """An overview continuation discards revoked spaces before restarting."""
    owner = caller_for(household["wouter"])
    reader = caller_for(household["partner"])
    for n in range(20):
        await save_as(
            owner, "household", f"note-{n}.md", "Shared fictional record. " * 20
        )
    monkeypatch.setattr(get_settings().index, "budget_chars", 1_000)
    first = await find.load_index(reader, "")
    await seed.execute(
        "DELETE FROM memberships WHERE person_id = $1 AND space_id = $2",
        household["partner"].id,
        household["shared"].id,
    )
    answer = await find.load_index(reader, "", **first["next"])
    assert answer["error"] == "index_changed"
    assert refs(answer) == []
    assert "Shared fictional" not in json.dumps(answer)


async def test_empty_arguments_are_first_calls(household):
    """Empty optional strings carry the same protocol and index as no arguments."""
    me = caller_for(household["wouter"])
    expected = await find.load_index(me, "")
    for args in (
        {"cursor": ""},
        {"folder": ""},
        {"space": ""},
        {"cursor": "", "folder": "", "space": ""},
    ):
        assert await find.load_index(me, "", **args) == expected


async def test_file_text_backfill_does_not_restart(flat_memory, seed, household):
    """A finished file-text job changes neither listing membership nor order."""
    me, _ = flat_memory
    file_id = uuid4()
    await seed.execute(
        "INSERT INTO attachments (id, space_id, engram_id, object_key, mime, byte_size, "
        "description, status, text_status) SELECT $1, space_id, id, 'made-up.pdf', "
        "'application/pdf', 4, 'Fictional attachment', 'ready', 'waiting' FROM engrams "
        "WHERE space_id = $2 AND path = 'travel/entry-249.md'",
        file_id,
        household["w_personal"].id,
    )
    first = await find.load_index(me, "", space="personal", folder="travel")
    await seed.execute(
        "UPDATE attachments SET text_status = 'read', pages = 3 WHERE id = $1", file_id
    )
    answer = await find.load_index(me, "", **first["next"])
    assert "error" not in answer
    assert not set(refs(first)) & set(refs(answer))


async def test_unrelated_alias_and_member_changes_do_not_restart(
    flat_memory, household, seed
):
    """Only this folder's space identity participates in its fingerprint."""
    me, _ = flat_memory
    first = await find.load_index(me, "", space="personal", folder="travel")
    await seed.execute(
        "UPDATE memberships SET alias = 'renamed-shared' WHERE person_id = $1 AND space_id = $2",
        household["wouter"].id,
        household["shared"].id,
    )
    await seed.execute(
        "UPDATE persons SET display_name = 'Changed reader name' WHERE id = $1",
        household["wouter"].id,
    )
    answer = await find.load_index(me, "", **first["next"])
    assert "error" not in answer
    assert answer["spaces"][0]["members"] == ["Changed reader name"]


async def test_unusable_roster_is_refused_in_overview_and_folder(
    household, seed, monkeypatch
):
    """The overview cannot hide a space that its continuation cannot display."""
    me = caller_for(household["wouter"])
    await save_as(me, "personal", "notes/a.md", "A fictional record.")
    await seed.execute(
        "UPDATE persons SET display_name = $1 WHERE id = $2",
        "😀" * 200,
        household["wouter"].id,
    )
    monkeypatch.setattr(get_settings().index, "budget_chars", 1_000)
    for args in ({}, {"space": "personal", "folder": "notes"}):
        with pytest.raises(MethodError) as error:
            await find.load_index(me, "", **args)
        assert error.value.code == "index_budget_too_small"
        assert "recall" in error.value.message


async def test_nested_memory_reaches_last_subfolder_without_scanning_siblings(
    flat_memory, seed, household
):
    """A 1,000-entry subtree needs three calls to its deepest last entry."""
    me, expected = flat_memory
    paths = sorted(expected - {"meta/persona.md"})
    await seed.executemany(
        "UPDATE engrams SET path = $1 WHERE space_id = $2 AND path = $3",
        [
            (
                f"projects/{n // 50:02d}/entry-{n:03d}.md",
                household["w_personal"].id,
                path,
            )
            for n, path in enumerate(paths)
        ],
    )
    first = await find.load_index(me, "")
    parent = await find.load_index(me, "", space="personal", folder="projects")
    assert len(parent["spaces"][0]["folders"]) == 20
    assert any(
        line.startswith("projects/19/ |") for line in parent["spaces"][0]["folders"]
    )
    leaf = await find.load_index(me, "", space="personal", folder="projects/19")
    assert ("personal", "projects/19/entry-999.md") in refs(leaf)
    assert "next" not in leaf
    seen, calls = await walk_tree(me, first)
    assert len(seen) == 1001
    print(
        json.dumps(
            {
                "nested_deepest_calls": 3,
                "nested_deepest_chars": sum(
                    len(json.dumps(x)) for x in (first, parent, leaf)
                ),
                "nested_all_calls": len(calls),
            }
        )
    )
