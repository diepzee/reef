# Built-in AI memory or a shared knowledge space?

**Unserved editorial draft — 30 December 2026. Publisher: Reef (Haai BV).**
Reef makes one of the products discussed here. This is a decision aid, not a
ranking or a claim that the products have passed the same hands-on test.
See the [evidence and price register](research.md) and [test protocol](protocol.md).

## Start with the problem you actually have

If you mainly want one assistant to remember your preferences, start with that
assistant's memory controls. You avoid maintaining another account and another
copy of your information. ChatGPT's current memory documentation describes
review, correction and source controls, with availability varying by account.
Built-in memory is not inherently opaque or uneditable.
[Source: OpenAI](https://help.openai.com/en/articles/8590148-memory-in-chatgpt).

If your work stays inside ChatGPT, a project may already be enough. Projects
combine chats, files and instructions, and sharing is documented for signed-in
users subject to account and workspace availability. Try that before adding a
separate service just to share context inside the same assistant.
[Source: OpenAI](https://help.openai.com/en/articles/10169521-projects-in-chatgpt).

Moving to a new assistant is another problem. Exporting and importing a memory
summary can help with a one-time move. Claude documents a memory import/export
flow, with legacy-account exceptions and experimental import behavior. A copied
summary is a snapshot: subsequent edits do not, by themselves, update the old
copy. Migration is not evidence that two assistants share a live source.
[Source: Anthropic](https://support.claude.com/en/articles/12123587-import-and-export-your-memory-from-claude).

## When a separate shared source is worth considering

Consider Reef when you want a note or file that people can inspect directly,
correct deliberately and make available to separately authorized assistants.
Reef's local implementation has personal and shared spaces, readable source
notes, source references, file retrieval and export. Its invitation preview
shows the selected text and destination before confirmation. A space invitation
grants access to the space, not just the highlighted note. Moving a personal
note or passage leaves a pointer; cancellation leaves the content in place.
[Implementation under review and limits](https://github.com/diepzee/reef/blob/8179ad5bd979a93f8f20eaa04e527471c3f5be6f/docs/note-invitations.md).

That adds responsibilities: choose the right space, check who can access it,
authorize each assistant, and verify an answer against its source. Revoking
access stops future reads; it cannot erase a recipient's earlier copy. Reef is
an additional service holding your material, and material retrieved by an
assistant reaches that provider. These are tradeoffs, not reasons to assume
another product is less secure.

| Your immediate need | Start here | Check before adding Reef |
| --- | --- | --- |
| Personal preferences in one assistant | Its built-in memory | Can you review/correct the relevant information there? |
| Shared work entirely inside one assistant | Its project/shared-source features | Does the actual plan permit the people and files you need? |
| A one-time assistant switch | A reviewed export/import | Does the destination retain the details you need? Keep the original until checked. |
| An existing team knowledge base | That system's supported assistant integration | Can it supply the source and permissions without copying everything? |
| The same chosen sources across people and assistants | Evaluate a shared-source service | Test separate identities, correction, access removal and export. |
| Offline or locally administered notes | A local document workflow | Reef's hosted workflow may add unnecessary account and service dependencies. |

The named alternatives in the research register may be a better fit for their
advertised workflows, such as personal capture or a broader workspace. We have
not run their tasks and have not selected a direct rival. Marketing claims and
search result appearance do not tell us what Reef prospects actually consider.

## Try one source before moving a library

Proposed single next action: [save one harmless fact and check a later answer](https://reefwith.me/app/connect?entry=compare-native-memory).
Choose one assistant, save a synthetic fact, ask about it in a fresh conversation,
then open the original and compare. A second assistant comes after that check.
Use the canonical [Claude](https://reefwith.me/docs#connect-claude) or
[ChatGPT](https://reefwith.me/docs#connect-chatgpt) connection reference.

**Publication gate:** these links describe the intended handoff, not a completed
consumer-provider trial. Reef access remains controlled; no unrestricted signup
or native iPhone distribution is offered here. The canonical connection copy and
the corresponding RUG-240 drafts still need the observed-provider review
recorded in [research.md](research.md). Do not serve this article until that gate
and the comparison evidence review are complete.
