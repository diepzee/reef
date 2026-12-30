## What this guide will demonstrate

**Unserved draft.** The expected result below is a test procedure, not an observed cross-provider result. Both supported provider sessions are still needed before publication.

Reef stores the notes and files you intentionally save. Two assistants authorized to the same Reef identity can request that stored source. This does not migrate either assistant's chat history, copy its built-in memories, or automatically synchronize everything you say. An assistant must actually read the source to use an update.

First finish a useful answer with one assistant. Use the [Claude setup draft](/guides/connect-claude) or [ChatGPT setup draft](/guides/connect-chatgpt); these links are reserved draft destinations until the setup guides pass their release gates. The canonical [connection reference](/docs#connect-claude) remains available. The [shared-context starting point](/app/connect?entry=guide-shared-context) deliberately begins with the same single-assistant first-answer flow.

## Save an invented decision

In the first authorized assistant, ask it to deliberately save this note in your Personal Reef space as `lantern-decision.md`, titled “Lantern project delivery decision”:

> The synthetic Lantern project uses the violet crate for Friday delivery. Decision recorded by the practice team.

Require the assistant to show the successful save and source reference. Open the source in Reef and inspect the text. If it only repeats the instruction in chat, the decision has not been proven stored.

Use Personal for this exercise. Another assistant on the same Reef identity does not require inviting another person. A different Reef identity does not inherit your Personal space.

## Ask from the other assistant

Start a fresh conversation in the other authorized assistant. Request a new Reef retrieval:

> Which crate does the synthetic Lantern project currently use for Friday delivery? Cite the saved source.

Do not include “violet” in the question. Inspect the tool call/result and open the source. Record the answer, source reference, source version and observation time. An answer remembered from another conversation is not sufficient evidence.

## Update the decision, then read again

Ask the first assistant to open the existing note and replace its decision with:

> The synthetic Lantern project now uses the amber crate for Friday delivery. This replaces the earlier violet-crate decision.

Check the saved original and its new version in Reef before proceeding. If a concurrent-edit refusal occurs, reopen the current note, compare it and explicitly retry the intended correction; do not overwrite a newer decision blindly.

In a new conversation in the second assistant, ask the same question and explicitly request a fresh source read. The expected current decision is amber. Record when the save completed and when that new result was observed. Do not promise immediate propagation, a fixed delay or refresh of already-open chat text. A direct local database/tool check can establish stored-source behavior, but cannot measure either provider's caching or tool selection.

## Test the reverse direction

Use a new synthetic path, `lantern-reverse-decision.md`, to avoid reusing answers. Repeat save → other assistant's fresh retrieval → update → fresh retrieval, reversing the clients. Both directions must use the same authorized Reef identity. Log the actual plan, role, device and client version independently; a successful desktop session does not certify mobile.

## If the answer is wrong

Open the saved source first. If the source is wrong, correct it and inspect the saved version. If the source is right but the answer is stale, start a new conversation, select Reef and explicitly ask it to open that source again. If no tool call happens, revisit the relevant connection guide and permissions. If the identity is wrong, stop and reconnect the intended account. Never mark the first-answer check successful just because the other assistant is installed.

## Evidence required before publication

Capture both directions with real provider tool calls, the update and the reopened source. A short reusable clip may show the observed result from one direction only if the caption states its actual tested scope and links the full matrix. The local scenario and tests in the development evidence package are rehearsal material, not the real demonstration. No cross-provider success, delay or real-user outcome is claimed yet.
