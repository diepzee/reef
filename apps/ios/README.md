# Reef for iPhone

Native SwiftUI client in the Reef monorepo. RUG-228 establishes the targets and
RUG-229 adds device sign-in. This is not a distributable product: browsing is
RUG-232, and capture/durable uploads are RUG-230/231. The embedded Share extension
still explicitly declines capture.

## Build and test

Minimum deployment target: iOS 17. CI selects Xcode 26.3 on `macos-15-intel`; local
validation currently uses Xcode 27.3 with the iOS 26.5 simulator. No Apple account,
production credentials or signing assets are needed for simulator tests.

From the repository root:

```sh
just ios-core-test
just ios-test
# Override the simulator when needed:
just ios-test 'platform=iOS Simulator,id=YOUR-SIMULATOR-ID'
```

The Xcode project and shared scheme are committed, so a clean checkout does not
need a project generator. Edit `project.yml` and run `just ios-generate` with
XcodeGen 2.46.0 when changing targets. Commit the generated project and plists.

`Reef/` owns app navigation and SwiftUI screens. `ReefShare/` owns the native
extension entry point. `Packages/ReefCore/` contains code usable by both targets.
The packaging test checks the actual embedded extension; the UI test launches
the native root. Package tests cover origin validation, callback validation, session renewal,
offline behavior and revocation without network access. The simulator also tests
actual Keychain persistence and deletion with ad-hoc signing.

## Boundaries

- Development bundle identifiers are provisional. Choose the distribution team,
  final IDs and provision the declared app-group/Keychain entitlements before distribution.
- The extension explicitly refuses capture in this development build; it must
  never imply it saved anything. Do not distribute this shell as a finished app.
- Use `contracts/http/` for the supported API contract in RUG-229. Permissions,
  quota accounting and extraction remain server-owned.
- Native version/build numbers are independent of server release stamping.
  TestFlight/App Store signing belongs to RUG-235, not ordinary PR jobs.
- Keep signing assets, real tokens and private documents out of git.

## CI and repository ownership

Native checks run for iOS, shared-contract and CI-policy changes. CI uses the
iPhone 17 Pro / iOS 26.2 simulator; the documented local default is iOS 26.5.
The initial macOS 26 arm64 run failed before acquiring a runner, so CI uses the
supported Intel image. The pin is explicit rather than following `latest`.
See the [runner image manifest](https://github.com/actions/runner-images/blob/main/images/macos/macos-15-Readme.md).

The repository's `Required checks` gate fails when a selected job fails, is
cancelled or unexpectedly skips. See [the monorepo guide](../../docs/monorepo.md)
for dependency routing, ownership and deployment activation steps.

## Native sign-in (RUG-229)

The app now opens system-browser sign-in, stores separate device credentials in
Keychain, restores them on launch and handles renewal, offline errors and logout.
The supported versioned HTTP flow and compatibility policy live in
[`contracts/http/README.md`](../../contracts/http/README.md).

Tests use ad-hoc simulator signing, requiring no Apple account; unsigned apps
cannot access Keychain. Both targets declare the same Keychain access group and
app group in `project.yml`. Provision these identifiers during RUG-235. The local
Keychain test writes only to a random synthetic service origin and cleans up.
The UI points to production; sign-in endpoints work there only after the backend
change is merged. Browsing, capture and durable uploads remain separate tickets.
