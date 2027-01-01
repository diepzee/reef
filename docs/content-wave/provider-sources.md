# Provider evidence / 30 December 2026

This is a read-only documentation review. No clean provider account, authorization, tool result or phone application was tested. Do not equate this worker running in a Codex/ChatGPT host with a verified consumer connection.

| Official source | What it establishes for this draft | What remains unknown |
| --- | --- | --- |
| [Claude remote custom connectors](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) | Lists Free (one custom connector), Pro, Max, Ultra, Team and Enterprise; organizational roles gate setup. Remote connections originate from Anthropic, including desktop/mobile use; a private loopback server is not reachable without an approved network path. | Actual Reef authorization, Free-slot availability, exact account UI, mobile setup and retrieval |
| [Claude connector use](https://support.claude.com/en/articles/11176164-use-connectors-to-extend-claude-s-capabilities) | Describes individual authorization and conversation connector selection; organizational enablement may be required. | Whether the selected Reef tool is invoked and the answer cites the right saved source |
| [ChatGPT custom MCP setup](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) | Documents Business/Enterprise/Edu web custom MCP access with role restrictions; mobile custom MCP setup is unsupported. Current Plugins path replaces a prerequisite Developer Mode toggle. | A supported clean account, exact workspace permission, Reef OAuth compatibility and useful retrieval |
| [OpenAI connect/test instructions](https://developers.openai.com/plugins/deploy/connect-chatgpt) | Describes adding a server in Plugins, authentication discovery, tool inspection, a fresh conversation and recording tool results. | Real consumer session behavior; a direct tool/API test cannot validate assistant selection or answer quality |
| [Plugins in ChatGPT](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt) | Desktop local MCP capabilities do not imply web/mobile availability. Plugin and workspace controls depend on interface. | The existing app's Plugins → MCPs → Add form is not proven equivalent to the documented web flow |

No price, purchase recommendation or unsupported Plus/Pro custom-web entitlement is inferred. Provider pages can change independently of Reef releases; revisit these exact URLs on the day of a clean-account test.

## Existing documentation mismatch to resolve before release

`frontend/src/views/FirstMemory.tsx` currently gives ChatGPT the desktop-style MCP form and links the official web alternative. `site/docs.html#connect-chatgpt` includes both forms. The new draft explicitly targets the officially documented web route and links canonical Reef connection docs; it does not replace the implementation owned by B. Record the observed interface before changing canonical copy. The statement under `#connect-claude` that every conversation starts already knowing is stronger than the evidence: connector availability is not an observed read. The drafts require an explicit fresh retrieval and source inspection instead. This is a content release gate, not permission to change sibling-owned activation code.
