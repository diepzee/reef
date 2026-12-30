# Working in the Reef monorepo

One repository, independently testable clients. Backend and web development do
not require Xcode. Ordinary native PR builds require no Apple account or signing
credentials. Use synthetic examples in every shared fixture.

| Path | Owns | Checks |
| --- | --- | --- |
| `src/reef/`, `tests/` | Server behavior, authorization, quotas, extraction | `just test`, `just lint` |
| `frontend/` | Web/PWA screens and browser clients | `bun test`, `bunx tsc --noEmit`, `bun run build`, Playwright (inside frontend) |
| `clients/python/`, `clients/ts/` | Installed assistant/terminal clients | Backend suite includes CLI parity; Node builds/tests in CI |
| `apps/ios/Reef/` | Native SwiftUI app | `just ios-test` |
| `apps/ios/ReefShare/` | Native Share-extension entry point | Embedded-extension packaging test |
| `apps/ios/Packages/ReefCore/` | Swift shared by app and extension | `just ios-core-test` |
| `contracts/http/` | Future supported HTTP schemas, compatibility notes, synthetic consumer fixtures | Selects server, web, native and CLI checks |
| `scripts/ci/`, `.github/` | Dependency routing and required checks | `just ci-test`; all CI lanes |

## Working together

Keep these existing paths; do not move backend/web/CLI code to make room for the
native app. Assign changes by module and preserve concurrent work. An API change
needs server and consumer owners to agree on compatibility and fixtures before
implementation. Old native versions can remain installed after a server deploy.
Keep authorization and storage policy on the server; a client is not an authority.

Put shared Swift logic in ReefCore only when the app or extension actually needs
it. Shared code does not grant shared storage: app-group and Keychain entitlements
need explicit design in the sign-in/capture tickets. Signing, TestFlight and App
Store publishing belong to RUG-235, separate from ordinary CI.

## CI selection and the merge gate

The CI workflow always starts. `scripts/ci/policy.py` examines the entire git diff,
including removed paths and both sides of renames. It has no 300-file API limit.
Unknown paths or unavailable history select every lane, rather than silently
skipping checks.

- iOS-only changes select native tests.
- Server changes select backend/CLI tests and the image build.
- Web changes also select frontend and all browser engines; backend tests include
  web/API source contracts.
- HTTP contracts select every consumer and server lane.
- CI policy/workflow changes select every lane and run the policy's own tests.
- Documentation selects backend claim/example checks. Changelog fragments use
  their separate always-triggered workflow. Release analysis runs on PRs.

`Required checks` runs with `always()` after selection and every check. It requires
success for each selected job; failure, cancellation, missing results or an
unexpected skip block it. A failure to select jobs also blocks it. Release tagging
on main depends on this gate, so intentionally skipped unrelated lanes do not
silently prevent a valid release or permit a failed selected lane.

`just ci-test` exercises native-only, backend-only and contract changes, real git
renames/deletions and >300 paths, each required-job failure/cancellation/skip,
malformed selection, the gate's actual nonzero exit, workflow dependencies and
container watch-path coverage.

## Production deployment boundaries

The app, worker and backup share the root Dockerfile. Their reviewed watch paths
are in `deploy/watch-paths.json`: all repository COPY inputs, Dockerfile and
metadata are included; native-only files are excluded. The tests check this
against the actual Dockerfile. `apps/` is also excluded from the Docker context.
The model services are manually deployed and have no Git source; Postgres is
image-based. Do not change their settings as part of this rollout.

Railway watch patterns are service settings. This JSON is the source of the
reviewed list, **not an automatically applied Railway config file**. Railway's
[config-as-code mechanism is deprecated](https://docs.railway.com/config-as-code),
so introducing a new railway.json would not reliably activate the policy.

### Activation with the approved merge

1. Observe all checks on the final PR head, including native tests and `Required
   checks`. Keep the old required Backend and Frontend checks during transition.
2. Add `Required checks` (GitHub Actions integration 15368) to the existing main
   ruleset, preserving its other rules and bypass actors. Do not remove the old
   requirements until main contains the new workflow. Also keep the separate
   changelog check enabled.
3. Merge only with user authorization. Then set the three Git-connected services'
   watch patterns to the exact JSON list and read them back. Preserve source,
   start command, variables, cron, health checks and all other service settings.
4. Confirm a subsequent native-only commit skips server deployment, while a server
   or shared Docker input still deploys. Record the observed configuration and
   deployment evidence in RUG-228.

Until these activation steps are recorded, routing and watch policy are reviewed
code, not a claim that production protection/settings have changed. This avoids
requiring a check that has not yet been proved or altering deployment while the
foundation PR is still a draft.

The helper supplies explicit JSON on stdin because Railway CLI 5.78 ignores
service-config flags when stdin is not a terminal. The exact watch-path change can be reviewed without writing anything:

```sh
python3 scripts/ci/watch_paths.py
# During the approved merge rollout:
python3 scripts/ci/watch_paths.py --apply
```

This targets the existing production project explicitly and changes only
`build.watchPatterns` on the three named services in one change set. Railway may
redeploy for a configuration change; verify app and worker health afterward.
Never paste a full environment config into a ticket: it contains credentials.
