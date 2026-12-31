# Acquisition and retained first-use cohorts

RUG-238 extends RUG-184's private `onboarding` row and `scripts/onboarding_report.py`. It does not collect page views or introduce an event warehouse. This change is implementation, not evidence that an entry point produces retained users. No production query, configuration change or real-user trial was performed for this work.

## First touch

The optional `entry` query parameter is a descriptive hint, never permission, identity or proof of invitation acceptance. Only these values are stored:

- `home`
- `guide-claude`, `guide-chatgpt`, `guide-shared-context`, `guide-pdf`
- `example-trip`
- `compare-native-memory`, `compare-alternative`
- `directory-claude`, `directory-chatgpt`, `directory-mcp`
- `invitation`

Missing hints become `direct` (unattributed traffic, not proof someone typed the URL). Invalid, empty or repeated hints become `unknown`. Historical rows default to `unknown`; no historical attribution is reconstructed. The parser accepts exactly one decoded `entry` key on a safe `/app` return path. Identical repeated keys are still ambiguous. Other query values are discarded. No referrer, arbitrary URL, email, prompt, answer, document text or filename is stored in this measurement.

A signed, HTTP-only retry cookie groups anonymous starts. The first stored entry and start time win for 30 minutes from that start, regardless of refreshed cookie expiry. A stale, missing, invalid or already-linked attempt starts a new row. A successful returning login removes its provisional row without changing its original acquisition cohort. The first verified account binding links an anonymous row to a person; a unique person constraint prevents two linked rows. Staff and test accounts registered in `test_accounts` are excluded from aggregates.

Unverified staff, bots and abandoned returning users cannot be recognized without more tracking. Starts therefore count browser attempts before verification, and verified stages count unique people. Cross-device retries, lost cookies and retries after 30 minutes can produce multiple anonymous starts. Attribution cannot follow an earlier visit or another device. Invitation hints alone do not identify a recipient or distinguish sharing acquisition from existing-user sharing retention.

## Report contract

Run `uv run python scripts/onboarding_report.py`; `--all-only` prints aggregate cohorts without the entry breakdown. The no-argument SQL function `reef_onboarding_weeks()` retains its original RUG-184 shape and definitions. The script calls its new boolean overload, `reef_onboarding_weeks(true)`, which adds entry cohorts and evidence labels. Consumers of the script's CSV must accept the expanded header.

The report covers the current UTC Monday week and the preceding eleven. `all` is the overall cohort; do not sum it with entry rows. Every vocabulary entry gets rows, including zero-traffic entries. Every available stage reports its numerator as `reached`, denominator as `denominator` (= `starts`), verified sample size as `verified_users`, and percentage from starts. A zero denominator has a blank percentage. `matured_starts` have had their full 14-day window; `pending_starts` have not. Numerators are observed-to-date, so never compare incomplete cohorts as final conversion rates. `complete` requires the entire signup week plus 14 days to have elapsed, even if its early starts have matured.

| Stage | Meaning |
| --- | --- |
| starts / verified | Web signup starts / first verified account bindings |
| connected | First successful assistant call; a connection proxy |
| saved | First durable file or user-directed note save |
| recall_hit | First nonempty direct recall or recall included in load_index; a proxy |
| confirmed / not_helpful | First optional Yes / No on Connect; the first vote stands |
| within_5m | Explicit Yes within 300 seconds of signup start |
| second_client | Successful call from a second recognized assistant family |
| week_two | Any successful call in `[start + 7 days, start + 14 days)`; existing return proxy |
| confirmed_and_returned | Both an explicit Yes and the existing week-two return proxy; primary retained-user numerator |
| week_two_recall | A nonempty recall in week two after an earlier nonempty recall; a narrower retrieval proxy |
| confirmed_then_week_two_recall | A week-two subsequent recall after the person's explicit Yes; still no confirmation of that later answer |

Milestones remain bounded to the first 14 days. `median_seconds` measures start-to-stage elapsed time among those who reached the stage; the `confirmed` row is time to explicit value. For `confirmed_and_returned`, the timestamp is when both conditions had been met. It is not necessarily a later confirmed useful answer. The first recall ever occurring in week two can count as `week_two` but not `week_two_recall`.

Eligible page visits and subsequent explicitly confirmed useful answers are `not_instrumented`, with blank numerator, denominator and percentage. Deliberate shared-note reopen, invitation acceptance and retained recipients are `requires_RUG_190`, also blank. These are unavailable, not zero conversions. RUG-190 owns shared-space attribution, deliberate reads by someone other than the contributor, membership changes and 28-day recipient repeat use. Do not derive those events from a generic tool call or an `invitation` hint.

The new recall proxy has no historical backfill. Evaluate it only for cohorts starting after the deployed migration and hook became active. Old or rollout-straddling cohorts cannot establish its historical rate. Existing RUG-184 milestones remain comparable. Newly added entry-specific cohorts likewise need fresh traffic.

## Privacy and reliability

The same row security, two collection switches (`REEF_CALL_LOG` and `REEF_CALL_ONBOARDING`), personal export, account-deletion cascade and 90-day purge cover the new fields. Switches are unchanged by this work. Optional writes and feedback reads use a savepoint; a measurement error is rolled back without aborting signup, storage or tool transactions. Logs contain only the error class, never the input or SQL payload. The reporting helper exposes counts and medians, not rows or person identifiers, and retains restricted function execution rights.

## Synthetic baseline

The dedicated `reef_plg_measure_test` fixture is the only database queried during development. `tests/test_onboarding_acquisition.py::test_partial_cohorts_and_synthetic_baseline` creates an older guide cohort with one verified, confirmed returning person, one abandoned attempt and an excluded test account; it also creates one incomplete home attempt. This illustrative excerpt is not production evidence:

| Cohort | Entry | Stage | Reached / starts | Verified | Matured / pending | Complete |
| --- | --- | --- | --- | --- | --- | --- |
| Three UTC weeks ago | guide-pdf | confirmed_and_returned | 1 / 2 (50%) | 1 | 2 / 0 | Yes |
| Current UTC week | home | starts | 1 / 1 (100%) | 0 | 0 / 1 | No |
| Three UTC weeks ago | directory-mcp | starts | 0 / 0 (unavailable rate) | 0 | 0 / 0 | Yes |
| Any cohort | invitation | invite_accepted | unavailable | — | — | — |

No ranking or growth claim follows from these synthetic numbers.

## Real baseline and first complete review

After approved deployment, an authorized operator can run the same report inside reef-app and save only its aggregate CSV in the approved reporting location. This work does not run that command in production or change collection settings. Record deployment time, collection-switch state, report time and the first fully observed signup week. Keep the original overall RUG-184 rows as the pre-change baseline; entry-specific and new retrieval-proxy baselines start after rollout. Report zero traffic explicitly rather than adding synthetic production users.

Review the first full post-rollout UTC signup week on the Monday three weeks after it starts. Run the same command and retain the CSV header, numerator, denominator, verified sample size, incomplete-window counts and unavailable metrics. For every fixed entry plus direct and unknown, record:

| Entry | Cohort | Primary reached / starts | Confirmed / verified | Later recall proxy | Evidence limits | Decision | Reason and next review |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Each entry | First fully observed week | From report | Explicit confirmed count / verified_users | Report separately | Include zero traffic, unavailable data and small samples | continue / change / stop | One concrete reason and date |

For zero traffic, a defensible decision is “continue measurement; insufficient traffic,” not “the entry failed.” Tiny differences are descriptive, not statistical evidence. Do not choose a winning entry from incomplete windows, incomparable rollout coverage or a handful of starts. Confirmed / verified is a supplementary denominator; preserve the primary starts denominator in the saved report.

## Integrated auth and export

The auth route imports `entry_from_return_path` from `reef.acquisition` and supplies it to the existing start call:

```python
key = await onboarding.start(
    _signup_attempt(request),
    entry=entry_from_return_path(request.query_params.get("return_to")),
)
```

Pass the original return path before redirect fallback normalization where available; the helper validates it independently. Continue using the auth worker's validated full return path for redirects. Repeated `entry` keys must reach the helper intact, not a flattened query dictionary. Do not infer the invitation label from a raw invitation identifier.

The personal export includes `Onboarding.entry` and `Onboarding.returned_recall`, including null when there has been no later recall, and omits internal attempt/person identifiers. The new migration uses only current Reef roles. Apply the migration before code invokes the new columns and SQL overload. Do not enable collection or admission as part of this patch.

The full combined migration chain was rebuilt in `reef_plg_measure_test`. Combined integration tests exercise actual signup routes, sessions, private source writes, PDF text extraction, retrieval and confirmation through PostgreSQL; only OIDC and object storage are replaced. They verify direct/unknown attribution, cancellation/expiry retries, first touch and returning accounts. The synthetic week-two check moves the fixture start time; it is not observed user retention. External WorkOS, a real assistant answer and the ten uncoached real-user trials remain untested.
