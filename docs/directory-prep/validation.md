# Docs and plugin packaging validation — 2026-12-30

Independent review branch starts at main
`80bd62bc622c566d2706a00c938c4527bf285a33`, verified with `git fetch origin main`
and `git ls-remote origin refs/heads/main`. Only the two named research commits
were cherry-picked. Original preparation and PR #429 branches remain intact.
No runtime PR, publishing implementation or trip example was incorporated.

## Available local checks

Claude Code **2.1.357**:

```sh
claude plugin validate plugins/reef --strict --json
claude plugin validate plugins/reef --profile directory --json
claude plugin validate plugins/reef --strict --profile directory --json
claude plugin validate .claude-plugin/marketplace.json --strict --json
```

| Check | Observed result |
| --- | --- |
| Plugin strict manifest | Pass; no manifest errors or warnings |
| Plugin directory profile | Pass with `ICON_MISSING` nonblocking warning; `PRIVACY_URL_MISSING` is informational because the README supplies the URL |
| Plugin strict + directory profile | **Fails** because strict profile treats the missing-icon warning as an error; no README finding remains |
| Marketplace strict manifest | Pass |

No portal validation, installation, live MCP call or provider trial occurred.
The newer CLI can check some directory conditions locally; it does not replace
the portal's additional checks. Icon/manifest edits are outside this task's
README ownership. The existing remote configuration, commands and manifests
are byte-for-byte unchanged. No absence of security issues is inferred from a
successful syntax check.

Additional completed checks:

- README has more than 40 words outside fenced code; relative license and local
  documentation links resolve. Public setup/privacy/terms URLs were checked
  read-only in the initial research on this date; no sign-in was attempted.
- All local links in the new docs resolve; sibling implementation and guide
  links resolve through immutable `git show` references rather than missing
  main-branch files. Runtime entry URLs remain proposed integration handoffs,
  not availability assertions for this docs-only PR.
- All 14 pinned RUG-240 asset byte counts and SHA-256 values match its manifest;
  three synthetic fixture hashes match the comparison protocol. Assets were
  neither copied nor served.
- Listing text remains within its documented limits: name 4/100, one-liner
  78/200, subtitle 23/30 and description 928/2,000 characters.
- The 20-tool source inventory matches the current tool-surface read-only and
  destructive sets. Locked installed SDK versions and annotation serialization
  were inspected locally after `uv sync --frozen --offline`; no database opened.
- Historical notices leave the older document bodies unchanged. The only
  package addition is `plugins/reef/README.md`. The narrow changelog fragment
  covers that visible documentation; research is not presented as a release.
- `git diff --check` passes. No runtime source, protocol, schema, lockfile,
  manifest, command, application route or generated site file changed.

No unrelated backend or browser suite was rerun for these documentation changes.
Current reviewer limitations and the behavior decision are recorded in
[readiness.md](readiness.md) and [runtime-proposal.md](runtime-proposal.md).

## Inventory reproduction method

Parse top-level async functions in `src/reef/server.py` with Python 3.13 `ast`;
select `_read_only`, `_additive` and `_destructive` decorators, their title and
optional `name`/`parts_shell`. Build `mcp.types.ToolAnnotations` with each
decorator's actual two booleans. Wrap a dummy async callable using the locked
`fastmcp.tools.function_tool.FunctionTool.from_function`, call `to_mcp_tool`,
then `model_dump(mode="json", by_alias=True, exclude_none=True)`. This serializes
metadata only. Record installed versions with `importlib.metadata` and Python
field defaults with `ToolAnnotations.model_fields`. Compare the inventory with
`READ_ONLY`/`DESTRUCTIVE` literals in `tests/test_tool_surface.py`. This avoids
starting Reef or invoking tools while preserving the explicit-versus-omitted
distinction; a later runtime patch still needs real local tool-list tests.
