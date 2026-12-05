# Dreaming through Google Gemini

This implements Wouter's provider decision of 4 December 2026 and his model
and route decision of 5 December 2026 on PR #228. No real model was called,
no credential was inspected, and no deployment setting was changed. A
real-model measurement still waits for Wouter's go.

| Request | Implementation |
| --- | --- |
| Gemini client | `GeminiDreamModel` calls the Gemini Developer API (`generateContent`) with an AI Studio key in `REEF_DREAM_GEMINI_API_KEY`, set on the worker only. The previous provider client and key setting are removed. |
| Model, thinking and JSON | Default `gemini-4-hydrogen` (Gemini 4 Hydrogen). Gemini 4 models cannot turn thinking off, reject `MINIMAL` and a thinking budget, and Hydrogen defaults to `HIGH`. So every request sends `LOW` explicitly, without returned thought summaries. It asks for JSON with the existing clause schema. Thought and non-text parts never enter the parsed answer. Malformed, blocked and truncated responses are refused. |
| Accounting | Input is `promptTokenCount`; output is `candidatesTokenCount + thoughtsTokenCount`. Thinking tokens are billed as output, so they count towards the cost and both caps. Prices are settings, defaulting to US$1.50 input / US$7.50 output per million tokens. Numeric journal usage, request reservations, timeouts, retries, per-dream and per-person daily caps remain. |
| Paid tier | The key's project must have active billing, without Contributor/data-sharing opt-in. The client cannot tell billing status from the key; operators check it before turning on either consent switch. The runbook explains the US$1 caps in euros with an example exchange rate. |
| Privacy | Privacy page, owner setting text, release note and design name Google (Gemini API), paid tier, with global processing including the United States, and no EU residency. They say paid-tier content is not used for training, and that the whole note and short passages from related notes in the same space are sent. |
| Recorded decision | The dreaming design and the memory engine (open point 6 and decisions table) record Google, Gemini 4 Hydrogen and the Developer API. |
| Independent evaluation | B2 and B6 default to `dream_openai`: OpenAI Codex with `gpt-6.2-sol`, ephemeral runs, tools disabled, input on stdin and diagnostics discarded. The answerer sees only the question, fixed date and first recall passages; the judge sees the ledger separately. `--answerer none --judge none` keeps export-only runs. |

The Vertex EU route was a hedge until the route decision. It is removed:
there is no route setting, no Vertex project setting and no Vertex client.

Selection is unchanged: **43/45 defects**, **44/125 protected candidates**,
and the twenty-note held-out set remains **10/10 current and 7/10 records**
as candidates, with three dated paths excluded. The cost report uses the
Gemini 4 Hydrogen prices, which equal the rates used before. Its zero-thought
first-pass scenario is US$0.390417 across both spaces; the full sweep is
US$0.605666. These are token scenarios, not measured usage or expected bills.
Real thought tokens add cost and may make the caps stop a run earlier.

Validation uses fake HTTP transports and a fake Codex subprocess. It covers
the endpoint and key header, low thinking, thought accounting, non-text
parts, malformed envelopes and JSON, incomplete replies, timeout retries,
kept reservations, model-name injection, a missing key, instrumentation
suppression and text-free errors. Existing planner, consent, daily budget,
fact-preservation, journal and undo checks remain in the suite.

Google documentation checked on 5 December 2026:

- [Gemini models: model code `gemini-4-hydrogen`](https://ai.google.dev/gemini-api/docs/models).
- [Latest model card: Gemini 4 Hydrogen, thinking levels](https://ai.google.dev/gemini-api/docs/latest-model).
- [Thinking levels: `low` to `xhigh`, default `high`, no `minimal` on Gemini 4](https://ai.google.dev/gemini-api/docs/thinking).
- [Prices: US$1.50 / US$7.50, output includes thinking tokens](https://ai.google.dev/gemini-api/docs/pricing).
- [generateContent request, thinking config, JSON schema and usage](https://aistudio.google.com/api-reference/generate-content).
- [Paid-service terms and processing locations](https://ai.google.dev/gemini-api/terms#data-use-paid).
