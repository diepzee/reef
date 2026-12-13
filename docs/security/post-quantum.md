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
| Reef to file storage (Cloudflare R2) | TLS | Not verified | Cloudflare decides what the endpoint accepts. Reef's image offers the hybrid key exchange |
| Reef to the sign-in provider (WorkOS) | TLS | Not verified | WorkOS decides what the endpoint accepts. Reef's image offers the hybrid key exchange |
| Reef to telemetry (Logfire) | TLS | Not verified | Pydantic (Logfire) decides what the endpoint accepts. Reef's image offers the hybrid key exchange |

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
| The database disk | Unknown | Not verified | Railway |

AES-256 is considered safe against known quantum attacks. The best known
attack (Grover's algorithm) halves the effective key length, which leaves 128
bits.

### Signatures and random values

| Where | What protects it | Post-quantum | Who controls it |
|---|---|---|---|
| Sign-in tokens issued by the sign-in provider | Classical signatures | No | WorkOS |
| Tokens Reef issues to connected assistants | HMAC-SHA256 (HS256, through FastMCP) under a key derived from `REEF_JWT_SIGNING_KEY`. Reef does not check this key's length | Yes. This is symmetric cryptography | Reef |
| Session cookies and staged confirmations | HMAC-SHA256 under `REEF_SESSION_SECRET`. Reef refuses to serve with a secret shorter than 64 characters (`MIN_SECRET_LENGTH` in `src/reef/limits.py`) | Yes. This is symmetric cryptography | Reef |
| Sign-in state in the browser sign-in | 256 random bits (`secrets.token_hex(32)` in `src/reef/web/routes_auth.py`) | Yes. Nothing to break but a guess | Reef |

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

1. **File storage (Cloudflare R2).** Whether the connection from Reef
   negotiates `X25519MLKEM768`.
2. **Sign-in provider (WorkOS).** The same question.
3. **Telemetry (Logfire).** The same question.
4. **The database disk.** Whether Railway encrypts it at rest.
5. **A real connector signing in after the token-encryption change (#262).**
   The tests cover both formats. Nobody has yet watched a real assistant
   connect and sign in on the new build.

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
