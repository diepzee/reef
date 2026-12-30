## Before you start

**Unserved draft.** Official documentation was reviewed on 30 December 2026. A clean Claude account has not yet authorized Reef in this review. The local screenshots show Reef, not a successful Claude connection.

Start with one assistant and a harmless fact. You need access to Reef; new-account availability is controlled and may require an invitation. Do not treat this guide as an unrestricted signup offer.

Claude's [custom-connector requirements](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) currently list Free, Pro, Max, Ultra, Team and Enterprise. Free has one custom-connector slot; organizational setup needs the organization owner or explicitly permitted role. This is documentation evidence, not a tested Reef plan matrix. Begin on the web. Mobile and desktop behavior must be checked separately before this guide promises parity.

## Save one fact in Reef

1. Open [the Claude starting point](/app/connect?entry=guide-claude). If sign-in is required, use the Reef identity whose Personal space you intend to use.
2. In **One fact to remember**, enter: “The synthetic Lantern rehearsal starts on 8 May at 14:00.”
3. In **Question to ask later**, enter: “When does the synthetic Lantern rehearsal start?” Keep the answer out of the question.
4. Select **Save fact**. Confirm that **Claude** is selected. Personal is private to you and the assistants you authorize; no teammate invitation is needed.

## Authorize the connection

Use [Reef's canonical connection instructions](/docs#connect-claude) and the MCP address shown in the app. For the public service the address is `https://reefwith.me/mcp`; a loopback test address is not a public provider endpoint.

The official route is the connectors page, **Add custom connector**, the endpoint, then the detected sign-in method. Reef uses browser sign-in. Complete authorization with the intended Reef account and enable the connector for the conversation. Managed-workspace users may first need their owner to make it available. Do not paste passwords or session tokens into chat. Exact button labels and the OAuth client option remain a live-account validation gate.

## Ask in a fresh conversation

Select **Continue** in Reef. Start a new Claude conversation and use the question Reef provides. Explicitly ask for Reef recall, the saved note and its source. Wait for a real tool result; merely opening Claude does not show that it has read Reef.

Return to Reef and open **Compare with the source**, then **Open original**. The expected fact is 8 May at 14:00. Mark **Yes** only if the answer and original agree and the answer is useful. If the assistant says it cannot find the note, that is a failed retrieval to investigate, not a successful answer. A second assistant is optional after this check.

## If the flow stops

| Symptom | Next step | Evidence status |
| --- | --- | --- |
| Sign-in cancelled or expired | Return to the same Claude entry link and sign in again; do not make a second account to retry | Local auth contract tested separately; provider interaction pending |
| Connector control missing | Check the official account/role requirements and available connector slot; stop if this interface lacks it | Official documentation only |
| Wrong Reef identity or Personal contents | Stop; disconnect/re-authorize with the intended identity, then inspect the source before retrying | Provider account switch pending |
| Old conversation ignores the connector | Start a fresh conversation, explicitly enable Reef and request a new source read | Procedure to test; no automatic-memory promise |
| Wrong or missing answer | Choose **No**, inspect the note, then **Try again** in a new conversation | Reef-side recovery can be checked locally |

## Demonstration and release gate

The development evidence package contains the invented scenario and Reef-side captures. It must not be presented as a Claude authorization video. Before publication, record one continuous clean-account authorization → saved fact → fresh answer → original-source check, including the actual plan, client version and device. Repeat the supported phone/desktop combinations or label them untested. See the development validation checklist for exact steps.
