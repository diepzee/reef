# Reef for Claude

Reef keeps readable notes and files in personal and shared spaces. This plugin
bundles a remote connection and three commands for recalling information, saving
a chosen fact and checking recent changes. It does not contain a local database
or copy your entire chat history into one.

## Before connecting

You need access to a Reef account and a Claude client that permits this plugin
and its remote connection. Access to Reef may require an invitation; this README
does not offer unrestricted signup. Your organization's policies may restrict
installation or authorization. No directory approval or provider-tested outcome
is claimed here.

For Claude Code, the repository's existing installation route is:

```sh
claude plugin marketplace add diepzee/reef
claude plugin install reef@haai
```

These commands install from the repository marketplace, not proof of an official
directory listing. Authorize the remote connection when your client requests it,
using the intended Reef identity. The endpoint configured in this bundle is
`https://reefwith.me/mcp`. Use the [canonical connection instructions](https://reefwith.me/docs#connect-claude)
for account and sign-in guidance; do not paste passwords or tokens into chat.

## Try one harmless fact

1. Use `/reef:remember The synthetic Lantern rehearsal starts on 8 May at 14:00.`
   Keep it in Personal. Check the returned text and destination.
2. Start a fresh conversation with Reef enabled and use
   `/reef:recall When does the synthetic Lantern rehearsal start? Show the source.`
3. Open the source in Reef and compare both the date and time with the answer.
   An installed plugin or connection badge alone is not a successful retrieval.

`/reef:whats-new` asks for recent changes in accessible spaces. Commands use Reef's
remote tools and server-provided retrieval guidance; exact invocation depends on
the client. If a call is unavailable, check account access and the connection,
then retry in a fresh conversation. Stop if the source belongs to the wrong
identity. Never create another account merely to retry a cancelled sign-in.

## Scope, data flow and consent

The remote service receives tool inputs and authenticates them as your Reef
account. Your assistant can retrieve content that account can access, including
shared spaces; returned passages reach the assistant provider. The plugin does
not create an additional note-level permission boundary. Review space members
before saving shared content. Private means private to the Reef account and its
authorized access, not hidden from a provider to which you send it.

Save only material you intend to keep. Review the exact words, destination and
effect in the two-step sharing preview, including whether the original moves,
before confirming. Cancel if the scope is wrong. Removing access prevents future
reads but cannot remove copies already obtained. Inspect an original before
relying on a generated answer; retrieval can be missing, stale or incorrect.

## Clients and limits

The bundle contains a fixed HTTPS remote reference and command text. Claude's
[component-support matrix](https://claude.com/docs/plugins/platform-support)
describes different behavior in chat, Cowork and Code; commands can become skills
in chat. Installing through the CLI does not establish an account-level install.
Local manifest validation is distinct from portal review and from a real
authorization/save/fresh-answer trial. Those provider/client trials remain
unverified in this documentation review, as does physical-phone behavior.
Reef's native iPhone app is not distributed.

For ChatGPT or another MCP client, use [Reef's documentation](https://reefwith.me/docs);
this Claude bundle does not install or validate those clients.

## Support and license

- [Setup and recovery](https://reefwith.me/docs)
- [Privacy](https://reefwith.me/privacy) and [terms](https://reefwith.me/terms)
- [Support: wouter@rugvin.be](mailto:wouter@rugvin.be)
- Plugin: [MIT license](LICENSE). The separately hosted
  [Reef server](https://github.com/diepzee/reef) is AGPL-3.0-or-later.
- Bundled icon: the existing Reef mark, copied unchanged. Its
  [provenance and separate AGPL-3.0-or-later license](ICON-NOTICE.md) are included.
