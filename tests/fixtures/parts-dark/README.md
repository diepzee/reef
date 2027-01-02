# Main surface snapshot

Original source: `origin/main` at `5dbe28c767c10baf56df0fac9aba28fefaea54fa`.

`protocol.md` started as the exact blob from `src/reef/protocol.md` at that commit.
`surface.json` records the descriptions and input parameters of `recall` and
`open`: their original function nodes from `src/reef/server.py`, without
decorators, were passed through `FunctionTool.from_function` and the existing
`_reason_required` shaping, using the same `Reason` annotation and dependencies.
RUG-204 added artifacts to the protocol and to `open`.
RUG-177 updated the protocol and the registered parts-off `recall` schema
for multi-question search.

The regression starts fresh server processes with `REEF_SEARCH_PARTS=false`
and `true`, inspects the registered tools, and compares the off-state serialized
fields byte for byte. It also compares the served protocol with no persona to
the protocol fixture. Update this fixture only for an intentional main-surface change.

The user-directed connector update intentionally removes only `reason` from
the input schema fixtures and replaces automatic startup/profiling guidance
with a functional tool guide; parts-on mechanics are unchanged.
