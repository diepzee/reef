# Post-quantum security (RUG-110)

**Status:** checked on 13 Dec 2026. This page lists every place Reef uses
cryptography, and says for each one whether it holds against an attacker
with a quantum computer.

**The risk this addresses.** Someone can record encrypted traffic today and
keep it. If a large quantum computer exists later, it can break the classical
key exchange and decrypt that recording. A post-quantum key exchange closes
this. Reef uses `X25519MLKEM768`: a hybrid of classical X25519 and ML-KEM-768.
An attacker has to break both.

**What it does not address.** Signatures (certificates, sign-in tokens) are
still classical. Forging one needs a quantum computer at the moment of the
attack, so recorded traffic does not help. That risk is later and smaller.

The operational notes are in the runbook: see "Post-quantum security
(RUG-110)" in [`docs/runbook.md`](../runbook.md).

## Inventory

"Post-quantum" has four values here:

- **Yes**: holds against known quantum attacks.
- **When the client supports it**: the server accepts it; the client decides.
- **No**: classical only.
- **Not verified**: nobody has checked.

### Data on the move

| Where | What protects it | Post-quantum | Who controls it |
|---|---|---|---|
| Public traffic to `reefwith.me`: the site, the web app and the assistant connection (`/mcp`) | TLS 1.3. The server accepts the hybrid key exchange `X25519MLKEM768` | When the client supports it. Current Chrome, Firefox and Safari do, and so do clients built on OpenSSL 3.5 or later. Older clients fall back to classical key exchange | Cloudflare, in front of Reef |
| TLS certificate of `reefwith.me` | Classical signatures | No. This is the same everywhere on the web today | Certificate authorities and browsers |
| `reef-app`, `reef-worker` and `reef-backup` to the database | TLS, required by `PGSSLMODE=require` on all three services. The connection negotiates `X25519MLKEM768` | Yes for the key exchange. `require` encrypts the connection but does not check the server's certificate | Reef (the variable, the app image) and Railway (the database image, Postgres 18.7) |
| Between services on Railway's private network | Railway's WireGuard | No | Railway |
| Reef to file storage (Cloudflare R2) | TLS 1.3. The connection negotiates `X25519MLKEM768` | Yes for the key exchange. Checked from inside the app container on 13 Dec 2026 | Cloudflare decides what the endpoint accepts. Reef's image offers the hybrid key exchange |
| Reef to the sign-in provider (WorkOS) | TLS 1.3. The connection negotiates `X25519MLKEM768` | Yes for the key exchange. Checked from inside the app container on 13 Dec 2026 | WorkOS decides what the endpoint accepts. Reef's image offers the hybrid key exchange |
| Reef to telemetry (Logfire) | TLS 1.3. The connection negotiates `X25519MLKEM768` | Yes for the key exchange. Checked from inside the app container on 13 Dec 2026 | Pydantic (Logfire) decides what the endpoint accepts. Reef's image offers the hybrid key exchange |

Reef's side of every outgoing connection comes from the app image. The image
has OpenSSL 3.5.9. OpenSSL 3.5 is the first version that offers
`X25519MLKEM768` by default. CI fails the build when the image's Python
reports an OpenSSL older than 3.5 (`.github/workflows/ci.yml`, step "Python's
OpenSSL offers post-quantum key exchange").

### Data at rest

| Where | What protects it | Post-quantum | Who controls it |
|---|---|---|---|
| Stored sign-in state for connectors: registrations and token sets, on the app's volume | AES-256-GCM. The key is derived from `REEF_JWT_SIGNING_KEY` with HKDF-SHA256 (`src/reef/oauth_store.py`). Records written before RUG-110 are in Fernet (AES-128). Reef still reads those, and rewrites each one as AES-256-GCM the first time it is read | Yes, once rewritten. A record that is never read again stays on AES-128 | Reef |
| Stored files and backups, in Cloudflare R2 | AES-256, applied by the storage provider | Yes | Cloudflare. Reef does not encrypt files or dumps itself before upload |
| The database disk | Railway's data processing agreement says "Databases are encrypted at rest". It names no algorithm and does not name volumes | Not verified. Symmetric disk encryption of normal strength would hold; Reef cannot check it from inside the service | Railway |

AES-256 is considered safe against known quantum attacks. The best known
attack (Grover's algorithm) halves the effective key length, which leaves 128
bits.

### Signatures and random values

| Where | What protects it | Post-quantum | Who controls it |
|---|---|---|---|
| Sign-in tokens issued by the sign-in provider | Classical signatures | No | WorkOS |
| Tokens Reef issues to connected assistants | HMAC-SHA256 (HS256, through FastMCP) under a key derived from `REEF_JWT_SIGNING_KEY`. Reef requires a nonempty value for the OAuth proxy, but enforces no minimum length; see the code review below | Yes, with a sufficiently random secret. The deployed secret's strength was not checked | Reef |
| Session cookies and staged confirmations | HMAC-SHA256 under `REEF_SESSION_SECRET`. Reef refuses to serve with a secret shorter than 64 characters (`MIN_SECRET_LENGTH` in `src/reef/limits.py`) | Yes. This is symmetric cryptography | Reef |
| Sign-in state in the browser sign-in | 256 random bits (`secrets.token_hex(32)` in `src/reef/web/routes_auth.py`) | Yes. Nothing to break but a guess | Reef |

### Code review follow-up (RUG-131, 13 Dec 2026)

**Signing key: recommend the same minimum, but do not enforce it yet.**
`server.main()` checks `REEF_SESSION_SECRET` against `MIN_SECRET_LENGTH = 64`
before serving HTTP, except in explicit insecure development mode. In
contrast, `AuthSettings.jwt_signing_key` is a string supplied through settings,
with no length validator. `_build_auth()` requires a nonempty value for the
OAuth proxy and passes it to FastMCP and `build_oauth_store()`. Reef does not
generate it at a fixed length. FastMCP 3.4.6 warns below 12 characters but
still accepts the string and derives a signing key from it. Derivation does
not make a predictable input secret random.

Enforcing 64 characters now could prevent a deployment with a shorter key
from starting. No startup check was added, and no production secret was
read. Recommend at least 32 cryptographically random bytes encoded as 64 hex
characters, then enforce the shared minimum only after the operator has
checked existing deployments. Length alone does not establish randomness.
Plan any rotation first: the same secret derives the OAuth store's encryption
keys (`src/reef/oauth_store.py`), so replacing it invalidates issued tokens
and makes existing stored connector state unreadable. Connectors would need
to register and sign in again unless their stored state is migrated.

**Database server verification: prerequisites, not a settings change.**
Reef passes its DSN to Piccolo's asyncpg engine (`src/reef/db.py`). Set
`PGSSLMODE=verify-full` and `PGSSLROOTCERT` to a readable PEM CA certificate
file on each of `reef-app`, `reef-worker` and `reef-backup`; the equivalent
DSN parameters are `sslmode=verify-full` and `sslrootcert=/path/to/root.crt`.
Check for DSN parameters that override the environment. This verifies both
the certificate chain and the hostname used to connect. asyncpg and the
backup client's libpq support this mode. See the [asyncpg connection
options](https://magicstack.github.io/asyncpg/current/api/index.html#asyncpg.connection.connect)
and [Postgres certificate verification](https://www.postgresql.org/docs/18/libpq-ssl.html).

On Railway's private network, obtain the database service's public CA
certificate through a trusted operator channel and distribute that file to
the three clients. It is not a public web CA supplied by the private DNS
name. The [Railway Postgres image's certificate setup](https://github.com/railwayapp-templates/postgres-ssl/blob/main/init-ssl.sh)
uses `/var/lib/postgresql/data/certs/root.crt`; confirm the deployed image's
actual certificate chain before using it. Copy only the public certificate,
never its private key, and verify its fingerprint through that trusted
channel. Do not establish trust from an unverified network handshake alone.

The server certificate must cover the exact private hostname in Reef's DSN
in its subject alternative names. The current upstream image supports
Railway's service hostnames, but this review did not inspect the deployed
certificate. If its names do not match, provision a matching certificate
signed by the trusted CA before enabling verification. Keep the CA stable
across server certificate renewals, or distribute a replacement trust bundle
before rotating it.

A missing or wrong CA file, expired certificate, or hostname mismatch stops
new database connections. That can prevent app startup, stop worker jobs and
fail backups. Test each client's chain and hostname first. Connection
settings remain unchanged; this does not verify production's certificate.

**Database client comment.** The Dockerfile now states the lasting rule:
the `pg_dump` client major version must be at least the server's. It no
longer names the stale server patch version 18.4. The recorded production
version remains Postgres 18.7 in the inventory above; no image was changed.

### Supply chain

Every base image is pinned by digest in the three Dockerfiles (`Dockerfile`,
`deploy/embed/Dockerfile`, `deploy/rerank/Dockerfile`). A build cannot pick up
a changed image under the same tag. Dependabot proposes the updates each week
(`.github/dependabot.yml`). This is not post-quantum work. It keeps the
OpenSSL version above from changing without a pull request.

## What we do not claim

- **Not "quantum-proof".** No one can promise that. The claim is: the key
  exchange holds against the quantum attacks known today.
- **Not for every visitor.** A client without `X25519MLKEM768` gets classical
  key exchange. Reef does not refuse such clients.
- **Not certificates.** Certificate signatures are classical. Post-quantum
  certificates are not in use on the public web yet.
- **Not sign-in tokens.** WorkOS issues and signs them. Reef cannot change how.
- **Not Railway's private network.** WireGuard is classical. The database
  link is covered anyway, because it runs TLS inside that network.
- **Not proof of who the database is.** `PGSSLMODE=require` encrypts. It does
  not verify the server's certificate. The private network is what limits who
  can answer on that address.
- **Not end-to-end encryption.** Reef's servers read engrams and files in
  order to search them. Encryption protects them on the way and in storage.

## Not yet verified

1. **The database disk.** Railway's data processing agreement (Exhibit C)
   says databases are encrypted at rest. It names no algorithm, and its
   volume documentation says nothing about encryption. Reef's database is a
   volume on a Railway service. Ask Railway to confirm that this covers
   volumes, and with which algorithm.
2. **A fresh sign-in by a real connector after the token-encryption change
   (#262).** Connectors that were signed in before the change still work
   and refresh their tokens on the new build (seen on 13 Dec 2026). Nobody
   has yet watched a real assistant sign in from nothing.

## Verified on 13 Dec 2026

From inside the `reef-app` container (OpenSSL 3.5.9, which is also the
library the app's Python uses), with OpenSSL's default offer and with only
`X25519MLKEM768` offered, each of these completed a TLS 1.3 handshake with
`X25519MLKEM768` and a valid certificate:

- the file storage endpoint (`REEF_S3_ENDPOINT`);
- the sign-in provider (`WORKOS_AUTHKIT_DOMAIN` and `api.workos.com`);
- telemetry (`logfire-eu.pydantic.dev` and `logfire-us.pydantic.dev`).

This shows what the endpoints accept and what the image offers. It was a
handshake with `openssl s_client`, not a capture of the app's own requests.

When you verify one, move its row in the inventory and date it.

## How to re-check

You need OpenSSL 3.5 or later locally: `openssl version`.

Each command offers only `X25519MLKEM768`. If the handshake completes, the
server accepted it. If the server does not, the handshake fails with an
alert. The output also names the negotiated group.

**Public traffic:**

```sh
openssl s_client -connect reefwith.me:443 -groups X25519MLKEM768 -tls1_3 </dev/null
```

**The database.** Postgres starts in plain text and then upgrades, so
`s_client` needs `-starttls postgres`. Run it from a shell that can reach
the database. Take the host and port from the database URL, and do not paste
the URL itself: it holds the password.

```sh
openssl s_client -connect <database-host>:<port> -starttls postgres -groups X25519MLKEM768 -tls1_3 </dev/null
```

**The other endpoints (the three open items above).** The same first command
answers the question for any HTTPS endpoint: replace `reefwith.me` with the
endpoint's host name.

**The image.** CI checks the OpenSSL version on every pull request. To see
it by hand in a built image:

```sh
docker run --rm <image> uv run --frozen --no-dev python -c "import ssl; print(ssl.OPENSSL_VERSION)"
```

**`PGSSLMODE`.** In the Railway dashboard, open the variables of `reef-app`,
`reef-worker` and `reef-backup`. Each must show `PGSSLMODE` with the value
`require`.

Re-check after any of these: a change of hosting or of the proxy in front of
Reef, a new database image, or a base image update that touches OpenSSL.
