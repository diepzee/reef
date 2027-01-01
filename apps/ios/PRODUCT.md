# Product

<!-- impeccable:product-schema 1 -->

## Platform

ios

## Users

The same households, people with several assistants, and small teams described in the [shared product context](../../PRODUCT.md), using an iPhone.

## Product Purpose

Reef keeps notes, files and artifacts available to people and their assistants. This workspace is the native SwiftUI client foundation, not a usable release. It launches a root screen and embeds a Share extension; authentication, capture and durable uploads are separate work.

## Operating Context

- Native iPhone app and Share extension, with an iOS 17 minimum deployment target.
- `Reef/` owns navigation and SwiftUI screens; `ReefShare/` owns the extension entry point; `Packages/ReefCore/` holds shared code.
- See [README.md](README.md) for committed build, simulator and packaging evidence. Simulator checks are not physical-device or distribution evidence.

## Capabilities and Constraints

- The development Share extension refuses capture and must never imply that it saved anything. Do not present this shell as a finished app.
- Authentication and uploads follow the supported HTTP contract; permissions, quota accounting and extraction remain server-owned.
- Signing, distribution identities, entitlements and TestFlight/App Store release are separate work. Keep tokens, signing assets and private documents out of git.
- Shared product boundaries still apply: Personal content is private, sharing requires a clear yes, deletion asks first, and people can export their data. These are product requirements, not claims that this native shell implements them.

## Brand Commitments

Preserve the Reef name and brain-coral mark, the shared glossary and plain language. Use the existing shared product principles: visible memory, deliberate sharing and independence from one assistant provider. Do not invent customer or usage evidence.

## Accessibility & Inclusion

Preserve the shared WCAG AA contrast commitment in light and dark. Native interaction guidance applies to this workspace; the website and browser app remain web surfaces.
