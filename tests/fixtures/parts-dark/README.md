# Main surface snapshot

Source: `origin/main` at `5dbe28c767c10baf56df0fac9aba28fefaea54fa`.

`protocol.md` is the exact blob from `src/reef/protocol.md` at that commit.
`surface.json` records the descriptions and input parameters of `recall` and
`open`: their original function nodes from `src/reef/server.py`, without
decorators, were passed through `FunctionTool.from_function` and the existing
`_reason_required` shaping, using the same `Reason` annotation and dependencies.
No feature-branch docstrings or schemas supplied the expected values.

The regression starts fresh server processes with `REEF_SEARCH_PARTS=false`
and `true`, inspects the registered tools, and compares the off-state serialized
fields byte for byte. It also compares the served protocol with no persona to
the raw main blob. Update this fixture only for an intentional main-surface change.
