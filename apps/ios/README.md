# Reef for iPhone

Native SwiftUI client in the Reef monorepo. This is the RUG-228 foundation,
not a usable release: the root screen launches and the Share extension
is embedded, but it does not accept or upload content yet. Authentication is
RUG-229; capture and durable uploads are RUG-230/231.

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
the native root. Package tests cover origin validation without network access.

## Boundaries

- Development bundle identifiers are provisional. Choose the distribution team,
  final IDs and app-group/Keychain entitlements before adding device auth/handoff.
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
