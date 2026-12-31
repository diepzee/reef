# Release 3.16.0 publication recovery

Prepared 2026-12-31. This is a bounded repair of release #425, not a new
release or a client-package retry. Root owns merging the repair and invoking
recovery. No recovery/publication was invoked during preparation.

## Observed failure and correction

Release commit `77f6a7ac63b0f3c58a1d435c6f51e37ef516cc32` passed push/main
[CI run 52981189598](https://github.com/diepzee/reef/actions/runs/52981189598).
Selection, backend, frontend, viewer, image, iOS and Required checks succeeded.
The PR-only release dry run was deliberately skipped. Tag and publish were
also skipped: their conditions lacked a status function, so GitHub's implicit
`success()` propagated the skipped ancestor despite a successful required gate.

Both jobs now use `!cancelled()` and explicitly require their own dependency to
succeed. Normal tagging still requires a push on main with the release subject;
publishing still requires successful tagging and `published=true`. The manual
path has its own read-only validation gate and does not run or impersonate the
normal Required checks. Normal push/PR selection and all required assertions
remain in place.

Sources: GitHub's [status-check functions](https://docs.github.com/en/actions/reference/workflows-and-actions/expressions#status-check-functions)
and [job dependencies](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-jobs#defining-prerequisite-jobs).

## Fixed recovery identity and checks

The only manual choice is `recover_release=3.16.0`, in the existing `ci.yml`
workflow on `refs/heads/main`. There is no arbitrary commit/version/run input.
The reviewed executor comes from the workflow SHA, in a separate checkout from
the immutable release artifacts. The tag and publish checkout is the verified
release commit, never moving main. The existing main workflow concurrency group
serializes recovery with normal release runs without cancelling an active run.
Do not queue multiple recovery invocations: GitHub retains only one pending run
per concurrency group.

Before publication credentials are issued, the read-only gate verifies:

- Target `77f6a7ac63b0f3c58a1d435c6f51e37ef516cc32` is an ancestor of main.
- Subject version and all six stamped manifests equal `3.16.0`.
- One parent and exactly one `Release-base` trailer both equal
  `fd79e6ed8ff568a885ab592418b97fbaeda20c33`.
- Exact run `52981189598` belongs to `diepzee/reef`, `ci.yml`, push/main and that
  target, and is completed/success. Its current job results must match all seven
  successful gates and the three reviewed skips; missing, truncated, duplicate,
  failed or cancelled jobs fail closed.
- The previous ancestral tag is `v3.15.0`, with exactly one release commit since
  it. The pre-stamp diff to the target parent contains no Python or TypeScript
  client changes. A changed client requires a separately reviewed recovery.
- Any existing remote tag, lightweight or annotated, peels to the exact target.
  Existing GitHub releases must have that tag and be stable/published. Only an
  actual HTTP 404 means absence; auth/network/rate-limit failures stop recovery.

The tag job repeats metadata, target-checkout, unchanged-client and collision
checks. It pushes an explicit SHA without force, re-reads the tag, and creates a
release using `--verify-tag`. Notes come from the target commit body, removing
only the existing machine trailers. No later source or notes are substituted.
Normal automatic release metadata/collision checks also use this helper.

| State | Result |
| --- | --- |
| No tag and no release | Create the exact tag, verify it, then create its release. |
| Matching tag only | Complete its release; leave the tag untouched. |
| Matching stable release and tag | Verified no-op, `published=false`; no registry retry. |
| Wrong-target tag, missing tag for existing release, draft/prerelease | Refuse before publication writes; require investigation. |
| API failure or unavailable exact CI evidence | Refuse; do not infer absence or bypass the gate. |

## Root-owned invocation after review and green checks

1. Merge the reviewed repair through the normal PR gates. Verify its exact
   merged main run is green. This executor CI does not replace the target's CI.
2. Confirm no release/recovery is active or already queued. Invoke once:

   ```sh
   gh workflow run ci.yml --repo diepzee/reef --ref main -f recover_release=3.16.0
   ```

3. Inspect the new workflow_dispatch run. Require recovery and tag success;
   expect publish to log `python=false` and `ts=false` for newly created release,
   or skip on a verified existing-release no-op. The preflight logs both false
   decisions even for a no-op. This manual path cannot publish registry packages.
4. Verify remote tag `v3.16.0` peels to the target and the GitHub release is
   published/stable with the target's notes. Verify the public 3.16.0 changelog
   still contains its 12 entries. Record actual client registry versions.
5. Stop on any mismatch. Do not force a tag, rerun the old workflow blindly,
   manually publish, or change the recovery allowlist to a newer main commit.

Client manifests were stamped 3.16.0 as part of the repository release, but
`git diff --name-only v3.15.0 77f6a7ac^ -- clients/python clients/ts` is empty.
Both registries remaining at 3.15.0 is expected. No generic partial-registry
recovery is implemented: this release needs none, and accepting arbitrary
package retries would exceed the remediation scope. Existing trusted publisher
workflow identity is unchanged. No provider, account, permission or secret
configuration is changed.

## Preparation evidence and limits

- 36 focused standard-library tests passed, including actual workflow predicate
  evaluation with skipped ancestors, failure/cancellation, recovery identity,
  version/trailer checks, moving main, changed clients, annotated/lightweight tag
  collisions, tag-only completion, release no-op and API errors.
- `ruff check scripts/ci` and formatting passed; actionlint 1.7.12 passed on
  `.github/workflows/ci.yml`.
- The read-only `release.py recover` preflight against live git/GitHub evidence
  passed on 2026-12-31: exact target verified, `python=false`, `ts=false`.
- Hosted checks and review of this repair remain required before merging.
  No publication-success claim is made by these local tests or preflight.
- Native PR #426 is excluded from 3.16.0; its unchanged-head iOS retry is separate
  evidence and does not make production native sign-in shipped. This repair
  changes no product behavior, rollout setting, collection or production state.

No release fragment is added: repository rules classify CI-only work as
`no-changelog`. The public release notes are not modified by the repair.
