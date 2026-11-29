# Base images are pinned by digest (the multi-arch index) so a rebuild gets the
# same bytes; the tag beside each is what the digest was resolved from. To
# update: docker buildx imagetools inspect <image:tag>, copy the index Digest.

# ---- Stage 1: build the React frontend ----
FROM node:22-slim@sha256:43ac6c60b8f89723f746e8a92ce91abd5017e627ce1ddfe4238355d3a30b772c AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
# Self-host builds pass --build-arg VITE_AUTH_DISABLED=true (docker-compose does
# this) to bake single-user mode into the bundle: no login, no marketing pages.
# Cloud builds omit it, so the committed frontend/.env.production (Firebase
# login) applies — Vite gives real env vars priority over .env files.
ARG VITE_AUTH_DISABLED=false
ENV VITE_AUTH_DISABLED=${VITE_AUTH_DISABLED}
# An organisation's self-hosted build passes --build-arg VITE_AUTH_MODE=local:
# sign-in with local accounts (AUTH_PROVIDER=local on the backend), no
# marketing pages, fonts served from the image.
ARG VITE_AUTH_MODE=""
ENV VITE_AUTH_MODE=${VITE_AUTH_MODE}
# One id per image build (frontend/src/buildCheck.js compares it with the
# server's X-Reliafy-Build header); pass --build-arg BUILD_ID=<git sha> to pick it.
ARG BUILD_ID=""
RUN VITE_BUILD_ID="${BUILD_ID:-$(date -u +%Y%m%d%H%M%S)-$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')}" \
    && export VITE_BUILD_ID && npm run build
# Cloud builds also prerender the marketing pages (landing/blog/legal) to
# static HTML for search indexing, plus sitemap.xml and robots.txt. Self-host
# builds (either kind) skip it — they have no marketing pages.
RUN if [ "$VITE_AUTH_DISABLED" != "true" ] && [ "$VITE_AUTH_MODE" != "local" ]; then npm run prerender; fi

# ---- Stage 2: Python backend serving the built frontend ----
FROM python:3.11-slim@sha256:bab1b7ef4b450c81002278d035eff85ebe394ae94df904f7a3ba14f7e16e487b
WORKDIR /code

# Everything that needs build tools happens in ONE layer that also removes
# them: a later `apt-get purge` in a separate RUN only hides files, and the image
# (downloaded on every Cloud Run cold start) would still carry them.
#
# - Python packages come from requirements.lock: exact versions with hashes,
#   generated from requirements.txt by tools/lock_requirements.sh.
# - RePyability v0.20 is pinned by its tag's commit (tag v0.20 = 5e81ea18).
#   Keep "RePyability vX.Y" here in step with the commit below: Download as
#   Python reads it to print the user's install line (rbd_export.detect_versions).
# - RePyability is installed --no-deps, after the rest, so our pinned
#   surpyval stays authoritative (it declares surpyval>=0.29, uncapped, and
#   --no-deps stops pip re-resolving it to a newer one; see requirements.txt).
# - firebase-admin is installed --no-deps with only what its auth module needs
#   (google-auth, cachecontrol, pyjwt, requests, httpx, all in the lock): we only verify ID
#   tokens, and its Firestore / Cloud Storage / gRPC dependencies (~60 MB) are
#   never imported.
# - Libraries' own test suites are stripped, and pip is removed: neither is
#   needed at runtime, and together they're ~100 MB.
COPY requirements.lock ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends git build-essential \
    && python -m pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --require-hashes -r requirements.lock \
    && pip install --no-cache-dir --no-deps "git+https://github.com/derrynknife/RePyability.git@5e81ea18928cb30069e6755577b8825e7d19db07" \
    && pip install --no-cache-dir --no-deps "firebase-admin==7.7.0" \
    && python -c "import firebase_admin, firebase_admin.auth, surpyval, repyability, access_parser, defusedxml, openpyxl" \
    && find /usr/local/lib/python3.11/site-packages -depth -type d \( -name tests -o -name test \) \
         -not -path '*/_pytest/*' -prune -exec rm -rf {} + \
    && python -m pip uninstall -y pip \
    && apt-get purge -y --auto-remove git build-essential \
    && rm -rf /var/lib/apt/lists/* /root/.cache

# No display on the server: skip matplotlib's GUI-backend probing at import.
# Its font/config cache goes to /tmp (the app user's home is read-only).
ENV MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib

COPY backend/ ./backend/
# Precompile our own code so a cold start doesn't byte-compile it.
RUN python -m compileall -q backend
COPY --from=frontend /frontend/dist ./frontend/dist

# Run as an unprivileged user. The code stays root-owned (read-only to the
# app); nothing is written at runtime except under /tmp.
RUN useradd --system --uid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin app
USER 10001:10001

# Cloud Run injects $PORT (default 8080); fall back to 8000 for local runs.
EXPOSE 8080
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
