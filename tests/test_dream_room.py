"""Guard frozen room rules with fictional engrams, without database access."""

import dream_room as room


def row(identifier: str, **kw: object) -> dict:
    """Build a fictional snapshot entry.

    :param identifier: local fixture id
    :param kw: field overrides
    :returns: independent engram dictionary
    """
    return {
        "id": identifier,
        "ref": f"personal/{identifier}.md",
        "space_id": "one",
        "path": f"{identifier}.md",
        "title": "Unspecified",
        "body": "A fact.",
        "tags": [],
        "version": 1,
        "revision_count": 1,
        "created_at": "2025-01-01",
        "replaced": False,
        "origin": "fictional",
        **kw,
    }


def test_groups_need_similarity_specific_label_and_same_space() -> None:
    """A rare label supports an edge, while a common category alone does not."""
    rows = [row(str(i), tags=["general"]) for i in range(10)]
    rows[0]["tags"].append("Nacre")
    rows[1]["tags"].append("NACRE")
    rows[2]["space_id"] = "two"
    rows[2]["tags"].append("Nacre")
    pairs = [
        {"a": "0", "b": "1", "similarity": 0.90},
        {"a": "0", "b": "2", "similarity": 0.99},
        {"a": "3", "b": "4", "similarity": 0.99},
    ]
    assert [g["members"] for g in room.group_candidates(rows, pairs)] == [["0", "1"]]
    pairs[0]["similarity"] = 0.89999
    assert room.group_candidates(rows, pairs) == []


def test_components_do_not_duplicate_overlapping_groups() -> None:
    """A bridging member creates one disclosed component, not two topics."""
    rows = [
        row("a", title="Nacre"),
        row("b", title="Nacre Zephyr"),
        row("c", title="Zephyr"),
    ]
    pairs = [
        {"a": "a", "b": "b", "similarity": 0.91},
        {"a": "b", "b": "c", "similarity": 0.92},
    ]
    groups = room.group_candidates(rows, pairs)
    assert len(groups) == 1
    assert groups[0]["members"] == ["a", "b", "c"]
    assert len(groups[0]["edges"]) == 2


def test_wiki_resolution_uses_space_and_ignores_code_and_fragments() -> None:
    """Identical paths in another space cannot repair a missing local target."""
    rows = [
        row(
            "a",
            body="[[b.md]] [[other:b.md#part]] [[missing:x.md]] `[[code.md]]`\n```\n[[hidden.md]]\n```\n[[b.md]]",
        ),
        row("b", space_id="two"),
    ]
    broken = room.broken_targets(rows, {"one": "personal", "two": "other"})
    assert [(b["target"], b["reason"]) for b in broken] == [
        ("b.md", "missing_path"),
        ("missing:x.md", "unknown_alias"),
    ]


def test_time_accumulation_and_clean_exclusion() -> None:
    """Every detector excludes its source from the frozen clean control."""
    rows = [
        row("plan", body="The plumber will come on 12 January 2025."),
        row(
            "replaced", body="The plumber will come on 12 January 2025.", replaced=True
        ),
        row("long", body="x" * 6001),
        row("headed", body="## Details\n" + "x" * 6001),
        row("codeheading", body="```\n## Example\n```\n" + "x" * 6001),
        row("versions", revision_count=21),
        row("boundary", revision_count=20, body="x" * 6000),
        row("broken", body="[[missing.md]]"),
    ]
    result = room.classify(rows, [], {"one": "personal"})
    assert [r["id"] for r in result["past-plans"]] == ["plan"]
    assert result["past-plans"][0]["clauses"][0]["past_date"] == "2025-01-12"
    assert {r["id"] for r in result["accumulated"]} == {
        "long",
        "codeheading",
        "versions",
    }
    assert {r["id"] for r in result["clean"]} == {"replaced", "headed", "boundary"}
    assert result["summary"]["gates_50"]["time_engrams"] is False


def test_clean_sample_is_repeatable_and_has_no_replacement() -> None:
    """Sampling cannot be tuned by rereading or retrying the same snapshot."""
    rows = [row(str(i)) for i in range(250)]
    first = room.classify(rows, [], {"one": "personal"})["clean"]
    assert (
        first == room.classify(list(reversed(rows)), [], {"one": "personal"})["clean"]
    )
    assert len({r["id"] for r in first}) == 200


def test_review_sample_spans_sizes_without_inventing_groups() -> None:
    """The review includes size endpoints and reports a shortfall honestly."""
    groups = [{"id": str(i), "members": list(range(i + 2))} for i in range(100)]
    sample = room.spread_sample(groups)
    assert len(sample) == len({g["id"] for g in sample}) == 40
    assert [len(sample[i]["members"]) for i in (0, -1)] == [2, 101]
    assert len(room.spread_sample(groups[:3])) == 3
