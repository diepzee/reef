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
| Plugin directory profile | Pass; `PRIVACY_URL_MISSING` remains informational because the README supplies the URL |
| Plugin strict + directory profile | **Pass** after the authorized icon follow-up; no errors, warnings, holds or incomplete checks |
| Marketplace strict manifest | Pass |

No portal validation, installation, live MCP call or provider trial occurred.
The newer CLI can check some directory conditions locally; it does not replace
the portal's additional checks. The authorized follow-up adds only the local presentation `icon` field to
the plugin manifest. Remote configuration, commands, capabilities and all other
manifest fields are unchanged. No absence of security issues is inferred from a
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
- Historical notices leave the older document bodies unchanged. The package additions are the README, existing icon and its provenance/license
  records. The narrow changelog fragment covers the visible documentation and icon;
  research is not presented as a release.
- `git diff --check` passes. No runtime source, protocol, schema, lockfile,
  command, application route or generated site file changed; the manifest change
  is limited to the icon field.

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

## Authorized icon follow-up

At original PR head `00cfc4af`, strict directory profile failed on `ICON_MISSING`.
The follow-up copies the existing 1024×1024 primary Reef mark without editing,
adds `icon: ./.claude-plugin/icon.png` to the plugin manifest,
and retains its source license and provenance in the package. The current CLI
accepts this supported presentation field; no capability or account change is
required. [ICON-NOTICE.md](../../plugins/reef/ICON-NOTICE.md) records the source
commit, byte count and hash; source and copy are identical. The full source
license is preserved separately from the plugin's MIT license.

All three requested checks now pass: strict plugin, strict marketplace and strict
directory profile. Privacy URL inference remains an informational note only.
This resolves the concrete local packaging failure; it is not portal validation,
publication authorization or a provider outcome. Runtime proposal and account/
provider evidence gaps remain unchanged.
