## Before you start

**Unserved draft.** Documentation reviewed on 30 December 2026; no clean ChatGPT consumer account has authorized Reef for this article. A Codex tool session or local API result is not that evidence.

Use one assistant first. You need an existing Reef identity or a permitted signup/invitation. This guide targets the custom MCP workflow documented for ChatGPT **web**, subject to Business/Enterprise/Edu roles and workspace policy. Business creation is restricted to owners/admins; Enterprise/Edu can grant authorized developers access. The [official requirements](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt) say mobile custom MCP connection setup is unsupported. Do not infer this entitlement for other plans or buy a plan from this draft.

## Save your test fact

Open [the ChatGPT starting point](/app/connect?entry=guide-chatgpt). Sign in to the intended Reef identity. Save “The synthetic Lantern rehearsal starts on 8 May at 14:00.” with the question “When does the synthetic Lantern rehearsal start?” The question must not supply the answer. Confirm **ChatGPT** is selected after saving.

The first fact is in Personal. You need no shared space or second assistant to finish this check.

## Connect using the interface you actually have

Use [Reef's connection reference](/docs#connect-chatgpt) for the endpoint and authentication details. The current public endpoint is `https://reefwith.me/mcp` and requires Reef browser sign-in; leave custom credentials blank unless current Reef instructions explicitly require them.

The [documented web workflow](https://developers.openai.com/plugins/deploy/connect-chatgpt) starts in **Plugins**, then the plus control and **Add custom MCP server**. Supply the endpoint, configure authentication, review the warning and create the plugin. Inspect its discovered tools. Install it for the test and select it in a fresh conversation using `@`. This remains a documentation-based outline until tested with Reef.

The app also shows a **Plugins → MCPs → Add** form with Streamable HTTP and environment-variable fields. That is a different interface; this draft does not certify it on web or mobile. If your screen differs, use the linked official instructions and record the interface instead of trying to make an unrelated form match. Do not publish a plugin to a workspace as part of this test.

## Retrieve, then inspect the original

Continue in Reef to its question step. Start a fresh ChatGPT conversation, select Reef, and paste the question Reef supplies. Request a new Reef retrieval and a source link. Do not paste the expected answer into ChatGPT.

Back in Reef, select **Compare with the source** and **Open original**. Check both the 8 May date and 14:00 time. Confirm **Yes** only after seeing a useful answer that matches the saved source. A connection badge alone is not success. Connecting Claude can come later.

## Recovery

| Symptom | Next step | Evidence status |
| --- | --- | --- |
| Cancelled/expired Reef sign-in | Reopen the same ChatGPT entry link and retry the intended account | Integrated local auth coverage; live provider pending |
| No custom MCP control | Check the web workspace, role and permission; mobile setup is not promised | Official requirements; no clean-account trial |
| Wrong account/source | Stop and reconnect the intended Reef identity, then open the source | Live account-switch behavior pending |
| A long-running chat uses stale information | Open a fresh chat, select Reef and explicitly ask it to read the source again | Must observe actual provider behavior |
| Answer missing or incorrect | Select **No**, inspect/correct the source and **Try again** | Reef-side UI recovery testable locally |
| Tool list changed | Follow the official connection refresh process, then retry in a fresh chat | Provider validation pending; do not change workspace policy |

## Demonstration and release gate

Use the development package's synthetic inputs and Reef captures for rehearsal. Before publication, record the real authorization, actual tool invocation and answer, then source inspection in the authorized supported account. Show the plan, role and web client tested; label desktop and phone separately. The reusable local clip must retain its synthetic/local caption and must not stand in for this provider demonstration.
