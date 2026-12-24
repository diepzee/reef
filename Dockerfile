# Every base image is pinned by digest, so a build cannot pick up a changed
# image under the same tag. Dependabot proposes the updates
# (.github/dependabot.yml).
FROM oven/bun:1@sha256:3aa040e5445efa09d75bb428a64ba50db13e2b3ac9b6b0c7f145615f62b2ee18 AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/bun.lock ./
RUN bun install --frozen-lockfile
COPY frontend/ ./
RUN bun run build

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
# postgresql-client-18, not Debian's default. pg_dump refuses to dump from a
# server newer than itself ("aborting because of server version mismatch"),
# so the client major version must be at least the database server's.
# Keep this package aligned with the server's major version when upgrading;
# Debian's default client can lag behind and make scripts/backup.py fail.
#
# Tesseract reads scanned pages on Reef's own servers, in Dutch, French and
# English (see reef.reading.pages). Each language, and the orientation data
# (osd), is its own package. The `tesseract-ocr` package is NOT installed:
# besides the program it holds fifteen training tools, and those depend on
# ICU, Pango, Cairo, GLib, fontconfig and X11, about 62 MB that nothing here
# runs. `tesseract` itself needs only libtesseract5, so the package is
# downloaded and that one file is taken out of it. Both come from the same
# `apt-get update`, so the program and its library are the same version.
#
# libheif reads an iPhone's photos (HEIC), with libde265 as its HEVC decoder
# (see reef.reading.heif). Both are LGPL, and Debian's own packages, so its
# security updates reach them. libheif1 also brings the dav1d plugin, a
# BSD-licensed AV1 decoder. `--no-install-recommends` keeps the encoders
# out: libheif-plugin-x265 is GPL, and nothing here writes a HEIC file.
#
# tini is the init process the start command puts at PID 1: see CMD below.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates gnupg \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] \
https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-18 tini \
        libtesseract5 tesseract-ocr-eng tesseract-ocr-osd \
        tesseract-ocr-nld tesseract-ocr-fra \
        libheif1 libheif-plugin-libde265 \
    && mkdir /tmp/tesseract && cd /tmp/tesseract \
    && apt-get download tesseract-ocr \
    && dpkg-deb --extract tesseract-ocr_*.deb . \
    && install -m 0755 usr/bin/tesseract /usr/local/bin/tesseract \
    && cd / && rm -rf /tmp/tesseract \
    && apt-get purge -y curl gnupg && apt-get autoremove -y \
    && rm -rf /var/lib/apt/lists/*
# Every uploaded file is parsed in a child process that runs as `reader`, a
# user with no home, no shell and nothing of the worker's: a parser bug that
# a hostile file triggers gets that user's rights, not the worker's. The
# worker can hand files to `reader` only because it runs as root, so this
# image has no USER line: a worker that is not root runs the child as
# itself, and the child could then read the worker's secrets from
# /proc/<worker>/environ (see reef.reading.sandbox, and
# tests/test_docker_context.py, which checks both).
#
# `reader` has a fixed id that no common image uses, and a group of the same
# id. The child caps how many processes its user may have (RLIMIT_NPROC),
# and Linux counts them by id across every container on the same kernel.
# The id `useradd --system` would pick, 999, is the one Postgres and Redis
# containers run as: their processes would use up the cap, and Tesseract
# could not start. useradd warns that the id is above the system range;
# that is expected.
RUN groupadd --system --gid 48271 reader \
    && useradd --system --uid 48271 --gid 48271 --no-create-home \
        --shell /usr/sbin/nologin reader \
    && groupadd --system --gid 48272 exporter \
    && useradd --system --uid 48272 --gid 48272 --no-create-home \
        --shell /usr/sbin/nologin exporter
COPY --from=ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 /uv /usr/local/bin/uv
WORKDIR /app
# LICENSE travels with pyproject.toml because the metadata names it:
# `license-files` is a build-time input, so `uv sync` below fails outright
# without it. A laptop always has the file; the build context only has what
# is copied here.
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
# The CLI workspace member must exist in the image: any plain `uv run`
# (service overrides, one-off commands) resolves the whole workspace, and a
# missing member aborts the run before Python even starts.
COPY clients/python ./clients/python
COPY --from=frontend /fe/dist ./frontend/dist
COPY --from=frontend /fe/dist-view ./frontend/dist-view
COPY --from=frontend /fe/dist-share ./frontend/dist-share
COPY scripts ./scripts
COPY site ./site
COPY piccolo_conf.py ./
# The Phase 1 auth spike ships in the same image so the gate can be tested
# by overriding the start command on a throwaway Railway service, rather
# than maintaining a second Dockerfile that could drift from this one.
COPY spike ./spike
RUN uv sync --frozen --no-dev
ENV PYTHONPATH=/app/src
# migrate.py wraps `piccolo migrations forwards` in an advisory lock, so two
# containers booting at once cannot run the same migration concurrently.
#
# The admin credential is needed for those first seconds only, so the server
# is exec'd through `env -u`: exec replaces PID 1, meaning no live process in
# the container retains the migration credential once boot completes -- not
# in os.environ, and not in any /proc/*/environ. Unsetting inside migrate.py
# would be weaker (the parent shell would keep it); this leaves nothing to
# read. The backup cron is a separate Railway service with its own variables,
# and the restore runbook pulls the credential from the Railway control
# plane, so neither is affected. The backup URL is scrubbed too in
# case it is ever set here; `env -u` on an unset name is a no-op. Both
# spellings are unset: the REEF_ names and the RIF_ ones the deployment
# may still be using, because scrubbing only the new name would leave the
# credential readable under the old one.
#
# What that exec puts at PID 1 is tini, an init process, with the server
# under it. `uv` as PID 1 never collects a process whose parent has ended,
# so each one stays behind as a zombie; tini collects them, and passes
# SIGTERM on. tini is in CMD, after `env -u`, and NOT an ENTRYPOINT, for two
# reasons. As ENTRYPOINT it would start before the migration and keep the
# admin credential in /proc/1/environ for as long as the container lives.
# And Railway replaces an image's ENTRYPOINT when a service sets its own
# start command, so it would not reach those services anyway: their start
# command names tini itself, `tini -- uv run ...` (see docs/runbook.md).
CMD ["sh", "-c", "uv run --frozen --no-dev python scripts/migrate.py && exec env -u REEF_MIGRATION_DATABASE_URL -u REEF_BACKUP_DATABASE_URL -u RIF_MIGRATION_DATABASE_URL -u RIF_BACKUP_DATABASE_URL tini -- uv run --frozen --no-dev python -m reef.server"]
