"""The eval world's formats and checks: the examples hold, each fault is caught.

Every test runs on a tiny world copied from ``eval/world/examples/`` into a
temporary folder, never on the world that is still being written. A test
breaks one thing in the copy and expects ``world_schema`` or ``world.py
validate`` to name it. One test reads the real world; it must hold only from
gate G5 on.
"""

import json
import os
import re
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import evalkit
import pytest
import seed as seed_script
import world as world_tool
import world_load
import world_schema

from reef.access import Principal
from reef.db import transaction_scope
from reef.engrams import save_engram

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import measure_recall

EXAMPLES = Path(__file__).resolve().parent.parent / "eval" / "world" / "examples"

NEW_QUOTE = "engrams/gezin/huis/dak-offerte-2026-05.md"
OLD_QUOTE = "engrams/gezin/huis/dak-offerte-2026-02.md"
CARD = "engrams/personal/people/bram-vercauteren.md"


@pytest.fixture
def tiny(tmp_path: Path) -> Path:
    """Copy the examples into a folder of their own.

    :param tmp_path: pytest's temporary folder
    :returns: the copy's root
    """
    root = tmp_path / "world"
    shutil.copytree(EXAMPLES, root)
    return root


def problems(root: Path, stage: str | None = None) -> list[str]:
    """Load a world and check its formats.

    :param root: the world folder
    :param stage: the stage to check, or None for all
    :returns: each problem as one line
    """
    return [
        str(p) for p in world_schema.check_schema(world_schema.load_world(root), stage)
    ]


def edit(root: Path, name: str, old: str, new: str) -> None:
    """Replace one piece of text in a world file.

    :param root: the world folder
    :param name: the file, relative to the root
    :param old: text that occurs in it exactly once
    :param new: what replaces it
    """
    path = root / name
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times in {name}"
    path.write_text(text.replace(old, new), encoding="utf-8")


def assert_caught(found: list[str], wanted: str) -> None:
    """Assert that one of the problems says what was broken.

    :param found: the problems
    :param wanted: a piece of the expected message
    """
    assert any(wanted in line for line in found), f"{wanted!r} not in {found}"


# --- the examples ---------------------------------------------------------------


@pytest.mark.parametrize("stage", [*world_schema.STAGES, None])
def test_the_examples_hold_at_every_stage(stage: str | None) -> None:
    """The examples are a valid tiny world, whatever the stage.

    :param stage: the stage checked
    """
    assert problems(EXAMPLES, stage) == []


def test_every_format_has_an_example() -> None:
    """Section 3's formats, and both export files, each have an example."""
    for name in [
        "timeline.toml",
        "roster.toml",
        "links/pairs.toml",
        "reviews/overrides.toml",
        "reviews/history.toml",
        "export.json",
        "questions.json",
    ]:
        assert (EXAMPLES / name).is_file(), name
    for folder, pattern in [
        ("facts", "*.toml"),
        ("outline", "*.toml"),
        ("manifest", "*.toml"),
        ("engrams/personal", "*/*.md"),
        ("engrams/gezin", "*/*.md"),
        ("files/gezin", "*.html"),
        ("slots", "*.toml"),
        ("drafts", "*.toml"),
        ("questions", "*.toml"),
        ("reviews", "*-r1.toml"),
    ]:
        assert list((EXAMPLES / folder).glob(pattern)), folder
    world = world_schema.load_world(EXAMPLES)
    assert world.conversations and world.questions and world.reviews
    assert world.overrides
    assert all(row.source != world_schema.OVERRIDES for row in world.reviews)
    assert world.dropped and world.renamed
    assert all(row.source != world_schema.HISTORY for row in world.reviews)
    assert any(engram.replaces for engram in world.engrams.values())
    assert any("updates" in row.data for row in world.manifest_engrams)


def test_the_export_examples_hold_and_load() -> None:
    """Both export files have their form and load where Reef reads them."""
    export = json.loads((EXAMPLES / "export.json").read_text())
    questions = json.loads((EXAMPLES / "questions.json").read_text())
    assert world_schema.check_export(export) == []
    assert world_schema.check_questions_export(questions) == []
    paths = [engram.path for engram in evalkit.private_engrams(export)]
    assert "gezin/huis/dak-offerte-2026-05.md" in paths
    assert measure_recall.parse_questions(json.dumps(questions)) == questions


def test_the_export_example_is_the_example_world() -> None:
    """``export.json`` holds the examples' engrams and files as written."""
    world = world_schema.load_world(EXAMPLES)
    export = json.loads((EXAMPLES / "export.json").read_text())
    dates = {row.id: row.data["date"].isoformat() for row in world.manifest_engrams}
    exported = {
        f"{space['alias']}/{engram['path']}": engram
        for space in export["spaces"]
        for engram in space["engrams"]
    }
    assert exported.keys() == world.engrams.keys()
    for ref, engram in world.engrams.items():
        out = exported[ref]
        assert (out["title"], tuple(out["tags"]), out["body"], out["date"]) == (
            engram.title,
            engram.tags,
            engram.text,
            dates[ref],
        )
        replaces = [f"{engram.space}/{t}" for t in out["relations"].get("replaces", [])]
        assert tuple(replaces) == engram.replaces
    files = {
        f"{space['alias']}/file/{item['filename']}": item["text"]
        for space in export["spaces"]
        for item in space["files"]
    }
    assert files == {ref: item.data.decode() for ref, item in world.files.items()}


def test_the_question_export_example_is_the_example_questions() -> None:
    """``questions.json`` holds one entry per question and per turn."""
    world = world_schema.load_world(EXAMPLES)
    exported = json.loads((EXAMPLES / "questions.json").read_text())
    ids = {row.id for row in world.questions} | {
        turn["id"] for row in world.conversations for turn in row.data["turn"]
    }
    assert {entry["id"] for entry in exported} == ids


# --- stages ---------------------------------------------------------------------


def test_a_stage_asks_only_for_its_own_files(tmp_path: Path) -> None:
    """A world of roster and timeline holds at ``roster`` and not beyond.

    :param tmp_path: pytest's temporary folder
    """
    for name in ("roster.toml", "timeline.toml"):
        shutil.copy(EXAMPLES / name, tmp_path / name)
    assert problems(tmp_path, "roster") == []
    assert_caught(problems(tmp_path, "facts"), "facts: is missing")
    assert_caught(problems(tmp_path), "slots: is missing")


def test_an_unknown_stage_is_refused() -> None:
    """``check_schema`` names the stages it knows."""
    with pytest.raises(ValueError, match="stage"):
        world_schema.check_schema(world_schema.load_world(EXAMPLES), "draft")


def test_a_card_ref_is_declared_at_facts_and_exists_at_world(tiny: Path) -> None:
    """Refs: form at ``roster``, declared at ``facts``, existing from ``world``.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "roster.toml",
        'roles = ["roofer", "dakwerker"]',
        'roles = ["roofer", "dakwerker"]\ncard = "gezin/people/koen-de-leiendal.md"',
    )
    assert problems(tiny, "roster") == []
    assert_caught(problems(tiny, "facts"), "is not declared in an outline")
    edit(
        tiny,
        "outline/F-career.toml",
        "# Example outline of unit F-career.",
        '[[engram]]\nref = "gezin/people/koen-de-leiendal.md"\nkind = "ref"\n'
        'language = "nl"\ncluster = ""\nlength = "short"\nlinks = []\nfacts = []\n',
    )
    assert problems(tiny, "facts") == []
    assert_caught(problems(tiny, "world"), "names no engram or file")


# --- broken forms ---------------------------------------------------------------

BROKEN = [
    # (file, text, replacement, stage, a piece of the message)
    (
        "timeline.toml",
        'summary = "First roof quote."\n',
        "",
        "roster",
        "missing field 'summary'",
    ),
    (
        "timeline.toml",
        'summary = "First roof quote."',
        'sumary = "x"',
        "roster",
        "unknown field 'sumary'",
    ),
    (
        "timeline.toml",
        "date = 2026-04-01",
        'date = "2026-04-01"',
        "roster",
        "'date' must be a date",
    ),
    (
        "timeline.toml",
        "[2026-02-01, 2026-02-28]",
        "[2026-02-28, 2026-02-01]",
        "roster",
        "period ends before it starts",
    ),
    ("timeline.toml", "plan = true\n", "", "roster", "plan must be true"),
    (
        "timeline.toml",
        'id = "t-02"',
        'id = "t-01"',
        "roster",
        "event id occurs more than once",
    ),
    (
        "roster.toml",
        'id = "p-koen"',
        'id = "p-bram"',
        "roster",
        "roster id occurs more than once",
    ),
    (
        "roster.toml",
        'id = "p-koen"',
        'id = "koen"',
        "roster",
        "a roster id starts with p-, o- or pl-",
    ),
    (
        "roster.toml",
        '"000 00 00 31"',
        '"0471 23 45 67"',
        "roster",
        "must look like 000 00 00 NN",
    ),
    (
        "roster.toml",
        "@kwelwater.example",
        "@kwelwater.be",
        "roster",
        "must end in .example",
    ),
    (
        "roster.toml",
        '"personal/people/bram-vercauteren.md"',
        '"personal/people/Bram.md"',
        "roster",
        "changes when Reef stores it",
    ),
    (
        "facts/F-house-a.toml",
        'value = "18400"',
        'value = "18.400"',
        "facts",
        "must be written like 1250",
    ),
    (
        "facts/F-house-a.toml",
        'value = "18400"',
        'value = "1.250"',
        "facts",
        "must be written like 1250",
    ),
    (
        "facts/F-house-a.toml",
        'value = "18400"',
        'value = "18,400"',
        "facts",
        "must be written like 1250",
    ),
    (
        "facts/F-house-a.toml",
        'value = "2027-02-15"',
        'value = "15/02/2027"',
        "facts",
        "must be an ISO date",
    ),
    (
        "facts/F-house-a.toml",
        'type = "amount"\nattribute = "roof-quote-total"\nevent = "t-01"',
        'type = "amount"\nevent = "t-01"',
        "facts",
        "value, type and attribute come together",
    ),
    (
        "facts/F-house-a.toml",
        'type = "amount"\nattribute = "roof-quote-total"\nevent = "t-01"',
        'type = "money"\nattribute = "roof-quote-total"\nevent = "t-01"',
        "facts",
        "type must be one of",
    ),
    (
        "facts/F-house-a.toml",
        'change = "replaced"\n',
        "",
        "facts",
        "supersedes and change come together",
    ),
    (
        "facts/F-house-a.toml",
        'supersedes = "house-001"',
        'supersedes = "house-099"',
        "facts",
        "supersedes unknown fact 'house-099'",
    ),
    (
        "facts/F-house-a.toml",
        'change = "updated"',
        'change = "changed"',
        "facts",
        "change must be one of",
    ),
    ("facts/F-house-a.toml", "plan = true\n", "", "facts", "plan must be true"),
    (
        "facts/F-house-a.toml",
        'about = ["o-leiendal"]\norigin = "F-house-a"\ndate = 2026-05-08\nvalue = "30"',
        'about = ["o-nobody"]\norigin = "F-house-a"\ndate = 2026-05-08\nvalue = "30"',
        "facts",
        "unknown roster id 'o-nobody'",
    ),
    (
        "facts/F-house-a.toml",
        'event = "t-01"',
        'event = "t-99"',
        "facts",
        "is not in the timeline",
    ),
    (
        "facts/F-house-a.toml",
        'id = "house-002"',
        'id = "house-001"',
        "facts",
        "fact id occurs more than once",
    ),
    (
        "facts/F-house-a.toml",
        'id = "house-003"',
        'id = "house-300"',
        "facts",
        "uses fact numbers 001-249",
    ),
    (
        "facts/F-house-a.toml",
        'origin = "F-house-a"\ndate = 2026-02-12',
        'origin = "F-house-b"\ndate = 2026-02-12',
        "facts",
        "origin must be 'F-house-a'",
    ),
    (
        "facts/F-career.toml",
        "period = [2026-04-01, 2026-11-30]",
        "",
        "facts",
        "needs a date or a period",
    ),
    (
        "facts/F-career.toml",
        'value = "000 00 00 12"',
        'value = "0471-23-45-67"',
        "facts",
        "phone '0471-23-45-67' must look like",
    ),
    (
        "facts/X-a.toml",
        'id = "house-700"',
        'id = "house-500"',
        "facts",
        "uses fact numbers 700-799",
    ),
    (
        "links/pairs.toml",
        'role_terms = ["my manager", "mijn manager", "manager"]',
        'role_terms = ["manager"]',
        "facts",
        "role_terms must hold the role",
    ),
    (
        "links/pairs.toml",
        'bridge = "career-001"',
        'bridge = "career-009"',
        "facts",
        "bridge names unknown fact",
    ),
    (
        "links/pairs.toml",
        'language = "en"',
        'language = "fr"',
        "facts",
        "language must be one of",
    ),
    (
        "links/pairs.toml",
        "and asks for the number.",
        "and asks for 000 00 00 12.",
        "facts",
        "brief names the value of career-002",
    ),
    (
        "outline/F-house-a.toml",
        'role = "replacing"\n',
        "",
        "facts",
        "replaces is given exactly when role is replacing",
    ),
    (
        "outline/F-house-a.toml",
        'length = "short"\nlinks = []',
        'length = "tiny"\nlinks = []',
        "facts",
        "length must be one of",
    ),
    (
        "outline/F-house-a.toml",
        'links = ["gezin/huis/dak-offerte-2026-02.md"]',
        'links = ["gezin/huis/nergens.md"]',
        "facts",
        "is not declared in an outline",
    ),
    (
        "outline/F-house-a.toml",
        'format = "html"',
        'format = "md"',
        "facts",
        "format must be one of",
    ),
    (
        "outline/F-career.toml",
        'kind = "meet"',
        'kind = "meeting"',
        "facts",
        "kind must be one of",
    ),
    (
        "manifest/E-house-a.toml",
        '{ id = "house-001", anchor = "totaal 18.400 euro" }',
        '{ id = "house-001", anchor = " " }',
        "world",
        "has an empty anchor",
    ),
    (
        "manifest/E-house-a.toml",
        '{ id = "house-001", anchor = "totaal 18.400 euro" }',
        '{ id = "house-901", anchor = "totaal" }',
        "world",
        "names unknown fact 'house-901'",
    ),
    (
        "manifest/E-house-a.toml",
        'date = 2026-02-12\ncluster = "offerte"\ncompetes = { ref = "gezin/huis/dak-offerte-2026-05.md", attribute = "roof-quote-total" }\n',
        'date = 2026-02-12\ncluster = "offerte"\n',
        "world",
        "a clustered engram needs competes",
    ),
    (
        "manifest/E-house-a.toml",
        'mentions = ["o-leiendal"]\nfacts = [\n  { id = "house-001"',
        'mentions = ["p-nobody"]\nfacts = [\n  { id = "house-001"',
        "world",
        "unknown roster id 'p-nobody'",
    ),
    (
        "manifest/E-house-a.toml",
        "line = 2026-05-20",
        'line = "2026-05-20"',
        "world",
        "'line' must be a date",
    ),
    (
        "manifest/E-career.toml",
        'ref = "personal/people/bram-vercauteren.md"',
        'ref = "personal/people/bram.md"',
        "world",
        "has no manifest entry",
    ),
    (
        "manifest/E-career.toml",
        'ref = "personal/people/bram-vercauteren.md"',
        'ref = "personal/people/bram.md"',
        "world",
        "names no engram file",
    ),
    (
        "manifest/X-a.toml",
        'attached_to = "gezin/huis/dak-offerte-2026-05.md"',
        'attached_to = "personal/people/bram-vercauteren.md"',
        "world",
        "in the file's own space",
    ),
    (
        NEW_QUOTE,
        "**Update 2026-05-20:**",
        "**Update 20 mei:**",
        "world",
        "an update line is",
    ),
    (
        NEW_QUOTE,
        "replaces: [[huis/dak-offerte-2026-02.md]]",
        "about: [[huis/dak-offerte-2026-02.md]]",
        "world",
        "relation 'about' is not used here",
    ),
    (
        NEW_QUOTE,
        "replaces: [[huis/dak-offerte-2026-02.md]]",
        "replaces: [[huis/nergens.md]]",
        "world",
        "which is no engram",
    ),
    (
        NEW_QUOTE,
        "Vervangt [[huis/dak-offerte-2026-02.md]]",
        "Vervangt [[huis/dak-offerte-2026-02.md|de oude]]",
        "world",
        "a wiki link has a label",
    ),
    (
        NEW_QUOTE,
        "Vervangt [[huis/dak-offerte-2026-02.md]]",
        "Vervangt [[personal:career/one-on-one-2026-04-14.md]]",
        "world",
        "a shared engram links only to shared engrams",
    ),
    (
        NEW_QUOTE,
        'title = "Offerte dak, mei 2026"\n',
        "",
        "world",
        "front matter needs a title",
    ),
    (CARD, "+++\ntitle", "title", "world", "does not start with +++ front matter"),
    (
        "slots/Q0-1.toml",
        'family = "plain"',
        'family = "linked"',
        "questions",
        "linked questions use their pair",
    ),
    (
        "slots/Q0-1.toml",
        'pool = ["house-002", "house-004", "house-005"]',
        'pool = ["house-002"]',
        "questions",
        "a plain pool holds at least 3 facts",
    ),
    (
        "slots/Q0-1.toml",
        'expect = ["gezin/file/dak-offerte-2026-05-details.html"]',
        'expect = ["gezin/file/nergens.html"]',
        "questions",
        "names no engram or file",
    ),
    (
        "slots/Q0-1.toml",
        "wants the total of the latest roof quote.",
        "wants the Totaal 16.900 euro line.",
        "questions",
        "brief quotes an anchor of house-002",
    ),
    (
        "drafts/plain-a.toml",
        'brief = "Elke is planning',
        'brief = "Joris is planning',
        "questions",
        "brief differs from the brief of 'plain-01'",
    ),
    (
        "drafts/linked.toml",
        "text = \"What's my manager's mobile number again?\"",
        'text = "What is my manager\'s mobile number?"',
        "questions",
        "text differs from the question of pair",
    ),
    (
        "drafts/linked.toml",
        'from = "l-01"',
        'from = "plain-01"',
        "questions",
        "a linked draft comes from its own pair, 'l-01'",
    ),
    (
        "drafts/follow_up-a.toml",
        'from = "follow-01#2"',
        'from = "follow-01#3"',
        "questions",
        "no slot, turn or pair with a brief",
    ),
    (
        "drafts/follow_up-a.toml",
        "turn = 2\n",
        "turn = 1\n",
        "questions",
        "two drafts for one slot",
    ),
    (
        "questions/plain-a.toml",
        'text = "Hoeveel kost de laatste offerte',
        'text = "Wat kost de laatste offerte',
        "questions",
        "text differs from its draft",
    ),
    (
        "questions/plain-a.toml",
        'near = ["gezin/huis/dak-offerte-2026-02.md"]',
        "near = []",
        "questions",
        "near is required",
    ),
    (
        "questions/plain-a.toml",
        'family = "plain"',
        'family = "identifier"',
        "questions",
        "family differs from its slot's, 'plain'",
    ),
    (
        "questions/follow_up-a.toml",
        'id = "follow_up-a-01-2"',
        'id = "follow_up-a-01-3"',
        "questions",
        "turn 2 has id follow_up-a-01-2",
    ),
    (
        "questions/linked.toml",
        'slot = "l-01"',
        'slot = "plain-01"',
        "questions",
        "a linked question's slot is a pair id",
    ),
    (
        "questions/file.toml",
        'id = "file-01"',
        'id = "plain-a-01"',
        "questions",
        "question id occurs more than once",
    ),
    (
        "reviews/E-house-a-r1.toml",
        'A11 = "fix"',
        'A11 = "meh"',
        "roster",
        "verdict must be one of",
    ),
    (
        "reviews/E-house-a-r1.toml",
        "round = 1",
        "round = 2",
        "roster",
        "unit and round must match",
    ),
    (
        "reviews/E-house-a-r1.toml",
        'snapshot = "7a8c',
        'snapshot = "XX',
        "roster",
        "snapshot is a sha256",
    ),
    (
        "reviews/E-house-a-r1.toml",
        'roster = "o-leiendal" },\n]\n\n[[item]]',
        'roster = "o-nobody" },\n]\n\n[[item]]',
        "roster",
        "'o-nobody' is no roster id",
    ),
    (
        "reviews/E-house-a-r1.toml",
        'id = "gezin/huis/dak-offerte-2026-02.md"',
        'id = "gezin/huis/nergens.md"',
        "questions",
        "names no item of the world",
    ),
    (
        "reviews/follow_up-a-r1.toml",
        'alone = "unclear"',
        'alone = "no"',
        "roster",
        "alone must be one of",
    ),
    (
        "reviews/follow_up-a-r1.toml",
        'stable = "good"\n\n[[item.points]]',
        'stable = "ok"\n\n[[item.points]]',
        "roster",
        "each point is one of",
    ),
    (
        "reviews/follow_up-a-r1.toml",
        'id = "follow_up-a-01"',
        'id = "follow_up-b-01"',
        "questions",
        "names no item of the world",
    ),
    (
        "reviews/overrides.toml",
        'point = "fits"',
        'point = "Fits"',
        "roster",
        "point must be one of natural, true, fits",
    ),
    (
        "reviews/overrides.toml",
        "ruling = 10",
        'ruling = "10"',
        "roster",
        "'ruling' must be a number",
    ),
    (
        "reviews/overrides.toml",
        "ruling = 10",
        "ruling = 0",
        "roster",
        "ruling is the number of a ruling",
    ),
    (
        "reviews/overrides.toml",
        'item = "linked-01"',
        'item = "linked-99"',
        "questions",
        "[linked-99]: names no question or conversation",
    ),
    (
        "reviews/overrides.toml",
        "ruling = 10\n",
        'ruling = 10\n\n[[override]]\nitem = "linked-01"\npoint = "fits"\nruling = 9\n',
        "roster",
        "point fits is overruled twice",
    ),
    (
        "reviews/history.toml",
        'where = "ruling 6"\n',
        "",
        "roster",
        "[l-09]: missing field 'where'",
    ),
    (
        "reviews/history.toml",
        'new = "pl-kessel-lo"\n',
        "",
        "roster",
        "[pl-heverlee]: missing field 'new'",
    ),
    (
        "reviews/history.toml",
        'id = "l-09"',
        'id = "l-01"',
        "roster",
        "[l-01]: is listed as dropped but is still in the world",
    ),
    (
        "reviews/history.toml",
        'old = "pl-heverlee"',
        'old = "l-09"',
        "roster",
        "[l-09]: is listed twice",
    ),
]


@pytest.mark.parametrize(
    ("name", "old", "new", "stage", "wanted"),
    BROKEN,
    ids=[f"{row[0].rsplit('/', 1)[-1]}:{row[4][:40]}" for row in BROKEN],
)
def test_a_broken_form_is_caught(
    tiny: Path, name: str, old: str, new: str, stage: str, wanted: str
) -> None:
    """Each broken form is named, at its own stage.

    :param tiny: a copy of the examples
    :param name: the file broken
    :param old: the text replaced
    :param new: what replaces it
    :param stage: the stage that checks it
    :param wanted: a piece of the expected message
    """
    edit(tiny, name, old, new)
    assert_caught(problems(tiny, stage), wanted)


@pytest.mark.parametrize("value", ["1.25", "1250", "-3", "0.5"])
def test_a_canonical_decimal_passes(tiny: Path, value: str) -> None:
    """Amounts and numbers are written one way: no thousands mark, no trailing 0.

    ``1.25`` passes; ``1.250`` is refused (see ``BROKEN``), as a Dutch text
    means 1250 by it.

    :param tiny: a copy of the examples
    :param value: the value written
    """
    edit(tiny, "facts/F-house-a.toml", 'value = "18400"', f'value = "{value}"')
    assert not any("must be written like" in p for p in problems(tiny, "facts"))


def test_not_valid_toml_is_named(tiny: Path) -> None:
    """A file TOML cannot read is reported, not raised.

    :param tiny: a copy of the examples
    """
    (tiny / "slots" / "Q0-2.toml").write_text("[[slot]\n")
    assert_caught(problems(tiny), "slots/Q0-2.toml: not valid TOML")


@pytest.mark.parametrize(
    ("path", "wanted"),
    [
        ("engrams/gezin/huis/Dak.md", "changes when Reef stores it"),
        ("engrams/gezin/dak.md", "must be <space>/<folder>/<name>.md"),
        ("engrams/gezin/garage/dak.md", "is not in a domain folder"),
        ("engrams/gezin/huis/dak_oud.md", "lower case words and -"),
        ("engrams/familie/huis/dak.md", "spaces are personal, gezin"),
    ],
)
def test_an_engram_path_is_checked(tiny: Path, path: str, wanted: str) -> None:
    """An engram's path is lower case words in one domain folder of a space.

    :param tiny: a copy of the examples
    :param path: where the extra engram is put
    :param wanted: a piece of the expected message
    """
    target = tiny / path
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(tiny / OLD_QUOTE, target)
    assert_caught(problems(tiny, "world"), wanted)


def test_a_file_without_manifest_entry_is_caught(tiny: Path) -> None:
    """Every stored file has a manifest entry, and its name is unique.

    :param tiny: a copy of the examples
    """
    (tiny / "files" / "personal").mkdir()
    shutil.copy(
        tiny / "files/gezin/dak-offerte-2026-05-details.html",
        tiny / "files/personal/dak-offerte-2026-05-details.html",
    )
    (tiny / "files/gezin/Notes.txt").write_bytes(b"\xff\xfe")
    found = problems(tiny, "world")
    assert_caught(found, "has no manifest entry")
    assert_caught(found, "file names are unique across both spaces")
    assert_caught(found, "a file name is lower case words")
    assert_caught(found, "a file is UTF-8")


@pytest.mark.parametrize(
    ("unit", "numbers"),
    [
        ("F-house-a", range(1, 250)),
        ("F-work-b", range(250, 500)),
        ("F-career", range(1, 250)),
        ("E-house-a", range(500, 600)),
        ("E-work-b", range(600, 700)),
        ("X-b", range(700, 800)),
        ("E-patch", range(800, 850)),
        ("plain-a", None),
        ("F-garden", None),
    ],
)
def test_each_unit_has_its_fact_numbers(unit: str, numbers: range | None) -> None:
    """Fact numbers per unit, as section 3 sets them.

    :param unit: the unit
    :param numbers: the numbers it may use
    """
    assert world_schema.fact_range(unit) == numbers


# --- the export files -----------------------------------------------------------


def _broken_export(change) -> list[str]:
    """Check a changed copy of the example export.

    :param change: a function that changes the parsed export in place
    :returns: the problems
    """
    export = json.loads((EXAMPLES / "export.json").read_text())
    change(export)
    return world_schema.check_export(export)


def _gezin(export: dict) -> dict:
    """Find the shared space in an export.

    :param export: the parsed export
    :returns: the ``gezin`` space
    """
    return next(space for space in export["spaces"] if space["alias"] == "gezin")


def test_a_broken_export_is_caught() -> None:
    """The format marker, relations, attachments and dates are checked."""
    assert_caught(_broken_export(lambda e: e.update(format="reef")), "format must be")
    assert_caught(
        _broken_export(lambda e: e.update(schema_version=1)), "schema_version must be 2"
    )
    assert_caught(
        _broken_export(lambda e: _gezin(e)["engrams"][1]["relations"].update(about=[])),
        "relations holds only replaces",
    )
    assert_caught(
        _broken_export(
            lambda e: _gezin(e)["engrams"][1]["relations"].update(
                replaces=["huis/x.md"]
            )
        ),
        "which is not in gezin",
    )
    assert_caught(
        _broken_export(lambda e: _gezin(e)["files"][0].update(attached_to="huis/x.md")),
        "attached_to names no engram path",
    )
    assert_caught(
        _broken_export(lambda e: _gezin(e)["files"][0].update(date="8 mei 2026")),
        "date is an ISO date",
    )
    assert_caught(
        _broken_export(lambda e: _gezin(e)["engrams"][0].pop("tags")),
        "missing key 'tags'",
    )


def test_a_broken_question_export_is_caught() -> None:
    """``answer`` stands on file questions only, and file refs carry the key."""
    questions = json.loads((EXAMPLES / "questions.json").read_text())
    by_id = {entry["id"]: entry for entry in questions}
    by_id["plain-a-01"]["answer"] = "16.900 euro"
    by_id["file-01"]["expected"] = ["gezin/file/dak-offerte-2026-05-details.html"]
    by_id["linked-01"]["kind"] = "riddle"
    by_id["follow_up-a-01-2"]["id"] = "follow_up-a-01-1"
    found = world_schema.check_questions_export(questions)
    assert_caught(found, "plain-a-01: answer is there exactly when a file is expected")
    assert_caught(found, "is not <space>/file/world-<12 hex>/<name>")
    assert_caught(found, "linked-01: kind is a family")
    assert_caught(found, "follow_up-a-01-1: id occurs more than once")


# --- validate: the machine-checked criteria (T1-check) ----------------------------

TINY = world_tool.Bar(
    engrams=4,
    shared=2,
    files=1,
    span_months=6,
    kinds=2,
    per_kind=1,
    median_words=(0, 1000),
    long_share=0,
    short_share=0,
    average_links=0.5,
    linkless=2,
    planned_links=2,
    cluster_size=2,
    clustered_share=0.5,
    replaced=1,
    updated=1,
    minima=(("plain", 1), ("file", 1), ("follow_up", 1), ("linked", 1)),
)
"""The acceptance bar, lowered to what the four example engrams can reach."""

ONE_ON_ONE = "engrams/personal/career/one-on-one-2026-04-14.md"
LINE = re.compile(r"(schema|[AB]\d+) (holds|fails|stale) \S.*")


def checks(root: Path, bar: world_tool.Bar = TINY) -> world_tool.Checks:
    """Load a world for its checks.

    :param root: the world folder
    :param bar: the numbers each criterion needs
    :returns: the checks
    """
    return world_tool.Checks(world_schema.load_world(root), bar, root.parent / "repo")


def lines(
    root: Path, stage: str | None = None, bar: world_tool.Bar = TINY, **options
) -> dict[str, world_tool.Line]:
    """Validate a world and index its lines by criterion.

    :param root: the world folder
    :param stage: the stage, or None for all
    :param bar: the numbers each criterion needs
    :param options: passed on to ``validate``
    :returns: per criterion, its line
    """
    found = world_tool.validate(
        world_schema.load_world(root),
        stage,
        bar=bar,
        repo=root.parent / "repo",
        **options,
    )
    return {line.id: line for line in found}


def assert_fails(line: world_tool.Line, wanted: str) -> None:
    """Assert that a line fails and names the fault in one of its items.

    :param line: the line
    :param wanted: a piece of the expected item
    """
    assert line.status == "fails", str(line)
    assert any(wanted in item for item in line.items), f"{wanted!r} not in {line.items}"


def write_review(
    root: Path,
    entries: list[dict],
    *,
    snapshot: str = "0" * 64,
    reviewer: str = world_schema.REVIEWER,
) -> None:
    """Write a review record, round 2, so it is the latest of each item.

    :param root: the world folder
    :param entries: per item ``id``, ``revision``, ``verdicts`` and maybe
        ``names`` as ``(text, roster)`` pairs
    :param snapshot: the snapshot the record binds to
    :param reviewer: the reviewing model
    """
    text = [
        'unit = "check"',
        "round = 2",
        f'writer = "{world_schema.WRITER}"',
        f'reviewer = "{reviewer}"',
        "date = 2026-11-29",
        f'snapshot = "{snapshot}"',
        "",
    ]
    for entry in entries:
        verdicts = ", ".join(f'{k} = "{v}"' for k, v in entry["verdicts"].items())
        text += [
            "[[item]]",
            f'id = "{entry["id"]}"',
            f'revision = "{entry["revision"]}"',
            f"verdicts = {{ {verdicts} }}",
            'reason = "Checked."',
        ]
        if "names" in entry:
            names = ", ".join(
                f'{{ text = "{t}", roster = "{r}" }}' for t, r in entry["names"]
            )
            text.append(f"names = [{names}]")
        text.append("")
    (root / "reviews" / "check-r2.toml").write_text("\n".join(text), encoding="utf-8")


def review_all(root: Path, criteria: dict[str, str], **options) -> None:
    """Review every engram, file, question and conversation as they are now.

    :param root: the world folder
    :param criteria: the verdict per criterion, for every item
    :param options: passed on to :func:`write_review`
    """
    found = checks(root)
    ids = (
        list(found.world.engrams)
        + list(found.world.files)
        + [row.id for row in found.world.questions + found.world.conversations]
    )
    entries = [
        {
            "id": item,
            "revision": found.revision(item),
            "verdicts": criteria,
            "names": [
                (form, min(ids)) for form, ids in sorted(found.name_forms(item).items())
            ]
            if item in found.world.engrams or item in found.world.files
            else [],
        }
        for item in ids
    ]
    write_review(root, entries, **options)


MACHINE = ["schema", "A1", "A2", "A4", "A6", "A7", "A8", "A9", "A10"]
"""The machine-checked lines of section A."""


def test_the_examples_hold_every_machine_line(tiny: Path) -> None:
    """On a lowered bar, the examples meet every (M) line but B6.

    :param tiny: a copy of the examples
    """
    found = lines(tiny, "questions", complete=True)
    for key in [*MACHINE, "B1", "B2", "B3", "B4"]:
        assert found[key].status == "holds", (str(found[key]), found[key].items)


def test_the_outlines_hold_as_planned(tiny: Path) -> None:
    """At ``facts``, the A lines are measured on the outlines.

    :param tiny: a copy of the examples
    """
    found = lines(tiny, "facts")
    assert list(found) == ["schema", "A1", "A2", "A6", "A7", "A8", "A9", "A10"]
    assert all(line.status == "holds" for line in found.values()), found
    assert found["A8"].measure.startswith("planned links=2")
    raised = replace(TINY, planned_links=3, updated=2)
    assert lines(tiny, "facts", raised)["A8"].status == "fails"
    assert lines(tiny, "facts", raised)["A10"].status == "fails"


def test_each_stage_prints_its_own_lines(tiny: Path) -> None:
    """A stage prints only its lines; plain ``validate`` prints all, B6 last.

    :param tiny: a copy of the examples
    """
    world_lines = [
        "schema",
        "A1",
        "A2",
        "A3",
        "A4",
        "A5",
        "A6",
        "A7",
        "A8",
        "A9",
        "A10",
        "A11",
    ]
    assert list(lines(tiny, "roster")) == ["schema"]
    assert list(lines(tiny, "world")) == world_lines
    assert list(lines(tiny, "questions")) == [
        *world_lines,
        "B1",
        "B2",
        "B3",
        "B4",
        "B5",
    ]
    everything = lines(tiny)
    assert list(everything) == [*world_lines, "B1", "B2", "B3", "B4", "B5", "B6"]
    for line in everything.values():
        assert LINE.fullmatch(str(line)), str(line)


def test_the_real_bar_is_not_met_by_the_examples(tiny: Path) -> None:
    """With the bar of ``ACCEPTANCE.md``, the counted lines fail and say why.

    :param tiny: a copy of the examples
    """
    found = lines(tiny, "world", world_tool.BAR)
    assert str(found["A1"]).startswith("A1 fails engrams=4 gezin=2")
    assert "need engrams>=240" in found["A1"].measure
    for key in ("A6", "A7", "A8", "A9", "A10"):
        assert found[key].status == "fails", str(found[key])
    assert "need>=60%" in found["A9"].measure


def test_a_schema_fault_fails_the_schema_line(tiny: Path) -> None:
    """Amount ``1.250`` and a draft brief unlike its ``from`` fail ``schema``.

    :param tiny: a copy of the examples
    """
    edit(tiny, "facts/F-house-a.toml", 'value = "18400"', 'value = "1.250"')
    edit(
        tiny, "drafts/plain-a.toml", 'brief = "Elke is planning', 'brief = "Joris plans'
    )
    found = lines(tiny, "questions")["schema"]
    assert_fails(found, "must be written like 1250")
    assert_fails(found, "brief differs from the brief of 'plain-01'")


# --- A2 --------------------------------------------------------------------------


def test_an_anchor_across_title_and_body_is_not_found(tiny: Path) -> None:
    """An anchor stands in the title alone or the body alone.

    :param tiny: a copy of the examples
    """
    edit(tiny, CARD, "# Bram Vercauteren\n\n", "")
    edit(
        tiny,
        "manifest/E-career.toml",
        'anchor = "GSM: 000 00 00 12"',
        'anchor = "Bram Vercauteren Kwelwater NV"',
    )
    assert_fails(lines(tiny, "world")["A2"], "anchor of career-002 not found")


def test_an_anchor_matches_across_line_breaks(tiny: Path) -> None:
    """White-space runs in an anchor match any white space.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "manifest/E-career.toml",
        'anchor = "my manager [[people/bram-vercauteren.md]]"',
        'anchor = "my manager [[people/bram-vercauteren.md]] since the reorganisation"',
    )
    assert lines(tiny, "world")["A2"].status == "holds"


def test_a_fact_stated_nowhere_fails_a2(tiny: Path) -> None:
    """Every fact stands in at least one engram or file.

    :param tiny: a copy of the examples
    """
    with (tiny / "facts/F-career.toml").open("a", encoding="utf-8") as facts:
        facts.write(
            '\n[[fact]]\nid = "career-003"\ndomain = "career"\n'
            'statement = "Elke has a car allowance."\nabout = ["p-elke"]\n'
            'origin = "F-career"\ndate = 2026-04-01\n'
        )
    assert_fails(lines(tiny, "world")["A2"], "career-003: stated in no engram")


def test_a_fact_listed_twice_needs_both_anchors(tiny: Path) -> None:
    """A fact listed twice in one entry has each of its anchors checked.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "manifest/E-house-a.toml",
        '  { id = "house-002", anchor = "Totaal 16.900 euro" },',
        '  { id = "house-002", anchor = "missing phrase" },\n'
        '  { id = "house-002", anchor = "Totaal 16.900 euro" },',
    )
    assert_fails(lines(tiny, "world")["A2"], "anchor of house-002 not found")


# --- A4 --------------------------------------------------------------------------

OLD_LINE = "- Geldig tot eind april."


@pytest.mark.parametrize(
    "number",
    [
        "0471-23-45-67",
        "+32 471 23 45 67",
        "0471.23.45.67",
        "0471 (23) 45 67",
        "(0471) 23 45 67",
    ],
)
def test_a_real_looking_phone_number_fails_a4(tiny: Path, number: str) -> None:
    """Every form of a real phone number is caught, brackets included.

    :param tiny: a copy of the examples
    :param number: the number written in the engram
    """
    edit(tiny, OLD_QUOTE, OLD_LINE, f"{OLD_LINE}\n- bel {number} voor een afspraak.")
    assert_fails(lines(tiny, "world")["A4"], f"{number!r} is not a phone number")


def test_a_number_beside_a_date_is_still_a_phone(tiny: Path) -> None:
    """A date joined to other digits by a hyphen is part of the number.

    :param tiny: a copy of the examples
    """
    edit(tiny, OLD_QUOTE, OLD_LINE, f"{OLD_LINE}\n- bel 0471-2026-05-20.")
    assert_fails(lines(tiny, "world")["A4"], "'0471-2026-05-20' is not a phone")


def test_dates_and_update_lines_are_no_phone_numbers(tiny: Path) -> None:
    """Dates are taken out before numbers are looked at, also after a number.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        OLD_QUOTE,
        OLD_LINE,
        f"{OLD_LINE}\n- bel 000 00 00 31, bezoek 2026-02-10 en 12/02/2026, 1.2.2026.\n"
        "- slot 2 2026-05-20, en (000 00 00 31).",
    )
    found = lines(tiny, "world")["A4"]
    assert found.status == "holds", found.items


def test_a_school_year_in_a_link_is_no_phone_number(tiny: Path) -> None:
    """A school year in a link's path is a file name, not a number in the text.

    The same year written in the text itself still fails.

    :param tiny: a copy of the examples
    """
    edit(tiny, OLD_QUOTE, OLD_LINE, f"{OLD_LINE}\n- zie [[huis/dak-2025-2026.md]].")
    found = lines(tiny, "world")["A4"]
    assert found.status == "holds", found.items
    edit(tiny, OLD_QUOTE, "- zie [[huis/dak-2025-2026.md]].", "- jaar 2025-2026.")
    assert_fails(lines(tiny, "world")["A4"], "'2025-2026' is not a phone number")


def _add_code(root: Path, value: str, anchor: str) -> None:
    """Add a code fact to the old quote, with its anchor in the manifest.

    :param root: the world folder
    :param value: the code's value
    :param anchor: its anchor
    """
    with (root / "facts/F-house-a.toml").open("a", encoding="utf-8") as facts:
        facts.write(
            '\n[[fact]]\nid = "house-006"\ndomain = "house"\n'
            f'statement = "The roof file has code {value}."\n'
            'about = ["o-leiendal"]\norigin = "F-house-a"\n'
            f'date = 2026-02-12\nvalue = "{value}"\ntype = "code"\n'
            'attribute = "roof-file-code"\n'
        )
    edit(
        root,
        "manifest/E-house-a.toml",
        '{ id = "house-001", anchor = "totaal 18.400 euro" },',
        '{ id = "house-001", anchor = "totaal 18.400 euro" },\n'
        f'  {{ id = "house-006", anchor = "{anchor}" }},',
    )


def test_a_code_anchor_is_exempt_once(tiny: Path) -> None:
    """A code's anchor is exempt where it stands, not where its digits recur.

    :param tiny: a copy of the examples
    """
    _add_code(tiny, "0471-23-45-67", "dossiercode: 0471-23-45-67")
    edit(tiny, OLD_QUOTE, OLD_LINE, f"{OLD_LINE}\n- dossiercode: 0471-23-45-67.")
    assert lines(tiny, "world")["A4"].status == "holds"
    edit(
        tiny,
        OLD_QUOTE,
        "- dossiercode: 0471-23-45-67.",
        "- dossiercode: 0471-23-45-67. bel 0471-23-45-67.",
    )
    assert_fails(lines(tiny, "world")["A4"], "'0471-23-45-67' is not a phone number")


def test_an_anchor_exempts_only_its_own_value(tiny: Path) -> None:
    """A code anchor that spans a phone number does not exempt the number.

    :param tiny: a copy of the examples
    """
    anchor = "dossiercode: ABC. bel 0471-23-45-67"
    _add_code(tiny, "ABC", anchor)
    edit(tiny, OLD_QUOTE, OLD_LINE, f"{OLD_LINE}\n- {anchor}.")
    edit(
        tiny,
        "roster.toml",
        'text = "Peilnet"',
        'text = "Peilnet"\n\n[[word]]\ntext = "ABC"',
    )
    assert_fails(lines(tiny, "world")["A4"], "'0471-23-45-67' is not a phone number")


def test_an_unlisted_name_and_wrong_mentions_fail_a4(tiny: Path) -> None:
    """A capitalised name outside the roster, and ``mentions`` that differ.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        OLD_QUOTE,
        "na het bezoek van 10 februari",
        "na het bezoek van Pieter Janssens op 10 februari",
    )
    edit(
        tiny,
        "manifest/E-career.toml",
        'mentions = ["p-bram", "o-kwelwater", "pl-leuven"]',
        'mentions = ["p-bram"]',
    )
    found = lines(tiny, "world")["A4"]
    assert_fails(found, "names not in the roster: Pieter, Janssens")
    assert_fails(found, "mentions must be ['o-kwelwater', 'p-bram', 'pl-leuven']")


def test_a_name_in_other_capitals_is_the_roster_name(tiny: Path) -> None:
    """Case counts on each word's first letter only: ``Bram VERCAUTEREN`` is Bram.

    :param tiny: a copy of the examples
    """
    edit(tiny, CARD, "Kwelwater NV, Leuven.", "Kwelwater NV, Leuven. Bram VERCAUTEREN.")
    found = lines(tiny, "world")["A4"]
    assert found.status == "holds", found.items
    assert "Bram VERCAUTEREN" in checks(tiny).name_forms(
        "personal/people/bram-vercauteren.md"
    )


def test_a_link_path_or_address_is_no_name(tiny: Path) -> None:
    """The path of a wiki link and an e-mail address do not name anyone.

    :param tiny: a copy of the examples
    """
    found = checks(tiny)
    assert found.mentioned("personal/career/one-on-one-2026-04-14.md") == set()


def test_a_capitalised_sentence_start_needs_a_lower_case_use(tiny: Path) -> None:
    """A word at a line start passes only when it is written lower case elsewhere.

    :param tiny: a copy of the examples
    """
    edit(tiny, OLD_QUOTE, OLD_LINE, f"{OLD_LINE}\n- Zinken goten nakijken.")
    found = checks(tiny)
    assert "Voorschot" not in found.unlisted_names(NEW_QUOTE.removeprefix("engrams/"))
    assert "Zinken" in found.unlisted_names("gezin/huis/dak-offerte-2026-02.md")


@pytest.mark.parametrize(
    ("written", "wanted"),
    [
        (
            "bram.vercauteren@kwelwater.be",
            "'bram.vercauteren@kwelwater.be' does not end",
        ),
        (
            "a@kwelwater.be,bram.vercauteren@kwelwater.example",
            "'a@kwelwater.be' does not end",
        ),
        (
            "a@kwelwater.be; bram.vercauteren@kwelwater.example",
            "'a@kwelwater.be' does not end",
        ),
    ],
)
def test_an_e_mail_outside_example_fails_a4(
    tiny: Path, written: str, wanted: str
) -> None:
    """Every ``@`` address ends in ``.example``, each one of a list.

    :param tiny: a copy of the examples
    :param written: the addresses written on the card
    :param wanted: a piece of the expected item
    """
    edit(tiny, CARD, "bram.vercauteren@kwelwater.example", written)
    assert_fails(lines(tiny, "world")["A4"], wanted)


OLD_REF = "gezin/huis/dak-offerte-2026-02.md"


def _review_names(root: Path, names: list[tuple[str, str]] | None) -> world_tool.Line:
    """Review the old quote with these names, and check A4.

    :param root: the world folder
    :param names: the record's names as ``(text, roster)``, or None for none
    :returns: the A4 line
    """
    entry = {
        "id": OLD_REF,
        "revision": checks(root).revision(OLD_REF),
        "verdicts": {"A3": "good"},
    }
    if names is not None:
        entry["names"] = names
    write_review(root, [entry])
    return lines(root, "world")["A4"]


def test_a_record_must_list_every_name(tiny: Path) -> None:
    """A current record lists each name as written, under its own roster id.

    :param tiny: a copy of the examples
    """
    leiendal = ("Dakwerken Leiendal", "o-leiendal")
    assert_fails(_review_names(tiny, []), "misses the name 'Dakwerken Leiendal'")
    assert_fails(_review_names(tiny, None), "review record has no names list")
    found = _review_names(tiny, [leiendal, ("Jan Peeters", "")])
    assert_fails(found, "lists 'Jan Peeters', which is not in the roster")
    found = _review_names(tiny, [("unrelated", "o-leiendal")])
    assert_fails(found, "lists 'unrelated' as 'o-leiendal'")
    assert_fails(found, "misses the name 'Dakwerken Leiendal'")
    found = _review_names(tiny, [("Dakwerken Leiendal", "p-bram")])
    assert_fails(found, "misses the name 'Dakwerken Leiendal'")
    assert _review_names(tiny, [leiendal]).status == "holds"
    assert _review_names(tiny, [("dakwerken leiendal", leiendal[1])]).status == "holds"


def test_a_record_lists_both_forms_of_one_person(tiny: Path) -> None:
    """``Bram`` and ``Bram Vercauteren`` in one note are two forms to list.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        OLD_QUOTE,
        OLD_LINE,
        f"{OLD_LINE}\n- Bram Vercauteren vroeg ernaar; Bram belt terug.",
    )
    leiendal = ("Dakwerken Leiendal", "o-leiendal")
    found = _review_names(tiny, [leiendal, ("Bram Vercauteren", "p-bram")])
    assert_fails(found, "misses the name 'Bram'")
    found = _review_names(
        tiny, [leiendal, ("Bram Vercauteren", "p-bram"), ("Bram", "p-bram")]
    )
    assert "review record" not in " ".join(found.items), found.items


# --- A6 to A10 -------------------------------------------------------------------


def test_a_fact_past_the_freeze_fails_a6(tiny: Path) -> None:
    """Facts that are not plans end on or before 30 November 2026.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "facts/F-career.toml",
        "period = [2026-04-01, 2026-11-30]",
        "period = [2026-04-01, 2026-12-31]",
    )
    found = lines(tiny, "world")["A6"]
    assert found.status == "fails"
    assert "2026-12-31" in found.measure


def test_a_repeated_or_fenced_link_counts_once(tiny: Path) -> None:
    """Links count once per target; links in code count not at all.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        ONE_ON_ONE,
        "- Next one in four weeks.",
        "- Next one in four weeks, again with [[people/bram-vercauteren.md]].\n\n"
        "```\n[[people/nobody.md]]\n```\n\nSee `[[people/nobody-else.md]]`.",
    )
    found = checks(tiny)
    ref = "personal/career/one-on-one-2026-04-14.md"
    assert found.links[ref] == ["personal/people/bram-vercauteren.md"]
    assert found.a8().status == "holds"
    edit(
        tiny,
        ONE_ON_ONE,
        "See `[[people/nobody-else.md]]`.",
        "See [[people/nobody.md]].",
    )
    assert_fails(
        checks(tiny).a8(), "link to 'personal/people/nobody.md' names no engram"
    )


def test_a_cluster_needs_three_members_and_a_rival_value(tiny: Path) -> None:
    """A9 counts a member only in a big enough cluster, against a different value.

    :param tiny: a copy of the examples
    """
    assert_fails(checks(tiny, replace(TINY, cluster_size=3)).a9(), "has 2 members")
    edit(tiny, "facts/F-house-a.toml", 'value = "16900"', 'value = "18400.0"')
    assert_fails(checks(tiny).a9(), "no fact of 'roof-quote-total' that differs")


def test_a_supersede_across_attributes_fails_a10(tiny: Path) -> None:
    """A newer fact replaces an older one only for the same attribute.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "facts/F-house-a.toml",
        'value = "16900"\ntype = "amount"\nattribute = "roof-quote-total"',
        'value = "16900"\ntype = "amount"\nattribute = "roof-quote-sum"',
    )
    found = lines(tiny, "world")["A10"]
    assert_fails(found, "house-002: has another attribute than house-001")
    assert_fails(found, "without a changed fact anchored in both")


def test_a_new_value_below_its_update_line_fails_a10(tiny: Path) -> None:
    """The new value stands on the update line itself.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        NEW_QUOTE,
        "**Update 2026-05-20:** voorschot verlaagd naar 25%, na ons telefoontje.",
        "**Update 2026-05-20:** na ons telefoontje.\n- voorschot verlaagd naar 25%.",
    )
    assert_fails(lines(tiny, "world")["A10"], "no '**Update 2026-05-20:**' line")


def test_an_update_line_on_another_day_fails_a10(tiny: Path) -> None:
    """The update line's date is the new fact's start.

    :param tiny: a copy of the examples
    """
    edit(tiny, "manifest/E-house-a.toml", "line = 2026-05-20", "line = 2026-05-21")
    edit(tiny, NEW_QUOTE, "**Update 2026-05-20:**", "**Update 2026-05-21:**")
    assert_fails(lines(tiny, "world")["A10"], "line 2026-05-21 is not the start")


def test_an_update_that_repeats_the_old_value_fails_a10(tiny: Path) -> None:
    """The new anchor of an update must not show the old value instead.

    :param tiny: a copy of the examples
    """
    edit(tiny, NEW_QUOTE, "voorschot verlaagd naar 25%", "voorschot blijft 30%")
    edit(
        tiny,
        "manifest/E-house-a.toml",
        'anchor = "voorschot verlaagd naar 25%"',
        'anchor = "voorschot blijft 30%"',
    )
    assert_fails(lines(tiny, "world")["A10"], "shows the old value, not the new")


def test_a_replacement_missing_from_the_manifest_fails_a10(tiny: Path) -> None:
    """The relation block and the manifest name the same replaced pairs.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "manifest/E-house-a.toml",
        'replaces = ["gezin/huis/dak-offerte-2026-02.md"]\n',
        "",
    )
    assert_fails(lines(tiny, "world")["A10"], "in its block, not in the manifest")


# --- malformed input and stages (review round 2) -----------------------------------


def test_malformed_input_fails_lines_and_exits_1(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Fields of the wrong type fail lines; ``validate`` still prints them all.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    edit(tiny, "facts/F-career.toml", 'about = ["p-elke", "p-bram"]', "about = [[]]")
    edit(
        tiny,
        "manifest/E-career.toml",
        'facts = [\n  { id = "career-001", anchor = "my manager [[people/bram-vercauteren.md]]" },\n]',
        "facts = 1",
    )
    edit(
        tiny,
        "facts/F-house-a.toml",
        'date = 2026-02-12\nvalue = "18400"',
        'date = 2026-02-12T10:00:00\nvalue = "18400"',
    )
    code = world_tool.main(["--world", str(tiny), "validate", "--stage", "questions"])
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert [line.split()[0] for line in out] == [
        "schema",
        *[f"A{n}" for n in range(1, 12)],
        "B1",
        "B2",
        "B3",
        "B4",
        "B5",
    ]
    for line in out:
        assert LINE.fullmatch(line), line
    assert out[0].startswith("schema fails")
    found = lines(tiny, "world")
    assert_fails(found["A2"], "personal/career/one-on-one-2026-04-14.md: the manifest")
    assert_fails(found["A2"], "house-001: needs a date or a period")


def test_a_parse_error_counts_from_its_own_stage(tiny: Path) -> None:
    """A broken question file fails ``questions``, not ``roster``.

    :param tiny: a copy of the examples
    """
    (tiny / "questions" / "broken.toml").write_text("[[question]\n")
    assert problems(tiny, "roster") == []
    assert problems(tiny, "world") == []
    assert_caught(problems(tiny, "questions"), "questions/broken.toml: not valid TOML")


# --- A1 and A2 (review round 2) -----------------------------------------------------


def test_a1_counts_only_text_files_and_plans_a_personal_space(tiny: Path) -> None:
    """A PDF is no file for A1; a plan with no personal engram fails.

    :param tiny: a copy of the examples
    """
    (tiny / "files/gezin/scan.pdf").write_bytes(b"%PDF-1.4\n")
    found = checks(tiny, replace(TINY, files=2)).a1()
    assert found.status == "fails"
    assert "files=1" in found.measure
    for path in (
        "personal/career/one-on-one-2026-04-14.md",
        "personal/people/bram-vercauteren.md",
    ):
        edit(
            tiny,
            "outline/F-career.toml",
            f'ref = "{path}"',
            f'ref = "gezin/{path.split("/", 1)[1]}"',
        )
    planned = lines(tiny, "facts")["A1"]
    assert planned.status == "fails"
    assert "personal=0" in planned.measure


def test_a2_needs_every_fact_field(tiny: Path) -> None:
    """A fact without a statement fails A2, not only the schema line.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "facts/F-career.toml",
        'statement = "Bram Vercauteren\'s mobile number is 000 00 00 12."\n',
        "",
    )
    assert_fails(lines(tiny, "world")["A2"], "career-002: has no statement")


# --- A7 (review round 2) ------------------------------------------------------------


def test_a7_checks_language_labels_against_the_text(tiny: Path) -> None:
    """A note labelled Dutch but written in English does not count as Dutch.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "manifest/E-career.toml",
        'kind = "meet"\nlanguage = "en"',
        'kind = "meet"\nlanguage = "nl"',
    )
    found = lines(tiny, "world")["A7"]
    assert_fails(found, "labelled 'nl', but written in 'en'")


def test_a7_a_log_needs_dated_entries(tiny: Path) -> None:
    """A note labelled ``log`` counts as one only with lines that start with a date.

    :param tiny: a copy of the examples
    """
    edit(tiny, "manifest/E-career.toml", 'kind = "meet"', 'kind = "log"')
    assert_fails(
        lines(tiny, "world")["A7"], "a log needs 2 lines that start with a date"
    )
    edit(
        tiny,
        ONE_ON_ONE,
        "- Next one in four weeks.",
        "- Next one in four weeks.\n\n2026-04-20: sync moved.\n- 12 mei: sync again.",
    )
    assert lines(tiny, "world")["A7"].status == "holds"


def test_a7_counts_words_not_markup() -> None:
    """HTML entities, tags and Markdown marks are no words; a link is one."""
    assert world_tool.count_words("a &nbsp; b <br> - ## [[x.md]] **c**") == 4


@pytest.mark.parametrize(
    ("change", "holds"),
    [
        ({"median_words": (36, 37)}, True),
        ({"median_words": (37, 1000)}, False),
        ({"median_words": (0, 36)}, False),
        ({"long_words": 45, "long_share": 0.25}, True),
        ({"long_words": 45, "long_share": 0.5}, False),
        ({"short_words": 20, "short_share": 0.25}, True),
        ({"short_words": 20, "short_share": 0.5}, False),
        ({"language_share": 0.5}, True),
        ({"language_share": 0.6}, False),
        ({"per_kind": 1, "kinds": 2}, True),
        ({"per_kind": 2, "kinds": 1}, True),
        ({"per_kind": 2, "kinds": 2}, False),
    ],
)
def test_a7_each_bound_both_ways(tiny: Path, change: dict, holds: bool) -> None:
    """Each bound of A7 holds and fails on its own; lengths are 12, 35, 38, 49.

    :param tiny: a copy of the examples
    :param change: the bar changed from the tiny one
    :param holds: whether A7 holds then
    """
    found = checks(tiny, replace(TINY, **change)).a7()
    assert (found.status == "holds") == holds, str(found)


# --- A8 (review round 2) ------------------------------------------------------------


def test_a8_names_a_link_without_a_path_and_skips_a_self_link(tiny: Path) -> None:
    """``[[gezin:]]`` fails A8; a link to the engram itself is not counted.

    :param tiny: a copy of the examples
    """
    ref = "personal/career/one-on-one-2026-04-14.md"
    edit(
        tiny,
        ONE_ON_ONE,
        "- Next one in four weeks.",
        "- Next one in four weeks. [[career/one-on-one-2026-04-14.md]]",
    )
    assert checks(tiny).links[ref] == ["personal/people/bram-vercauteren.md"]
    edit(tiny, ONE_ON_ONE, "in four weeks.", "in four weeks. [[gezin:]]")
    assert_fails(checks(tiny).a8(), f"{ref}: link [[gezin:]] names no path")


def test_a_shared_engram_writes_links_without_a_space_name(tiny: Path) -> None:
    """Reef drops a space-named link from a shared engram whose target comes later.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        NEW_QUOTE,
        "Vervangt [[huis/dak-offerte-2026-02.md]]",
        "Vervangt [[gezin:huis/dak-offerte-2026-02.md]]",
    )
    assert_caught(problems(tiny, "world"), "writes its links without a space name")


# --- A9 (review round 2) ------------------------------------------------------------


def test_a9_rivals_share_the_words_of_their_fact(tiny: Path) -> None:
    """Partners must word the differing fact alike, not only differ in value.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "manifest/E-house-a.toml",
        '{ id = "house-001", anchor = "totaal 18.400 euro" }',
        '{ id = "house-001", anchor = "18.400" }',
    )
    assert_fails(
        checks(tiny).a9(),
        "that differs from gezin/huis/dak-offerte-2026-05.md in shared words",
    )


def test_a9_a_small_cluster_is_reported_but_does_not_fail(tiny: Path) -> None:
    """A two-note cluster does not count, and does not fail A9 by itself.

    :param tiny: a copy of the examples
    """
    found = checks(tiny, replace(TINY, cluster_size=3, clustered_share=0)).a9()
    assert found.status == "holds", str(found)
    assert any("so it does not count" in item for item in found.items)


# --- A10 (review round 2) -----------------------------------------------------------


def test_a10_refuses_a_change_of_type(tiny: Path) -> None:
    """The same number as ``amount`` and as ``number`` is no change of value.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "facts/F-house-a.toml",
        'value = "16900"\ntype = "amount"',
        'value = "18400"\ntype = "number"',
    )
    assert_fails(
        lines(tiny, "world")["A10"], "house-002: has another type than house-001"
    )


def test_a10_equal_decimals_are_no_change(tiny: Path) -> None:
    """``30`` and ``30.0`` are the same value, so the update is no change.

    :param tiny: a copy of the examples
    """
    edit(tiny, "facts/F-house-a.toml", 'value = "25"', 'value = "30.0"')
    assert_fails(lines(tiny, "world")["A10"], "has the same value as house-003")


def test_a10_an_update_line_in_code_does_not_count(tiny: Path) -> None:
    """An update line inside a code fence is an example, not an update.

    :param tiny: a copy of the examples
    """
    line = "**Update 2026-05-20:** voorschot verlaagd naar 25%, na ons telefoontje."
    edit(tiny, NEW_QUOTE, line, f"```\n{line}\n```")
    assert_fails(lines(tiny, "world")["A10"], "no '**Update 2026-05-20:**' line")


def test_a10_the_replacing_engram_is_newer(tiny: Path) -> None:
    """A replacing engram dated before the one it replaces fails A10.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "manifest/E-house-a.toml",
        'date = 2026-05-08\ncluster = "offerte"',
        'date = 2026-02-11\ncluster = "offerte"',
    )
    assert_fails(lines(tiny, "world")["A10"], "but is not dated after it")


def test_a_relation_block_that_names_a_target_twice_is_caught(tiny: Path) -> None:
    """Reef keeps a doubled target once; the world names it once.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        NEW_QUOTE,
        "replaces: [[huis/dak-offerte-2026-02.md]]",
        "replaces: [[huis/dak-offerte-2026-02.md]], [[huis/dak-offerte-2026-02.md]]",
    )
    assert_caught(problems(tiny, "world"), "names 'huis/dak-offerte-2026-02.md' twice")


# --- (J) lines -------------------------------------------------------------------


def test_judged_lines_need_current_good_records(tiny: Path) -> None:
    """A3, A5 and A11 hold on current records; an edit makes them stale.

    :param tiny: a copy of the examples
    """
    found = lines(tiny, "world")
    for key in ("A3", "A5", "A11"):
        assert_fails(found[key], "no " + key + " review")
    review_all(tiny, {"A3": "good", "A5": "good", "A11": "good"})
    found = lines(tiny, "world")
    for key in ("A3", "A5", "A11", "A4"):
        assert found[key].status == "holds", (str(found[key]), found[key].items)
    edit(tiny, OLD_QUOTE, OLD_LINE, "- Geldig tot eind mei.")
    found = lines(tiny, "world")
    for key in ("A3", "A5", "A11"):
        assert found[key].status == "stale", str(found[key])


def test_a_bad_verdict_or_another_reviewer_fails(tiny: Path) -> None:
    """A11 allows no ``bad``; A3 no ``fix``; records name both models.

    :param tiny: a copy of the examples
    """
    review_all(tiny, {"A3": "fix", "A5": "good", "A11": "bad"})
    found = lines(tiny, "world")
    assert found["A3"].status == "fails"
    assert found["A5"].status == "holds"
    assert found["A11"].status == "fails"
    review_all(tiny, {"A3": "good", "A5": "good", "A11": "good"}, reviewer="someone")
    assert_fails(lines(tiny, "world")["A5"], "reviewer gpt-6.2-sol")


def test_b5_counts_only_with_the_current_snapshot(tiny: Path) -> None:
    """A question's record binds to the corpus as it is now.

    :param tiny: a copy of the examples
    """
    review_all(tiny, {"B5": "good"})
    assert lines(tiny, "questions")["B5"].status == "stale"
    digest = checks(tiny).snapshot["digest"]
    review_all(tiny, {"B5": "good"}, snapshot=digest)
    found = lines(tiny, "questions")["B5"]
    assert found.status == "holds", (str(found), found.items)
    review_all(tiny, {"B5": "bad"}, snapshot=digest)
    assert lines(tiny, "questions")["B5"].status == "fails"


def _review_linked(root: Path, points: dict[str, str], verdict: str) -> None:
    """Write a round-3 record of ``linked-01`` with its five points.

    :param root: the world folder
    :param points: the points that are not good
    :param verdict: the B5 verdict
    """
    found = checks(root)
    marks = {point: points.get(point, "good") for point in world_schema.POINTS}
    text = [
        'unit = "linked"',
        "round = 3",
        f'writer = "{world_schema.WRITER}"',
        f'reviewer = "{world_schema.REVIEWER}"',
        "date = 2026-11-29",
        f'snapshot = "{found.snapshot["digest"]}"',
        "",
        "[[item]]",
        'id = "linked-01"',
        f'revision = "{found.revision("linked-01")}"',
        f'verdicts = {{ B5 = "{verdict}" }}',
        'reason = "B5 Fits."',
        "",
        "[[item.points]]",
        *(f'{point} = "{mark}"' for point, mark in marks.items()),
        "",
    ]
    (root / "reviews" / "linked-r3.toml").write_text("\n".join(text), encoding="utf-8")


@pytest.mark.parametrize(
    ("points", "verdict", "overrides", "status", "aside"),
    [
        ({"fits": "fix"}, "fix", True, "holds", 1),
        ({"fits": "bad"}, "bad", True, "holds", 1),
        ({"fits": "fix"}, "fix", False, "fails", 0),
        ({"fits": "fix", "true": "fix"}, "fix", True, "fails", 1),
        ({"true": "fix"}, "fix", True, "fails", 0),
        ({}, "good", True, "holds", 0),
    ],
)
def test_b5_counts_a_point_the_owner_overruled_as_good(
    tiny: Path,
    points: dict[str, str],
    verdict: str,
    overrides: bool,
    status: str,
    aside: int,
) -> None:
    """Ruling 14: ``reviews/overrides.toml`` sets aside one point of one item.

    The example sets aside ``fits`` of ``linked-01`` by ruling 10. Any other
    point still counts as the reviewer marked it, and the line says how many
    points were set aside.

    :param tiny: a copy of the examples
    :param points: the points of the record that are not good
    :param verdict: the record's B5 verdict
    :param overrides: whether the overrides file stays
    :param status: B5's status
    :param aside: the points set aside
    """
    if not overrides:
        (tiny / world_schema.OVERRIDES).unlink()
    review_all(tiny, {"B5": "good"}, snapshot=checks(tiny).snapshot["digest"])
    _review_linked(tiny, points, verdict)
    line = lines(tiny, "questions")["B5"]
    assert line.status == status, (str(line), line.items)
    assert line.measure.endswith(f" points set aside by a ruling={aside}"), str(line)


def test_the_overrides_hold_ruling_10() -> None:
    """Ruling 14 starts the file with ruling 10's three linked questions, point Fits."""
    world = world_schema.load_world(EXAMPLES.parent)
    assert {
        (r.data["item"], r.data["point"], r.data["ruling"]) for r in world.overrides
    } == {
        ("linked-04", "fits", 10),
        ("linked-06", "fits", 10),
        ("linked-14", "fits", 10),
    }
    assert world_tool.Checks(world).overrides == {
        "linked-04": {"fits": 10},
        "linked-06": {"fits": 10},
        "linked-14": {"fits": 10},
    }
    assert not [
        p
        for p in world_schema.check_schema(world, "questions")
        if p.where == world_schema.OVERRIDES
    ]


# --- B1 to B4 --------------------------------------------------------------------


def test_b1_traces_each_question_to_its_facts(tiny: Path) -> None:
    """Facts, expected items and the check phrase must fit together.

    :param tiny: a copy of the examples
    """
    edit(
        tiny, "questions/plain-a.toml", 'check = "16.900 euro"', 'check = "16900 euro"'
    )
    edit(
        tiny,
        "questions/file.toml",
        'ref = "gezin/file/dak-offerte-2026-05-details.html"\nfacts = ["house-700"]',
        'ref = "gezin/file/dak-offerte-2026-05-details.html"\nfacts = ["house-701"]',
    )
    edit(
        tiny,
        "questions/linked.toml",
        'ref = "personal/career/one-on-one-2026-04-14.md"\nfacts = ["career-001"]',
        'ref = "personal/career/one-on-one-2026-04-14.md"\nfacts = ["career-002"]',
    )
    found = lines(tiny, "questions")["B1"]
    assert_fails(found, "plain-a-01: check '16900 euro' stands in no expected item")
    assert_fails(found, "file-01: the expected items' facts together differ")
    assert_fails(
        found,
        "linked-01: personal/career/one-on-one-2026-04-14.md does not state career-002",
    )
    assert_fails(found, "linked-01: expects [role engram with the bridge fact")


def test_b1_refuses_a_fact_that_does_not_exist(tiny: Path) -> None:
    """A question that names an unknown fact id fails, even when stated.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "questions/plain-a.toml",
        'facts = ["house-002"]\ncheck',
        'facts = ["house-002", "house-999"]\ncheck',
    )
    edit(
        tiny,
        "questions/plain-a.toml",
        'ref = "gezin/huis/dak-offerte-2026-05.md"\nfacts = ["house-002"]',
        'ref = "gezin/huis/dak-offerte-2026-05.md"\nfacts = ["house-002", "house-999"]',
    )
    edit(
        tiny,
        "manifest/E-house-a.toml",
        '  { id = "house-002", anchor = "Totaal 16.900 euro" },',
        '  { id = "house-002", anchor = "Totaal 16.900 euro" },\n'
        '  { id = "house-999", anchor = "Totaal 16.900 euro" },',
    )
    assert_fails(
        lines(tiny, "questions")["B1"], "plain-a-01: names house-999, which is no fact"
    )


def test_b1_refuses_a_text_twice(tiny: Path) -> None:
    """No question text occurs twice.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "questions/file.toml",
        'text = "Wat rekent Leiendal voor de nieuwe dakgoten?"',
        'text = "Hoeveel kost de laatste offerte voor het dak in totaal?"',
    )
    assert_fails(lines(tiny, "questions")["B1"], "its text occurs more than once")


QUESTION = """
[[question]]
id = "{id}"
slot = "{id}"
family = "{family}"
language = "nl"
text = "{text}"
why = "Test."
facts = ["{fact}"]
check = "{check}"
near = ["gezin/huis/dak-offerte-2026-02.md"]

[[question.expect]]
ref = "{ref}"
facts = ["{fact}"]
"""


def add_question(root: Path, **fields: str) -> None:
    """Add one question to ``questions/extra.toml``.

    :param root: the world folder
    :param fields: ``id``, ``family``, ``text``, ``fact``, ``check`` and ``ref``
    """
    path = root / "questions" / "extra.toml"
    before = path.read_text(encoding="utf-8") if path.is_file() else ""
    path.write_text(before + QUESTION.format(**fields), encoding="utf-8")


def test_b2_updated_and_replaced_need_the_right_engram(tiny: Path) -> None:
    """``updated`` asks a checked update's new value; ``replaced`` the newer engram.

    :param tiny: a copy of the examples
    """
    old, new = "gezin/huis/dak-offerte-2026-02.md", "gezin/huis/dak-offerte-2026-05.md"
    add_question(
        tiny,
        id="up-good",
        family="updated",
        text="Welk voorschot nu?",
        fact="house-004",
        check="25%",
        ref=new,
    )
    add_question(
        tiny,
        id="up-bad",
        family="updated",
        text="Wat kostte het eerst?",
        fact="house-001",
        check="18.400 euro",
        ref=old,
    )
    add_question(
        tiny,
        id="re-good",
        family="replaced",
        text="Wat kost het dak?",
        fact="house-002",
        check="16.900 euro",
        ref=new,
    )
    add_question(
        tiny,
        id="re-bad",
        family="replaced",
        text="Wat kost het oude dak?",
        fact="house-001",
        check="18.400 euro",
        ref=old,
    )
    found = checks(tiny).b2()
    assert_fails(found, "up-bad: asks no new value of a checked update")
    assert_fails(found, "re-bad: expects no engram that replaces another")
    assert not any(i.startswith(("up-good", "re-good")) for i in found.items), (
        found.items
    )


def test_b2_a_role_term_beside_the_name_elsewhere_fails(tiny: Path) -> None:
    """Only the role engram may hold both a role term and the target.

    :param tiny: a copy of the examples
    """
    edit(
        tiny, OLD_QUOTE, OLD_LINE, f"{OLD_LINE}\n- Te bespreken met mijn manager Bram."
    )
    edit(tiny, CARD, "Kwelwater NV, Leuven.", "Kwelwater NV, Leuven. My manager.")
    edit(
        tiny,
        "questions/linked.toml",
        "text = \"What's my manager's mobile number again?\"",
        "text = \"What's Bram's mobile number again?\"",
    )
    found = checks(tiny).b2()
    assert_fails(
        found, "gezin/huis/dak-offerte-2026-02.md holds a role term and the target"
    )
    assert_fails(
        found, "the card personal/people/bram-vercauteren.md holds a role term"
    )
    assert_fails(found, "linked-01: the question holds no role term")
    assert_fails(found, "linked-01: the question names the target")


def test_b2_family_rules(tiny: Path) -> None:
    """Follow-up, cross-language, change of subject, two engrams and paraphrase.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "questions/follow_up-a.toml",
        'text = "En hoeveel voorschot moeten we betalen?"',
        'text = "En hoeveel voorschot vraagt de offerte?"',
    )
    found = checks(tiny).b2()
    assert_fails(found, "follow_up-a-01-2: names offerte of the title")
    edit(
        tiny,
        "questions/follow_up-a.toml",
        'family = "follow_up"',
        'family = "change_of_subject"',
    )
    edit(tiny, "questions/plain-a.toml", 'family = "plain"', 'family = "paraphrase"')
    edit(tiny, "questions/file.toml", 'family = "file"', 'family = "two_engrams"')
    add_question(
        tiny,
        id="cross",
        family="cross_language",
        text="How much is the roof?",
        fact="house-002",
        check="16.900 euro",
        ref="gezin/huis/dak-offerte-2026-05.md",
    )
    edit(tiny, "questions/extra.toml", 'language = "nl"', 'language = "en"')
    add_question(
        tiny,
        id="cross-nl",
        family="cross_language",
        text="Wat kost het dak?",
        fact="house-002",
        check="16.900 euro",
        ref="gezin/huis/dak-offerte-2026-05.md",
    )
    found = checks(tiny).b2()
    assert_fails(found, "follow_up-a-01-2: shares an expected item with turn one")
    assert_fails(found, "follow_up-a-01-2: shares a domain with turn one")
    assert_fails(
        found, "plain-a-01: shares dak, offerte with the title or file name of its"
    )
    assert_fails(found, "file-01: expects exactly two engrams")
    assert_fails(
        found, "cross-nl: gezin/huis/dak-offerte-2026-05.md is in the question's"
    )
    assert not any(i.startswith("cross:") for i in found.items), found.items


QUOTE_REF = "gezin/huis/dak-offerte-2026-05.md"
DETAILS_REF = "gezin/file/dak-offerte-2026-05-details.html"


@pytest.mark.parametrize(
    ("text", "ref", "named"),
    [
        ("Hoeveel is het voorschot in totaal?", QUOTE_REF, ""),
        ("Wat kost de offerte?", QUOTE_REF, "offerte"),
        ("Wat kost het werk in 2026?", QUOTE_REF, ""),
        ("Wat kost het in mei?", QUOTE_REF, "mei"),
        ("Hoeveel kosten de dakgoten?", DETAILS_REF, ""),
        ("Waar staan de details?", DETAILS_REF, "details"),
    ],
)
def test_b2_plain_and_paraphrase_go_by_title_and_file_name(
    tiny: Path, text: str, ref: str, named: str
) -> None:
    """Ruling 9: only words of the title and file name count; body and numbers not.

    :param tiny: a copy of the examples
    :param text: the question
    :param ref: the expected item
    :param named: the word it shares with the title or file name, or ``""``
    """
    for family in ("plain", "paraphrase"):
        add_question(
            tiny,
            id=family,
            family=family,
            text=text,
            fact="house-002",
            check="x",
            ref=ref,
        )
    items = [
        i for i in checks(tiny).b2().items if i.startswith(("plain:", "paraphrase:"))
    ]
    if named:
        assert items == [
            f"paraphrase: shares {named} with the title or file name of its answer"
        ]
    else:
        assert items == [
            "plain: shares no word with the title or file name of its answer"
        ]


def test_b2_words_too_common_to_name_a_note_do_not_count(tiny: Path) -> None:
    """Ruling 9: stop words shared with a title do not make a question plain.

    The held draft of ``paraphrase-a-17`` shares only "voor" and "de" with
    the title "Checklist voor de dakwerken": it asks by description, so it is
    ``paraphrase``. A word as plain as "dakwerken" names the note.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        f"engrams/{QUOTE_REF}",
        'title = "Offerte dak, mei 2026"',
        'title = "Checklist voor de dakwerken"',
    )
    texts = {
        "para": "Tegen wanneer moeten we bij de stad de parkeerplaats voor de "
        "container aanvragen?",
        "named": "Wat staat er op de checklist voor de container?",
    }
    for key, text in texts.items():
        add_question(
            tiny,
            id=key,
            family="paraphrase",
            text=text,
            fact="house-002",
            check="x",
            ref=QUOTE_REF,
        )
    items = [i for i in checks(tiny).b2().items if i.startswith(("para:", "named:"))]
    assert items == [
        "named: shares checklist with the title or file name of its answer"
    ]


def test_plain_and_paraphrase_slots_are_one_pool(tiny: Path) -> None:
    """Ruling 9: a plain slot holds a paraphrase; other families still match.

    :param tiny: a copy of the examples
    """
    edit(tiny, "questions/plain-a.toml", 'family = "plain"', 'family = "paraphrase"')
    assert problems(tiny, "questions") == []
    edit(tiny, "slots/Q0-1.toml", 'family = "plain"', 'family = "identifier"')
    assert_caught(problems(tiny, "questions"), "family differs from its slot's")


def test_records_of_dropped_questions_are_counted_not_failed(tiny: Path) -> None:
    """Ruling 12: a record of a question that has only a draft is history.

    The id must be a question id of a unit with a drafts file, and the record
    that names it must be that unit's own. A draft holds no question id, so
    two numbers of one unit cannot be told apart. A live question is not
    counted; another unit's id, or an id named in another unit's record,
    still fails.

    :param tiny: a copy of the examples
    """
    record = (tiny / "reviews" / "follow_up-a-r1.toml").read_text(encoding="utf-8")
    plain = record.replace('unit = "follow_up-a"', 'unit = "plain-a"').replace(
        'id = "follow_up-a-01"', 'id = "plain-a-07"'
    )
    (tiny / "reviews" / "plain-a-r1.toml").write_text(plain, encoding="utf-8")
    assert problems(tiny, "questions") == []
    schema = lines(tiny, "questions")["schema"]
    assert str(schema) == (
        "schema holds problems=0 need=0 review items of dropped questions=1"
        " review entries of dropped or renamed ids=0"
    )
    edit(tiny, "reviews/plain-a-r1.toml", 'id = "plain-a-07"', 'id = "plain-a-01"')
    assert "dropped questions=0 " in lines(tiny, "questions")["schema"].measure
    for wrong in ("plain-a-x7", "plain-b-07"):
        edit(tiny, "reviews/plain-a-r1.toml", 'id = "plain-a-01"', f'id = "{wrong}"')
        assert_caught(problems(tiny, "questions"), "names no item of the world")
        edit(tiny, "reviews/plain-a-r1.toml", f'id = "{wrong}"', 'id = "plain-a-01"')
    edit(
        tiny,
        "reviews/follow_up-a-r1.toml",
        'id = "follow_up-a-01"',
        'id = "plain-a-07"',
    )
    assert_caught(problems(tiny, "questions"), "names no item of the world")


def test_a_listed_dropped_id_is_accepted_and_counted(tiny: Path) -> None:
    """Ruling 16: a record entry that names a listed dropped id is history.

    An id that is not listed still fails.

    :param tiny: a copy of the examples
    """
    record = "reviews/follow_up-a-r1.toml"
    edit(tiny, record, 'id = "follow_up-a-01"', 'id = "l-09"')
    assert problems(tiny, "questions") == []
    schema = lines(tiny, "questions")["schema"]
    assert schema.status == "holds"
    assert schema.measure.endswith(" review entries of dropped or renamed ids=1")
    assert world_schema.history_items(world_schema.load_world(tiny)) == [
        (record, "l-09")
    ]
    edit(tiny, record, 'id = "l-09"', 'id = "l-10"')
    assert_caught(problems(tiny, "questions"), "[l-10]: names no item of the world")
    assert lines(tiny, "questions")["schema"].measure.endswith("ids=0")


def test_a_listed_old_roster_id_is_accepted_and_counted(tiny: Path) -> None:
    """Ruling 16: a ``names`` entry may use a listed old roster id.

    An old id that is not listed still fails, at every stage.

    :param tiny: a copy of the examples
    """
    record = "reviews/E-house-a-r1.toml"
    edit(
        tiny,
        record,
        'reason = "Reads like a household note; every amount is in the fact base."\n'
        "names = [\n"
        '  { text = "Dakwerken Leiendal", roster = "o-leiendal" },',
        'reason = "Reads like a household note; every amount is in the fact base."\n'
        "names = [\n"
        '  { text = "Heverlee", roster = "pl-heverlee" },',
    )
    for stage in ("roster", "questions"):
        assert problems(tiny, stage) == []
    schema = lines(tiny, "questions")["schema"]
    assert schema.measure.endswith(" review entries of dropped or renamed ids=1")
    edit(tiny, record, 'roster = "pl-heverlee"', 'roster = "pl-wilsele"')
    assert_caught(problems(tiny, "roster"), "names: 'pl-wilsele' is no roster id")


def test_the_history_holds_ruling_16() -> None:
    """Ruling 16 starts the file with three dropped ids and one renamed id."""
    world = world_schema.load_world(EXAMPLES.parent)
    assert {(r.data["id"], r.data["where"]) for r in world.dropped} == {
        ("work-065", "reviews/F-work-a-responses.md, round 1"),
        ("l-08", "ruling 6"),
        ("l-17", "ruling 6"),
    }
    assert [(r.data["old"], r.data["new"], r.data["where"]) for r in world.renamed] == [
        ("pl-brussels-airport", "pl-zaventem", "reviews/X-b-responses.md, round 4")
    ]
    assert not [
        p
        for p in world_schema.check_schema(world, "questions")
        if p.where == world_schema.HISTORY
    ]


def test_the_smallest_sizes_follow_rulings_9_and_10() -> None:
    """``paraphrase`` needs 20 and ``linked`` 8; the others are as before."""
    assert world_tool.MINIMA["paraphrase"] == 20
    assert world_tool.MINIMA["linked"] == 8
    assert world_tool.MINIMA["plain"] == 40
    assert dict(world_tool.BAR.minima) == world_tool.MINIMA


# --- the code family (ruling 21) ---------------------------------------------------

CODE_TEXT = (
    "Leiendal mailt over offerte 2026-117. Wat rekenen ze daarin voor de stelling?"
)


def test_code_is_a_family_of_at_least_15() -> None:
    """Ruling 21: ``code`` is a family, and B3 needs 15 of it."""
    assert "code" in world_schema.FAMILIES
    assert world_tool.MINIMA["code"] == 15
    assert dict(world_tool.BAR.minima)["code"] == 15


def test_the_examples_hold_a_code_question_on_a_code_slot() -> None:
    """The examples have a code slot in batch Q0-9 and a code question on it."""
    world = world_schema.load_world(EXAMPLES)
    [slot] = [row for row in world.slots if row.data["family"] == "code"]
    assert slot.source == "slots/Q0-9.toml"
    [question] = [row for row in world.questions if row.data["family"] == "code"]
    assert question.data["slot"] == slot.id


def test_a_code_question_sits_on_a_code_slot(tiny: Path) -> None:
    """A code slot holds only a code question, and a code question only a code slot.

    :param tiny: a copy of the examples
    """
    edit(tiny, "questions/code.toml", 'slot = "code-01"', 'slot = "file-01"')
    assert_caught(problems(tiny, "questions"), "family differs from its slot's, 'file'")
    edit(tiny, "questions/code.toml", 'slot = "file-01"', 'slot = "code-01"')
    edit(tiny, "questions/code.toml", 'family = "code"', 'family = "file"')
    assert_caught(problems(tiny, "questions"), "family differs from its slot's, 'code'")


def test_b2_code_holds_on_the_example(tiny: Path) -> None:
    """The example code question meets every B2 rule of its family.

    :param tiny: a copy of the examples
    """
    found = checks(tiny).b2()
    assert not [item for item in found.items if item.startswith("code-01:")], found


@pytest.mark.parametrize(
    ("old", "new", "wanted"),
    [
        (
            CODE_TEXT,
            "Leiendal mailt over hun offerte. Wat rekenen ze voor de stelling?",
            "code-01: holds no word that reef.codes takes for a code",
        ),
        (
            "offerte 2026-117.",
            "offerte 2026-118.",
            "code-01: no expected item holds 2026-118",
        ),
        (
            "offerte 2026-117.",
            "offerte 026-117.",
            "code-01: no expected item holds 026-117",
        ),
        (
            'check = "900 euro"',
            'check = "2026-117"',
            "code-01: the check phrase '2026-117' is the code itself",
        ),
    ],
)
def test_b2_code_catches_each_fault(
    tiny: Path, old: str, new: str, wanted: str
) -> None:
    """No code, a code no expected item holds as a whole word, or the code as answer.

    :param tiny: a copy of the examples
    :param old: text in the example question
    :param new: what replaces it
    :param wanted: a piece of the B2 item
    """
    path = tiny / "questions" / "code.toml"
    path.write_text(path.read_text(encoding="utf-8").replace(old, new))
    assert_fails(checks(tiny).b2(), wanted)


def test_a_code_slot_brief_names_the_code(tiny: Path) -> None:
    """The writer reads only the brief, so a code slot's brief names the code.

    :param tiny: a copy of the examples
    """
    assert not [p for p in problems(tiny, "questions") if "code-01" in p]
    edit(tiny, "slots/Q0-9.toml", "quote 2026-117 in", "quote number in")
    assert_caught(
        problems(tiny, "questions"),
        "a code slot's brief names the code Elke has in front of her",
    )


def test_b2_code_needs_a_code_of_the_slot_brief(tiny: Path) -> None:
    """The question types a code its slot's brief names, not another one.

    :param tiny: a copy of the examples
    """
    edit(tiny, "files/gezin/dak-offerte-2026-05-details.html", "<p>W", "<p>DW-117. W")
    edit(tiny, "questions/code.toml", "offerte 2026-117.", "dossier DW-117.")
    assert_fails(
        checks(tiny).b2(), "code-01: types no code that its slot's brief names"
    )


def test_b2_code_holds_on_an_expected_engram(tiny: Path) -> None:
    """A code question may expect an engram: Bram's card holds his e-mail address.

    :param tiny: a copy of the examples
    """
    address = "bram.vercauteren@kwelwater.example"
    edit(
        tiny,
        "slots/Q0-9.toml",
        "the roofer's quote 2026-117 in front of her",
        f"a mail from {address} in front of her",
    )
    edit(
        tiny,
        "questions/code.toml",
        CODE_TEXT,
        f"Ik kreeg een mail van {address}. Wat is zijn gsm-nummer?",
    )
    edit(tiny, "questions/code.toml", 'check = "900 euro"', 'check = "000 00 00 12"')
    edit(
        tiny,
        "questions/code.toml",
        'ref = "gezin/file/dak-offerte-2026-05-details.html"',
        'ref = "personal/people/bram-vercauteren.md"',
    )
    path = tiny / "questions" / "code.toml"
    path.write_text(
        path.read_text(encoding="utf-8").replace('"house-701"', '"career-002"'),
        encoding="utf-8",
    )
    found = checks(tiny).b2()
    assert not [item for item in found.items if item.startswith("code-01:")], found


def test_complete_b3_counts_the_code_family(tiny: Path) -> None:
    """Complete validation asks 15 code questions and finds the one example.

    :param tiny: a copy of the examples
    """
    assert_fails(checks(tiny, world_tool.BAR).b3(True), "code: 1 entries, need 15")


def test_b2_code_matches_the_code_whatever_its_case(tiny: Path) -> None:
    """A code typed in other capitals still stands in the expected item.

    :param tiny: a copy of the examples
    """
    edit(tiny, "files/gezin/dak-offerte-2026-05-details.html", "<p>W", "<p>DW-117. W")
    edit(tiny, "slots/Q0-9.toml", "quote 2026-117", "file DW-117")
    path = tiny / "questions" / "code.toml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("offerte 2026-117.", "dossier dw-117.")
    )
    found = checks(tiny).b2()
    assert not [item for item in found.items if item.startswith("code-01:")], found


def test_export_and_the_b6_record_carry_the_code_family(tiny: Path) -> None:
    """``questions.json`` gives kind ``code``, ``recall_sets.json`` set ``code``.

    :param tiny: a copy of the examples
    """
    assert world_tool.main(["--world", str(tiny), "export"]) == 0
    build = tiny / "build"
    questions = json.loads((build / "questions.json").read_text())
    sets = json.loads((build / "recall_sets.json").read_text())
    [entry] = [q for q in questions if q["id"] == "code-01"]
    assert (entry["kind"], entry["answer"]) == ("code", "900 euro")
    [item] = [s for s in sets if s.get("id") == "code-01"]
    assert (item["set"], item["answer"]) == ("code", "900 euro")
    found = checks(tiny)
    turns = [{"id": t.id, "family": t.family, "hits": []} for t in found.turns]
    assert world_load.rates(found, turns)["code"] == {
        "turns": 1,
        "found": 0,
        "share": 0.0,
    }


def test_stats_counts_the_code_family(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``stats`` counts code questions and ``stats --usage`` gives their deficit.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    world_tool.main(["--world", str(tiny), "stats"])
    assert ", code 1/1\n" in capsys.readouterr().out
    world_tool.main(["--world", str(tiny), "stats", "--usage"])
    assert "  code: 1, 1, 15  deficit 14" in capsys.readouterr().out


def test_b2_a_role_term_for_two_cards_fails(tiny: Path) -> None:
    """No role term points to two cards.

    :param tiny: a copy of the examples
    """
    text = (tiny / "links/pairs.toml").read_text(encoding="utf-8")
    second = (
        text.split("[[pair]]")[1]
        .replace('id = "l-01"', 'id = "l-02"')
        .replace(
            'card = "personal/people/bram-vercauteren.md"',
            'card = "gezin/huis/dak-offerte-2026-02.md"',
        )
    )
    (tiny / "links/pairs.toml").write_text(text + "\n[[pair]]" + second)
    assert_fails(checks(tiny).b2(), "role term 'manager' points to")


def test_b3_caps_and_minima(tiny: Path) -> None:
    """The cap always; family sizes and spread only when complete.

    :param tiny: a copy of the examples
    """
    capped = checks(tiny, replace(TINY, cap=2))
    assert_fails(capped.b3(False), "expected by 3 turns, cap 2")
    short = checks(tiny, replace(TINY, minima=(("replaced", 1),)))
    assert short.b3(False).status == "holds"
    assert_fails(short.b3(True), "replaced: 0 entries, need 1")
    spread = checks(tiny, replace(TINY, expected_share=0.9, clustered_turn_share=0.9))
    assert_fails(spread.b3(True), "engrams expected: 3/4")
    assert_fails(spread.b3(True), "turns expecting a clustered engram: 3/6")


def test_b4_refuses_a_relative_day(tiny: Path) -> None:
    """No question holds today, tomorrow or yesterday, in either language.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "questions/follow_up-a.toml",
        'text = "Wanneer beginnen ze aan ons dak?"',
        'text = "Beginnen ze morgen aan ons dak?"',
    )
    assert_fails(lines(tiny, "questions")["B4"], "follow_up-a-01-1: holds morgen")


# --- B1 to B4 (review round 2) ------------------------------------------------------


def test_b1_needs_facts_and_every_field(tiny: Path) -> None:
    """A question that asks about no fact, or has no language, fails B1.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "questions/plain-a.toml",
        'facts = ["house-002"]\ncheck',
        "facts = []\ncheck",
    )
    edit(
        tiny,
        "questions/plain-a.toml",
        'ref = "gezin/huis/dak-offerte-2026-05.md"\nfacts = ["house-002"]',
        'ref = "gezin/huis/dak-offerte-2026-05.md"\nfacts = []',
    )
    edit(tiny, "questions/file.toml", 'language = "nl"\n', "")
    found = lines(tiny, "questions")["B1"]
    assert_fails(found, "plain-a-01: asks about no fact")
    assert_fails(
        found, "plain-a-01: gezin/huis/dak-offerte-2026-05.md is given no fact"
    )
    assert_fails(found, "file-01: has no language")


EXTRA = """
[[question]]
id = "{id}"
slot = "{id}"
family = "{family}"
language = "{language}"
text = "{text}"
why = "Test."
facts = {facts}
check = "{check}"
near = []
"""


def add_entry(root: Path, expect: list[tuple[str, list[str]]], **fields: str) -> None:
    """Add a question with several expected items to ``questions/extra.toml``.

    :param root: the world folder
    :param expect: per expected item, its ref and the facts it supplies
    :param fields: ``id``, ``family``, ``language``, ``text`` and ``check``
    """
    facts = sorted({f for _, listed in expect for f in listed})
    text = EXTRA.format(facts=json.dumps(facts), **fields)
    for ref, listed in expect:
        text += f'\n[[question.expect]]\nref = "{ref}"\nfacts = {json.dumps(listed)}\n'
    path = root / "questions" / "extra.toml"
    before = path.read_text(encoding="utf-8") if path.is_file() else ""
    path.write_text(before + text, encoding="utf-8")


DETAILS = "gezin/file/dak-offerte-2026-05-details.html"
NEW_REF = "gezin/huis/dak-offerte-2026-05.md"


def test_b2_checks_each_expected_item_of_its_family(tiny: Path) -> None:
    """Every fact and item counts, not one that qualifies.

    :param tiny: a copy of the examples
    """
    add_entry(
        tiny,
        [(DETAILS, ["house-700"])],
        id="cross-file",
        family="cross_language",
        language="en",
        text="What do the gutters cost?",
        check="1.250 euro",
    )
    add_entry(
        tiny,
        [(NEW_REF, ["house-004", "house-005"])],
        id="up-mixed",
        family="updated",
        language="nl",
        text="Welk voorschot en wanneer?",
        check="25%",
    )
    add_entry(
        tiny,
        [(NEW_REF, ["house-002"]), (OLD_REF, ["house-001"])],
        id="re-copy",
        family="replaced",
        language="nl",
        text="Wat kost het dak nu?",
        check="16.900 euro",
    )
    add_entry(
        tiny,
        [(NEW_REF, ["house-002"])],
        id="file-none",
        family="file",
        language="nl",
        text="Wat kost het dak volgens de bijlage?",
        check="16.900 euro",
    )
    found = checks(tiny).b2()
    assert_fails(found, f"cross-file: {DETAILS} is no engram")
    assert_fails(found, f"up-mixed: {NEW_REF}: house-005 is not the new value")
    assert_fails(found, f"re-copy: {OLD_REF} replaces no engram")
    assert_fails(found, "file-none: expects no file")
    assert checks(tiny).entries_per_family()["file"] == 1


LINKED = "personal/career/one-on-one-2026-04-14.md"


@pytest.mark.parametrize(
    ("name", "old", "new", "wanted"),
    [
        (
            OLD_QUOTE,
            OLD_LINE,
            f"{OLD_LINE}\n- mijn manager is bram vercauteren.",
            "gezin/huis/dak-offerte-2026-02.md holds a role term and the target",
        ),
        (
            "manifest/X-a.toml",
            'description = "Offerte van Dakwerken Leiendal, mei 2026, met de prijs per post"',
            'description = "Offerte, door te sturen naar mijn manager Bram"',
            f"{DETAILS} holds a role term and the target",
        ),
        (
            ONE_ON_ONE,
            "- My goals for the year stay as they were.",
            "- My goals for the year stay as they were, Bram says.",
            f"the role engram {LINKED} names the target",
        ),
        (
            "manifest/E-career.toml",
            'anchor = "my manager [[people/bram-vercauteren.md]]"',
            'anchor = "since the reorganisation"',
            "is not a role term, then a link to personal/people/bram-vercauteren.md",
        ),
    ],
)
def test_b2_linked_isolation_has_no_way_round(
    tiny: Path, name: str, old: str, new: str, wanted: str
) -> None:
    """Names in any case, file descriptions, the role engram and the bridge.

    :param tiny: a copy of the examples
    :param name: the file changed
    :param old: the text replaced
    :param new: what replaces it
    :param wanted: a piece of the expected item
    """
    assert checks(tiny).b2().status == "holds"
    edit(tiny, name, old, new)
    assert_fails(checks(tiny).b2(), wanted)


@pytest.mark.parametrize(
    "word", ["vandaag", "Gisteren", "MORGEN", "today", "Yesterday", "tomorrow"]
)
def test_b4_refuses_each_relative_day(tiny: Path, word: str) -> None:
    """Each of the six words fails B4, in any case.

    :param tiny: a copy of the examples
    :param word: the word put in the question
    """
    edit(
        tiny,
        "questions/follow_up-a.toml",
        'text = "Wanneer beginnen ze aan ons dak?"',
        f'text = "Beginnen ze {word} aan ons dak?"',
    )
    assert_fails(
        lines(tiny, "questions")["B4"], f"follow_up-a-01-1: holds {word.lower()}"
    )


def test_b4_a_word_that_holds_one_passes(tiny: Path) -> None:
    """B4 matches whole words: ``morgenochtend`` is not ``morgen``.

    :param tiny: a copy of the examples
    """
    edit(
        tiny,
        "questions/follow_up-a.toml",
        'text = "Wanneer beginnen ze aan ons dak?"',
        'text = "Beginnen ze morgenochtend aan ons dak?"',
    )
    assert lines(tiny, "questions")["B4"].status == "holds"


# --- B6 --------------------------------------------------------------------------


def write_b6(root: Path, found: set[str], **settings: object) -> None:
    """Write a B6 record in which the given turns found an expected item.

    :param root: the world folder
    :param found: the turn ids that found one
    :param settings: settings to change from the pinned ones
    """
    world = checks(root)
    turns = [
        {
            "id": turn.id,
            "family": turn.family,
            "hits": [
                {"kind": "file" if "/file/" in ref else "engram", "ref": ref}
                for ref in (turn.refs if turn.id in found else [])
            ],
        }
        for turn in world.turns
    ]
    record = {
        "inputs": world_tool.input_digests(root, root.parent / "repo"),
        "settings": {
            "call": world_tool.B6_CALL,
            **world_tool.B6_SETTINGS,
            "REEF_SEARCH_MAX_RESULTS": 10,
            "effective_limit": 5,
            **settings,
        },
        "turns": turns,
    }
    (root / "build").mkdir(exist_ok=True)
    (root / "build" / "b6.json").write_text(json.dumps(record))


def test_b6_reads_the_record_and_applies_the_bounds(tiny: Path) -> None:
    """Found means an expected item in the first five; bounds come from the counts.

    :param tiny: a copy of the examples
    """
    assert lines(tiny)["B6"].status == "fails"
    write_b6(tiny, {"plain-a-01", "file-01", "follow_up-a-01-1"})
    found = lines(tiny)["B6"]
    assert found.status == "holds", str(found)
    assert found.measure == "plain=1/1 need>=1 all=3/6 need 3-4"
    write_b6(tiny, {"file-01", "follow_up-a-01-1"})
    assert lines(tiny)["B6"].status == "fails"
    write_b6(tiny, {turn.id for turn in checks(tiny).turns})
    assert "all=6/6" in lines(tiny)["B6"].measure


@pytest.mark.parametrize(
    "settings",
    [
        {"REEF_SEARCH_FILES_IN_FIVE": 5},
        {"REEF_FILE_TEXT": False},
        {"REEF_EMBEDDING_URL": "http://localhost:8080"},
        {"REEF_SEARCH_MAX_RESULTS": 4},
        {"call": world_tool.B6_CALL.replace("semantic=False", "semantic=True")},
        {"effective_limit": 10},
    ],
)
def test_b6_refuses_other_settings(tiny: Path, settings: dict) -> None:
    """A record made with other settings fails, whatever it found.

    :param tiny: a copy of the examples
    :param settings: the setting changed
    """
    write_b6(tiny, {"plain-a-01", "file-01", "follow_up-a-01-1"}, **settings)
    found = lines(tiny)["B6"]
    assert found.status == "fails"
    assert found.measure.startswith("other settings")


def test_b6_is_stale_after_a_change_and_fails_when_malformed(tiny: Path) -> None:
    """A changed input or turn makes the record stale; a broken one fails.

    :param tiny: a copy of the examples
    """
    write_b6(tiny, {"plain-a-01", "file-01", "follow_up-a-01-1"})
    edit(tiny, OLD_QUOTE, OLD_LINE, "- Geldig tot eind mei.")
    assert lines(tiny)["B6"].status == "stale"
    (tiny / "build" / "b6.json").write_text('{"inputs": {}, "turns": []}')
    assert lines(tiny)["B6"].measure.startswith("malformed record")


# --- B6 bounds and records (review round 2) -----------------------------------------


@pytest.mark.parametrize(
    ("found", "measure", "holds"),
    [
        (
            {"plain-a-01", "file-01", "code-01"},
            "plain=1/1 need>=1 all=3/6 need 3-4",
            True,
        ),
        (
            {"plain-a-01", "file-01"},
            "plain=1/1 need>=1 all=2/6 need 3-4",
            False,
        ),
        (
            {"plain-a-01", "file-01", "linked-01", "follow_up-a-01-1"},
            "plain=1/1 need>=1 all=4/6 need 3-4",
            True,
        ),
        (
            {
                "plain-a-01",
                "file-01",
                "linked-01",
                "follow_up-a-01-1",
                "follow_up-a-01-2",
            },
            "plain=1/1 need>=1 all=5/6 need 3-4",
            False,
        ),
        (
            {"file-01", "linked-01", "code-01"},
            "plain=0/1 need>=1 all=3/6 need 3-4",
            False,
        ),
    ],
)
def test_b6_each_bound_both_ways(
    tiny: Path, found: set[str], measure: str, holds: bool
) -> None:
    """The lower and upper bound of all turns, and the plain bound.

    :param tiny: a copy of the examples
    :param found: the turns that found an expected item
    :param measure: the line's measure
    :param holds: whether it holds
    """
    write_b6(tiny, found)
    line = lines(tiny)["B6"]
    assert (line.measure, line.status == "holds") == (measure, holds)


def test_b6_has_no_bound_on_paraphrase(tiny: Path) -> None:
    """Ruling 9: a paraphrase found or not found, B6 holds on the other bounds.

    :param tiny: a copy of the examples
    """
    edit(tiny, "questions/plain-a.toml", 'family = "plain"', 'family = "paraphrase"')
    write_b6(tiny, {"plain-a-01", "file-01", "code-01"})
    line = lines(tiny)["B6"]
    assert line.measure == "plain=0/0 need>=0 all=3/6 need 3-4"
    assert line.status == "holds"
    write_b6(tiny, {"file-01", "linked-01", "code-01"})
    assert lines(tiny)["B6"].status == "holds"


def _record(root: Path) -> dict:
    """Read the B6 record of a world.

    :param root: the world folder
    :returns: the record
    """
    return json.loads((root / "build" / "b6.json").read_text())


@pytest.mark.parametrize(
    ("change", "wanted"),
    [
        (lambda r: r["turns"].append(dict(r["turns"][0])), "occurs twice"),
        (
            lambda r: r["turns"][0]["hits"].extend(
                [{"kind": "engram", "ref": OLD_REF}] * 6
            ),
            "has more than 5 hits",
        ),
        (
            lambda r: r["turns"][0]["hits"].append({"kind": "engram", "ref": DETAILS}),
            "is marked engram, but it is a file",
        ),
        (
            lambda r: r["turns"][0].update(family="paraphrase"),
            "the record gives other families",
        ),
    ],
)
def test_b6_refuses_an_inconsistent_record(tiny: Path, change, wanted: str) -> None:
    """Doubled turns, extra hits, a file named an engram, another family: fail.

    :param tiny: a copy of the examples
    :param change: changes the record in place
    :param wanted: a piece of the measure
    """
    write_b6(tiny, {"plain-a-01", "file-01"})
    record = _record(tiny)
    change(record)
    (tiny / "build" / "b6.json").write_text(json.dumps(record))
    line = lines(tiny)["B6"]
    assert line.status == "fails"
    assert wanted in line.measure, line.measure


def test_a_missing_record_still_gives_numbers(tiny: Path) -> None:
    """A failing B6 line says what it needs in numbers.

    :param tiny: a copy of the examples
    """
    line = lines(tiny)["B6"]
    assert str(line) == (
        "B6 fails record=missing at build/b6.json turns=6 need plain>=1 all 3-4"
    )


# --- the command line --------------------------------------------------------------


def test_validate_exits_with_the_verdict(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``validate`` prints a line per criterion and exits 0 only when all hold.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    assert world_tool.main(["--world", str(tiny), "validate", "--stage", "roster"]) == 0
    assert capsys.readouterr().out == "schema holds problems=0 need=0\n"
    edit(tiny, "timeline.toml", 'summary = "First roof quote."\n', "")
    code = world_tool.main(
        ["--world", str(tiny), "validate", "--stage", "roster", "--items"]
    )
    out = capsys.readouterr().out.splitlines()
    assert code == 1
    assert out[0] == "schema fails problems=1 need=0"
    assert out[1] == "  timeline.toml [t-01]: missing field 'summary'"


def test_stats_counts_and_snapshots(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``stats`` counts the world; snapshots and their diff list the changes.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    root = str(tiny)
    assert world_tool.main(["--world", root, "stats"]) == 0
    out = capsys.readouterr().out
    assert "engrams 4: personal 2, gezin 2" in out
    assert "replaced pairs 1, engrams updated in place 1" in out
    assert "questions 5 entries, 6 turns" in out
    world_tool.main(["--world", root, "stats", "--snapshot"])
    first = capsys.readouterr().out.split()[-1]
    edit(tiny, OLD_QUOTE, OLD_LINE, "- Geldig tot eind mei.")
    world_tool.main(["--world", root, "stats", "--snapshot"])
    second = capsys.readouterr().out.split()[-1]
    assert first != second
    world_tool.main(
        ["--world", root, "stats", "--diff", root + "/" + first, Path(second).stem]
    )
    assert capsys.readouterr().out.splitlines() == [
        "changed engrams gezin/huis/dak-offerte-2026-02.md"
    ]
    snapshot = json.loads((tiny / second).read_text())
    assert snapshot["revisions"]["plain-a-01"] == checks(tiny).revision("plain-a-01")


def test_stats_gives_the_b6_rate_of_every_family(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Ruling 9: ``stats`` gives the share found of each family from the record.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    world_tool.main(["--world", str(tiny), "stats"])
    assert "B6 found per family: no record at build/b6.json" in capsys.readouterr().out
    write_b6(tiny, {"plain-a-01", "file-01", "code-01"})
    world_tool.main(["--world", str(tiny), "stats"])
    last = capsys.readouterr().out.splitlines()[-1]
    assert last.startswith("B6 found per family (B6 holds): plain 1/1 (100.0%), ")
    for family in world_schema.FAMILIES:
        assert f" {family} " in last, family
    assert "paraphrase 0/0 (-)" in last
    assert "linked 0/1 (0.0%)" in last
    assert last.endswith("code 1/1 (100.0%)")


def test_stats_usage_words_and_watch(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The ledger, a sitting's size, and watch hints after a change.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    root = str(tiny)
    world_tool.main(["--world", root, "stats", "--usage"])
    out = capsys.readouterr().out
    assert "  plain: 1, 1, 40  deficit 39" in out
    assert "  distinct expected engrams (half of 4) 3, need 2\n" in out
    assert "  turns expecting a clustered engram (40% of 6) 0, need 3  deficit 3" in out
    assert "  distinct expected engrams 3, need 3\n" in out
    world_tool.main(["--world", root, "stats", "--words", "E-house-a", "plain-a"])
    out = capsys.readouterr().out
    assert out.splitlines()[-1].startswith("sitting: ")
    assert "within 60000" in out
    world_tool.main(["--world", root, "stats", "--snapshot"])
    digest = Path(capsys.readouterr().out.split()[-1]).stem
    review_all(tiny, {"B5": "good"}, snapshot=digest)
    edit(tiny, NEW_QUOTE, "- Totaal 16.900 euro", "- Totaal 16.950 euro")
    world_tool.main(["--world", root, "stats", "--watch"])
    out = capsys.readouterr().out
    assert "plain-a-01: gezin/huis/dak-offerte-2026-05.md shares" in out


def test_find_lists_every_place(tiny: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``find`` searches items, paths, titles, aliases, files and role terms.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    world_tool.main(["--world", str(tiny), "find", "Leiendal"])
    out = capsys.readouterr().out.splitlines()
    assert "engram gezin/huis/dak-offerte-2026-02.md: body" in out
    assert "file gezin/file/dak-offerte-2026-05-details.html: text" in out
    assert "roster o-leiendal: aliases" in out
    world_tool.main(["--world", str(tiny), "find", "manager"])
    out = capsys.readouterr().out.splitlines()
    assert "pair l-01: role_terms" in out
    assert "roster p-bram: roles" in out


def test_the_real_world_validates() -> None:
    """The real world runs through every check; from gate G5 all but B6 hold.

    Before G5 the world is still being written, so the lines are only
    printed. Set ``EVAL_WORLD_GATE=G5`` to require them.
    """
    found = world_tool.validate(world_schema.load_world(world_tool.WORLD))
    for line in found:
        print(line)
        assert LINE.fullmatch(str(line)), str(line)
    if os.environ.get("EVAL_WORLD_GATE") == "G5":
        failing = [
            str(line) for line in found if line.id != "B6" and line.status != "holds"
        ]
        assert failing == []


# --- export and load (T1-load) -------------------------------------------------------


def _same_but_digest(found: object, example: object, digest: str) -> bool:
    """Compare an export with an example, whose digest is only illustrative.

    :param found: what ``export`` wrote, parsed
    :param example: the example file, parsed
    :param digest: the digest ``export`` computed
    :returns: whether they are equal once the example carries that digest
    """
    text = json.dumps(example)
    if isinstance(example, dict):
        text = text.replace(example["digest"], digest)
    else:
        old = re.search(r"world-([0-9a-f]{12})/", text)
        if old:
            text = text.replace(old[1], digest[:12])
    return json.loads(text) == found


def test_export_writes_the_example_world(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """``export`` writes both example files, and the digest is of the content.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    assert world_tool.main(["--world", str(tiny), "export"]) == 0
    assert "export.json" in capsys.readouterr().out
    export = json.loads((tiny / "build" / "export.json").read_text())
    questions = json.loads((tiny / "build" / "questions.json").read_text())
    assert world_schema.check_export(export) == []
    assert world_schema.check_questions_export(questions) == []
    digest = export["digest"]
    assert digest == world_tool.sha256(world_tool.canonical(export["spaces"]))
    examples = json.loads((EXAMPLES / "export.json").read_text())
    assert _same_but_digest(export, examples, digest)
    examples = json.loads((EXAMPLES / "questions.json").read_text())
    assert _same_but_digest(questions, examples, digest)
    assert measure_recall.parse_questions(json.dumps(questions)) == questions
    edit(tiny, NEW_QUOTE, "- Totaal 16.900 euro", "- Totaal 16.950 euro")
    changed, _ = world_tool.export_world(world_schema.load_world(tiny))
    assert changed["digest"] != digest


def test_export_needs_a_manifest_entry_per_item(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An engram without a dated manifest entry stops the export, by name.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    shutil.copy(tiny / NEW_QUOTE, tiny / "engrams/gezin/huis/dak-offerte-extra.md")
    assert world_tool.main(["--world", str(tiny), "export"]) == 1
    assert "gezin/huis/dak-offerte-extra.md" in capsys.readouterr().err


def _recall_sets_hold(
    world: world_schema.World, questions: list[dict], sets: list[dict]
) -> None:
    """Assert what ruling 18 asks of ``recall_sets.json``.

    Every item has its form. Each conversation is one session with its
    turns in order. Every turn of ``questions.json`` is there exactly once,
    and expects what it expects there, except a linked question: it expects
    one item, and its check phrase stands in that item.

    :param world: the world the files were written from
    :param questions: ``questions.json``, parsed
    :param sets: ``recall_sets.json``, parsed
    """
    assert world_schema.check_recall_sets(sets) == []
    checks = world_tool.Checks(world)
    turns = {turn.id: turn for turn in checks.turns}
    found = []
    for item in sets:
        if "session" not in item:
            found.append(item)
            assert turns[item["id"]].number is None
            continue
        session = [turns[q["id"]] for q in item["session"]]
        assert len({turn.entry for turn in session}) == 1
        assert [turn.number for turn in session] == list(range(1, len(session) + 1))
        assert len(session) == sum(t.entry == session[0].entry for t in checks.turns)
        found += item["session"]
    assert sorted(q["id"] for q in found) == sorted(q["id"] for q in questions)
    flat = {q["id"]: q for q in questions}
    for question in found:
        turn = turns[question["id"]]
        assert question["set"] == turn.family == flat[turn.id]["kind"]
        assert question["text"] == flat[turn.id]["text"]
        assert question["answer"] == turn.data["check"]
        if turn.family != "linked":
            assert question["expected"] == flat[turn.id]["expected"]
            continue
        assert len(question["expected"]) == 1
        assert question["expected"][0] in flat[turn.id]["expected"]
        [ref] = [
            r
            for r, out in zip(turn.refs, flat[turn.id]["expected"], strict=True)
            if out == question["expected"][0]
        ]
        assert checks.holds_phrase(ref, turn.data["check"])


def test_export_writes_the_recall_sets(tiny: Path) -> None:
    """``export`` writes ``recall_sets.json``, the same bytes each time.

    :param tiny: a copy of the examples
    """
    assert world_tool.main(["--world", str(tiny), "export"]) == 0
    build = tiny / "build"
    first = (build / "recall_sets.json").read_bytes()
    sets = json.loads(first)
    questions = json.loads((build / "questions.json").read_text())
    _recall_sets_hold(world_schema.load_world(tiny), questions, sets)
    [session] = [item["session"] for item in sets if "session" in item]
    assert [q["id"] for q in session] == ["follow_up-a-01-1", "follow_up-a-01-2"]
    linked = next(i for i in sets if i.get("id") == "linked-01")
    assert linked["expected"] == ["personal/people/bram-vercauteren.md"]
    assert linked["answer"] == "000 00 00 12"
    assert world_tool.main(["--world", str(tiny), "export"]) == 0
    assert (build / "recall_sets.json").read_bytes() == first


def test_export_stops_when_a_linked_check_phrase_is_not_in_one_item(
    tiny: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A linked check phrase in both expected items stops the export, by id.

    :param tiny: a copy of the examples
    :param capsys: pytest's output capture
    """
    path = tiny / "engrams/personal/career/one-on-one-2026-04-14.md"
    path.write_text(path.read_text() + "\nGSM: 000 00 00 12\n", encoding="utf-8")
    assert world_tool.main(["--world", str(tiny), "export"]) == 1
    assert "linked-01" in capsys.readouterr().err


def test_a_broken_recall_set_is_caught() -> None:
    """Each fault in the form of ``recall_sets.json`` is named."""
    question = {
        "id": "plain-a-01",
        "text": "Hoeveel kost het dak?",
        "expected": ["gezin/huis/dak-offerte-2026-05.md"],
        "answer": "16.900 euro",
        "set": "plain",
    }
    assert world_schema.check_recall_sets([question]) == []
    assert_caught(world_schema.check_recall_sets({}), "a JSON list")
    assert_caught(
        world_schema.check_recall_sets([question | {"set": "x"}]), "set is a family"
    )
    assert_caught(
        world_schema.check_recall_sets([question | {"kind": "plain"}]), "unknown key"
    )
    assert_caught(
        world_schema.check_recall_sets([question | {"expected": []}]),
        "expected is a list of refs",
    )
    assert_caught(
        world_schema.check_recall_sets(
            [question | {"expected": ["gezin/file/dak.html"]}]
        ),
        "is not <space>/file/",
    )
    assert_caught(
        world_schema.check_recall_sets([{"session": [question]}]), "two or more"
    )
    assert_caught(
        world_schema.check_recall_sets([{"session": [question, question]}]),
        "occurs more than once",
    )
    assert_caught(
        world_schema.check_recall_sets(
            [{"session": [question, question | {"id": "x"}], "set": "plain"}]
        ),
        "only the key 'session'",
    )


def test_the_real_world_recall_sets() -> None:
    """The real world's ``recall_sets.json`` holds what ruling 18 asks."""
    world = world_schema.load_world(world_tool.WORLD)
    export, questions = world_tool.export_world(world)
    sets = world_tool.export_sets(world, export["digest"])
    _recall_sets_hold(world, questions, sets)
    assert world_tool.export_sets(world, export["digest"]) == sets


def test_only_an_export_with_the_marker_is_the_world() -> None:
    """The world's export has the marker; an ordinary schema-2 export has not."""
    export = json.loads((EXAMPLES / "export.json").read_text())
    assert world_load.is_world_export(export)
    ordinary = {"schema_version": 2, "spaces": export["spaces"]}
    assert not world_load.is_world_export(ordinary)
    assert world_load.world_email(export["digest"]) == (
        f"world-{export['digest'][:12]}@reef.local"
    )


async def _world_person(graph) -> Principal:
    """A fixture person with a personal space and the shared space ``gezin``.

    :param graph: the topology builders
    :returns: the person, as a principal
    """
    person = await graph.person("world@example.test", "World")
    await graph.personal_space(person)
    await graph.shared_space("gezin", person)
    return Principal(person_id=person.id, email=person.email)


def _more_files(root: Path) -> None:
    """Add a Markdown and a plain-text file, and a forward cross-space link.

    The one-on-one (personal, April) links to the May quote (gezin, May),
    which is written after it.

    :param root: the world folder
    """
    (root / "files" / "personal").mkdir()
    (root / "files/gezin/dak-planning.md").write_text(
        "# Planning dak\n\n- Stelling plaatsen: week 7\n- Pannen: week 8\n",
        encoding="utf-8",
    )
    (root / "files/personal/one-on-one-notes.txt").write_text(
        "Notes for the next one-on-one.\nAsk about the Peilnet pilot.\n",
        encoding="utf-8",
    )
    with (root / "manifest/X-a.toml").open("a", encoding="utf-8") as manifest:
        manifest.write(
            '\n[[file]]\nref = "gezin/file/dak-planning.md"\n'
            'attached_to = "gezin/huis/dak-offerte-2026-05.md"\n'
            'description = "Planning van de dakwerken"\ndate = 2026-05-10\n'
            'facts = [{ id = "house-701", anchor = "Stelling plaatsen" }]\n'
            '\n[[file]]\nref = "personal/file/one-on-one-notes.txt"\n'
            'attached_to = "personal/career/one-on-one-2026-04-14.md"\n'
            'description = "Notes for a one-on-one"\ndate = 2026-04-14\n'
            'facts = [{ id = "career-001", anchor = "one-on-one" }]\n'
        )
    edit(
        root,
        ONE_ON_ONE,
        "- Next one in four weeks.",
        "- Next one in four weeks.\n- Roof: [[gezin:huis/dak-offerte-2026-05.md]]",
    )


async def test_the_world_loads_and_a_second_load_writes_nothing(
    tiny: Path, graph, seed
) -> None:
    """Engrams, tags, the whole graph, files of each format and pages arrive.

    :param tiny: a copy of the examples
    :param graph: the topology builders
    :param seed: a connection past the policies, to read what was written
    """
    _more_files(tiny)
    world = world_schema.load_world(tiny)
    found = world_tool.Checks(world)
    export, _ = world_tool.export_world(world)
    me = await _world_person(graph)
    assert await world_load.load_export(me, export) == world_load.Loaded(4, 3)
    rows = await seed.fetch(
        "SELECT m.alias, e.path, e.title, e.tags, e.body FROM engrams e "
        "JOIN memberships m ON m.space_id = e.space_id"
    )
    stored = {f"{r['alias']}/{r['path']}": r for r in rows}
    assert stored.keys() == world.engrams.keys()
    for ref, engram in world.engrams.items():
        row = stored[ref]
        assert (row["title"], tuple(row["tags"]), row["body"]) == (
            engram.title,
            engram.tags,
            engram.text,
        )
    links = await seed.fetch(
        "SELECT fm.alias || '/' || f.path AS source, "
        "tm.alias || '/' || t.path AS target, l.kind FROM links l "
        "JOIN engrams f ON f.id = l.from_engram_id "
        "JOIN memberships fm ON fm.space_id = f.space_id "
        "JOIN engrams t ON t.id = l.to_engram_id "
        "JOIN memberships tm ON tm.space_id = t.space_id WHERE l.status = 'active'"
    )
    wanted = {
        (ref, target, "references")
        for ref, targets in found.links.items()
        for target in targets
    } | {
        (ref, old, "supersedes")
        for ref, engram in world.engrams.items()
        for old in engram.replaces
    }
    assert (
        "personal/career/one-on-one-2026-04-14.md",
        "gezin/huis/dak-offerte-2026-05.md",
        "references",
    ) in wanted
    assert {(r["source"], r["target"], r["kind"]) for r in links} == wanted
    files = await seed.fetch(
        "SELECT a.id, m.alias, a.filename, a.description, a.object_key, a.status, "
        "a.text_status, a.mime, e.path FROM attachments a "
        "JOIN engrams e ON e.id = a.engram_id "
        "JOIN memberships m ON m.space_id = a.space_id"
    )
    by_ref = {f"{r['alias']}/file/{r['filename']}": r for r in files}
    assert by_ref.keys() == world.files.keys()
    readers = {"html": "html", "md": "markdown", "txt": "plain"}
    for ref, item in world.files.items():
        row, entry = by_ref[ref], found.entries[ref]
        assert (
            row["description"],
            row["object_key"],
            row["status"],
            row["text_status"],
            f"{row['alias']}/{row['path']}",
        ) == (
            entry["description"],
            world_tool.file_key(export["digest"], item.filename),
            "ready",
            "read",
            entry["attached_to"],
        )
        pages = await seed.fetch(
            "SELECT number, text, reader FROM file_pages WHERE attachment_id = $1 "
            "ORDER BY number",
            row["id"],
        )
        text = world_tool.page_texts(item.data, item.filename)
        reader = readers[item.filename.rpartition(".")[2]]
        assert [(p["number"], p["text"], p["reader"]) for p in pages] == [
            (n, page, reader) for n, page in enumerate(text, 1)
        ]
        if item.filename.endswith(".html"):
            assert not any(re.search(r"<[a-z/!]", p["text"]) for p in pages)
    revisions = await seed.fetchval("SELECT count(*) FROM revisions")
    assert await world_load.load_export(me, export) == world_load.Loaded(0, 0)
    assert await seed.fetchval("SELECT count(*) FROM revisions") == revisions
    assert await seed.fetchval("SELECT count(*) FROM attachments") == 3


async def test_a_load_over_other_content_stops(tiny: Path, graph, seed) -> None:
    """An engram at the same path with another body stops the load; so does
    a broken export, before anything is written.

    :param tiny: a copy of the examples
    :param graph: the topology builders
    :param seed: a connection past the policies, to read what was written
    """
    export, _ = world_tool.export_world(world_schema.load_world(tiny))
    me = await _world_person(graph)
    broken = json.loads(json.dumps(export))
    broken["digest"] = "0" * 64
    with pytest.raises(world_load.LoadError, match="digest is not the sha256"):
        await world_load.load_export(me, broken)
    assert await seed.fetchval("SELECT count(*) FROM engrams") == 0
    async with transaction_scope():
        await save_engram(
            me,
            "personal",
            "people/bram-vercauteren.md",
            "Someone else.\n",
            message="test",
            title="Bram Vercauteren",
            tags=["people", "work"],
            channel="system",
            via=None,
        )
    with pytest.raises(world_load.LoadError, match="is there with other content"):
        await world_load.load_export(me, export)


async def test_a_file_whose_engram_is_missing_stops_the_load(tiny: Path, graph) -> None:
    """A file is never stored without the engram it is attached to.

    :param tiny: a copy of the examples
    :param graph: the topology builders
    """
    export, _ = world_tool.export_world(world_schema.load_world(tiny))
    me = await _world_person(graph)
    item = _gezin(export)["files"][0]
    with pytest.raises(world_load.LoadError, match="is not there"):
        await world_load._store_file(me, "gezin", export["digest"], item)


async def test_replacements_load_after_their_targets(tiny: Path, graph) -> None:
    """A replacing engram dated before its target still loads after it.

    :param tiny: a copy of the examples
    :param graph: the topology builders
    """
    export, _ = world_tool.export_world(world_schema.load_world(tiny))
    new = next(e for e in _gezin(export)["engrams"] if e["relations"])
    new["date"] = "2026-01-01"
    export["digest"] = world_tool.sha256(world_tool.canonical(export["spaces"]))
    order = [f"{a}/{e['path']}" for a, e in world_load._ordered(export)]
    assert order.index("gezin/huis/dak-offerte-2026-02.md") < order.index(
        "gezin/huis/dak-offerte-2026-05.md"
    )
    me = await _world_person(graph)
    assert await world_load.load_export(me, export) == world_load.Loaded(4, 1)


class _Pool:
    """Stands in for Reef's connection pool in ``seed.py``."""

    async def start_connection_pool(self) -> None:
        """Open nothing."""

    async def close_connection_pool(self) -> None:
        """Close nothing."""


async def test_seed_private_loads_the_world_with_its_marker_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``seed.py --private`` gives the world to the loader, anything else as before.

    :param tmp_path: pytest's temporary folder
    :param monkeypatch: pytest's monkeypatch fixture
    """
    calls: list[tuple[str, object]] = []
    me = Principal(person_id=uuid4(), email="x@reef.local")

    async def person(dsn: str, email: str, name: str) -> Principal:
        """Record the person asked for.

        :param dsn: the superuser's connection string
        :param email: the address
        :param name: the display name
        :returns: a made-up principal
        """
        calls.append(("person", email))
        return me

    async def engrams(principal: Principal, items, **options) -> int:
        """Record the engrams the old way would write.

        :param principal: the person
        :param items: the engrams
        :param options: progress and tag
        :returns: how many
        """
        calls.append(("old", [item.path for item in items]))
        return len(items)

    async def space(principal: Principal, alias: str) -> None:
        """Record the shared space asked for.

        :param principal: the person
        :param alias: the space's name
        """
        calls.append(("space", alias))

    async def load(principal: Principal, export: dict) -> world_load.Loaded:
        """Record the world the loader would write.

        :param principal: the person
        :param export: the export
        :returns: nothing written
        """
        calls.append(("world", export["digest"]))
        return world_load.Loaded(0, 0)

    monkeypatch.setattr(seed_script, "DB", _Pool())
    monkeypatch.setattr(seed_script.evalkit, "refuse_unless_local", lambda *a: None)
    monkeypatch.setattr(seed_script.evalkit, "ensure_eval_person", person)
    monkeypatch.setattr(seed_script.evalkit, "seed_engrams", engrams)
    monkeypatch.setattr(seed_script.world_load, "ensure_shared_space", space)
    monkeypatch.setattr(seed_script.world_load, "load_export", load)
    export = json.loads((EXAMPLES / "export.json").read_text())
    path = tmp_path / "export.json"
    path.write_text(json.dumps(export))
    await seed_script.seed_private(path)
    assert calls == [
        ("person", world_load.world_email(export["digest"])),
        ("space", "gezin"),
        ("world", export["digest"]),
    ]
    calls.clear()
    path.write_text(json.dumps({**export, "digest": "0" * 64}))
    with pytest.raises(SystemExit, match="digest is not the sha256"):
        await seed_script.seed_private(path)
    assert calls == []
    ordinary = {k: v for k, v in export.items() if k not in ("format", "digest")}
    path.write_text(json.dumps(ordinary))
    await seed_script.seed_private(path)
    assert calls[0] == ("person", evalkit.PRIVATE_EMAIL)
    assert calls[1][0] == "old"
    assert "gezin/huis/dak-offerte-2026-05.md" in calls[1][1]
    assert len(calls) == 2


def _pinned(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Pin B6's settings for this test only, and check they read back.

    :param monkeypatch: pytest's monkeypatch fixture
    :returns: the settings as the record holds them
    """
    world_load.pin(monkeypatch.setattr)
    settings = world_load.pinned_settings()
    assert world_tool.settings_problems(settings) == []
    assert settings["effective_limit"] == world_tool.B6_LIMIT
    return settings


async def test_b6_searches_a_tiny_world_and_writes_its_record(
    tiny: Path, graph, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each turn is searched alone with the pinned call; B6 reads the record.

    :param tiny: a copy of the examples
    :param graph: the topology builders
    :param monkeypatch: pytest's monkeypatch fixture
    """
    _pinned(monkeypatch)
    repo = tiny.parent / "repo"
    inputs = world_tool.input_digests(tiny, repo)
    world = world_schema.load_world(tiny)
    export, _ = world_tool.export_world(world)
    me = await _world_person(graph)
    await world_load.load_export(me, export)
    calls: list[tuple[str, dict]] = []
    search = world_load.search_engrams

    async def spy(principal: Principal, text: str, **options: object) -> list[dict]:
        """Record each search, then run it.

        :param principal: the person
        :param text: the query
        :param options: the call's options
        :returns: what Reef returns
        """
        calls.append((text, options))
        return await search(principal, text, **options)

    monkeypatch.setattr(world_load, "search_engrams", spy)
    found = checks(tiny)
    turns = await world_load.search_turns(me, found.turns)
    pinned = {"limit": 5, "semantic": False, "rerank": False, "files": True}
    assert calls == [(turn.text, pinned) for turn in found.turns]
    hits = {turn["id"]: [hit["ref"] for hit in turn["hits"]] for turn in turns}
    assert hits["plain-a-01"][0] == "gezin/huis/dak-offerte-2026-05.md"
    assert "gezin/file/dak-offerte-2026-05-details.html" in hits["file-01"]
    record = world_load.b6_record(inputs, tiny, repo, turns)
    assert world_tool.record_problem(record) is None
    assert set(record["rates"]) == {*world_schema.FAMILIES, "all"}
    assert record["rates"]["plain"]["found"] == 1
    world_load.write_json(tiny / world_tool.B6_RECORD, record)
    line = checks(tiny).b6()
    assert str(line) == B6_TINY, (str(line), hits)
    rates = world_load.rates(checks(tiny), turns)
    assert rates["all"]["turns"] == len(turns)
    assert world_load.projected(rates)["plain"]["planned"] == 46


B6_TINY = "B6 fails plain=1/1 need>=1 all=6/6 need 3-4"
"""What B6 says of the examples, searched in the test database: every turn is
found, which is over the upper bound of 80%."""


def test_the_b6_record_gives_measured_rates_only(tiny: Path) -> None:
    """Rulings 9 and 10: the record gives each family's turns, found and share.

    It holds no planned size and no projection, which the rulings outdated;
    only the pilot's diagnostic adds those.

    :param tiny: a copy of the examples
    """
    found = checks(tiny)
    turns = [
        {
            "id": turn.id,
            "family": turn.family,
            "hits": [{"ref": ref} for ref in turn.refs][: 1 if i else 0],
        }
        for i, turn in enumerate(found.turns)
    ]
    rates = world_load.rates(found, turns)
    linked = sum(turn.family == "linked" for turn in found.turns)
    assert linked
    assert rates["linked"] == {"turns": linked, "found": linked, "share": 1.0}
    assert rates["all"] == {
        "turns": len(turns),
        "found": len(turns) - 1,
        "share": round((len(turns) - 1) / len(turns), 3),
    }
    assert rates["paraphrase"] == {"turns": 0, "found": 0, "share": None}
    pilot = world_load.projected(rates)
    assert pilot["linked"]["planned"] == world_load.PLANNED_TURNS["linked"]
    assert pilot["linked"]["projected"] == world_load.PLANNED_TURNS["linked"]


def test_a_record_is_refused_when_an_input_moves(tiny: Path) -> None:
    """The inputs are hashed before the search and checked again after it.

    :param tiny: a copy of the examples
    """
    repo = tiny.parent / "repo"
    inputs = world_tool.input_digests(tiny, repo)
    edit(tiny, OLD_QUOTE, OLD_LINE, "- Geldig tot eind mei.")
    with pytest.raises(world_load.LoadError, match="eval/world changed"):
        world_load.b6_record(inputs, tiny, repo, [])


async def test_b6_on_the_real_world(graph, monkeypatch: pytest.MonkeyPatch) -> None:
    """B6: load the real world, search every turn alone, write the record.

    The record is written before anything is asserted. The bounds are
    required from gate G5 on; set ``EVAL_WORLD_GATE=G5``. Before G5 the
    world is still being written, so a world that cannot be exported yet is
    only reported.

    :param graph: the topology builders
    :param monkeypatch: pytest's monkeypatch fixture
    """
    gate = os.environ.get("EVAL_WORLD_GATE") == "G5"
    _pinned(monkeypatch)
    inputs = world_tool.input_digests(world_tool.WORLD, world_tool.REPO)
    world = world_schema.load_world(world_tool.WORLD)
    try:
        export, _ = world_tool.export_world(world)
    except ValueError as error:
        print(f"cannot export the world yet: {error}")
        assert not gate
        return
    me = await _world_person(graph)
    await world_load.load_export(me, export)
    checks_ = world_tool.Checks(world)
    turns = await world_load.search_turns(me, checks_.turns)
    record = world_load.b6_record(inputs, world_tool.WORLD, world_tool.REPO, turns)
    world_load.write_json(world_tool.WORLD / world_tool.B6_RECORD, record)
    line = world_tool.Checks(world_schema.load_world(world_tool.WORLD)).b6()
    print(line)
    if gate:
        assert line.status == "holds", str(line)


async def test_isolated_world_file_namespaces_do_not_collide(tiny: Path, graph):
    """Two fictional memories can hold identical files without sharing object keys."""
    export, _ = world_tool.export_world(world_schema.load_world(tiny))
    first = await _world_person(graph)
    person = await graph.person("another-world@example.test", "Other world")
    await graph.personal_space(person)
    await graph.shared_space("gezin", person)
    second = Principal(person_id=person.id, email=person.email)
    assert await world_load.load_export(first, export) == world_load.Loaded(4, 1)
    assert await world_load.load_export(
        second, export, file_namespace="b" * 64
    ) == world_load.Loaded(4, 1)
    assert await world_load.load_export(
        second, export, file_namespace="b" * 64
    ) == world_load.Loaded(0, 0)
