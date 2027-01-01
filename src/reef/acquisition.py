"""Bounded acquisition hints; never retain a URL or treat a hint as identity."""

from urllib.parse import parse_qsl, urlsplit

ENTRIES = (
    "home",
    "guide-claude",
    "guide-chatgpt",
    "guide-shared-context",
    "guide-pdf",
    "example-trip",
    "compare-native-memory",
    "compare-alternative",
    "directory-claude",
    "directory-chatgpt",
    "directory-mcp",
    "invitation",
)


def normalize_entry(entry: object) -> str:
    """Absent hints are direct; unsupported or ambiguous hints are unknown."""
    if entry is None:
        return "direct"
    return (
        entry if isinstance(entry, str) and entry in (*ENTRIES, "direct") else "unknown"
    )


def entry_from_return_path(path: str | None) -> str:
    """Read exactly one entry from a safe app path, without retaining the path.

    Pass the original return path before redirect fallback normalization if
    available, so unsafe input remains unknown instead of looking direct.
    Duplicate keys (including encoded keys) are unknown, even if identical.
    Other query values, including private invitation details, are ignored.
    """
    from reef.web.oidc import safe_return_path

    if path is None or path == "":
        return "direct"
    if not isinstance(path, str) or safe_return_path(path) != path:
        return "unknown"
    try:
        values = [
            value
            for key, value in parse_qsl(
                urlsplit(path).query, keep_blank_values=True, max_num_fields=64
            )
            if key == "entry"
        ]
    except ValueError:
        return "unknown"
    if not values:
        return "direct"
    return values[0] if len(values) == 1 and values[0] in ENTRIES else "unknown"
