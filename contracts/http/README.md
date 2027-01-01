# Native HTTP v1

`reef.openapi.yaml` is the supported native surface. Browser `/api/*` routes and
MCP OAuth credentials are separate interfaces. Provider tests call the actual
native routes with real database policies and validate responses against these
schemas; Swift tests decode the same synthetic `fixtures/native-v1.json`.

## Sign-in and device authority

1. The app creates a random verifier and state, retaining both in memory. POST
   `/api/native/v1/sign-in` sends the S256 challenge and state. No account or
   credential is supplied. The response names a same-origin browser URL and a
   ten-minute public request, containing no identity or account authority.
2. `ASWebAuthenticationSession` opens that URL. Reef uses its existing AuthKit
   browser sign-in, then shows the account and asks for explicit approval. The
   browser-only approval route requires the existing cookie and CSRF header.
3. Approval creates a distinct remembered device labelled “Reef for iPhone”. It
   stores the short-lived grant in the existing encrypted volume-backed store.
   The fixed callback `me.reefwith.ios.development://sign-in?state=…` carries only
   state. The app checks scheme, host, path, query and state; no arbitrary return
   URL is supported. Bundle identity remains provisional until distribution.
4. POST `/token` presents the public request and the retained verifier. It
   consumes the grant once. Credentials return only in an uncached JSON body;
   browser cookies are neither read nor issued by native authenticated routes.
5. Access credentials last 15 minutes. A separate renewal credential permits
   renewal for 90 days of inactivity, at most one year from original sign-in,
   matching remembered browsers. Renewal never resets that original timestamp.
   Renewal credentials are not one-use: the app and Share extension can renew
   concurrently. Every authenticated request checks the stored device and person
   epoch; revocation blocks already-issued access and renewal credentials too.

Short-lived grants inherit the existing **single app process, one attached
volume** deployment assumption. In-process locking makes consumption atomic in
that deployment. Do not enable multiple processes/replicas without moving grant
consumption to an atomic shared store. Expired records are handled by the store's
TTL. A lost exchange response requires a fresh sign-in, never replaying a grant.

Native credentials use purpose-separated signing with the existing session
implementation. They are rejected as browser cookies and MCP bearer tokens.
Web Settings lists and revokes native devices using the same owner-only policy;
“sign out everywhere” also ends native sessions. Other devices remain usable.

## Client storage and outcomes

Credentials are stored only in Keychain, with
`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` and synchronization disabled.
The app and extension declare the same Keychain access group and app group.
Signed device builds need those identifiers provisioned; physical-device sharing
is verified in RUG-235. Simulator tests use local ad-hoc signing (no Apple account) so Keychain access
is exercised with the declared group. This does not prove signed physical-device
extension handoff.

An offline or temporary server failure retains credentials and offers retry. A
confirmed 401 ends local access. Local logout clears Keychain immediately and
attempts server revocation; if offline, the UI explicitly says revocation was not
confirmed and points to web Settings. Pending network responses cannot restore a
session after logout. Credentials never enter ordinary preferences, URLs or logs.

The app checks both its expected HTTPS origin and the exact callback; its URL
transport follows no redirects and has no cookie jar or disk cache. Apple
references: [web authentication](https://developer.apple.com/documentation/authenticationservices/aswebauthenticationsession/),
[device-only Keychain accessibility](https://developer.apple.com/documentation/security/ksecattraccessibleafterfirstunlockthisdeviceonly).

## Content, errors and retries

Paths use the person's space alias, not a global space namespace. Unknown and
inaccessible content both return 404. Collection filters for a missing or
inaccessible space return an empty collection. The server remains authoritative for folder
membership, read-only access and storage charged to the space owner.

Native requests share the existing public-account workload budget and lease
lifetime, including uploads that own their storage transactions. A refused
request returns `429 rate_limited` with `Retry-After`, or
`503 workload_unavailable` when admission cannot be checked. Identity and
storage status retain their separate bounded allowance; changing clients does
not create a fresh public budget. Existing upload size and account storage limits
still apply. Authenticated self-logout remains available when those work
allowances are exhausted or workload accounting is unavailable; it still checks
the current account epoch and device before committing revocation. This recovery
exemption does not apply to renewal, other device mutations or content writes.

Native note saves require `expected_version`, including `0` for initial creation.
A stale save returns `409 version_conflict`; preserve the local draft and read the
current version. `409 storage_limit` means the owner's account allowance is full.
Malformed input returns `400 bad_request`; an over-limit upload returns
`400 file_too_large`, both with actionable detail. Treat errors as codes; detail text may improve.

Uploads preserve originals. Repeating an upload currently creates another file;
it does not deduplicate the request. Durable
operation-key semantics belong to RUG-231. Until then an `Idempotency-Key` header
is explicitly rejected with `400 unsupported_idempotency`; a client must not
assume that header makes retries safe or silently retry ambiguous uploads. The
schema covers this refusal, without claiming a durable queue already exists.

File download returns a 302 to a short-lived signed object URL. Fetch that URL
without the Reef Authorization header; the native session transport deliberately
does not follow it automatically. Never log the signed URL.

GET may be retried after connection failure. Do not automatically retry consumed
sign-in grants or ambiguous writes. On 401, attempt renewal once; if that is also
rejected, clear local access and ask for sign-in. Never downgrade to cookies.

## Compatibility and models

v1 is the oldest supported native contract. Keep its routes, required fields and
field meanings through all 0.1 clients and for at least six months after a v2
client ships. New response fields are additive and clients ignore unknown fields.
Never add a required request field or narrow an accepted enum in place. A breaking
change needs a new path version and an explicit retirement decision.

`compat/v1-auth.schema.json` freezes the first consumer's required auth fields.
Tests validate newer server responses against it as well as today's OpenAPI.
Keep it unchanged when adding newer versions. Initial Swift auth models are small
and handwritten; generation would add another toolchain for four types. Introduce
pinned, reproducible generation when RUG-232 adds the broader content models.

The browser-only consent HTML/approval route is deliberately outside this native
client contract. Real-device sign-in and signed app/extension Keychain sharing are
still needed before distribution; a simulator smoke test does not prove them.
