"""Runtime configuration.

Persistence is MongoDB. In production point ``MONGODB_URI`` at a MongoDB Atlas
cluster; locally, if no URI is set or the cluster can't be reached, the app
falls back to an in-memory MongoDB simulator (see :mod:`backend.db`) so it runs
with no external dependencies. Everything is driven by environment variables.
"""

from __future__ import annotations

import os


MONGODB_URI = os.environ.get("MONGODB_URI")
MONGODB_DB = os.environ.get("MONGODB_DB", "reliafy")
# Short server-selection timeout so the simulator fallback kicks in quickly
# when Atlas is unreachable, rather than hanging on startup.
MONGODB_TIMEOUT_MS = int(os.environ.get("MONGODB_TIMEOUT_MS", "3000"))

# Upload ceiling for CSV datasets. Raw bytes are stored inside the Mongo
# document, whose hard limit is 16MB — stay well under it.
MAX_UPLOAD_BYTES = int(os.environ.get("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))
# A dataset's two tables (its life data and its measurements) live in one
# document: together they stay under this, so the document (with its columns,
# checksums and preview-free metadata) never nears Mongo's 16 MB.
MAX_DATASET_BYTES = int(os.environ.get("MAX_DATASET_BYTES", str(12 * 1024 * 1024)))
# Shape limits for a CSV read into a DataFrame (uploads and stored datasets).
# Life data is long and narrow; these sit far above any real dataset while
# keeping one parse's memory bounded.
MAX_CSV_ROWS = int(os.environ.get("MAX_CSV_ROWS", "500000"))
MAX_CSV_COLS = int(os.environ.get("MAX_CSV_COLS", "500"))
# Default ceiling on a request body. Routes that take larger files (Excel
# workbooks, diagram imports, upload links) have their own higher caps and
# CSV routes a lower one; see backend/http_limits.py.
MAX_REQUEST_BYTES = int(os.environ.get("MAX_REQUEST_BYTES", str(10 * 1024 * 1024)))

# Outbound transactional email (team invites, share notifications). Optional:
# unset -> sends are logged no-ops. Works with any SMTP provider (Gmail app
# password, Resend, Postmark, SES).
# Operator push notifications (Pushover). Unset -> logged no-op. Preferred over
# email for operator alerts: it reaches a phone in seconds. User-facing mail
# (invites, share notifications) still goes over SMTP below.
PUSHOVER_TOKEN = os.environ.get("PUSHOVER_TOKEN")
PUSHOVER_USER = os.environ.get("PUSHOVER_USER")
# Push an operator alert when the server hits an unexpected error. On by
# default wherever push is configured; set false to keep a dev machine quiet.
PUSH_ERROR_ALERTS = (os.environ.get("PUSH_ERROR_ALERTS", "true").strip().lower()
                     not in ("0", "false", "no", "off"))

SMTP_HOST = os.environ.get("SMTP_HOST")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER")
SMTP_PASS = os.environ.get("SMTP_PASS")
EMAIL_FROM = os.environ.get("EMAIL_FROM")


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes", "on")


# ---- Authentication --------------------------------------------------------
# When AUTH_DISABLED is set, the backend skips Firebase token verification and
# treats every request as one fixed user. This is "single-user mode" — the
# supported way to run a self-hosted instance (and local development) with zero
# external dependencies. Never enable it on a multi-user/cloud deployment.
AUTH_DISABLED = _truthy(os.environ.get("AUTH_DISABLED"))
DEV_USER_ID = os.environ.get("DEV_USER_ID", "dev-user")
# Cloud Run sets K_SERVICE in every container it runs. Single-user mode there
# would serve one shared account to the whole internet, so refuse to start.
if AUTH_DISABLED and os.environ.get("K_SERVICE"):
    raise RuntimeError(
        "AUTH_DISABLED is set on a Cloud Run service (K_SERVICE is present). "
        "Single-user mode is for local and self-hosted installs only; unset "
        "AUTH_DISABLED for this deployment."
    )

# A private test site: when ALLOWED_EMAILS is set (comma-separated), only those
# verified addresses may use the API; every other signed-in account gets a 403.
# Empty (the default) leaves sign-in open, as on reliafy.com.
ALLOWED_EMAILS = {
    e.strip().lower()
    for e in os.environ.get("ALLOWED_EMAILS", "").split(",")
    if e.strip()
}

# Which sign-in a multi-user deployment uses: "firebase" (the default, as on
# reliafy.com) or "local" (email-and-password accounts kept in this app's own
# database, for a self-hosted organisation; see backend/local_accounts.py).
# AUTH_DISABLED (single-user mode) wins over both.
AUTH_PROVIDER = (os.environ.get("AUTH_PROVIDER") or "firebase").strip().lower()
if AUTH_PROVIDER not in ("firebase", "local"):
    raise RuntimeError(f"AUTH_PROVIDER must be 'firebase' or 'local', not {AUTH_PROVIDER!r}.")
if AUTH_DISABLED and AUTH_PROVIDER == "local":
    raise RuntimeError("AUTH_DISABLED and AUTH_PROVIDER=local can't both be set: pick one.")
LOCAL_AUTH = AUTH_PROVIDER == "local"


def _env_or_file(name: str) -> str:
    """``NAME``, or the contents of the file named by ``NAME_FILE`` (Docker and
    Kubernetes secrets), stripped. Empty when neither is set."""
    path = (os.environ.get(f"{name}_FILE") or "").strip()
    if path:
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip()
        except OSError as exc:
            raise RuntimeError(f"{name}_FILE points at a file that can't be read: {path}") from exc
    return (os.environ.get(name) or "").strip()


# Local accounts (AUTH_PROVIDER=local). The first administrator is created on
# first start from these when the database has no accounts yet; without them,
# the sign-in page offers a one-time setup form instead.
LOCAL_ADMIN_EMAIL = (os.environ.get("LOCAL_ADMIN_EMAIL") or "").strip()
LOCAL_ADMIN_PASSWORD = _env_or_file("LOCAL_ADMIN_PASSWORD") if LOCAL_AUTH else ""
LOCAL_ADMIN_NAME = (os.environ.get("LOCAL_ADMIN_NAME") or "").strip()
# The shared workspace every local account joins.
LOCAL_ORG_NAME = (os.environ.get("LOCAL_ORG_NAME") or "Organisation").strip() or "Organisation"
# How long a sign-in lasts without use, and at most.
LOCAL_SESSION_IDLE_HOURS = float(os.environ.get("LOCAL_SESSION_IDLE_HOURS") or 12)
LOCAL_SESSION_MAX_HOURS = float(os.environ.get("LOCAL_SESSION_MAX_HOURS") or 24 * 7)
# Session cookies are Secure (HTTPS only) unless PUBLIC_BASE_URL is plain
# http:// (a trial on a private network without TLS) or this says otherwise.
_secure_default = not (os.environ.get("PUBLIC_BASE_URL") or "").strip().lower().startswith("http://")
SESSION_COOKIE_SECURE = _truthy(os.environ.get("SESSION_COOKIE_SECURE", "true" if _secure_default else "false"))
# A self-hosted organisation's install: local accounts. Some cloud-only
# defaults below (telemetry, Google front ends, outbound fetches) follow it.
SELF_HOSTED = LOCAL_AUTH

# OAuth clients named by a metadata URL (CIMD) are fetched from the internet;
# off by default on a self-hosted install, which makes no outbound calls.
OAUTH_CIMD = _truthy(os.environ.get("OAUTH_CIMD", "false" if SELF_HOSTED else "true"))

# Shows the menu's placeholder entries (pages not built yet) so its structure
# can be tried; set on a private test site only. Off by default.
MENU_PREVIEW = _truthy(os.environ.get("MENU_PREVIEW"))

# Turns on "What do you do?": a user picks roles, the menu shows what those
# roles use first and Home leads with them. Off by default: nobody is asked,
# everyone has the full menu, and roles already saved are kept but not used.
MENU_ROLES = _truthy(os.environ.get("MENU_ROLES"))

# ---- Client address ----------------------------------------------------------
# Rate limits and the visitor hash key on the client IP taken from
# X-Forwarded-For (see backend/request_ip.py). Set TRUST_X_FORWARDED_FOR=false
# when the app is reachable without a proxy in front, so the peer address is
# used instead. TRUSTED_PROXY_CIDRS lists further proxy ranges (comma-separated)
# whose entries are skipped when reading the header from the right.
TRUST_X_FORWARDED_FOR = _truthy(os.environ.get("TRUST_X_FORWARDED_FOR", "true"))
TRUSTED_PROXY_CIDRS = [
    c.strip() for c in os.environ.get("TRUSTED_PROXY_CIDRS", "").split(",") if c.strip()
]
# Treat Google's own front-end addresses (goog.json minus Google Cloud
# customer ranges; snapshot in backend/google_ip_ranges.json) as proxy
# hops: requests through Firebase Hosting reach Cloud Run from them.
TRUST_GOOGLE_FRONTENDS = _truthy(os.environ.get("TRUST_GOOGLE_FRONTENDS", "false" if SELF_HOSTED else "true"))

# ---- Response security headers ------------------------------------------------
# Extra sources for the Content-Security-Policy connect-src (space-separated):
# the cross-origin SSE stream host (VITE_STREAM_ORIGIN) in production.
CSP_CONNECT_EXTRA = os.environ.get("CSP_CONNECT_EXTRA", "https://*.run.app").split()
# Extra frame-src sources: the Firebase auth domain's sign-in iframe.
CSP_FRAME_EXTRA = os.environ.get(
    "CSP_FRAME_EXTRA", "https://reliafy-app.firebaseapp.com https://*.firebaseapp.com"
).split()

# ---- Sample (starter) content ---------------------------------------------
# Seeded sample datasets/models are stored once under this synthetic owner and
# surfaced to every user (read-only) so a fresh account isn't empty. A user can
# "delete" a sample, which only hides it for them (recorded per-user) and never
# touches the shared copy other users still see. Set SEED_SAMPLES=false to skip
# seeding entirely.
SAMPLE_OWNER = "__samples__"
SEED_SAMPLES = _truthy(os.environ.get("SEED_SAMPLES", "true"))


# ---- Billing, plans, and AI credits ---------------------------------------
# All of this is inert until BILLING_ENABLED is set: no plan caps are enforced
# and the AI is free (no credit checks). Turn it on once Stripe + an AI key are
# configured and the billing UI is live. Money values are USD cents (ints).
def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


BILLING_ENABLED = _truthy(os.environ.get("BILLING_ENABLED"))

# Operator/admin accounts: comma-separated emails with full access regardless
# of payment — plan caps don't apply and AI usage isn't credit-checked/charged.
ADMIN_EMAILS = {
    e.strip().lower()
    for e in os.environ.get("ADMIN_EMAILS", "").split(",")
    if e.strip()
}

# Operator support replies (POST /api/v1/support/replies): replies to mail sent
# to the support inbox, sent over the SMTP settings above. Inert without SMTP.
SUPPORT_FROM = os.environ.get("SUPPORT_FROM", "" if SELF_HOSTED else "hello@reliafy.com").strip()
SUPPORT_FROM_NAME = os.environ.get("SUPPORT_FROM_NAME", "Reliafy support").strip()
# A blind copy of every reply, so the sent reply shows in the support inbox.
# Set it empty to send no copy.
SUPPORT_COPY_TO = os.environ.get("SUPPORT_COPY_TO", "" if SELF_HOSTED else "hello@reliafy.com").strip()
SUPPORT_REPLIES_PER_HOUR = _int("SUPPORT_REPLIES_PER_HOUR", 20)

# Salt for the daily visitor hash in first-party analytics. Any stable value
# works; setting a private one in prod stops anyone recomputing hashes from
# guessed (day, ip, ua) tuples.
METRICS_SALT = os.environ.get("METRICS_SALT", "reliafy-metrics")

# Product-usage logging (backend/services/usage.py): which features and MCP
# tools signed-in accounts use, with outcomes. Account-linked events expire
# after 90 days; only identifier-free daily totals are kept longer. On by
# default (a self-hosted install logs into its own database); set
# USAGE_LOGGING=false to record nothing.
USAGE_LOGGING = _truthy(os.environ.get("USAGE_LOGGING", "false" if SELF_HOSTED else "true"))

# Free-tier caps (owned items, excluding shared samples). Pro lifts them.
FREE_MAX_DATASETS = _int("FREE_MAX_DATASETS", 3)
FREE_MAX_MODELS = _int("FREE_MAX_MODELS", 3)
FREE_MAX_RBDS = _int("FREE_MAX_RBDS", 1)
# Degradation/RUL is the flagship feature: free gets a taste, Pro gets fleets.
FREE_MAX_DEGRADATION_MODELS = _int("FREE_MAX_DEGRADATION_MODELS", 1)
FREE_MAX_TRACKED_ITEMS = _int("FREE_MAX_TRACKED_ITEMS", 3)
FREE_MAX_RCM_STUDIES = _int("FREE_MAX_RCM_STUDIES", 1)
FREE_MAX_FLEETS = _int("FREE_MAX_FLEETS", 1)
# Outage logs (an RBD's observed up/down history, issue #159).
FREE_MAX_OUTAGE_LOGS = _int("FREE_MAX_OUTAGE_LOGS", 1)
# Fault trees built by hand (backend/services/fault_trees.py), as many as RBDs.
FREE_MAX_FAULT_TREES = _int("FREE_MAX_FAULT_TREES", 1)
# Saved reliability and maintainability predictions, likewise as many as RBDs:
# enough to do one useful study each on Free.
FREE_MAX_RELIABILITY_PREDICTIONS = _int("FREE_MAX_RELIABILITY_PREDICTIONS", 1)
FREE_MAX_MAINTAINABILITY_PREDICTIONS = _int("FREE_MAX_MAINTAINABILITY_PREDICTIONS", 1)
# The asset tree and its failure reports, open to every account (12 Dec 2026): on Free, 5
# lines in the tree (positions, items and locations together) and 5 failure reports, in the
# account's own workspace (backend/maintenance/core/free_caps.py). Team workspaces need Pro to edit.
FREE_MAX_TREE_LINES = _int("FREE_MAX_TREE_LINES", 5)
FREE_MAX_FAILURE_REPORTS = _int("FREE_MAX_FAILURE_REPORTS", 5)
# Libraries aren't capped: making one is part of Pro (billing.libraries_allowed).

# Retired Agent plan (US$2/month, MCP only; sold briefly in October 2026, no
# longer offered — MCP is part of Pro). Existing subscribers keep these caps,
# and the daily MCP quota below, until their subscription ends.
AGENT_MAX_DATASETS = _int("AGENT_MAX_DATASETS", 50)
AGENT_MAX_MODELS = _int("AGENT_MAX_MODELS", 50)
AGENT_MAX_RBDS = _int("AGENT_MAX_RBDS", 25)
AGENT_MAX_DEGRADATION_MODELS = _int("AGENT_MAX_DEGRADATION_MODELS", 10)
AGENT_MAX_TRACKED_ITEMS = _int("AGENT_MAX_TRACKED_ITEMS", 50)
AGENT_MAX_RCM_STUDIES = _int("AGENT_MAX_RCM_STUDIES", 10)
AGENT_MAX_FLEETS = _int("AGENT_MAX_FLEETS", 5)
AGENT_MAX_OUTAGE_LOGS = _int("AGENT_MAX_OUTAGE_LOGS", 10)
AGENT_MAX_FAULT_TREES = _int("AGENT_MAX_FAULT_TREES", 25)
AGENT_MAX_RELIABILITY_PREDICTIONS = _int("AGENT_MAX_RELIABILITY_PREDICTIONS", 25)
AGENT_MAX_MAINTAINABILITY_PREDICTIONS = _int("AGENT_MAX_MAINTAINABILITY_PREDICTIONS", 25)
AGENT_MAX_TREE_LINES = _int("AGENT_MAX_TREE_LINES", 5)
AGENT_MAX_FAILURE_REPORTS = _int("AGENT_MAX_FAILURE_REPORTS", 5)
# Availability (Monte-Carlo) simulation is not part of the Agent plan: it stays
# Pro (billing.premium_compute_allowed) on every surface.

# MCP tool calls (tools/list and initialize don't count): a small allowance
# per UTC calendar month so Free users can try Reliafy from their AI agent,
# and the grandfathered Agent subscribers' quota per UTC day. Pro has no
# quota, only the per-user rate limit every request gets.
MCP_FREE_MONTHLY_CALLS = _int("MCP_FREE_MONTHLY_CALLS", 20)
MCP_AGENT_DAILY_CALLS = _int("MCP_AGENT_DAILY_CALLS", 2000)
# Longest an MCP request may run before the server ends it. Tool calls answer
# in seconds (long simulations run as compute jobs), and a request left open
# keeps the web instance billed until the platform's own timeout.
MCP_REQUEST_TIMEOUT_S = _int("MCP_REQUEST_TIMEOUT_S", 60)
# The MCP connector's on/off switch (backend/services/mcp_switch.py) is kept
# in the database (app_settings). MCP_ENABLED overrides it:
# true forces MCP on, false forces it off; unset (or anything else) leaves
# it to the stored switch, whose default is off on the cloud and on for a
# self-hosted install (billing off).
def _tristate(value: str | None) -> bool | None:
    value = (value or "").strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    return None


MCP_ENABLED = _tristate(os.environ.get("MCP_ENABLED"))

# One-time prepaid credit packs (Stripe Checkout, mode=payment). `grant_cents`
# is the credit added on success (>= price_cents builds in the bonus).
CREDIT_PACKS = [
    {"id": "p5", "label": "$5", "price_cents": 500, "grant_cents": 500},
    {"id": "p20", "label": "$20", "price_cents": 2000, "grant_cents": 2100},
    {"id": "p50", "label": "$50", "price_cents": 5000, "grant_cents": 5500},
]

# A small starter grant the first time we see a user (so the assistant is
# try-able without paying). USD cents.
FREE_GRANT_CENTS = _int("FREE_GRANT_CENTS", 25)

# AI credit included with each month of the Pro subscription (granted on every
# paid subscription invoice, idempotently per invoice). Internally stored in
# cents; users only ever see "credits" (1 credit == 1 cent, never shown as $).
PRO_MONTHLY_CREDIT_CENTS = _int("PRO_MONTHLY_CREDIT_CENTS", 1000)

# The site's public origin (e.g. https://reliafy.com). Used for Stripe
# redirect/return URLs so they don't depend on the Host header seen behind a
# proxy (Firebase Hosting forwards to Cloud Run with the service host). Unset =
# fall back to the request's own base URL.
PUBLIC_BASE_URL = (os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/") or None
# Where MCP upload links point. reliafy.com sits behind Firebase Hosting, whose
# proxy to Cloud Run may cap request size and time; set this to the Cloud Run
# service URL so a 30 MB PUT goes straight to the app. Defaults to PUBLIC_BASE_URL.
UPLOAD_BASE_URL = (os.environ.get("UPLOAD_BASE_URL") or "").strip().rstrip("/") or None

# ---- Stripe -----------------------------------------------------------------
# The double-underscore names are kept for continuity with older deploy config;
# the single-underscore forms work too.
STRIPE_API_KEY = os.environ.get("STRIPE__API_KEY") or os.environ.get("STRIPE_API_KEY")
STRIPE_WEBHOOK_SECRET = (
    os.environ.get("STRIPE__WEBHOOK_SECRET") or os.environ.get("STRIPE_WEBHOOK_SECRET")
)
# Recurring Price id for the Pro plan subscription.
STRIPE_PRO_PRICE_ID = (
    os.environ.get("STRIPE__PRICE_ID") or os.environ.get("STRIPE_PRO_PRICE_ID")
)
# Recurring Price id of the retired Agent plan (US$2/month, MCP only). It is
# no longer sold; the id (or, unset, its Stripe lookup key — see
# services/stripe_prices.py) only lets webhooks recognise an existing Agent
# subscription's price.
STRIPE_AGENT_PRICE_ID = os.environ.get("STRIPE_AGENT_PRICE_ID") or None

# ---- Operator AI provider (server-side metered assistant) ------------------
# The assistant runs on OUR key and is billed to users as credits. Pick the
# provider/model here; the matching key must be present for the AI to work.
AI_PROVIDER = (os.environ.get("AI_PROVIDER") or "anthropic").strip().lower()
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
# The metered assistant runs a cost-efficient model — it handles transactions
# and app operation (heavy model-building goes to the Reliability Agent on Opus).
_DEFAULT_AI_MODEL = {"anthropic": "claude-sonnet-4-6", "openai": "gpt-5.6-luna"}
AI_MODEL = os.environ.get("AI_MODEL") or _DEFAULT_AI_MODEL.get(AI_PROVIDER, "")

# Reasoning effort for the OpenAI assistant on the Responses API
# (/v1/responses). gpt-5.x are reasoning models; 'medium' balances quality
# against latency/cost, and Responses preserves the reasoning across tool
# round-trips within a turn (unlike chat/completions). Values: minimal|low|
# medium|high. Blank it ("") to omit reasoning entirely (non-reasoning models).
OPENAI_REASONING_EFFORT = os.environ.get("OPENAI_REASONING_EFFORT", "medium").strip()

# Whether the OpenAI Responses API retains each response server-side (``store``).
# Off by default: the assistant is stateless and we keep no transcripts, which is
# what a self-hosted instance should do unless its operator decides otherwise.
# Turning it on lets the operator read conversations back in the OpenAI dashboard
# — useful for checking the assistant's prompt and answers against what users
# actually ask, but it means conversations (including anything a user pastes in)
# are retained by the provider and readable by whoever holds that account. Say so
# in your privacy policy before enabling it.
AI_STORE = (os.environ.get("AI_STORE", "false").strip().lower()
            in ("1", "true", "yes", "on"))

# Markup applied to the provider's token cost when charging credits.
try:
    AI_MARKUP = float(os.environ.get("AI_MARKUP", "1.30"))
except ValueError:
    AI_MARKUP = 1.30

# Approximate list prices, USD per 1M tokens (input, output). Used to convert
# token usage into a credit charge; the markup absorbs drift. Unknown models
# fall back to a deliberately not-too-cheap default so we never undercharge.
# ``cached_in`` is the provider's discounted rate for cached/repeated prompt
# tokens (OpenAI prompt caching / Anthropic cache reads). Models without a
# cached_in entry bill cached tokens at the full input rate (never undercharge).
TOKEN_PRICES = {
    "gpt-5.6-luna": {"in": 1.0, "cached_in": 0.1, "out": 6.0},  # metered assistant
    "gpt-5.5": {"in": 5.0, "cached_in": 0.5, "out": 30.0},
    "claude-sonnet-4-6": {"in": 3.0, "cached_in": 0.3, "out": 15.0},
    "claude-haiku-4-5-20251001": {"in": 0.8, "cached_in": 0.08, "out": 4.0},
    "claude-opus-4-8": {"in": 15.0, "cached_in": 1.5, "out": 75.0},
    "gpt-4o": {"in": 2.5, "cached_in": 1.25, "out": 10.0},
    "gpt-4o-mini": {"in": 0.15, "cached_in": 0.075, "out": 0.6},
}
TOKEN_PRICE_FALLBACK = {"in": 5.0, "out": 30.0}

# ---- Maintenance (CMMS) --------------------------------------------------------
# Reliafy Maintenance: positions, items, fitments, RCM tasks and work orders,
# kept in a graph (backend/maintenance). In development: off unless
# MAINTENANCE_ENABLED, and then (with sign-in on) only for operators and the
# addresses in MAINTENANCE_EMAILS (backend/maintenance/access.py).
MAINTENANCE_ENABLED = _truthy(os.environ.get("MAINTENANCE_ENABLED"))
MAINTENANCE_EMAILS = {
    e.strip().lower() for e in (os.environ.get("MAINTENANCE_EMAILS") or "").split(",") if e.strip()
}
# MAINTENANCE_FOR_PRO (off by default): Maintenance comes with Reliafy Pro. A personal workspace has
# all of it when its user has Pro; a team's when its owner's Pro covers the team, for every member
# (those with Pro change it, the rest view). Operators and MAINTENANCE_EMAILS keep it either way.
# Off, only those people have it, as before (backend/maintenance/access.py).
MAINTENANCE_FOR_PRO = _truthy(os.environ.get("MAINTENANCE_FOR_PRO"))
# Work management (WORK_MANAGEMENT): on by default. Off ("0", "false", "no",
# "off") keeps Reliafy as reliability software: the tree, RCM and the tasks it
# gives, maintenance plans as hypothetical plans (tasks, intervals, packages and
# shutdowns, each task with an optional "last done" that only the simulations
# read), forecasts and what-ifs, spares, readings, failure reports as data,
# history import, LSA. Everything about executing work is hidden in the app and
# refused over REST, MCP and the CLI: work orders (raising, assigning, closing,
# labour, parts used), package visits, alarms and triggers raising work, the
# to-do lists of what's due, and a failure report's corrective-action loop.
# Nothing is deleted: work orders already in the log stay there, hidden, and
# show again when it's turned back on. MAINTENANCE_WORK_ORDERS is the earlier
# name, still read when WORK_MANAGEMENT isn't set (deprecated).
def work_management_from(env) -> bool:
    """WORK_MANAGEMENT from the environment (else its deprecated name, else on)."""
    value = env.get("WORK_MANAGEMENT") or env.get("MAINTENANCE_WORK_ORDERS") or "on"
    return value.strip().lower() not in ("0", "false", "no", "off")


WORK_MANAGEMENT = work_management_from(os.environ)
# Where the event log lives: "mongo" (a collection in the app's database; the
# graph is rebuilt in memory from it), "sqlite" (one local file holding the
# log and the graph), or "auto": mongo when a real MongoDB is configured,
# else sqlite.
MAINTENANCE_STORE = (os.environ.get("MAINTENANCE_STORE") or "auto").strip().lower()
# The SQLite file (outside the repo, so `git clean` and worktree removal never
# take the data with them).
MAINTENANCE_DB_PATH = os.environ.get("MAINTENANCE_DB_PATH") or os.path.expanduser(
    "~/.reliafy/maintenance.sqlite"
)
# How many MB of PDFs one maintenance workspace may keep (documents stored in
# the app rather than linked; each is at most 20 MB). The bytes live beside the
# event log: in MongoDB for a deployment, so keep this well within its storage.
MAINTENANCE_DOCUMENT_BYTES = int(float(os.environ.get("MAINTENANCE_DOCUMENT_MB") or 100) * 1024 * 1024)
# Sound and files held by one workspace's field reports (backend/maintenance/captures.py).
MAINTENANCE_CAPTURE_BYTES = int(float(os.environ.get("MAINTENANCE_CAPTURE_MB") or 100) * 1024 * 1024)
# Changes one maintenance workspace may start per minute (anything more is
# refused with "Too many changes in the last minute"). The smoke suite raises
# it: several browsers editing one workspace at once go past the usual 600.
MAINTENANCE_WRITES_PER_MINUTE = int(os.environ.get("MAINTENANCE_WRITES_PER_MINUTE") or 600)
# Where the graph projected from the log lives (docs/maintenance-graph.md):
# "sqlite" (the default: in this process, in memory for a mongo log) or
# "neo4j" (one shared graph in Neo4j: every read is a round trip to it, so only
# with Neo4j close to the app).
MAINTENANCE_GRAPH = (os.environ.get("MAINTENANCE_GRAPH") or "sqlite").strip().lower()
# "neo4j": keep a copy of the SQLite graph in Neo4j, brought up to date in the
# background after writes and by the hourly job, for graph queries. Requests
# never wait for it. Off by default.
MAINTENANCE_GRAPH_MIRROR = (os.environ.get("MAINTENANCE_GRAPH_MIRROR") or "").strip().lower()
# "neo4j": answer the graph queries (backend/maintenance/graph_query.py) in
# Cypher when the mirror is up to date for the workspace (else in Python). Off
# by default: each is a round trip to Neo4j.
MAINTENANCE_GRAPH_QUERIES = (os.environ.get("MAINTENANCE_GRAPH_QUERIES") or "").strip().lower()
# Prefix for the graphs' namespace in Neo4j (one database can hold several).
MAINTENANCE_GRAPH_NAMESPACE = (os.environ.get("MAINTENANCE_GRAPH_NAMESPACE") or "").strip()
# The workspaces the mirror copies to Neo4j (comma-separated org ids: a user's
# uid, or team:<id>; `python -m backend.scripts.maintenance_graph status` lists
# them with their sizes). Empty: the mirror copies nothing. Every other
# workspace is skipped by the background sync, the hourly catch-up and the
# command, and removed from the mirror if it's there.
MAINTENANCE_GRAPH_MIRROR_ORGS = frozenset(
    o.strip() for o in (os.environ.get("MAINTENANCE_GRAPH_MIRROR_ORGS") or "").split(",") if o.strip()
)
# Owner-only graph queries in Cypher (#423; backend/maintenance/graph_cypher.py):
# the addresses that may run them, through the app's API or MCP (they also need
# Maintenance). Empty: off for everyone. Only for the owner of the workspaces in
# MAINTENANCE_GRAPH_MIRROR_ORGS: Neo4j AuraDB Free has no access control, so a
# query can read whatever the mirror holds.
GRAPH_QUERY_EMAILS = {
    e.strip().lower() for e in (os.environ.get("GRAPH_QUERY_EMAILS") or "").split(",") if e.strip()
}
# A graph query's limits: the transaction timeout (seconds), the most rows the
# query plan may estimate at any step (a bigger plan is refused before it runs),
# and the most bytes of rows returned (the rest are cut off, with a note).
GRAPH_QUERY_TIMEOUT_S = float(os.environ.get("GRAPH_QUERY_TIMEOUT_S") or 10)
GRAPH_QUERY_MAX_ESTIMATED_ROWS = int(os.environ.get("GRAPH_QUERY_MAX_ESTIMATED_ROWS") or 1_000_000)
GRAPH_QUERY_MAX_BYTES = int(os.environ.get("GRAPH_QUERY_MAX_BYTES") or 1_000_000)
NEO4J_URI = (os.environ.get("NEO4J_URI") or "").strip()
NEO4J_USERNAME = (os.environ.get("NEO4J_USERNAME") or "neo4j").strip()
NEO4J_PASSWORD = os.environ.get("NEO4J_PASSWORD") or ""
NEO4J_DATABASE = (os.environ.get("NEO4J_DATABASE") or "").strip() or None

# ---- Reliability Agent (Anthropic Managed Agents) --------------------------
# A separate, self-contained agent on Anthropic's Managed Agents runtime: Claude
# runs in a managed cloud sandbox we provision with surpyval + the scientific
# stack, so it can fit real models on uploaded data and stream its work back.
# Kept apart from the metered assistant (its own module + metering reason) so it
# can be proven out and the old assistant retired cleanly. Runs on the shared
# ANTHROPIC_API_KEY.
# Feature flag: show the Reliability Agent surface at all. Off by default so the
# in-progress POC stays hidden in production until it's ready (and a funded
# Anthropic account is in place); flip on per environment.
RELIABILITY_AGENT_ENABLED = (os.environ.get("RELIABILITY_AGENT_ENABLED") or "").strip().lower() in ("1", "true", "yes", "on")
RELIABILITY_AGENT_MODEL = os.environ.get("RELIABILITY_AGENT_MODEL") or "claude-opus-4-8"
# Managed Agents beta header (the SDK usually sets this; kept overridable).
MANAGED_AGENTS_BETA = os.environ.get("MANAGED_AGENTS_BETA") or "managed-agents-2026-04-01"
# Pre-created Environment / Agent ids. If unset, they're created on first use
# and cached in-process (fine for a single instance / POC).
RELIABILITY_AGENT_ENV_ID = os.environ.get("RELIABILITY_AGENT_ENV_ID") or None
RELIABILITY_AGENT_AGENT_ID = os.environ.get("RELIABILITY_AGENT_AGENT_ID") or None
# Packages pre-installed into the sandbox (space-separated env override).
# Defaults match the app's stack — surpyval from the same git pin as
# requirements.txt so the agent's models match production.
RELIABILITY_AGENT_PIP = (os.environ.get("RELIABILITY_AGENT_PIP") or "").split() or [
    "surpyval", "repyability",
    "numpy", "scipy", "pandas", "matplotlib",
]
# Managed Agents session runtime price (USD per session-hour), for metering.
try:
    MANAGED_AGENT_USD_PER_HOUR = float(os.environ.get("MANAGED_AGENT_USD_PER_HOUR", "0.08"))
except ValueError:
    MANAGED_AGENT_USD_PER_HOUR = 0.08

# ---- AI request limits and credit holds -------------------------------------
# Every metered AI call first reserves (holds) its maximum cost from the
# user's balance, then settles to the actual cost and returns the rest.
# Request size limits for /api/assistant/step|stream: the whole JSON body, and
# the number of items in the message history.
AI_MAX_REQUEST_BYTES = _int("AI_MAX_REQUEST_BYTES", 1024 * 1024)
AI_MAX_MESSAGES = _int("AI_MAX_MESSAGES", 400)
# Output-token ceiling per assistant step: the Anthropic request's
# ``max_tokens`` and the OpenAI request's ``max_output_tokens`` (reasoning
# tokens count towards it). The hold covers this many output tokens.
AI_MAX_OUTPUT_TOKENS = _int(
    "AI_MAX_OUTPUT_TOKENS", 1500 if AI_PROVIDER == "anthropic" else 8000)
# AI requests one user may have running at once (assistant steps and
# Reliability Agent turns together).
AI_MAX_CONCURRENT = max(1, _int("AI_MAX_CONCURRENT", 2))
# A Reliability Agent turn holds up to this many credits (or the whole balance,
# if smaller) and is stopped once its metered cost reaches the hold. A turn
# needs at least the minimum to start.
RELIABILITY_AGENT_TURN_MAX_CENTS = _int("RELIABILITY_AGENT_TURN_MAX_CENTS", 500)
RELIABILITY_AGENT_TURN_MIN_CENTS = max(1, _int("RELIABILITY_AGENT_TURN_MIN_CENTS", 5))
# Firebase/GCP project whose ID tokens we accept. Cloud Run usually injects
# GOOGLE_CLOUD_PROJECT; FIREBASE_PROJECT_ID overrides it if the Firebase project
# differs from the GCP project.
FIREBASE_PROJECT_ID = (
    os.environ.get("FIREBASE_PROJECT_ID")
    or os.environ.get("GOOGLE_CLOUD_PROJECT")
    or None
)


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# ---- Compute service and its queue (#146) ----------------------------------
# Heavy analyses (availability simulations) run on a second Cloud Run service,
# ``reliafy-compute`` (same image, ``uvicorn backend.compute_app:app``), behind
# a Cloud Tasks queue. The web app records a job (``rbd_jobs``), pushes a task
# to the queue, and the compute service posts the result back to the web app's
# callback. With COMPUTE_QUEUE unset (self-hosted, local dev, tests) everything
# runs in-process, synchronously, exactly as before. See ops/compute-service.md.
#
# The compute service's base URL (the task target and the OIDC audience).
COMPUTE_URL = (os.environ.get("COMPUTE_URL") or "").strip().rstrip("/") or None
# The Cloud Tasks queue: projects/<project>/locations/<region>/queues/<name>.
COMPUTE_QUEUE = (os.environ.get("COMPUTE_QUEUE") or "").strip() or None
# Where the compute service posts results: the web service's
# /internal/compute/callback, by its run.app URL. Also the audience of the
# compute service's ID token, which the web verifies.
COMPUTE_CALLBACK_URL = (os.environ.get("COMPUTE_CALLBACK_URL") or "").strip() or None
# The service account Cloud Tasks signs the task's OIDC token as (the web
# service's own account; it needs run.invoker on reliafy-compute).
COMPUTE_INVOKER_SA = (os.environ.get("COMPUTE_INVOKER_SA") or "").strip() or None
# The compute service's own service account: the only identity whose callback
# the web accepts.
COMPUTE_SA = (os.environ.get("COMPUTE_SA") or "").strip() or None
# Compute side: simulations run in this many worker processes (each with its
# own random-number state, so concurrent jobs stay reproducible). 0 runs them
# in the request thread, one at a time.
COMPUTE_WORKERS = _int("COMPUTE_WORKERS", 0)
# How long Cloud Tasks waits for /compute/run (keep under the compute
# service's --timeout).
COMPUTE_DISPATCH_DEADLINE_S = _int("COMPUTE_DISPATCH_DEADLINE_S", 290)
# A job still queued or running after this long has been dropped by the queue
# (its retries are spent): it is reported failed.
RBD_JOB_STALE_S = _int("RBD_JOB_STALE_S", 40 * 60)
# Finished jobs (and their results) are kept this long, then the TTL index
# drops them.
RBD_JOB_TTL_DAYS = _int("RBD_JOB_TTL_DAYS", 7)
# Availability simulations are the run history (#112): a free plan's runs are
# kept this long after they finish (RBD_JOB_TTL_DAYS when 0) ...
RBD_RUN_TTL_DAYS = _int("RBD_RUN_TTL_DAYS", 0)
# ... and a Pro or team plan's this long. Each run keeps the period its
# owner's plan gave it when it started.
RBD_RUN_PRO_TTL_DAYS = _int("RBD_RUN_PRO_TTL_DAYS", 90)
# The runtime quote (#286): the calculation service's machine type (each type
# has its own calibration factor), and how many jobs it runs at once (its
# max instances × concurrency; the queue's max concurrent dispatches).
COMPUTE_MACHINE = (os.environ.get("COMPUTE_MACHINE") or "").strip() or "compute"
COMPUTE_PARALLEL_JOBS = _int("COMPUTE_PARALLEL_JOBS", 2)
# MCP analyse rbd waits this long for a queued simulation before answering
# with the job id (the agent then calls get kind job).
MCP_JOB_WAIT_S = _float("MCP_JOB_WAIT_S", 20.0)

# ---- Free quick availability simulations (#147) ----------------------------
# Users without premium compute (billing.premium_compute_allowed) may run a
# quick availability simulation in the app: a timed pilot block of 50
# replications, then one run of the whole blocks that fit FREE_SIM_SECONDS
# (never more than FREE_SIM_MAX_REPLICATIONS; rbd_analysis._quick_simulation),
# FREE_SIMS_PER_DAY per user per UTC day.
FREE_SIM_SECONDS = _float("FREE_SIM_SECONDS", 3.0)
FREE_SIMS_PER_DAY = _int("FREE_SIMS_PER_DAY", 50)
FREE_SIM_MAX_REPLICATIONS = _int("FREE_SIM_MAX_REPLICATIONS", 2000)
# Quick simulations on the Free / Agent MCP plans. Off: those plans get no
# simulations over MCP (Derryn, 29 Sep / 3 Oct); switch on to extend them.
MCP_FREE_QUICK_SIMS = _truthy(os.environ.get("MCP_FREE_QUICK_SIMS", "false"))

# ---- Lifecycle emails (#272) -----------------------------------------------
# A welcome email on a new account's first verified sign-in, and a tip email
# on day 3. Off until the copy is approved: set LIFECYCLE_EMAILS=true to send.
# Both respect the product-update opt-out and skip test domains; each goes to
# a user at most once (the ``lifecycle_emails`` send log).
LIFECYCLE_EMAILS = _truthy(os.environ.get("LIFECYCLE_EMAILS", "false"))
# The day-3 run is triggered daily by Cloud Scheduler: POST
# /internal/lifecycle/day3 with an OIDC token. The token must be Google-signed,
# for this audience (the endpoint's run.app URL), and of this service account.
# Either unset = the endpoint refuses every call. See ops/lifecycle-emails.md.
LIFECYCLE_CRON_AUDIENCE = (os.environ.get("LIFECYCLE_CRON_AUDIENCE") or "").strip() or None
LIFECYCLE_CRON_SA = (os.environ.get("LIFECYCLE_CRON_SA") or "").strip() or None

# ---- Content pipeline (#367) ------------------------------------------------
# One scheduled job, POST /internal/content/run, called by Cloud Scheduler
# with an OIDC token (same check as the lifecycle job): it emails an approved
# What's new (frontmatter `send: auto`) — a test copy to the operators on the
# Friday before, the list at 10:00 Brisbane on its date — and runs any steps
# installed extensions add. See ops/content-pipeline.md.
# Either of the first two unset = the endpoint refuses every call.
CONTENT_CRON_AUDIENCE = (os.environ.get("CONTENT_CRON_AUDIENCE") or "").strip() or None
CONTENT_CRON_SA = (os.environ.get("CONTENT_CRON_SA") or "").strip() or None
# Off unless true: no `send: auto` update is emailed (test copy or list).
UPDATE_AUTO_SEND = _truthy(os.environ.get("UPDATE_AUTO_SEND", "false"))
# Addresses the automatic send skips, comma-separated (case-insensitive). Set
# on the service, never in the repo. Opt-outs are honoured regardless.
UPDATE_EMAIL_EXCLUDE = {
    e.strip().lower()
    for e in os.environ.get("UPDATE_EMAIL_EXCLUDE", "").split(",")
    if e.strip()
}
# Who gets the test copies (comma-separated);
# defaults to ADMIN_EMAILS.
CONTENT_OPERATOR_EMAILS = sorted(
    {e.strip().lower() for e in os.environ.get("CONTENT_OPERATOR_EMAILS", "").split(",") if e.strip()}
    or ADMIN_EMAILS
)
# Seconds one run may spend sending before it stops; the next run continues.
UPDATE_AUTO_SECONDS = _int("UPDATE_AUTO_SECONDS", 240)
