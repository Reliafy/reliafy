# Self-hosting for a team: local accounts, logs and diagnostics

`docker compose up` (see the README) runs Reliafy for one person, with sign-in
off. For a team on your own server, turn on **local accounts**: people sign in
with an email address and password kept in your own database, and everyone
works in one shared organisation workspace.

## Local accounts

Build the image with `--build-arg VITE_AUTH_MODE=local` and run it with:

| Setting | What it does |
|---|---|
| `AUTH_PROVIDER=local` | Sign-in with local accounts (instead of single-user mode). Don't set `AUTH_DISABLED`. |
| `PUBLIC_BASE_URL` | The address people open, e.g. `https://reliafy.example.com`. Links in emails and set-password links use it. With `http://` the session cookie isn't marked Secure. |
| `LOCAL_ADMIN_EMAIL`, `LOCAL_ADMIN_PASSWORD` (or `LOCAL_ADMIN_PASSWORD_FILE`) | The first administrator, made on first start when there are no accounts yet. Leave them out to set one up on the sign-in page instead. |
| `LOCAL_ORG_NAME` | The shared workspace's name (default "Organisation"). |
| `LOCAL_SESSION_IDLE_HOURS`, `LOCAL_SESSION_MAX_HOURS` | How long a sign-in lasts unused (12 h) and at most (7 days). |
| `SMTP_*`, `EMAIL_FROM` | Optional: set-password links are emailed too. Without them, an administrator copies the link or a temporary password to the person. |

Administrators get an **Organisation** page in the menu: add a person (a
one-time sign-in link, or a temporary password they change on first sign-in),
set their role, start a new sign-in for them, or disable and re-enable them.
Roles: **Administrator** (manages people), **Member** (works as usual),
**Read-only** (views and exports; can't save or run analyses). A disabled
person is signed out at once and their API tokens stop working; their work
stays in the workspace.

Passwords are stored as argon2id hashes. Sessions are an HttpOnly cookie;
every request that changes something carries a CSRF token.

With local accounts on, the install makes no calls to Google, Firebase or
Stripe, fetches no OAuth client metadata (`OAUTH_CIMD=false`), keeps no
product-usage log (`USAGE_LOGGING=false`) and serves its fonts itself.

## Logs

With local accounts on, logs are JSON lines (`LOG_FORMAT=json`; set it to
`plain` for the old text). They go to stdout and, with `LOG_FILE` set, to a
rotating file (`LOG_FILE_MAX_MB`, default 20; `LOG_FILE_BACKUPS`, default 10).
`LOG_LEVEL=DEBUG` adds detail.

Each line says when, how bad, the app and library versions, and for a request
its id (also sent back as `X-Request-Id`), the route **template**
(`/api/models/{model_id}`), method, status, duration and the user as an opaque
id. An error adds its type, a stable error code, the reference shown to the
user ("reference E-7F3K2") and the traceback as file, line and function.

Logs never hold your data: a log call's arguments aren't written (only its
message template), exception messages aren't written (they often quote data),
nor is any text a package logged (only where it came from), and every line
passes a redaction step last that keeps only known fields and removes email
addresses, long numbers, tokens and secrets. This applies at every level, DEBUG
included.

A fit, a diagram's analysis, a background calculation and an upload each write
a line saying what it was like: the model type, sizes as ranges (`100-999`
rows), facts that apply (some units still running) and how it ended. Never a name
or a value. `LOG_FACTS=false` turns these lines off.

A refusal (a 4xx answer, or an agent's call turned down) says which check
refused: its place in the code, and as much of the message as is word for word
in the app's own code, stopping where anything of yours begins ("Provide a CSV
file or a dataset_id."). Wherever the app carries on without something, or
falls back to a default, a line says where.

When something fails, the message a person sees carries a reference
(`E-7F3K2`, or the request's id): search the logs for it. A background
calculation's lines share a `job` id with the request that started it, and a
crash in the browser is logged with its script, line and function.

## Diagnostic bundle

`python -m backend.diagnostics [--days 7] [--out file.zip]`, or **Download
logs** on the Organisation page, writes one zip: a summary of the errors
(`summary.txt`, start there), the redacted logs, the versions, the settings with every secret masked, health checks (database,
disk, memory, CPU level) and job counts. Its `README.txt` lists exactly what's
inside. Nothing is ever sent anywhere: read it, then pass it on if you want
help.
