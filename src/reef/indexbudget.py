"""Bound the assistant's index without changing the web app's full index.

The budget counts JSON, including space details and escaping, but excludes
the operating protocol and persona. All database reads run in the caller's
transaction under row security. Nothing here records use or calls a model.
"""

import json
from collections import defaultdict

from reef.access import Principal, alias_map, arm
from reef.models import EngramAccess


def index_chars(index: dict) -> int:
    """Measure the index as JSON, conservatively including escaped Unicode.

    :param index: the payload without operating_protocol
    :returns: number of characters with ordinary JSON separators
    """
    return len(json.dumps(index))


async def rank_main_engrams(
    principal: Principal, spaces: list[dict]
) -> list[tuple[str, dict]]:
    """Rank main engrams; dreaming will replace this choice later.

    Order by distinct readable inbound links, then this person's number of
    uses in the last 90 days, then updated_at. Alias and path break ties so
    repeated loads do not shuffle. The caller takes ten, apart from meta/;
    folder titles use the same order. No activation weights are applied.

    :param principal: the person whose private usage counts
    :param spaces: full index spaces, already restricted to the requested folder
    :returns: (space alias, engram) pairs, most important first
    """
    await arm(principal)
    aliases = await alias_map(principal)
    rows = await EngramAccess.raw(
        "SELECT e.space_id, e.path, count(*) AS uses "
        "FROM engram_access a JOIN engrams e ON e.id = a.engram_id "
        "WHERE a.person_id = {} "
        "AND a.accessed_at >= LOCALTIMESTAMP - INTERVAL '90 days' "
        "GROUP BY e.space_id, e.path",
        principal.person_id,
    )
    uses = {
        (aliases[row["space_id"]], row["path"]): row["uses"]
        for row in rows
        if row["space_id"] in aliases
    }
    candidates = [
        (space["alias"], engram) for space in spaces for engram in space["engrams"]
    ]
    candidates.sort(key=lambda item: (item[0], item[1]["path"]))
    return sorted(
        candidates,
        key=lambda item: (
            item[1]["inbound"],
            uses.get((item[0], item[1]["path"]), 0),
            item[1]["updated"],
        ),
        reverse=True,
    )


def budget_index(
    shaped: list[dict], ranked: list[tuple[str, dict]], folder: str, budget: int
) -> dict:
    """Keep meta/, ten main engrams and summaries of the remaining folders.

    Insert whole lines only, prioritising meta/ and main engrams. If even
    this overview exceeds the budget (many folders, huge titles or space
    rosters), leave entries for the caller's continuation. Never truncate
    a path, invent a group, or remove members from consent information.

    :param shaped: spaces with the existing formatted engram lines
    :param ranked: (alias, engram) pairs ordered by rank_main_engrams
    :param folder: normalised folder prefix, including its trailing slash
    :param budget: maximum serialized index characters, at least 256
    :returns: bounded overview; the caller adds continuation and notices
    """
    result = {"spaces": []}
    used = index_chars(result)
    by_alias = {}
    lines = {}
    for space in shaped:
        alias = space["alias"]
        lines[alias] = {line.split(" | ", 1)[0]: line for line in space["engrams"]}
        entry = {**space, "engrams": [], "folders": []}
        cost = index_chars(entry) + (2 if result["spaces"] else 0)
        if used + cost <= budget:
            result["spaces"].append(entry)
            by_alias[alias] = entry
            used += cost

    def append(alias: str, key: str, line: str) -> bool:
        """Append one complete line if it fits.

        :param alias: destination space
        :param key: engrams or folders
        :param line: the complete line
        :returns: whether the line was included
        """
        nonlocal used
        if alias not in by_alias:
            return False
        target = by_alias[alias][key]
        cost = len(json.dumps(line)) + (2 if target else 0)
        if used + cost > budget:
            return False
        target.append(line)
        used += cost
        return True

    meta = [item for item in ranked if item[1]["path"].startswith("meta/")]
    main = [item for item in ranked if not item[1]["path"].startswith("meta/")][:10]
    included = set()
    for alias, engram in meta + main:
        path = engram["path"]
        if append(alias, "engrams", lines[alias][path]):
            included.add((alias, path))

    for alias, line in folder_lines(ranked, folder, included):
        append(alias, "folders", line)
    return result


def folder_lines(
    ranked: list[tuple[str, dict]], folder: str, included: set[tuple[str, str]]
) -> list[tuple[str, str]]:
    """Summarize immediate child folders, counting rows not separately shown.

    :param ranked: readable engrams in relevance order
    :param folder: normalized prefix with trailing slash, or empty at root
    :param included: alias/path pairs already shown as orientation previews
    :returns: alias and formatted folder line pairs in path order
    """
    folders = defaultdict(list)
    for alias, engram in ranked:
        path = engram["path"]
        if (alias, path) in included:
            continue
        relative = path[len(folder) :]
        if "/" in relative:
            child = folder + relative.split("/", 1)[0] + "/"
            folders[alias, child].append(engram)
    result = []
    for (alias, path), engrams in sorted(folders.items()):
        titles = "; ".join(" ".join(row["title"].split()) for row in engrams[:3])
        latest = max(row["updated"] for row in engrams)[:10]
        result.append(
            (alias, f"{path} | {len(engrams)} engrams | latest {latest} | {titles}")
        )
    return result
