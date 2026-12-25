# The Reliafy Maintenance graph: SQLite and Neo4j

Every change in Reliafy Maintenance is an event in the log (MongoDB in a
deployment, the local SQLite file otherwise). The graph — positions,
locations, items, fitments, tasks, work orders and the edges between them — is
a projection of the log, and can always be rebuilt from it.

## Backends

| | Where the graph lives | Reads |
|---|---|---|
| **SQLite** (default) | In each process: in memory, replayed from the Mongo log at start (or in the local SQLite file) | Local: microseconds |
| **Neo4j mirror** | SQLite as above, plus a copy in Neo4j kept in step in the background | Requests read SQLite; graph queries may read Neo4j |
| **Neo4j** (primary) | One shared graph in Neo4j; no replay at start | Every read is a round trip to Neo4j |

Both backends implement the same methods (`backend/maintenance/store.py`
`GraphStore`, `backend/maintenance/neo4j_store.py` `Neo4jGraphStore`), and the
maintenance tests pass on both.

In Neo4j a node is `(:Node:<Label> {ns, org, id, label, props, ...})`: `props`
is the node's JSON (as SQLite keeps it, so the two compare equal), and its
plain values (`name`, `retired`, `to`, ...) are on the node too, for Cypher.
Edges are relationships of their type (`-[:PART_OF {id, props}]->`). `ns` is a
namespace, so one database can hold several graphs. Constraints and indexes on
`(ns, org, id)` and `(ns, org, label)` are made on first use. Needs Neo4j 5.26
or later (AuraDB is), but not 5.26.0 itself: it gives every relationship in one
write the first one's type (later 5.26 patches don't).

An event a graph can't project (a projector error, or a type its version
doesn't know, as during a rolling deploy) is rolled back, logged and passed
over, and so is a gap in the log that stays open 30 seconds. With the Mongo
log, each one is also recorded in the `maintenance_skips` collection (one row
per projection version and sequence number, with how many times it was passed
over: `backend/maintenance/skip_log.py`), since the in-memory graph forgets its
own note at every restart. Operators read the count and the latest few at
`GET /api/maintenance/skipped`.

## Latency: why Neo4j isn't on the request path

The AuraDB Free instance is in Google Cloud asia-southeast1 (Singapore);
Cloud Run is in australia-southeast1 (Sydney). One query is about 370 ms from
Brisbane and 150–200 ms from Sydney, and a maintenance page makes dozens of
reads. So production uses the **mirror**: requests read and write SQLite as
before, and Neo4j is only written in the background and read by graph queries
that are switched on.

## Mirror mode (production now)

```
MAINTENANCE_GRAPH_MIRROR=neo4j
MAINTENANCE_GRAPH_MIRROR_ORGS=<org id>[,<org id>...]   # the workspaces copied; empty: none
NEO4J_URI=neo4j+s://<id>.databases.neo4j.io
NEO4J_USERNAME=<user>
NEO4J_PASSWORD=<password>          # Secret Manager
NEO4J_DATABASE=<database>          # optional (the user's default)
```

- **Only the workspaces in `MAINTENANCE_GRAPH_MIRROR_ORGS` are copied** (empty,
  the default: none). Every other one is passed over by the background sync,
  the hourly catch-up and the command, even when asked for by name, and the
  hourly catch-up removes any the mirror holds (copied before the list
  narrowed). An org id is a user's uid (their personal workspace) or
  `team:<team id>`; `status` (below) lists them with their sizes, and
  `status --email <address>` marks the ones that address owns or is in a team
  of. While Neo4j has no access control (AuraDB Free), this is what keeps graph
  queries in Cypher to the owner's own data (below).
- The SQLite graph records the last event that wrote each node and edge.
  For each workspace, Neo4j holds the position its copy is up to date with
  (`(:MaintenanceMirror {ns, org, applied, version})`). A sync sends what
  changed since then and the new position in **one statement** (one round
  trip); more than 2,000 rows go as several statements in one transaction.
- The statement writes only if the position is still the one it read (the
  bookkeeping node is locked first): syncing is idempotent and resumable, and
  several Cloud Run instances can sync at once — one writes, the others find it
  done.
- A copy at another projection version (`PROJECTION_VERSION`), or older than the
  SQLite graph's change records go back, is copied whole.
- **When it syncs:** after each write this process makes, a background thread
  is woken (a queue of one: a burst of writes is one sync; the request never
  waits); at start-up (in the background); and in the content job each hour it
  runs (10:05–17:05 Brisbane). Cloud Run gives a process little CPU between
  requests, so a background sync may finish on the next request or the next
  hourly run.
- **Keep-alive:** AuraDB Free pauses when idle. The hourly step (a ping and the
  catch-up) keeps it awake. Neo4j unreachable is logged and reported in the
  job's result; it never fails the job or a request.

To turn it on in Cloud Run (the password as a secret; the rest as plain
settings):

```
printf '%s' "<password>" | gcloud secrets create reliafy-neo4j-password --project "$PROJECT" --data-file=-
gcloud secrets add-iam-policy-binding reliafy-neo4j-password --project "$PROJECT" \
  --member "serviceAccount:$WEB_SA" --role roles/secretmanager.secretAccessor
gcloud run services update reliafy --project "$PROJECT" --region "$REGION" \
  --update-secrets "NEO4J_PASSWORD=reliafy-neo4j-password:latest" \
  --update-env-vars "^;^NEO4J_URI=neo4j+s://<id>.databases.neo4j.io;NEO4J_USERNAME=<user>;NEO4J_DATABASE=<database>;MAINTENANCE_GRAPH_MIRROR=neo4j;MAINTENANCE_GRAPH_MIRROR_ORGS=<org id>"
```

Then `rebuild --apply` and `verify` (below) once, from a machine with the
production environment. Turning it off is `--remove-env-vars
MAINTENANCE_GRAPH_MIRROR`.

Graph queries (`backend/maintenance/graph_query.py`) — `downstream` (what loses
supply if a position fails; used by Maintenance's impact), `location_rollup`
(positions and items in a location and the locations inside it) and
`class_members` (an item class's subtree and the items and parts in it) — run as
one Cypher round trip when `MAINTENANCE_GRAPH_QUERIES=neo4j` and the mirror is
up to date for the workspace (the query checks), else in Python. Both answer
the same; the tests hold them to it. Off by default: in Python they're faster
than a round trip to Singapore.

## Commands

```
python -m backend.scripts.maintenance_graph ping       # one round trip, timed
python -m backend.scripts.maintenance_graph status [--email EMAIL]   # every workspace's size, which are mirrored, how far behind
python -m backend.scripts.maintenance_graph sync [--org ORG]
python -m backend.scripts.maintenance_graph rebuild [--org ORG]           # dry run: what would be copied
python -m backend.scripts.maintenance_graph rebuild [--org ORG] --apply [--prune]
python -m backend.scripts.maintenance_graph verify [--org ORG] [--target mirror|graph]
```

Each replays the log (Mongo when `MONGODB_URI` is set, else the local file)
into a fresh in-memory SQLite graph first. `rebuild --apply` copies each
workspace in scope whole, in one transaction each; `--prune` also removes
workspaces Neo4j holds that the log doesn't, or that are outside
`MAINTENANCE_GRAPH_MIRROR_ORGS`. `verify` compares the replay with Neo4j node
for node and exits 1 on any difference: the check before trusting a copy.

### Erasing part of a workspace with its history (operators only)

The log is never rewritten, except when a workspace's owner asks for something
to be removed together with its history (a delete in the app keeps it).
`python -m backend.scripts.maintenance_purge --org ORG --root ID ...` finds
everything connected to the roots (edges either way, or ids held in
properties; `--barrier ID` is never entered) and every event that names only
that. A dry run lists them; `--apply` overwrites each in place as
`event.purged` with the payload `{"purged": true, "on": DATE}` (same id,
sequence number, organisation, time and actor, so the log has no gaps), removes
`maintenance_*` records that name only what goes, replays the log to check the
rest is unchanged, and copies the workspace whole to the mirror. An event
naming both something that goes and something kept refuses the purge, and
nothing is written.

Every running process notices on its next sync (the log's purge count,
`purged` on the counter document, is read with the events) and rebuilds its
graph from the log; a mirror then copies every workspace whole once.

## Owner-only graph queries in Cypher (#423)

An agent (or the owner, through the API) can run its own read-only Cypher on the
mirror: questions across the structures that no other tool answers in one call
(what's downstream of a position; items of a class fitted in an area; open work
with no redundancy; failures by class; critical spares short).

**Owner-only, for now.** The mirror lives on the existing AuraDB **Free**
instance, which has no access control: a query can read whatever the database
holds. So:

- Only the addresses in `GRAPH_QUERY_EMAILS` may run graph queries, and only
  with Maintenance (`backend/maintenance/access.py` `graph_query_allowed`, the
  one check every way in uses; operator status alone is never enough). Empty,
  the default, is off for everyone, the owner included.
- Only the owner's workspaces are mirrored (`MAINTENANCE_GRAPH_MIRROR_ORGS`,
  above), so there is nothing else in the database to reach. Before every query
  the database is checked to hold nothing outside the caller's mirrored
  workspaces (their own and their teams', in the list); if it does, queries are
  refused until it's pruned (`rebuild --apply --prune`, or the hourly job). A
  query can only be run for a workspace in the list.
- They run on the mirror only, never on Neo4j as the primary graph
  (`MAINTENANCE_GRAPH=neo4j`, which holds every workspace): there they're
  unavailable.
- For everyone else the tools and routes don't exist: MCP leaves them out of
  `tools/list` (and the guide's `graph` topic out of `maintenance guide`'s
  choices) and answers a call with "Unknown tool"; the REST routes answer 404.

**Settings** (as well as the mirror's, above):

```
GRAPH_QUERY_EMAILS=<owner's address>             # empty (default): off for everyone
MAINTENANCE_GRAPH_MIRROR_ORGS=<owner's org id>   # empty (default): nothing mirrored
GRAPH_QUERY_TIMEOUT_S=10                         # transaction timeout
GRAPH_QUERY_MAX_ESTIMATED_ROWS=1000000           # refuse plans bigger than this at any step
GRAPH_QUERY_MAX_BYTES=1000000                    # rows returned, about
```

To find the owner's org id: `python -m backend.scripts.maintenance_graph status
--email <address>` from a machine with the production environment (it lists
each workspace in the log with its nodes, edges and events, marking that
address's), or set `GRAPH_QUERY_EMAILS` first and call the schema: a workspace
that isn't mirrored is refused with its id.

**The surface** (`backend/maintenance/graph_cypher.py`):

| | MCP (read tools, heavy slot, usage logged by name) | REST |
|---|---|---|
| Schema | `maintenance_graph_schema()` | `GET /api/maintenance/graph/schema` |
| Query | `maintenance_graph_query(cypher, params?, limit?, include_props?)` | `POST /api/maintenance/graph/query` `{cypher, params?, limit?, include_props?}` |

The query runs for the caller's workspace: over MCP their personal one, over
REST the active one (`X-Workspace-Id`). `$org` (that workspace) and `$ns` (the
mirror's namespace) are always passed, and queries should match on them:
`MATCH (p:Position {ns: $ns, org: $org})`. A query that doesn't mention `$org`
gets a hint saying so. `maintenance guide` topic `graph` (allowed users only)
has the rules for agents.

**What gets through.** Three layers:

1. The query is read as tokens, with comments, strings and `quoted names` set
   aside (so none can hide a second statement or a clause), and refused, naming
   what isn't allowed, if it has more than one statement or any of: `CREATE`,
   `INSERT`, `MERGE`, `SET`, `DELETE`, `DETACH`, `NODETACH`, `REMOVE`, `DROP`,
   `LOAD` (CSV), `FOREACH`, `USE`, `SHOW`, `GRANT`, `DENY`, `REVOKE`, `ALTER`,
   `RENAME`, `START`, `STOP`, `TERMINATE`, `ENABLE`, `DEALLOCATE`,
   `REALLOCATE`, `DRYRUN`, `CALL` (procedures and subqueries alike: `EXISTS`,
   `COUNT` and `COLLECT { }` subqueries remain), query options (`CYPHER`,
   `EXPLAIN`, `PROFILE`), and any dotted function that isn't Cypher's own
   (`apoc.`, `db.`, `dbms.`, `gds.`...; `date.`, `datetime.`, `duration.`,
   `point.` and the like are allowed). The words are fine as properties
   (`t.start`), map keys and aliases (`AS start`).
2. It runs in a READ access-mode session: Neo4j refuses any write (tested).
3. `EXPLAIN` first: a plan that isn't read-only, or that estimates more rows
   than `GRAPH_QUERY_MAX_ESTIMATED_ROWS` at any step, is refused before it runs.

**Limits.** A `GRAPH_QUERY_TIMEOUT_S` (10 s) transaction timeout; 1,000 rows by
default (`limit` up to 5,000) and about `GRAPH_QUERY_MAX_BYTES` (1 MB), cut off
with a note; the query text at most 20,000 characters, its parameters 100 KB.

**What comes back.** `{columns, rows, row_count, truncated, note?,
estimated_rows, hint?, freshness}`. A node is `{label, id, ...its plain
properties}`, without the mirror's bookkeeping (`ns`, `org`, `_w`) or the
stored JSON (`props`, which `include_props` adds, parsed: nested values such as
checklists and stock moves live only there); a relationship `{type, id, from,
to}` (its ends' ids, when the ends are in the result); a path `{nodes,
relationships}`; dates and durations ISO strings.

**Freshness.** Every answer (and the schema) says how current the mirror is
for the workspace: the last event it holds and when it synced, against the
workspace's latest change in the log and its time. When it's behind (a change
made seconds ago), `freshness.note` says so, a sync is asked for, and the query
still runs on the copy as it is.

**The schema** lists, for the caller's workspace, each label with its count and
property keys (types, how many nodes have each), each relationship type with
its count and the labels it connects, the conventions (dates are ISO text,
open statuses, retired flags, how the structures link), the limits, and 11
worked examples, each tested on a mirrored plant:

| Example | Asks |
|---|---|
| `downstream` | What loses supply if a position fails, nearest first (`$id`) |
| `upstream` | What feeds a position (`$id`) |
| `class_in_location` | Items of an item class subtree fitted now in a location subtree (`$class_id`, `$location_id`) |
| `open_work_without_redundancy` | Positions with open work and no redundancy to carry them |
| `failures_by_class` | Failures in the last 3 years by position class, from fitments |
| `critical_spares_short` | Critical spares below their minimum (counting successors and alternatives) |
| `unmitigated_failure_modes` | Failure modes no live task mitigates |
| `spares_placed` | Items not fitted, by where they're placed now |
| `item_history` | Every position an item has been in, and why each fitment ended (`$item_id`) |
| `subtree_fitted` | A position's branch, depth, and what's fitted to each (`$id`) |
| `failures_by_manufacturer` | Items and failures by manufacturer |

For example, what loses supply if a position fails:

```
MATCH (s:Position {ns: $ns, org: $org, id: $id})
MATCH p = SHORTEST 1 (s)((a)<-[:FROM]-(i:Interface WHERE NOT coalesce(i.retired, false))-[:TO]->(b)){1,}(t:Position)
WHERE t <> s AND NOT coalesce(t.retired, false)
RETURN t.id AS id, t.name AS name, length(p) / 2 AS hops
ORDER BY hops, name
```

**Tests.** `backend/tests/test_maintenance_graph_cypher.py` (no Neo4j: who may,
the check, caps, serialisation, MCP and REST gating) runs in the suite.
`backend/tests/test_maintenance_graph_cypher_neo4j.py` runs only with
`NEO4J_TEST_URI` (like #417's), on its own (graph queries refuse while the
database holds anything else, so not beside the parity run): every example on
a mirrored plant and its answers against the app's, the three read-only layers,
the limits, freshness, and a workspace outside the list never reaching Neo4j
(and pruned when it does). Each test keeps to its own namespace and removes it.

**The Data model page** (`/data-model`, `frontend/src/views/DataModelPage.jsx`)
draws the schema for the same people: one circle per label (sized by count),
one arrow per relationship type between two labels, loops for a label linked
to itself, with a table of the same rows for keyboards, screen readers and
phones. `GET /api/maintenance/access` says who may (`graph`), and the menu
links it only where the menu preview is on. It can also draw an intended
design next to what's built: `GET /api/maintenance/graph/design` returns the
`data_model` document in `app_settings`, checked by
`backend/maintenance/graph_design.py` (its docstring has the shape; plain text
only, sizes capped), or `{available: false, reason}`. The app never writes that
document. The page then shows "What's built", "What's designed" (proposed
edges dashed) and "Both" (designed but not built dashed, built but not designed
amber), and downloads the diagram as a PNG or an Arrows (arrows.app) JSON file.
cytoscape.js (MIT) draws it, loaded only on that page.

**Later: paying users.** Graph queries for Pro users (an optional extra) will
use a **per-workspace subgraph sandbox**: each query runs on a throwaway graph
holding only that workspace's data, so isolation doesn't depend on what else
the database holds or on Neo4j's commercial access control (Aura Business
Critical, about US$290 a month at its minimum, or a self-managed Enterprise
licence; Community Edition has none). Not built. Until then, keep both lists to
the owner alone.

## RCM on the positions

The position tree is the spine of RCM. A position performs functions, each
function fails in one or more ways (functional failures), and each functional
failure is caused by some of the position's failure modes:

```
(:Position)-[:PERFORMS]->(:Function {text, standard, standard_basis?, basis_on?})
(:Function)-[:HELD_TO]->(:Standard {text, parameter?, comparator?, value?, unit?, when?, source?, order})
(:Function)-[:FAILS_AS]->(:FunctionalFailure {text})
(:FunctionalFailure)-[:BREACHES]->(:Standard)       # optional: none means the whole function
(:FunctionalFailure)-[:CAUSED_BY]->(:FailureMode)
(:Function)-[:FAILS_DIRECTLY_AS]->(:FailureMode)    # an FMEA row: no functional failure written yet
(:FunctionalFailure)-[:RESULTS_FROM]->(:FunctionalFailure)   # effect -> cause, on the same tree
(:Position)-[:CAN_FAIL_AS]->(:FailureMode)          # as before
(:Task)-[:MITIGATES]->(:FailureMode)                # many-to-many: see below
(:Task)-[:WATCHES]->(:MeasurementPoint)            # a reading trigger (task.trigger_set)
(:Reading)-[:READ_DURING]->(:WorkOrder)             # taken or set at a work order (reading.added work_order_id)
(:LoggedEvent {event_type, note, when})-[:LOGGED_ON]->(:Position)   # position.event_logged
```

A failure mode's analysis and decision are properties on the mode
(`effects`, `notes`, `consequence`, `outcome`, `rtf_basis`, `decision_notes`,
`task_note` for a decision with no scheduled task, `task_id`: the decision's
own task, `on_found`: what's done when an on-condition or failure-finding
check finds it, and `evidence`: the saved model or analysis behind it, `{type,
id}`). The interval and unit of a scheduled decision are its task's. A
combination's members (`failure_mode.outcomes_set`) may each carry their own
`on_found`; both are optional keys added in Nov 2026, so older events replay
unchanged.

Since Nov 2026 the mode's `notes` are the one place for its rationale. Old
`decision_notes` are read merged into them (the notes, a "Decision" line, then
the decision notes); the first save of the notes, or `python -m
backend.scripts.merge_decision_notes [--org ORG] [--apply]`, records
`failure_mode.decision_notes_merged {id, notes}`, whose projector sets `notes`
and clears `decision_notes`. A `decide` never writes `decision_notes` now: its
`decision.notes` is a deprecated alias that adds to the mode's notes. A
failure mode under no functional failure still belongs to its position (the
app lists it as unassigned).

A failure mode may also sit directly under a function, with no performance
standard or functional failure between (`FAILS_DIRECTLY_AS`): that is how an
FMEA worksheet reads, function › failure mode. `failure_mode.placed {id,
function_id}` makes the edge (`function_id` null drops it); assigning the mode
to a functional failure drops it too. The RCM reads list these in the
function's `modes`; the Explorer's RCM tab shows them under **No functional
failure yet**, and a function with such modes and no functional failure is not
analysed. The mode is one record either way: the scores, effects and decision
stay with it when it is assigned.

The FMEA and FMECA fields are properties on the mode too, written by
`failure_mode.scored {id, changes}` (a field set to null is cleared):
`severity`, `occurrence`, `detection` (1–10), `cause`, `effect_local`,
`effect_next` (`effects` is the end effect), `detection_method`, `action`,
`action_owner`, `action_due`, `action_status`, and for criticality
`failure_rate`, `time_unit`, `rate_source`, `mode_ratio`, `loss_probability`,
`operating_time`, `severity_class`. The risk priority number, the action
priority and the mode criticality are computed on every read
(`backend/maintenance/fmea.py`), never stored.

Events: `function.added` / `updated` / `removed`, `functional_failure.added`
/ `updated` / `removed`, `failure_mode.assigned` (under a functional failure,
or none), `failure_mode.placed` (directly under a function, or not),
`failure_mode.analysed`, `failure_mode.scored` and `failure_mode.retired`. Deleting a
function or a functional failure leaves its failure modes on the position,
unassigned; deleting a failure mode retires the tasks that serve it alone and
unlinks the ones that serve other modes too.

### Several tasks for one failure mode, one task for several

`MITIGATES` is many-to-many. A failure mode's decision may be a combination
of tasks (an inspection that catches the slow failures and a replacement at a
hard life; the classic RCM sources expect this for safety, environmental and
hidden consequences), and one act of work may be the task for several modes
(one monthly water sample for five chemistry modes). A task on a position may
serve failure modes on that position and on the positions inside it, never
the other way: a round at the pool covers the chlorinator's modes.

- The decision's own task is the first of the mode's tasks: the one its
  decision made or adopted, recorded as `task_id` on the mode
  (`failure_mode.analysed`, `changes.task_id`; older code stores the key
  unused). Without one, the first live task by outcome, start and name.
- The task owns its interval. `decide` changes a task's name and interval
  only while that task serves this mode alone; once it serves others, those
  change on the task (`maintenance tasks.update`), for every mode, or the mode
  gets a task of its own. The evidence on a decision applies to its own task.
- Events: `task.linked` and `task.unlinked` (`id`: the task, `failure_mode_id`,
  `on`) add or remove one link, the task's other links kept. `task.added` may
  carry `failure_mode_ids` beside `failure_mode_id` (the first of them): the
  projector links every one; code from before the field links the one it
  knows. `task.updated` with `failure_mode_id` still means "the only link", so
  every event in the log replays as it did. `PROJECTION_VERSION` stays.
- Reads: `decision.tasks` lists every live task serving the mode, its own
  first, each with `shared_with` (how many other modes it serves);
  `decision.task`, `interval`, `interval_unit` and `task_id` stay the first
  one's, so older readers see what they saw. A task's view lists
  `failure_modes`, `failure_mode` being the first. The roll-up's `tasks`
  counts modes with at least one live task; `scheduled_without_task` counts
  decisions that schedule work with no live task to do it (shown, never a
  gate: `analysed` rests on decisions, as before).
- A combination of tasks (RCM II): one decision with several outcomes, a
  regular inspection plus a fixed-time replacement, each scheduled one with a
  task of its own. The members are `outcomes` on the mode, `[{outcome,
  task_id}]`, set whole by `failure_mode.outcomes_set` (`[]` ends it); the
  first is the decision's own (`outcome`, `task_id`), so readers of one
  outcome read the combination's first. A plain decision on a mode that never
  had a combination emits only what it always did. Reads add
  `decision.outcomes` (each with its task, interval and `task_id`, null when
  its task has gone), and `scheduled_without_task` counts a combination any
  of whose scheduled tasks has gone. Copying a position copies it.
  `PROJECTION_VERSION` stays: a new event, no existing shape changed.
  A member may carry its own `evidence` (`{type, id}`, an optional key in the
  event's payload since Nov 2026; absent, the member is projected exactly as
  before). The evidence check takes each scheduled member on its own (its
  evidence, else the decision's where it fits) and gives the whole one status;
  `partly` when some members have evidence and some don't.
  Since Nov 2026 one kind may come more than once (two `fixed_interval`
  members, each with its own task), and members are told apart by their
  `task_id`, never by their outcome. The payload of `failure_mode.outcomes_set`
  is the same list as ever, so there's no new event and every log replays as
  it did; only the rule that refused a repeated outcome was lifted.
- Retiring a mode retires its sole tasks and unlinks shared ones; restoring
  it brings its sole tasks back (`tasks_restored`), not the shared links.
  Merging a mode moves every link across. Moving a mode (or a function) takes
  the tasks serving only the moving modes; a shared task stays and keeps
  serving a moved mode while the new position is inside the task's, else that
  link is unlinked and the move says so (`tasks_unlinked`, `note`). Moving a
  task is allowed when every mode it serves is on the target or inside it.
  Copying a position copies every link, the decision's own task re-pointed to
  the copy; a task serving a mode on a position inside the branch is linked
  once that position's copy exists (`task.linked`).
- The worksheet import: a row that repeats a failure mode (same text, same
  function and functional failure) with another task adds that task to the
  mode; a task named on several rows, or on the position already, is one task
  linked to each (a row asking it to have another interval is a row error).
  The CSV export writes one row per task, so it reads back as written.

### Several performance standards on one function

A function is one job (one verb, one object); how well it must do it can be
several numbers (pH, alkalinity and hardness; flow and pressure). Each is a
`Standard` node the function is `HELD_TO`: `text` (what people read: "pH
7.2-7.8", required), and optionally the structured limit (`parameter`,
`comparator`, `value`, `unit`, for the day readings are checked against it),
`when` it applies (a condition, never a standard of its own) and its `source`.
A functional failure may `BREACH` one of its function's standards (none: the
whole function, as a total loss does). A standard with no functional failure
is reported (`standards_without_failure` on the function), never a gate:
`analysed` rests on decisions, as before.

- Events: `standard.added` (`id, function_id, text, order, on` and the
  optional fields), `standard.updated` (`changes`, `order` among them),
  `standard.removed` (flagged, history kept; the `BREACHES` edges into it go).
  `functional_failure.added` may carry `standard_id`; `functional_failure.updated`
  takes `standard_id` in `changes` (None: the whole function), re-pointing the
  edge. Code from before standards stores that key on the node, unused, and
  logs the three new types and passes over them. `PROJECTION_VERSION` stays.
- The function's old single `standard` text stays on the node. Reads give
  `standards` (the list, each with how many failures breach it) and `standard`
  as the list's texts joined with "; " once there is a list, else the old
  text, so older readers, the worksheet and the CSV see one line;
  `legacy_standard` shows the old text while a list stands in for it. The
  first list operation (`add_standard`, or a sheet adding a second standard)
  keeps that text as the list's first item, verbatim. `update_function`
  refuses `standard` once the list exists. Nothing is split by the app:
  `split_standard` proposes lines from ";" and line breaks (a dry run) and
  writes the user's edited lines.
- Standards hang off the function, so they move with it (`function.moved`)
  and are flagged with it (`remove_function` emits `standard.removed` for
  each). A copied position copies them (`standard.added` after each
  `function.added`), and each failure's breach re-pointed to the copy.
- The worksheet: every distinct "Performance standard" cell under a function
  is one standard (a row with the function and a standard alone lists one);
  when a function has a list, a functional failure's own row names the one
  it breaches. The CSV export writes a function's standards as such rows,
  then each failure's rows with the standard it breaches (blank: the whole
  function); a function with its one text (no list) reads and writes as
  before, the text on every row.
- The app's Explorer shows the standards as a level of the RCM tree
  (`frontend/src/explorerRcm.js`, `graftRcm`): position › function ›
  standard › functional failure › failure mode. Each functional failure sits
  under the standard it `BREACHES`; the ones that breach none sit under one
  "No standard" row after the standards (a total loss, or a link not made
  yet); a function with no standard at all has its failures right under it.
  A function that still has its one `standard` text (no list) shows that
  text as one standard row with every functional failure under it: a display
  rule only (with one standard there is nothing else to breach), so nothing
  is written to read it that way, and the first list operation keeps the
  rule's meaning (the text becomes the first item). The rows' menus call the
  same routes as the dialogs (`add_standard`, `update_standard`,
  `reorder_standards`, `remove_standard`, `update_functional_failure
  standard_id`); the one text's row edits the function's `standard`.

### The working behind a performance standard

Some performance standards are worked out from the operating context (a
dosing rate from a tank's volume and its demand, a flow from a turnover
time). `standard_basis` on the Function keeps that working: Markdown text, LF
line endings, at most 20,000 characters (`BASIS_TEXT`), no control characters.
The server stores it as text and never renders it.

- `function.added` carries `standard_basis` and `on` only when there is a
  working, so older events replay to the same node. `function.updated` carries
  it in `changes` like `text` and `standard` (`""` clears it), plus a
  top-level `on`; the projector keeps that day as `basis_on` ("updated
  <date>"). A copied position carries the working (and its date).
- Code from before the field: its `function.added` projector reads named keys,
  so it projects the function without the working; its `function.updated`
  projector (`_patch`) stores `changes.standard_basis` on the node, unused and
  unshown; the top-level `on` is ignored. Nothing fails.
- Reads: the full text is only in per-position reads (`rcm_worksheet`: `GET
  /positions/{id}/rcm` and `maintenance get.rcm`) and in one function's
  read (`GET /functions/{id}`, `maintenance get.function`). The bulk
  `rcm_all` (the asset tree's RCM tab) gives each function `has_basis` and
  `basis_preview` (its first 240 characters as one plain line) instead.
- **Merged into the notes (Nov 2026).** The working is now written in the
  function's notes and rationale; nothing new writes `standard_basis`. Reads
  merge a working still on the node into the notes (`merged_notes`: the notes,
  a "Working" line, then the working; the working alone when there are no
  notes), and `standard_basis` / `has_basis` / `basis_preview` describe those
  notes for older readers. The first save of such a function's notes emits
  `function.working_merged` (`id, notes`): the projector replaces `notes` and
  clears `standard_basis` on the node (`working_merged: true`); the old events
  stay as written. `merge_workings(dry_run=True)` and
  `python -m backend.scripts.merge_function_workings [--org ORG] [--apply]`
  emit it once for every live function that still has a separate working.
  `standard_basis` on add/update is a deprecated alias that writes the notes.
  A function's notes may run to 25,000 characters (`FUNCTION_NOTES`).
- A PDF of the working is a Document with its `OF` edge to the Function (no
  new event, edge or kind; at most 5 on one function). It moves with the
  function (the edge is on the node), isn't copied with a position (no
  document is), and is removed with the function: `remove_function` emits
  `document.removed` for each, and the app deletes a kept PDF's bytes.

### Notes and rationale on every RCM row

Every function, performance standard, functional failure and failure mode has
its title (`text`) and its notes: a long description where the rationale for
it is written (why the standard is set where it is, what a mode rests on).
Plain text, line breaks kept as LF, trimmed, at most 4,000 characters
(`LONG_TEXT`); a function's, which hold the working behind its standards, at
most 25,000 (`FUNCTION_NOTES`).

- `function.notes_set`, `standard.notes_set` and `functional_failure.notes_set`
  (`id, notes`) replace the row's `notes` whole (`""` clears them). The add and
  update methods take `notes` and emit the event after the row's own; a copied
  position copies them. Older code has no projector for them, so it skips them.
- A failure mode's notes are its `notes` from `failure_mode.analysed`, as
  before (no new event).
- Reads: `notes` is on every row kind in `rcm_worksheet`, `rcm_all`, one
  function's read and the FME(C)A read built on them.

### A higher functional failure caused by lower ones

A functional failure can result from functional failures on positions inside
its own position, at any depth: "Free chlorine below 1 ppm" on the pool
results from "No output" on the salt chlorinator inside it. The failure-mode
questions for it are then answered on the lower position, and it needs no
failure modes of its own. The edge points from effect to cause, as `CAUSED_BY`
does, so what explains a failure is always a walk out of it. Many to many: a
failure may have several causes below, a lower failure may cause several above,
and a failure may have causes below and failure modes of its own. At most 50
causes per failure; the edge has no properties.

| Event | Payload | Projector |
|---|---|---|
| `functional_failure.linked` | `id, cause_id, position_id, cause_position_id, on` | `put_edge("RESULTS_FROM", id, cause_id)` |
| `functional_failure.unlinked` | `id, cause_id, position_id, cause_position_id, on` | `delete_edge("RESULTS_FROM", id, cause_id)` |

`id` is the effect (the higher failure), `cause_id` the lower one; the two
position ids are for the event feed and the audit, and the projectors read only
the failure ids. Linking twice, or unlinking what isn't linked, writes nothing.
A link is refused, saying what to do, when either failure (or its function) was
deleted, either position is retired, the two are the same failure, the cause is
on another tree (the tops of their positions differ), the link would close a
loop, or the effect already has 50 causes. Another workspace's failure is not
found. Since Nov 2026 the cause may be anywhere on the effect's tree: inside its
position (the usual case), beside it (the pool water's chlorine from the salt
chlorinator next to it) or on the same position; before, only positions inside
counted. That is a read rule, not a projection, so no event changed meaning.

Links are analysis, not history, so nothing is refused for having them; they
go, with an `unlinked` event each, when:

- either failure is deleted, or its function is (`links_removed` in the result);
- the cause's position is retired (`links_removed`);
- a function or functional failure moves, or a position is moved to another
  parent, so that its two ends would be on different trees (`links_removed`
  and a `note` in the result). Links whose ends stay on one tree stay.

Retiring or merging failure modes leaves links alone. Copying a position
copies the links between failures inside the copied branch, and a link from a
failure above the branch when that failure is still above where the copy goes
(otherwise it's counted in `links_skipped`).

**Covered and analysed.** A functional failure is *covered* when it has at
least one failure mode of its own or one counted cause, every one of its own
failure modes has a decision, and every counted cause is covered in turn. A
cause counts while it is live, on a live position on the same tree as the
effect's position; the walk skips failures already on it, so a loop (refused
when linking; only possible from two links written at the same moment) never
hangs a read. A position is
*analysed* when it has a function, every function has a functional failure,
every functional failure is covered, and every failure mode on the position has
a decision. The cause's position need not be analysed, only the linked failure.

The RCM reads (`rcm_all`, `rcm_worksheet`, `functional_failure`) give each
functional failure `covered`, `explained_below` (counted causes and no failure
modes of its own), `causes` (each with `position`, `inside`: whether it counts,
`covered` and `chain`: the counts over every failure mode reachable through it),
`effects` (each with `position` and `inside`) and `below` (the counts over every
failure mode under its counted causes, or null). A chain counts each failure
mode once however many paths reach it, and a position's own counts stay its
own failure modes only, so nothing is counted twice.

The events are new types: `PROJECTION_VERSION` stays, and code from before them
passes them over, so there a failure explained only below reads as not covered
until it's replaced.

Where to write them: `POST /api/maintenance/functional-failures/{ff_id}/causes`
`{cause_id}` and `DELETE /api/maintenance/functional-failures/{ff_id}/causes/{cause_id}`
in the app (both answer with the functional failure, its causes and effects);
`maintenance failure_modes.link_cause` / `unlink_cause`
(`functional_failure_id`, `cause_id`) over MCP, with their REST twins
(`POST /api/v1/maintenance/failure_modes.link_cause`) and CLI commands
(`reliafy maintenance failure_modes.link_cause --functional-failure-id … --cause-id …`)
built from the same table. The graph schema's examples `failure_causes` and
`failure_effects` walk the links in Cypher.

### Moving RCM to another position

RCM written on the wrong position can be moved, keeping every id, decision,
effect, note, evidence link and task date. Three events re-point the edges
that tie a thing to its position (`PERFORMS`, `CAN_FAIL_AS`, `ON`); each names
everything that moved with it, so a replay never works the rule out again:

| Event | Payload | What moves |
|---|---|---|
| `function.moved` | `id, position_id, from_position_id, order, failure_mode_ids, task_ids, on, task_changes?` | the function, its functional failures, the live failure modes under them and those modes' live tasks |
| `failure_mode.moved` | `id, position_id, from_position_id, functional_failure_id, order?, task_ids, on, task_changes?` | one mode with its decision and live tasks, under one of the new position's functional failures (or none) |
| `task.moved` | `id, position_id, from_position_id, on, task_changes?` | one position's task |
| `work_order.moved` | `id, position_id, from_position_id, on, task_id?, point_id?` | one open work order, with its task (emitted before the task's or the RCM row's move event) or its alarm point; appends `{from_position_id, position_id, task_id, on}` to the work order's `moves` |
| `point.moved` | `id, position_id, from_position_id, on, task_changes?` | one position's measurement point (its readings hang off it); `task_changes` pins tasks by use that counted it as their position's counter |
| `functional_failure.moved` | `id, function_id, from_function_id, position_id, from_position_id, order, standard_id?, failure_mode_ids, task_ids, on, task_changes?` | one functional failure under another function (same position or another) with the modes named and their live tasks; the standard it breached stays with the old function, `standard_id` names one of the new function's |
| `standard.moved` | `id, function_id, from_function_id, position_id, from_position_id, order, functional_failure_ids, unlinked_functional_failure_ids, on` | one performance standard to another function, alone: the functional failures that breached it stay with their function under no standard (`unlinked_functional_failure_ids` names them); `functional_failure_ids` are the new function's failures that breach it now (an undo puts the breaches back this way) |

Who moved it and when are the event's `actor` and `at`, as for every event.
A functional failure moving on its own position names every mode under it
(deleted and merged ones too), so they stay under it; moving to another
position names the live ones, as `function.moved` does.
A deleted or merged mode still under a moved functional failure stays on the
old position (it's history there) and is taken from under the functional
failure, so no edge crosses positions. Retired tasks stay where they were.

A move is refused, with a message saying what to do instead, when:

- the target isn't a position in the workspace, is retired, or is where the
  thing already is; or the thing itself was deleted, merged or retired;
- a failure mode has failures (fitments ended by it, not voided) or
  inspection findings recorded against it, or other modes were merged into it:
  that history belongs to the old position, so add the mode on the new one
  instead;
- the target already has a live mode of the same name;
- a task has work done on it (retire it and add a new task on the target);
  cancelled work orders don't count. Open work orders aren't history yet: since
  Nov 2026 they move with their task (one `work_order.moved` each; a work
  package's visit stays where it is, its line still naming the task);
- a task prevents a failure mode that isn't moving with it and isn't on the
  target. It isn't unlinked silently: move the mode (its tasks go with it), or
  unlink the task first;
- only an item's or a location's task: those don't move between positions.

A task by use isn't refused. It keeps counting the measurement it counted
(`_task_point` at the moment of the move, pinned as its `point_id`) and its
last-done reading while that measurement fits the target: on it, on a position
above or below it, or on the item fitted to one of those. When it doesn't, the
move raises `NeedsChoice` (HTTP 409, `needs_choice`: each such task with what
it counts and the counters in its unit at the target) until `measurement` says,
per task: `keep`, `switch` (`point_id`; `last_done_reading`, or worked out from
the last-done date and marked `last_done_reading_estimated`) or `calendar`
(`interval`, `unit`). What changes is carried in the move event's
`task_changes` ({task_id: fields}), so replaying it never works anything out
again; moves logged before it have none and replay as they did.

After a move, failures and work orders on the new position name the mode as
usual (`_mode_ref` finds it there); naming it on the old position says where it
went.

The events are new types, so no existing projection changes meaning and
`PROJECTION_VERSION` stays. Code from before them logs an event it doesn't
know and passes over it (see `GraphStore._project`), so during a rolling
deploy an older instance shows the thing where it was until it's replaced.

**Order and undo.** A moved thing goes last among its new siblings.
`reorder_rcm(parent_id, ids)` (`PUT /rcm/order`; `maintenance failure_modes.reorder
) places a position's functions, a function's functional failures or a
functional failure's failure modes, emitting the existing `*.updated` events
with `order`, as `reorder_standards` does. Each move's result names where the
thing came from (`from_position_id`, `from_functional_failure_id`,
`from_function_id`, `from_standard_id`; reorders give `previous_ids`), so a
`maintenance apply` batch of moves answers with an `undo` list that puts them
back. The app's RCM tab sends one batch per drag-and-drop through `POST
/rcm/apply` (the arranging actions only, `apply.ARRANGE`, run through the
service directly; the same checked-on-a-copy-first rule, the same answer).
`move_standard(standard_id, function_id, functional_failure_ids)` (`POST
/standards/{id}/move`; `maintenance failure_modes.move_standard`) moves a
standard to another function on any position: a workshop rearranges the
analysis as it talks it through. The new function's old single text becomes its
list's first item first, as `add_standard` does. Its undo moves it back with
the failures that breached it (`ids`); the app adds a `reorder_standards` to put
it back in its place.

Dragging a standard in the app carries everything under it: one batch of
`move_standard` then `move_functional_failure` for each functional failure that
breached it (`function_id` the same, `standard_id` the moved standard), so they
and their failure modes, decisions and tasks go with it, by `move_function`'s
rules across positions. No new event: `standard.moved` and
`functional_failure.moved`, all or nothing (the trial run first). Its undo list,
newest first, moves each failure back (breaching nothing), then the standard
back with them breaching it again; the app adds the old order of the standards
and of the function's failures. Links dropped because they would no longer run
downwards are said in the answer and aren't put back by Undo, as for a
function's move.

The evidence check (`backend/maintenance/rcm_decisions.py`, applied by
`rcm_graph.resolve`) is done on every read, never stored. A task with no unit
given runs in days, so days are checked against the linked analysis's unit.

The app's Assets › Explorer shows it on its RCM tab, where the asset tree and
the RCM are one table: the tree (by positions) is the first column, each
position's functions, functional failures and failure modes are nested in it,
and every row has the RCM's columns. Adding a function, failure or mode there
adds a row to the tree. A position that isn't analysed (above) is marked "not
analysed" in the tree.

### Reading the RCM as an agent

Besides `maintenance get.rcm` (a position, or its branch), two reads
answer an agent's questions in one call: `maintenance get.failure_mode`
(one mode by its id: decision with its evidence check, tasks, where it sits,
and the tasks on its position or above it that could serve it too, as
`GET /api/maintenance/failure-modes/{id}/tasks` lists them) and
`maintenance list.rcm_gaps` (`rcm_graph.gaps`: modes undecided, with no
task, hidden without a failure-finding task, or with evidence to check;
functions, performance standards and functional failures with nothing under
them; the whole workspace or one branch with `target_id`). The RCM reads over
MCP list a mode's tasks once, on the mode, not again under its decision.

### Importing an FMEA / RCM worksheet onto a position

`backend/maintenance/rcm_sheet.py` adds a worksheet (Excel or CSV, one row per
failure mode) to one position's RCM: `POST
/api/maintenance/positions/{id}/rcm/import/preview` (nothing written) and
`…/rcm/import`, MCP `change import_excel target=rcm position_id` (`dry_run`
true: the preview), and the
RCM tab's "Import worksheet…". The sheet is read and mapped by the worksheet
parser (`services/rcm_import.build_tree`), and written through the
service's methods (`add_function`, `add_functional_failure`,
`add_failure_mode`, `update_failure_mode`, `decide_failure_mode`), so it is
ordinary events and no new event type.

It only adds. A function with the same text (case and spacing aside) is used
as it is, and so is a functional failure with the same text under it; a
failure mode already on the position is left as it is, wherever it is, except
that one with no decision takes the sheet's, and one under nothing yet (from the
failure history) goes under the functional failure its row names. So the
same sheet imported twice adds nothing the second time, and the RCM tab's
Export CSV (named as the import reads it) imports back adding nothing. Its last
columns say how each task is done (labour, trade, tools, spares, consumables,
permits, downtime, the cost typed on it: `services/task_needs.py`), so a like
position given the file gets the same tasks, done the same way; a task that has
some of its own keeps them. Every
row is checked first; a row in error (an interval over the task limits) means
nothing is written. Limits: 5,000 rows read, 500 new failure modes per import
(each is a few events); a failure mode over 200 characters gets a shortened
name with the full text in its notes.

### Fields left by the earlier RCM studies

Before RCM was built on the positions, it was kept in separate study
documents and applied onto positions. Events written then (`function.added`,
`functional_failure.added`, `failure_mode.added`, `task.added`) may carry
`study_id` and `rcm_function_id` / `rcm_failure_id` / `rcm_mode_id` fields.
The projectors tolerate them, nothing reads or writes them any more, and the
log is never rewritten, so those events replay as they always did.

### A position's description and operating context

A position has two text fields: `description`, a short line on what it is,
and `operating_context`, how it's used (the load, the environment, the hours
it runs). Both are plain text of at most 4,000 characters. `operating_context`
is optional on `position.created` (left out when empty, so older events replay
to the same node) and set or cleared ("") through `position.updated`.

### Retiring the rest of the tree, and restoring anything

Nothing is erased. Every level can be taken out of use with a flag event and
brought back with its reverse: `location.retired`, `item.retired`,
`part.retired`, `manufacturer.retired` and `point.retired` join the retires
that were there (positions, tasks, failure modes, classes, conditions, groups,
connections), each projected by `_flag("retired")`; `<node>.restored`
(`position`, `location`, `item`, `task`, `failure_mode`, `part`,
`manufacturer`, `point`, `item_class`, `condition`, `group`, `interface`) and
`document.restored` (a link; a deleted PDF's bytes are gone) are projected by
`_unflag`, which turns the flag off and keeps `restored_on`. The service
refuses a retire while something depends on the thing (fitted, located,
placed, stocked, listed, an open work order, a task going by a point) and a
restore while what it needs is still retired (its parent, its subject, its
failure mode), so the graph is consistent after either. `positions retire`
and `locations retire` take `cascade`: a delete (`tree_delete.py`), which
never refuses. The live subtree goes (a location's locations inside and the
positions located at them, with everything inside those). Items fitted to a
position that goes are taken out (`item.removed`, reason `other`) and then
retired (`item.retired`; since 7 Dec 2026, listed in the record's
`items_retired`), unless they can't be retired on their own (positions on them
in use, an open work order on the item): those are kept as loose items. Undo
restores the retired items (`item.restored`) before refitting them. An item
kept at a deleted location that carries positions (a truck at the depot) goes
the same way as a position: its positions go, the items fitted to them retire,
then it retires (`item.retired`, in `items_retired`; its placement stays in the
history), unless it has an open work order. Other items
stored at a deleted location lose their place
(`placement.ended`; `placement.reinstated` on undo). Open work orders are
cancelled; tasks and work packages are retired.
It's built from those existing events, plus `tree.deleted` (a `Deletion` node
recording everything it took, numbered `n` per workspace) so that `restore`
with `cascade` undoes it as a unit: `fitment.reinstated` reopens a fitment the
delete ended, `work_order.uncancelled` puts a work order back at the status
it had, and `tree.restored` marks the record. What changed since (an item
fitted elsewhere) is skipped and listed. `dry_run` with `cascade` counts what
would go and writes nothing.
In a position's RCM, `remove_function`, `remove_standard`,
`remove_functional_failure` and `retire_failure_mode` take `cascade` the same
way (`rcm_delete.py`): everything under the row goes (a function's standards,
functional failures, the modes under them or placed directly under it, the
documents on it; a standard's breaching failures; their tasks, a task serving
a mode outside what goes being unlinked instead; the cause links of every
failure that goes). It's built from the existing events plus `rcm.deleted` (an
`RcmDeletion` node recording it all) so that `restore_rcm` undoes it as a
unit, with `function.restored`, `functional_failure.restored` and
`standard.restored` (which also re-points the failures that breached it) and
`rcm.restored` marking the record. Without `cascade` the removes keep their
old meaning (the modes stay on the position, unassigned). Reads leave retired locations, items, parts,
makers and points out of lists and matches; a direct read answers with
`retired: true`.

Edits that had no event before: `interface.updated` (kind, medium, name,
rating, and the position that realises it), `document.updated` (title, kind),
`photo.updated` (caption), `coordinates.cleared`, `part.supersession_cleared`
and `parts.not_interchangeable`. All of these are new event types:
`PROJECTION_VERSION` stays, and code from before them passes over each
(logged, skipped) and projects the rest.

`maintenance apply` (backend/maintenance/apply.py) runs a list of the typed
tools' actions as one call. Every operation first runs on a throwaway copy of
the organisation's graph (`store.scratch_copy`: an in-memory `GraphStore`
filled from `snapshot(org)`, with an empty log of its own), so a failure
anywhere refuses the batch before the live log is touched; then the same
operations run on the live store in order. The log records each operation's
events as it always would; a batch isn't one event.

## Failure reports: from a failure to its closure

A failure report (FRACAS: failure reporting, analysis and corrective action)
is an event-sourced record like everything else: `failure_report.*` event
types (the loop's in `projectors/failure_reports.py`, passing it between
people in `projectors/report_handover.py`), one `FailureReport` node per report, and every change kept on
the node with who and when (`history`), the way a work order keeps its notes.

- `FailureReport` {number (shown as FR-n), position_id, title, description,
  occurred_on, found_by, consequence (the RCM vocabulary, or null), status
  (reported, investigating, corrective_action, verifying, closed, rejected),
  filed_on, failure_mode_id, the item as it was when filed (item_id,
  item_name, item_serial, part_id, part_number, part_name, item_class_id,
  item_class_name: a snapshot, so the report still says what was there after
  a replacement), investigation, actions ([{id, what, owner, due, status,
  done_on, work_order_id, work_order_ref, added}]), verification, closed,
  rejected, history}.
- `FailureReport REPORTED_AT Position` (the key: every read goes by the
  position), `INVOLVES Item` while the item exists, `FOUND FailureMode`.
- An action can carry a change to the plan (`plan` {kind (interval, task,
  decision), change, about, from, to, proposed, made}; `report_plan.py`):
  `failure_report.plan_proposed` and `failure_report.plan_withdrawn` keep it or
  take it back, and `failure_report.plan_made` {task_ids} records that the
  change was made, after the change's own events. How those tasks stand now is
  read, not stored.
- What passing it on added, each with its own event type and absent on an
  older report: `with` ({name, uid, note, due, on, at, by}: who has it now;
  a read adds `answered` once they've done their part, `report_given`),
  `notes`, `links` (the analyses behind it), `check` ({text, due, since}: what
  will show the fix worked), `earlier_checks` (verifying again keeps the check
  before it) and `to_look_at` (something noticed, counted as no failure until
  `failure_report.confirmed`; every count asks `core/terms.py`
  `counts_as_failure`).
- Failures in the history that no report is about are worked out on read by
  the ranking's own matching (`failure_ranking.unreported_failures`).
- The repeat check (reports at the same position since the fix) is worked
  out on read, never stored. "This level and below" is one function,
  `Maintenance._report_scope`, which the list reads and the tree roll-up
  (`open_reports` on each row and inside it) follows.

## Field reports: what someone saw, as they recorded it

A field report (`captures.py`; "capture" in code) is a bundle of notes,
photos, sound recordings and PDFs made in the field, often offline, and sent
later. It may be about positions, locations, items or work orders. It is a
plain data dump: it changes nothing else and proposes nothing; a person or
their agent acts on it with the ordinary tools and marks it `parsed`, then
`done`.

- `Capture` {number, title, status (new, parsed, done), status_note,
  status_by, status_on, taken_at (device time with offset), device_tz,
  received_at, created_on, by, by_name, via, has_notes, has_location,
  media_expected, about_missing, clock_suspect, media ([{id, kind (audio,
  file), mime, size, sha256, name, duration_s, added_on}]), keep, expires_on,
  expired, expired_on, expired_reason}.
- `Capture ABOUT Position | Location | Item | WorkOrder` (any number; an id
  that no longer exists when the report arrives is kept in `about_missing`
  rather than refusing the report).
- `Photo OF Capture`: a report's photo is an ordinary photo (`photo.added`,
  `via: report`), cleaned the same way, so showing it on the pump it is of is
  `photo.linked` or a move, never a copy.
- **Content is outside the log.** Notes, the location and every byte live in
  a content store (MongoDB or a folder); the events carry only what a report
  is. That is what lets retention, or a privacy request, delete them: the log
  is never rewritten.
- **Sent twice, recorded once.** The report's id and each attachment's id are
  made by the sender (a UUID). Creating a report that exists answers that
  report; an attachment goes up in pieces by offset and resumes from what the
  content store holds; the projector ignores a second `capture.media_added`
  for the same id.
- **An id belongs to its workspace.** The content store records which workspace
  first used each id (`maintenance_capture_ids`, or an `.org` file beside the
  content), for good. Named from another workspace, it's answered as an id that
  can't be used there.
- **Retention.** `expires_on` is 90 days after the report was made, or 30
  days after it was marked done if sooner; none while `keep`. The daily run
  emits `capture.expired` and deletes the content. A photo that also shows
  somewhere else is taken off the report (`photo.unlinked`) and stays; the
  rest are removed (`photo.removed`). The day holds in every workspace, whether
  or not its plan still runs; after a person's own plan ends they can still keep
  a report or delete it.

Events: `capture.created`, `capture.media_added`, `capture.status`,
`capture.kept`, `capture.expired`.

### Requests: what becomes of one

Every field report is a request for work (`work_requests.py`), whichever way
it was sent. New events add how urgent it is and what became of it to the
`Capture`; one from before them is a request nobody has answered.

- `Capture` also has `made`, `priority`, `answers` (how many it has had) and
  `answer` {kind (raised, linked, declined), work_order_id or reason, by,
  by_name, on}; none once it's opened again.
- `WorkOrder ANSWERS Capture`: the job raised for it, or the open one it was
  added to.
- `request.made` {id, priority, on} follows the report's own
  `capture.created`. `request.raised`, `request.linked`, `request.declined`
  and `request.reopened` each carry `after`, how many answers there were: the
  projector takes one only while that still holds. So of two people who
  answer at once, on however many servers, the first in the log stands, and
  the other opens no job.
- `request.raised` is written just before its job's `work_order.opened`, with
  the job's id. A claim whose job never opened, or was cancelled, doesn't
  stand: the request can be answered again.
- A job that waits for approval has no event of its own yet: the request for
  approval is about the `Capture`, on its own or among a draft's changes.
  While one waits, no second is raised from the same request, whatever it's
  on. Linked, declined, marked done or raised another way meanwhile, it
  closes by itself (`approval.overtaken`), whichever way that was done.
- What it says is copied onto the job as it's raised (into the notes; the
  photos by `photo.linked`), so the report's content can go on its day.
- **The one thing somebody who may only view can write.** `Access.report` lets
  them through to a `Maintenance` that still refuses every write, but for the
  events `reporter_may` names: a report of their own, `request.made` for it,
  and photos on it. The check is on the event as it's emitted, so it holds
  whatever a route or a tool does.

## Approvals: a team's own say on which changes wait

Off until a team adds a rule. The code is `backend/maintenance/approvals/`
(its `__init__` says what the rest of Maintenance calls); `projectors.py`
lists the events and what each carries. All are new types, so an older log
replays unchanged.

- `ApprovalGroup` {name, people} and `ApprovalRule` {what, when, steps, own,
  remind_days, then_ask, after}: patched `removed`, never deleted, so a
  request can still name them. Both events carry the values before, for the
  settings' history. `rev` counts saves: a save sent with an old one is
  refused.
- `ApprovalStandIn` {person, stand_in, from, to}: days in the workspace's zone.
- `ApprovalRequest`: the change asked for (`kind`, `context`, `draft_id`), the
  `steps` as they were when it was sent (a later change to a rule doesn't move
  a request on its way), `authors`, `answers`, `reminders`, `status` and,
  once approved, whether the change was made. `APPROVAL_FOR` goes to each
  task, package, job or position it's about.
- One `ApprovalInbox` per workspace, `WAITING_APPROVAL` to each request still
  waiting: counting what waits reads those and nothing else.
- Who may answer now is worked out on read from the groups, the team and the
  stand-ins of the day, never stored: someone who leaves the team is no longer
  asked. A step nobody can answer is reported to the owner and waits.
  Silence is never a yes.
- `approval.overtaken` {id, reason, by, on, at} closes a request because
  something else settled what it asked for. Its status is `withdrawn`, and
  `withdrawn.itself` tells it from one somebody took back: `by` settled the
  other thing, and may have no right to take this back. A draft it holds goes
  back to whoever made it; one opened only to hold that change is given up.
- An event records who was signed in (`by`), taken from the session. An answer
  from anything but a signed-in person is refused before it reaches the log.
- The daily run works out who is due a reminder and records it
  (`approval.reminded`), so each is given once. It sends nothing.
- `backend/maintenance/write_classes.py` says what each write is for this:
  a change to the plan, a record of what happened, work, set-up, or not
  controlled. A test fails on a new action or event type that isn't in it.

### Holding a change back

Every way in goes through `approvals/gate.py` before it writes: a route
(`routers/maintenance/_gate.py`), a tool's action (`mcp_tools/gate.py`), a
batch, an import, a device's queued changes, a draft being issued.

- With no rule for its class, a change is made as it always was: nothing is
  copied and nothing more is read.
- A plan change is made on a throwaway copy first; what it touched there is
  what the rules are matched on. A match raises `Held` and writes nothing.
- Deferring, skipping and closing know what they touch, so the method that
  does it asks (`decide_one` in `approvals/gate_ops.py`), with no copy. A job raised
  by hand for a date after its visit is a deferral: neither is written until the yes.
- What an action is can depend on what it's given (`PLAN_WHEN`, `ROUTE_PLAN_WHEN` in
  `write_classes.py`): closing a job is work, and with `count_from_done`, or a restart the plan
  doesn't make by itself, a plan change. An import is what its sheet holds (`SHEETS`): one of tasks,
  packages or dates is a plan change, one of what's there or what happened a record.
- A failure mode with tasks that stops being a safety or environmental one is a plan change too, though its
  tasks stay as they are: a rule on safety tasks would no longer hold them.
- An import that waits keeps its file, packed (`approvals/files.py`), and its saved mapping
  written out, as either can be gone by the last yes. A dry run of one, which writes nothing,
  is tried for real on the copy to say what would be held (`Change.for_real`).
- Taking a task's line off a visit's job, when the plan still has the task on that visit, skips
  the visit for it: `settle_task` asks as a skip. Where the visit stays due, nobody is asked.
- **Sent, a plan change is a draft** (`plan_draft.opened`, `.sent`) holding the
  change as it was made: `{do, args}` of an action, or `{do: "app.<route
  function>", args}` from a screen. The last yes issues it, as its author, in
  the same step. A deferral, a skip or a close is kept on its request
  (`context.change`) with what has to be the same still (`context.still`).
- What a change asks for is worked out in one place, from everything it did on the copy
  (`gate.asked_for`), so **sent again** it asks for as much as it would the first time: the
  whole draft as it is by then, or all that the one change kept on the request does, under
  every one of today's rules. If somebody saves the draft meanwhile, it's looked at again.
- Underneath, an approved draft is issued only when its request asked about every kind of change
  it holds that a rule covers. Otherwise none of it is made and the draft is open again, to be sent.
- A change kept on its request that changes the plan too, sent when no rule was on that, isn't
  made on the last yes if one has been added since: it says to make the change again.
- One save on a screen that's several requests is gathered in one draft
  (`approvals/gather.py`), so it's asked about and made whole. A new record's
  id is worked out from a key kept with the change (`store.ids_from`): the one
  the screen was given is the one it has.
- Approved, but it can't be made (somebody changed the same thing): the
  request is approved and says why (`approval.finished`, `ok` false), the draft
  stays with its author, and making it again needs no new yes. Changing it
  does.
- Made now and approved after: `approval.requested` with `after`, the change's
  own events, then `approval.finished`. A rejection only records.
- Underneath, `_emit` on a workspace with rules refuses a covered event that
  nobody looked at (`gate.check`): it is there to catch a way in added later.
  The daily run, projections and imports of history aren't held.
- A failure report's proposed change is asked about as the task or failure mode it changes. It
  keeps the change as proposed, so one replaced meanwhile isn't made; notes added to the report
  don't stop it.

## A workspace's own settings: work orders on or off

`workspace_settings.set {work_orders, on}` keeps one `WorkspaceSettings` node per
workspace (`backend/maintenance/workspace_settings.py`); a workspace with none uses work
orders. The deployment's `WORK_MANAGEMENT` is the ceiling: off there, no workspace has
them. `work_management_on(m)` answers for the workspace of a `Maintenance`, read from
its graph each time, so two requests, or two workspaces of one daily run, never share an
answer. Off hides work orders and raises none; nothing is retired or cancelled, so
turning them on again shows them as they were, and the next daily run raises what is due.

## Another system's records: imports

`backend/maintenance/importer.py` reads the file; `backend/maintenance/imports/`
does the rest. One sheet is one import, and an import is **one event**:

```
import.applied {id, kind, profile, rows, on, counts, events: [{type, payload}, …]}
```

- **Rehearsed first.** The rows go through the app's own methods
  (`create_position`, `fit`, `remove`, …) on an in-memory copy of the workspace
  (`rehearsal.py`), so every rule holds and every problem is found. A dry run
  stops there. For real, the events the rows came to are written together as
  `import.applied`: a sheet is in whole or not at all, and 5,000 rows are one
  write. If the workspace changed meanwhile, it is rehearsed again.
- **Its projector** projects the events inside it, each by its own projector,
  so the graph is the same as if they had been logged one by one, and keeps an
  `Import` node (kind, profile, rows, counts). Code that looks for an event by
  type reads the ones inside too (`core/helpers.py` `_flat_events`). `GET
  /events` gives how many there are, not all of them.
- **Ids.** `position.created` and `item.created` may carry `external_id`, the
  id another system knows the thing by; events without one mean what they always
  did. `external_id.set {id, external_id, on}` puts one on something already
  here that a row found another way (by path or serial number).
- **Closed work orders** come in closed, as one new event each inside the import:
  `work_order.imported {id, number, external_id?, title, type, position_id |
  subject, opened, closed, notes, action, labour?, cost?, fitted?, failed?}`.
  It links to no task, so nothing falls due because of it. `action` has the
  edges a work order closed in the app has (what it ended and started, the
  failure mode found), so life data and the item's history count it the same
  way. An item still fitted comes out by the app's own `item.removed`; `fitted`
  is what went in, and `failed` marks a removal already here as the failure it
  was. Numbers are taken from the app's own count in one block
  (`next_number(org, kind, count=…)`), so none clash.
- **Open work orders** are the app's own events (`open_orders.py`): `work_order.opened` on the day the
  sheet gives, then `external_id.set` (its old number), `work_order.status` (with
  the other system's word for it in the note), `.assigned`, `.priority_set` and
  `.updated`. A row that names a planned task is raised for it, so the plan goes by
  it; if the task's work order is open already, that one takes the old number. The
  due date is never later than the visit's: that is a deferral, with its own event,
  its reason and its approval. A row that names a package raises its next visit
  (`work_order.package_opened`). One open here that a later sheet has closed goes
  through `close_work_order`, as closing it by hand would, and is left open where a
  rule asks for approval, work is recorded on it here, or it is a package's visit.
- **Parts, stock and tasks** are the app's own events; `part.created` may also
  carry `external_id`, `currency` and `critical`, and `task.added` an
  `external_id`.
- **Mappings** are `import_profile.saved {id, name, kind, columns, values,
  date_format, on}` (the same id again: changed) and `import_profile.removed`,
  an `ImportProfile` node each.
- **Found again.** By id; else by the same position, item (serial number, else
  name) and fitted date (a part: number and manufacturer; a task: position and
  name; a work order: position, title and closing day, or opening day while open).
  What's found is never changed, but for two things: an item still fitted here whose
  row now has a removal date is taken out (`item.removed`), and an open work order
  whose row now has a closing date is closed, as above.

## Products: design trees and the items built from them

For a user who designs and builds things, not only runs a plant. A product is
a design: a top-level position tree (the functional hierarchy) flagged as a
design, with the catalogue part it is (its bill of materials hangs on that
part). An item built from it is the existing serial-numbered `Item`, fitted at
the top of a copy of the design's tree. Three event types, all new (older logs
replay unchanged; no projection version bump):

- `design.declared {position_id, part_id?, rev, on}` sets `design` {rev,
  part_id, on} on the top position and `Position DESIGN_OF Part`. Declared
  again, it changes the revision label or the part. Refused for a position
  inside another, a tree with any fitment (a plant or an item, not a design)
  or a tree built from a design.
- `design.cleared {position_id, on}` sets `design` to null and drops
  `DESIGN_OF`. Refused while items built from it are in use.
- `position.implements {position_id, design_position_id, design_rev}` on
  every position of a built tree: `design_position_id`, `design_rev` and
  `Position IMPLEMENTS Position` (the design's). The built tree's top also
  carries `item_id` and `serial` (`built_item_id`, `built_serial`): the item
  built into it, kept when that item is later swapped.

The meters a design gives each item (Dec 2026, `design_meters.py`) are two more
new types: `design.meter_added {id, position_id, name, unit, on}`, a node of its
own (`DesignMeter`, `Position HAS_METER DesignMeter`), so nothing that reads
measuring points meets one, and `design.meter_removed {id, on}`. A design isn't
run, so it has no readings. A build puts a counter read by hand on the item's
position for each (`point.added`), and so does a part a design change adds; it's
the item's own from then on.

Building (`Maintenance.build_item`) is `copy_position` to the top level, then
`create_item` (the product's part, the serial), `fit` at the new top, then one
`position.implements` per copied position. The provenance survives renames
and moves inside the item's tree; a design position retired later reads as
"gone" (`implements.gone` on a position, `design_gone` on a tree row), never
unlinked. Since Dec 2026 a built task records the design task it came from
(`task.updated` setting `from_design {task_id, hash}`, `hash` the task as copied).

**Design changes reaching built items** (`design_apply.py`, Dec 2026). Life
models follow the design until relinked on the item (a design copy's
`position.model_relinked` carries `own`, which sets `overridden`), like sets
and missions. Positions and tasks go through Apply: `design_changes` works out,
per built item, what the design gained or lost since (read only, through
`position.implements` and `from_design`); `apply_design` with `dry_run` (the
default) lists what would be added, changed or skipped and writes nothing. A
copy edited on the item (its fingerprint isn't `hash`) is skipped. A built
position whose design position is retired is never removed while it has
fitments, readings, failure reports or work orders (`not_offered`); an empty
one only when its change key is picked. Apply writes ordinary events
(`position.created`, `position.implements`, `task.updated`, `task.added`,
`task.retired`, `position.model_linked`...), each carrying the `apply_id`
(`Maintenance._emit` adds it while `_event_tag` is set), then
`design.applied {apply_id, design_position_id, items, rev, on, counts, record}`
(a `DesignApply` node; `record` keeps each item's earlier values). It sets each
item's revision (`position.implements` on the top with the new `design_rev`).
`undo_apply` writes the reversing events under the same `apply_id` and then
`design.apply_undone {apply_id, on}`; it's refused once anything is recorded
on a position the Apply added. `design.revised {position_id, rev, on, note}`
names a new revision (and keeps `design_revisions`); nothing else moves.
`copy.follow_reset {kind, copy_id, design_id, on}` records "Follow the design
again" on a set, model link, task or mission copy, beside the events that set
it to the design's.

Reads group built positions by the design position they implement
(`design_rollup`: items, what's fitted there, pooled life rows in
`class_life_data`'s shape, failure reports there and below on each item).
Failure reports can't be filed on a design's positions: a report is about an
item. The tree rows carry `design` (a design's top), `design_position_id`
(a built position) and `built_from` (a built tree's top), so the app can keep
designs and built items out of the Assets landing.

**Copies of the withdrawn ready-made product.** Until Nov 2026 a ready-made
product could be added (through the same service methods as anything else, so
its log is ordinary events); it has been withdrawn and nothing adds it now.
Copies already in a workspace are the user's own data and stay. Their events
still replay: `design.template_marked {position_id, template}` sets
`from_template` on a design's top position, and `position.sample_cleared {id,
name, sample_key}` renamed an earlier "… (sample)" copy in place and set
`from_sample`.

### A product's physical layout (design locations)

A product has locations of its own (Forward left arm, Centre body › Battery
bay): ordinary `Location` nodes marked as the design's. Two more event types,
new (no projection version bump):

- `location.design_declared {id, product_id}`, straight after the location's
  `location.created`, sets `design_of` (the product's top position id). A
  location made inside a design location gets one too.
- `location.carried {id, position_id, design_location_id?}` sets `carried_by`
  (a built tree's top position) and `design_location_id` (the design location
  it copies).

Design locations are never assets: `places`, `location_tree`, `locations` and
the app's Explorer leave them (and carried ones) out; `location_tree(of=…)` /
`locations(of=…)` (`GET /locations?of=`, MCP `list.locations product_id`) list
a product's or a built unit's own. A design's positions may be placed only at
its own design locations (inheritance as for assets); an asset's never; a
built unit's at the places you look after or its own carried ones. Design
locations hold no items, stock, tasks or work orders. Moving a location keeps
it in its own layout.

`build_item` copies the design locations (parents first) as `location.created`
+ `location.carried`, and each copied position's `location_id` is the copy of
its design position's. A carried location's top has no parent: it is wherever
its unit is, so its path (`_location_path`) starts with the location of the
unit's top position, and moving the unit moves it with no event of its own. A
location's read counts the positions on the units kept there through their
carried locations.

Deleting a design or carried location (`delete_tree`, kind location) takes the
locations inside it but not the positions placed there: each gets
`position.updated {location_id: null}` and the record's `unplaced` keeps the
[position, location] pairs, which an undo puts back. Deleting a product's top
position, or a built tree's, takes its locations with it.

## Signal channels and derived points

A `SignalChannel` node sits on a position or an item (an `ON` edge) and holds a
sensor's settings (unit, axes, sample rate, running speed, tag). Its events are
`signal_channel.added`, `.updated`, `.retired` and `.restored`. The snapshots a
channel receives are *not* in the event log or the graph: they live in the
snapshot store (`maintenance_snapshots` in Mongo; a table beside the graph
locally), keyed by channel and time, because a burst of raw samples is far too big
for an event. Re-sending a snapshot (same channel, same millisecond) is a no-op.

A watch band or an overall level is a **derived point** (`derived_point.added`): a
`MeasurementPoint` (condition, read from the time-series store like a feed's) with a
`derived` property `{from, rule}` and a `DERIVED_FROM` edge to its source. Every new
snapshot adds one value to each live derived point of its channel (`derived.py`),
and a new one is backfilled from the snapshots already stored. A new kind of derived
point (a formula over other points, say) is a new rule registered with
`derived.register`. Its values are appended to the series store, which can't take a
value back, so a rule is fixed when the point is made. Editing a band's range
therefore makes a new *version*: `derived_point.added` carries `supersedes` (the old
point) and `applies_after` (the time of the latest stored snapshot), the new point is
not backfilled, and the old one is retired with its values untouched. Replay gives the
same chain; the channel view joins a chain into one band with its change points. Name
and limits change in place (`point.updated`); warning levels are `signal_band.limits`
(drawn, no work opened). `signal_settings.set` holds the workspace's optional storage
warning level. A channel may name a speed channel (`speed_channel_id`); each snapshot
takes its rpm from that channel's nearest reading within an hour and keeps where it
came from (`speed_from`). Everything is kept; `signals.apply_retention` is the place a
thinning policy would go.

## Work packages: tasks done on one visit

A work package bundles tasks done together on one visit (the weekly check of
one area) so each visit raises **one** work order, not one per task. Tasks keep
everything they have (interval, instructions, checklist, failure-mode links);
a package changes how their work orders are raised, never what a task is.

Nodes and edges:

- `WorkPackage` {name, timing (`fixed` or `from_last_visit`), every, unit,
  pattern ({weekday}, {weekday, nth} or {day}; or none), anchor, tolerance
  ({amount, unit}: days, or hours on a package by operating hours), trade, notes,
  created, members ([{task_id, visit_rule, every_nth?, suppresses?}]),
  paused, retired}.
- `WorkPackage PLANNED_FOR Position` or `WorkPackage PLANNED_AT Location`: what
  a top package was made on. A package on a position takes any task on the same
  asset (the top of that position tree) and **lives where its tasks meet**: the
  deepest position all its live tasks (and its layers') are on or inside,
  worked out on read (`_package_subject`; reads give it as `subject`, the edge
  as `made_on`, the tree as `asset`), so adding or taking out a task moves it
  with no event of its own. Its hours counter and a shutdown's outage go by
  the position it was made on. A package on a location holds the tasks at it
  (positions located there, or the location itself).
- `WorkPackage BUNDLES Task`, one per member. A task has at most one home
  package that isn't retired. Items' tasks (they follow the serial number) and
  rounds (`include_positions`) stay on their own; tasks by operating hours go
  in a package by operating hours, calendar tasks in one by the calendar.
- `WorkPackage LAYERED_ON WorkPackage`: a layer. It has no position or
  location of its own and visits on some of its parent's visits (the first
  Saturday of the month on a package every Saturday); its tasks go on the top
  package's work order that day. Layers have fixed dates, and each of a
  layer's next dates is checked to be one of its parent's when it's made or
  changed.
- `WorkOrder RAISED_FROM WorkPackage` (the top package), `FOR` each task on it.
  The work order carries `visit_on`, `visit_number`, `covers_to` (the latest
  visit whose lines it holds), `lines` ([{task_id, name, package_id,
  position_id or location_id, instructions, trade?, point_id?}]) and `released`
  ([{task_id, reason, on}]). Its `checklist` stays one flat list, so
  `work_order.check` by index works as before: each task's line ({text, done,
  task_id, position_id?}) followed by its own steps ({..., step: true}).

Why layers are packages of their own: a monthly check is the weekly visit plus
extra lines on the first Saturday, and a quarterly one adds to the monthly.
Modelled as a package on another, each layer keeps its own name, cadence,
trade and member list (so it can be paused, listed and proposed like any
package), while the work order, the tolerance and the next-visit rules stay
the top package's alone: there is never more than one work order per visit.
A rule per member ("every 4th visit") alone couldn't say "the first Saturday",
since some months have five.

When things are due, worked out on read (nothing about visits is projected):

- A fixed package visits on its cadence (`schedule.Cadence`: every N days,
  weeks, months or years from the anchor; a weekday every N weeks; the nth
  weekday or a day of every N months). The next visit is the first one after
  the last dealt with, not the first from today on (`visits_owed.py`). Dealt
  with: skipped, raised on a work order that's closed (with the visits that
  passed while it was open), or every task due on it done since. A cancelled work
  order deals with nothing. One deferred, or moved to the working day after, is
  owed from the day it's held. So a visit nobody raised
  (the daily run was down, a reading typed in days late) stays owed, late by
  the package's window, and is raised as one work order that also covers any
  passed since. Never owed: a visit before the package was made or restored or
  its timing last changed, in a pause, out of season, or while its equipment
  was out of service. By operating hours a visit is known by its reading: a job
  done within a tenth of the interval before it has dealt with it. With work
  orders switched off a visit past its tolerance is skipped, as nobody can deal
  with it. A `from_last_visit` package's next visit is the close date plus the
  interval.
- Where a package's visits **meet** those of a bigger one on its asset
  (`overlap`: covers, joins, needs), each due date is worked out in turn, the
  biggest package first (`visits_meet.py`, the one answer behind every read).
  Its window is `early_days` before the date to its tolerance after it.
  1. *Needs*: done at the last visit of a package it needs on or before the end
     of the window; with none since it was last done, held on its own date and
     marked `none_in_time`.
  2. *Covered*: else, when a package that covers it is held in the window, this
     visit isn't. Its tasks aren't done, and aren't overdue.
  3. *Joined*: else it moves to the nearest visit in the window of a package it
     joins.
  4. *Held* on its own date.

  Then its clock: `restart` counts the next one from the day it was covered or
  done, `keep` takes the next date of its own pattern. Covered visits take a
  number too, so "every 3rd visit" stays on its rhythm. A covered visit covers
  nothing, and neither does one that was skipped, or whose package is paused or
  retired: what it covered is due again. A cancelled job deals with nothing, so
  its visit is raised again and still covers. A job nobody starts stops covering
  when the smaller visit's window ends.
- A covered visit is **held** all the same (`kept_for`) when leaving it out would
  take a task past a limit of its own that has no room to spare: one set by law,
  or that prevents a safety or environmental failure (`firm_limits.py`).
- What a covered visit leaves on the log is `visit.covered`, written when the
  covering job is finished, never before: until then nothing has to be taken back
  when plans change. No work order is raised for it. An open one nobody has
  touched is cancelled as covered once the bigger job is open; one somebody
  started, put off or planned is left to be done.
- A joined or needed visit is a work order of its own, due on the bigger visit's
  day, raised with its job and following it while nobody has touched it
  (`visit.joined`). Its lines don't go on the bigger job: the visit number, what a
  job covers to, how late it is, what closing it restarts and who agrees to it
  are each kept per job, for the one package it's `RAISED_FROM`. Linked packages
  on one asset on one day count one call-out, the largest.
- A member task is due on its package's visits by its visit rule (`every`, or
  `nth`: the first visit and every Nth after), not on its own interval, which
  stays for tasks outside a package and for a paused package's tasks. A task
  on a visit may cover others (`suppresses`): they're left off that visit, are
  not marked done, and aren't overdue because of it. The task view gains
  `package` and `due_by: "package"`; its `next_due` is the visit it's due on.
- A work order is late once today is past its `visit_on` plus the tolerance
  (`late`, `days_late`, `visits_missed`). Only one is open per package: while
  it's open, tasks due on later visits whose dates have come are added to it
  as lines (`work_order.package_lines_added`).
- At close, each ticked task line is done. Each line not ticked must be listed
  as not done: `work_order.task_released` takes the task off the work order
  (the `FOR` edge) and sets `owed_from` on the task, so it goes on the next
  visit whatever its visit rule, until it's done. The unchanged
  `work_order.closed` then renews the tasks still on it. An action may name a
  line's `position_id`, so a replacement or a failure found there is recorded
  at that position with the usual `action.recorded`, `item.removed` and
  `item.fitted` events.
- Lines can be marked during the visit, saved at once so a lost signal or a
  refresh loses nothing (`work_order.line_marked`): done, not_done with a
  reason, problem with a finding (an action, at the line's position), or todo
  to clear it. The tick follows the mark; a line's state is read from both
  (a mark the tick no longer matches is ignored). At close, a line marked
  not_done needs no repeating, and a problem's finding is recorded then,
  after any actions given, through the same action events: so all of a
  close's checks still run before anything is written, and a replacement is
  dated the day the work order closes.

Events (all new; no existing event changed meaning or shape;
`PROJECTION_VERSION` 7 is the package's `timing_changed` and `joined`, and 8 its
`windows`, both kept from events that always carried them):

| Event | Payload | Projects |
|---|---|---|
| `package.created` | id, name, timing, every, unit, pattern, anchor, tolerance?, season?, trade, notes, tasks, on; position_id, subject {kind: location, id} or parent_id | the node, its `PLANNED_FOR` / `PLANNED_AT` or `LAYERED_ON` edge, a `BUNDLES` per task |
| `package.updated` | id, changes, on | a plain patch (members' visit rules as the whole `members` list); `timing_changed` when its cadence, anchor, hours or season changed; a `windows` entry {until: on, tolerance, season} with the ones it had, when either changed |
| `package.task_added` / `package.task_removed` | id, task_id, visit_rule?, every_nth?, suppresses?, on | `BUNDLES` and `members`; `joined` {task_id: on} |
| `package.task_limit_accepted` | id, task_id, reason, basis, on, by? | the task's `limit_accepted` {package_id, reason, basis, on, by?} |
| `package.task_limit_reopened` | id, task_id, on, by? | the task's `limit_accepted` cleared |
| `package.paused` | id, on, reason, until?, full_visit, by? | `paused`, `paused_until`, a `pauses` entry |
| `package.resumed` | id, on, full_visit?, by? | `paused` false, the last pause's `ended` |
| `package.retired` / `package.restored` | id, on, reason? | `retired` (retiring a top package retires its layers) |
| `work_order.package_opened` | id, number, title, type, package_id, position_id or subject, due, visit_on, visit_number, notes, on, trade?, lines | the work order, `ON`, `RAISED_FROM`, a `FOR` per line |
| `work_order.package_lines_added` | id, lines, through, on | lines appended, more `FOR`, `covers_to` |
| `work_order.task_released` | id, task_id, reason, on, visit_on | `FOR` removed, `released`, the task's `owed_from` |
| `service.stopped` | id (a position or an item), from, until?, reason, on, by? | `out_of_service`, a `service_history` entry |
| `service.resumed` | id, on, by? | `out_of_service` cleared, the entry's `ended` |
| `service.dates_set` | id, on, by, out {from, to}, tasks [{task_id, choice, was, due, work_order_id?, owed_from?}] | after a return: each task's `first_due` and `rescheduled_on` (as `task.rescheduled`), its open job's `due` and `visit`, or `owed_from`. Not written when every date is kept |
| `visit.deferred` | task_id or package_id, basis, original_due, original_reading?, on_time_until, from, to, to_reading?, reason, number, on, by, work_order_id?, approval | an entry on `visit_changes`; the open job's `due` and `visit` |
| `visit.skipped` | task_id or package_id, basis, original_due, original_reading?, through, through_reading?, missed, reason, on, by, work_order_id?, approval | an entry on `visit_changes`; the job's `visit.skipped` (its cancelling is `work_order.cancelled`, after) |
| `visit.put_back` | task_id or package_id, basis, was, due, on, by, work_order_id? | an entry on `visit_changes`; the open job's `due` and `visit` back |
| `package.overlap_set` | id, covers, joins, needs, early_days, when_covered, on | the package's `overlap` |
| `visit.covered` | package_id, basis, original_due, original_reading?, number, day, clock, covered_by {package_id, work_order_id, visit_on}, on, by | an entry on the package's `visits_covered`, and on the covering job's `covered_visits`. With clock `restart`, a `schedule.restarted` (cause `covered`) comes before it |
| `visit.joined` | id, package_id, due, visit {original_due, due, on_time_until, moved: "joined", clock, with {id, how, visit_on, work_order_id}} or null, on | the job's `due` and `visit`; null puts it back on its own date |
| `work_order.visit_set` | id, visit {original_due, due, on_time_until, moved, deferrals, by_law?} | `visit`, on a job raised for a visit that had already moved |
| `task.counts_from_set` | id, counts_from ("plan", or null: the day it was done), plan {on, date, first, reading, unit, point_id, first_due, rescheduled_on} | `counts_from` and `plan`, where the plan's dates and readings count from |
| `task.done_for` | id, done, date, reading | `done_for`: done on `done`, ahead of the plan's date (or reading) its work order was for |
| `workspace.working_days_set` / `workspace.working_days_cleared` | location_id (null: the workspace's), days, holidays, moves, on, by? | a `WorkingDays` node, or its `cleared` |
| `task.non_working_set` / `package.non_working_set` | id, moves (null: as its place says) | `non_working` |
| `task.notice_set` / `package.notice_set` | id, days (null: the usual 14) | `notice_days` |
| `work_order.needs_copied` | id, on, tasks (see "What a job needs") | `needs` on the work order |
| `work_order.line_marked` | id, task_id, state (todo, done, not_done, problem), reason?, finding?, on | the task line's `done` and `mark` {state, reason?, finding?, on} (replaced each time; todo and done clear it) |
| `task.checklist_answers_set` | id, answers [{text, kind (pass_fail, number, choice), unit?, lowest?, highest?, choices?, point_id?}], on | `checklist_answers` on the task: what its lines ask for, by their words. A line not in it is a tick. New work orders copy it on to their lines (`ask`, `key`) |
| `work_order.line_answered` | id, index, key, value (null clears it), ok, note, on, reading_id | the line's `done` and `answer`. `reading_id`: the reading the number was also recorded as |
| `stop.added` | id, position_id, started, ended (UTC; null: still stopped) or day, hours, planned, note, work_order_id, report_id, on, by | a `Stop` node, `STOPPED` at its position and `DURING` its work order or failure report |
| `stop.changed` | id, changes, ran_again, on, by | those on the `Stop`; `STOPPED` moved with `position_id`. `ran_again`: this ends one still going |
| `stop.removed` | id, on, by | `removed` on the `Stop`: read nowhere |
| `action.cause_set` | id, cause (a failure report's root cause list) | `cause` on the `Action` recorded just before it |
| `work_order.line_taken_off` | id, task_id, name, reason, on, by | the task's line, its steps and its `FOR` edge removed from a work order that hasn't started (the plan changed); kept under `taken_off`. The task isn't owed, unlike `work_order.task_released`. A work order only for that task is `work_order.cancelled` instead |

Projectors write only through `put_node`, `patch_node`, `put_edge` and
`delete_edge`, so both stores stay in step; no store method was added.

**A visit that moved.** `visit_changes` on a task or a top package lists every
deferral, skip and undo. Each carries its `basis`: what the next visit counted
from when it was made (last done, a date set, the last finished job and the
cadence). A change stands only while that's still so: once the task is done, or
its schedule is changed, the next visit is worked out as it always was. A
deferral moves the visit's date and nothing else: lists, counts and lateness go
by it, and the job's `visit` keeps the original date, every deferral and the end
of the original window, which `visit_history` judges it by. A skip counts as held
on its own date, for the next one's sake only (visits already past by then are
missed with it; a fixed package's stay owed unless they're skipped too). Work
raised by hand for a planned visit with a date after the visit's is a deferral,
with its reason, its limit and its law (`raise_by_hand`).

**What the next one counts from.** A task counts from the day it was done, or,
with `counts_from` "plan", from the plan's dates: every interval from `plan.date`
(its `reading` for a limit by use), each worked out from that first one, so they
don't drift (31 Jan, 28 Feb, 31 Mar). Choosing it keeps the date the task has;
a date set for it since (`task.rescheduled`) is where they go on from. The next
is the first of them after the last visit dealt with: done, skipped, or done
early for it (on its own work order in the half interval before, `done_for`;
else in the last tenth, read from the dates). `restarted` is the one place the
answer is put together, so every read of a due date has it; a task in an active
package goes by the package's `timing` instead. Leaving the package (taken out, or
the package retired) writes `task.counts_from_set` when the two differ, and
`schedule.restarted` when the package's restart is later than anything the task
has, so it goes on counting as its visits did (`count_as_packaged`). A visit
that was skipped or deferred writes the same `visit.skipped` or `visit.deferred`
on the task. `plan_dates.py`, `visit_moves.py`.

Working days are worked out on read, so changing them moves only
visits still to come: a job already raised keeps its date. One required by law (a
`statutory` task's, or a package's with one on it that day) never moves later:
"after" is the working day before for it. A visit brought forward stays on its
own date when that day has gone, or already has the visit before it. A planned
visit's `due` goes later only as a deferral: `update_work_order` refuses it.
`visit_moves.py`,
`working_days.py`, `service_return.py`.

Pauses, seasons and equipment out of service (nothing about them runs on a
clock: each is worked out on read from its dates and the workspace's today):

- **A pause** says why, by whom and until when. It's over by itself on its
  return date; open-ended is allowed and flagged (`no_return_date`), and one
  back by itself is flagged `past_return_date` until a resume acknowledges it.
  While paused, the package and its layers raise nothing and their tasks are
  held: not raised on their own and not overdue. An open work order from it is
  frozen: still open, shown `paused`, and not late. Its late clock counts only
  days outside pauses (and seasons), so it carries on from the return.
  Visits during it are never owed. With `full_visit` (the default), the first work
  order raised after the pause also carries every task due on a visit during
  it (a layer's day and an every-Nth task's turn included); without it the
  package carries on from its next visit.
- **A season** (`season`: {months} or {start, end} as MM-DD, across the new
  year allowed; `schedule.Season`) limits a package or layer to part of the
  year. Its visits outside it don't exist, nothing is raised, and an open work
  order isn't late while out of season. It isn't a pause: nothing needs
  pausing or resuming.
- **Out of service** is kept on the position or item node itself
  (`out_of_service` {from, until?, reason}, with `service_history`): the
  smallest model, since the node is what's out and every read already has it.
  A task on it, or on a position inside it, isn't due, raised or late while it
  holds (its next due is the return date), and a package leaves those lines
  off its visits and raises the rest. An item's mark covers the item's own
  tasks and positions inside the item, not the position it's fitted to.

Lateness by the meter and of lines left off (`visit_lateness.py`; worked out on read,
no event of their own):

- **A tolerance in hours** on a package by operating hours is counted from its
  counter's readings: the visit due at 500 h with 50 h is late once a reading is
  past 550 h, whatever the date (hours run while it was paused aside). While no
  reading or operating plan says where the meter is, it isn't called late:
  `by_meter.known` is false and its `text` says to record the hours.
- **A line not done** when its visit's work order closed keeps that visit as
  its due date (`left_off`: the visit, the work order, the reason) and is
  overdue once that visit's tolerance has passed. It still goes on the next
  visit, and once that's raised it's counted as that work order, not again as a
  task.

A task's own limits against its package (`package_limits.py`): the package's
dates are never moved. A read compares the task's interval and second limit with
its visits, both how far apart they are and the next one, and gives `own_limit`
when one comes later than the limit allows (10% past the limit is let go, and a
few days for a weekday pattern). Accepting one is an event; `basis` is the
task's and the package's intervals at the time, so the acceptance stops standing
when either changes. `visited_often` is the other way round.

Generating: `generate` first gives every active top package its turn (one work
order for the next visit inside the horizon, with a line per task due that day,
or lines added to the open one), then raises the other tasks one by one as
before, skipping every task in an active package. A workspace with no packages
generates exactly as before, with the same result. With packages, the result
also has `packages`, `lines_added` and `packages_skipped`.

`packages.propose` (a read) drafts packages from the live tasks on positions and
locations in no package, grouped by cadence bucket (within 10%: weekly,
fortnightly, monthly, quarterly, 6-monthly, yearly, multi-year), area (the
location, else the top of the position tree) and trade, each with a ready
`create` and warnings (intervals mixed in one bucket, a task with its own open
work order, a first visit later than a task's own limit). A task on a calendar
rule or with a season is grouped only with tasks that share it and keeps its
dates; tasks by operating hours are grouped by their hours counter, the shortest
interval setting the visits (`package_drafts.py`). What a package can't keep is
in `left_out` with the reason.
With `weekday`, the drafts visit on that day: in each area and trade the
shortest cadence is a top package, and each longer one whose dates fall on its
visits is a layer on it (checked with the same rule as a layer being made); one
that doesn't (monthly on a fortnightly package) is a top of its own. A layer's
create names its top as `parent_id: "@<ref>"`, so the drafts run as one
`maintenance apply`, or through the app's `create_packages` (all or nothing,
rehearsed first on a scratch copy of the graph). The Explorer's Maintenance › What it needs
uses both, and `packages(position_id | location_id)` for its list.

Not built yet: tolerance in hours, packages by use, shutdown packages, review
flags when a member changes after packaging, planned hours, and turning rounds
into packages.

## Restarts: one job makes other tasks count again

Four things restart a schedule: a task is done and lists others
(`restarts_on_done`), a component is replaced (tasks set to restart, on it and
inside it), an unplanned job did a planned task ("This also did"), and by hand.
One step only: a restart never sets off another. The code is
`restart_links.py` (what restarts, and the preview), `restart_visits.py` (which
visits it leaves) and `restart.py` (a task on its own, which restarts at its
new item's fitting when it's read, with no event).

- **A restarted task isn't done.** `schedule.restarted` sets `restart` on the
  task (what it counts from now) and adds to `restarts` (its history).
  `last_done` stays. It counts from the restart until it's done after it.
- **A packaged task** counts from the restart on its package's visits: its limit
  is the shorter of its own interval and its turn on the visits. It's left off
  the visits that come too soon and goes on the visit nearest its limit that
  isn't later than the package's tolerance allows. With none, `choice` says:
  `wait` (the next visit after), `visit` (the last one before) or `own_job`, a
  job raised on its limit, which is also what happens when nobody chose.
- **A package** restarts from a day (or an hours reading) at a step of its
  rhythm, and its layers with it. A visit from before then isn't owed, nor a
  task left off one, and its tasks' own limits are checked from the restart. A
  task required by law keeps both: it's still to do, and its limit still counts
  from when it was last done.
- **A task required by law** (`source: "statutory"`) isn't pushed later by work
  that didn't do it. "Everything" on an asset or a position leaves it out, and
  the whole package it's in, layers included; the answer lists both under
  `kept`. Named in a link or restarted by hand it does restart, and the preview
  says that doesn't record it as done. A replacement restarts it as any other
  task (a new item comes with its own certificate), and "This also did" records
  it as done.
- **A copy keeps its links to itself.** Copying a branch, and building an item
  from its design, gives each task's copy the links to the copies of the tasks
  in the branch. Links to tasks outside it, and to packages (never copied), are
  left out. Changing a design's links later doesn't reach items already built.
- **Only a replacement from then on.** A packaged task set to restart follows
  replacements recorded with their own event, so a log written before replays to
  the same dates.
- **The preview** runs the same close on a throwaway copy of the workspace.

| Event | Payload | Projects |
|---|---|---|
| `restart.links_set` | id, links [{kind: task or package, id}], everything, on_problem, on_not_done, on | the task's `restarts_on_done` (none: null) |
| `schedule.restarted` | kind (task, package), id, from, reading?, step?, reason, cause, on, by, choice?, package_id?, packages?, after_number? | `restart` and `restarts` on the task or top package; a package's and its layers' anchors; the job's `restarted` |
| `task.credited` | id, work_order_id, on, reading?, by, cause, package_id?, choice? | the task done that day, a `credits` entry, `CREDITED` from the job; the job's `credited` |

## A counter's meter replaced

A `Reading` keeps what the meter showed. Once a counter's meter has been replaced
(`meter_swap.py`), the point carries `swaps` and a later meter's readings their
`meter` (1 for the second) and `offset`, what to add for the life of what it
measures; `_readings` gives life, so everything by use goes on. An old meter at
9,000 h and a new one reading 3 is 9,003 h (`offset` 9,000 less what the new meter
read when it was fitted). A feed's readings stay in the time series as sent.

| Event | Payload | Projects |
|---|---|---|
| `point.meter_replaced` | id, point_id, on, last_reading, first_reading, started_at, last_id?, first_id?, note, by | a `swaps` entry and the two readings |
| `point.meter_replacement_corrected` | id, point_id, last_reading, first_reading, started_at, corrected_on, reason, by | the entry, its readings and the offsets after it |
| `point.meter_replacement_undone` | id, point_id, on, reason, by | the entry gone, its readings struck out |
## Plans, drafts and versions

The maintenance plan of an asset or place is its tasks and packages: nothing
copies them (`plans.py`, `plan_drafts.py`, Dec 2026). Four nodes sit beside them:

- `Plan` {name, owner, reason, review_every, review_unit, next_review,
  last_review, version, issued_on, retired}, `PLAN_FOR` one position or location.
  It covers everything below, except a part with a plan of its own. A workspace
  with no `Plan` works the same.
- `PlanVersion` {version, on, by, note, draft, summary}, `VERSION_OF` its plan: a
  mark in the log, from `plan.issued` or a draft's issue. `summary` is the plan
  in short as it was then, so comparing two versions reads two nodes.
  Why it was changed and who approved it aren't in the event: they're read from its
  draft (`reason`) and the request it was issued on (`approval_id`), so a version
  made before they were shown has them too.
- `PlanWords` {plan_id, said}: an instruction, a list of steps or what a task needs,
  as some version had it. Its id is the plan's and the text's fingerprint, which the
  summaries hold, so a text is kept once however many versions it stays the same in.
  A version whose summary or words weren't kept (an earlier shape, or too large) is
  read by replaying the log up to its mark on a scratch store, for a log of up to
  25,000 events; past that the comparison says it can't.
- `PlanDraft` {number, title, reason, plan_id, changes, basis, jobs, status
  (`open`, `sent`, `issued`, `withdrawn`)}, `DRAFT_OF` its plan if it has one.
  `changes` is a list of the maintenance tool's own write actions; `basis` is the
  records they write to as they were when it was last saved or previewed, which
  is how a change made meanwhile is noticed.

**Issuing is one event.** `plan_draft.issued` holds the events the changes came to
(`events: [{type, payload}]`, each with the `draft_id`), as `op.applied` does for a
device's change. One event is appended whole or not at all, so a restart can't
leave half a draft written. Anything reading the log by event type must look
inside both: `core/helpers.py` `_flat_events`.

**Long work, short lock.** `GraphStore.exclusive()` holds one lock for the whole
process: every workspace's writes, and its reads too, since each request first brings
the graph up to date under it. Trying a draft's changes can take seconds, so
`long_work.py` does it with nothing locked: it notes the last event the graph holds,
works the change out, then takes the lock, and writes only if this workspace has had no
event since. Otherwise it's worked out again, three times at most, and then refused
(409). Use it for any change that takes long to work out.

**Open work orders.** A change issued from a draft also emits
`work_order.plan_changed` for each open job it touches: the lines added, changed
and taken off with the reason, or, for a job that had been started and was left,
only the note that the plan has changed (`plan_jobs.py`).

## The calendar and the hours ahead

`work_calendar.py` (Dec 2026) reads what's there and writes one thing.

- **Dates** are the plan year's (`plan_year.py`: a task's `days` are when it's next
  due, then the forecast's, each on the day it's held where the place has working
  days). Nothing here works one out again. A job is on `planned_for`, else `due`; it
  stands for the visit it was raised for, so that visit isn't shown beside it.
- **A year has today's date in it once.** The day a year on counts for a task with
  nothing due today, so work every 12 months is once a year whichever day you look.
  A forecast is of a window instead, so its 12 months end the day before.
- **The year is kept** between reads (`kept_year.py`): once per workspace and day in
  each process, then brought up to date from the events written since. `NEAR` lists the
  types that move only what's near the asset they're on, `NO_DATE` those that move
  nothing, and `AFRESH` those the whole year is worked out again for. **Every new event
  type goes in one of them**, or `test_maintenance_kept_year.py` fails. When in doubt it's
  `AFRESH`: slower, never wrong. Put it in one of the other two only when a test shows
  the kept year still equals a fresh one.
- **Moving** is `defer_visit` for a visit and `update_work_order(planned_for)` for a
  job. The calendar has no write of its own for either.
- `trade.hours_set {id, trade, hours, on}` puts a `TradeHours` node: the hours a week
  a trade has, for everyone in it together (`hours: null` clears it; its id is from the
  trade's name, case and spacing aside). A week with days off has that much less.
- A new way to narrow the calendar goes in `Wanted`, once, for the calendar and the
  hours ahead alike.

## LSA: task resources

The RCM says what is done and why; the logistic support analysis (LSA) says
how. Each task carries its LSA record: what doing it needs.

- **One event, the whole record.** `task.resources_set {id, resources}` sets
  the task node's `resources`: `labour` [{trade, people, hours}] (hours per
  person), `tools` [{name, qty?, note?, point_id?}], `spares` [{part_id?,
  name, qty}], `consumables` [{name, qty, unit, cost?}] (cost for that
  quantity), `access` {downtime_hours?, permits, isolation?,
  access_equipment?}, `method` (short text: the how, apart from the
  instructions) and `duration_hours` (elapsed). A key missing or null is none;
  `resources: null` clears the lot. `Maintenance.set_task_resources` merges by
  section (a section sent replaces that one) and emits the whole result, so a
  replay never needs the record before it. `task.added` keeps its shape.
- **Which sensor does the monitoring lives here.** A tool line's `point_id`
  names the measuring point or signal channel the instrument reads; the RCM
  decision stays about what and why.
- **Spares link the parts register** by `part_id` (the same `Part` ids as
  parts lists and stock); a line with no part is free text. Reads add the part
  number and unit cost.
- **Read on every task** as `resources`, with `labour_hours` (people × hours,
  summed), `people`, `materials_cost` (spares at their part's unit cost plus
  consumables' costs, where known) and `cost_estimate` (labour at a trade rate:
  blank, since the workspace keeps no trade rates; never invented).
- **Rollups.** `Maintenance.lsa_rollup(tasks)` adds a set up: labour hours by
  trade (a line with no trade takes its task's), tools once each (the most any
  task needs), spares and consumables summed, permits. A package's read and
  each row of `packages()` carry it as `rollup`; the Explorer's Maintenance › What it needs shows it
  for the tasks ticked, and a position's Summary gives annual labour (hours ×
  365.25 ÷ the interval in days; tasks raised by an event or by use are left
  out and counted).
- **Copies.** Copying a position copies its tasks' records, less the tools'
  `point_id` (the copy has no points yet).

### What a job needs: copied when it's raised

The person doing the work reads the work order, not the task. So a work order
keeps a copy of what its tasks need as they were when it was raised
(`backend/maintenance/job_needs.py`, Dec 2026).

- **One new event**, right after `work_order.opened` (from a task),
  `work_order.package_opened` or `work_order.package_lines_added` (only the
  lines added): `work_order.needs_copied {id, on, tasks}`. The events before it
  keep their shape. Each of `tasks` is `{task_id, name, why, permits?,
  isolation?, access_equipment?, downtime_hours?, labour?, tools?, spares?,
  consumables?, trade?, method?, duration_hours?}`; a key left out is none.
  `why` is `{source, reference, outcome, failure_modes: [{id, text, hidden,
  consequence, consequence_text}]}`. The projector keeps them on the work order
  as `needs`, a later entry for the same task replacing the one before.
- **Changing the task later doesn't change the copy.** While the job is open,
  a read adds `task_now {permits, isolation}` to an entry when the task's own
  have changed since, so nobody works to an old permit without knowing.
- **Read** as `work_order().needs`: `tasks` (one per task, in line order, with
  `copied` and `copied_on`), `together` (the lot added up, as
  `lsa_rollup`) and `copied` (true when every entry is a copy). `null` for a
  job raised from no task.
- **Older jobs** have no such event: the read gives the task as it is now,
  with `copied: false`, open and finished ones alike.

## Parts taken from stock on a job, and put back

`work_order.part_used` doesn't say which store its parts came from (the stock
goes down in a `stock.adjusted` of its own), so removing the line used to leave
the stock down. Two events since Dec 2026 (`backend/maintenance/part_returns.py`):

- `work_order.part_issued {id, work_order_id, part_id, location_id, quantity,
  on}`, right after the `part_used` whose id it carries: the store the parts
  came from (`issued_from` on the `PartUse`).
- `work_order.part_returned {id, work_order_id, part_id, location_id, delta,
  reason, on}`, in place of `work_order.entry_removed` for a line whose parts
  came from stock: the line comes off and the parts go back, in one event. Its
  projector does nothing for a line already removed, so two servers removing
  the same line put the parts back once.

Parts leave the store **on the day they were used**: a close's day, or the `on`
of `add_part_used` (and of a use at a position). That may be before today, for a
job closed late or a close somebody agreed to days after it was sent. If the
shelf has been counted on a day since, the parts had already gone, and what the
count found missing was them. `stock.used_before_count {part_id, location_id,
delta, reason, on, work_order_id}` takes the place of `stock.adjusted` then: its
move goes in on its day, the first count after it found that much less missing,
and the number there now stays what the count left. So the store ends as it would
have if the use had been recorded on its day, whoever had to agree and whenever
they did. A count on the same day doesn't say which came first: the parts come
off, as they do when it isn't counted.

A line from before `part_issued` still finds its store when the stock's own
moves, which name the work order, leave no doubt. Otherwise nothing is guessed:
the line comes off, stock stays as it is, and `parts[].stock.text` on the work
order says so. The same for a store or a part that has been retired.

## The repair job a finding still needs, raised once

A closed work order can hold a finding nobody fixed on it: an inspection that
found something failed or degraded, or a problem on a package visit's line. Its
read lists them as `follow_ups`, each with the repair job raised for it
(`backend/maintenance/follow_ups.py`, Dec 2026).

- **One new event**: `work_order.follow_up_raised {id, key, work_order_id,
  replaces, on}`. `id` is the closed work order, `key` the finding (a line's
  task, `line:<task id>`, or the position inspected), `work_order_id` the repair
  job and `replaces` the job the finding had before (cancelled since, or never
  opened), or null. It projects `follow_ups {key: {work_order_id, on}}` on the
  closed work order and `WorkOrder FOLLOWS_UP WorkOrder`, from the repair job.
- **It comes before the job's own `work_order.opened`, and claims the finding.**
  The projector takes it only while the finding still has the job `replaces`
  names. Every server applies the log in the same order, so when two people
  raise one finding at once the first event wins everywhere, and only its job is
  opened: the other gets that job back, and no number is used up.
- **A claim whose job never opened** (the server stopped between the two events)
  is passed over after a few seconds, by the next person to raise the finding.
- **A cancelled repair job** doesn't count: the finding is offered again.
- **Older repair jobs** have no such event, so nothing says which finding they
  were for: the finding is still offered.

## Who does the work: people, priorities and rates

The people on a job, who usually does a task or a package, how urgent each is, and
what an hour of somebody's costs (`backend/maintenance/assigned.py`,
`backend/maintenance/people.py`, Dec 2026). All of it is optional.

| Event | Payload | Projects |
|---|---|---|
| `work_order.assigned` | id, people (`[{uid, name, group?}]`, the lead first, at most ten; `[]` nobody), on | `people` on the work order, and `assignee`, the lead's name |
| `work_order.priority_set` | id, priority (`urgent`, `high`, `normal`, `low` or null), on | `priority` |
| `task.usual_set`, `package.usual_set` | id, people, priority, on | `usual_people` and `priority` on the task or package |
| `work_order.labour_by` | id, work_order_id, hours, who, uid, rate, rate_private, on, note | a `Labour` node, as `work_order.labour`, with `uid` and `rate_private` |

- **A person is a member's account id, or a typed name.** The id and the name as it
  was are both kept; the name shown is the one they have now. A typed name is never
  matched to a member. An id that isn't in the team any more reads `left: true`.
- **The lead can be a group**, one of those approval rules ask (`ApprovalGroup`):
  `group` is then `group_<its id>`, and `uid` is null. Who's in it is read when it's
  asked, so the job is in the My work of everyone in it now, until one of them takes
  or starts it (`work_order.assigned` again, with them as the lead). A group that's
  gone, or that nobody is in any more, reads `left: true`. The id is never written
  as it stands: it would tie every job the group has to one asset's history when an
  operator erases that ("Erasing part of a workspace").
- **`assignee` still works.** It's the lead's name, so what read one typed name
  before reads the same. A job with an `assignee` and no `people` (every one from
  before) has that typed name as its lead. Setting `assignee` on a job with people
  picked for it changes its lead, as `work_order.assigned`.
- **One event a record**, also when several jobs are ticked or a leaver's are handed
  over: an operator erasing one asset's history couldn't take an event that names
  another asset's job too ("Erasing part of a workspace").
- **A job raised takes what its task or package says then**: `work_order.assigned`
  and `work_order.priority_set` follow its opening, only where something is set. A
  package's job takes the package's own, never its tasks'. A later change reaches
  open jobs only when asked, and only those not started (`job_lines.py`).
- **Rates aren't in the log or the graph.** Both are read by everyone in the
  workspace, and by its exports and webhooks. A member's usual hourly rate is in
  `maintenance_rates`, by the day it starts, and what each line of their hours cost
  in `maintenance_line_rates`. The event says only `rate_private: true`, with `rate`
  null. `with_rates` fills them in for whoever runs the workspace; for anyone else,
  and where nobody is asking (an export's job, a webhook, the daily run), the line
  has no rate and `totals.private_rates` counts the lines left out. Reading a
  `Labour` node's rate anywhere else misses these lines: go through `with_rates`.
  The one thing matched on them whoever asks is an approval rule that starts at a
  cost (`approvals/facts.py`, `judged_cost`): it goes by the full cost, and that
  figure is compared and dropped. A request's `facts` keep the cost without them,
  and `cost_from`, the amounts its rules start at.

## Jobs copied and linked, and saved views

A job that has to do with another, what failed on one that has closed, and the Orders page's filters kept by name
(`backend/maintenance/job_links.py`, `job_copy.py`, `failure_said.py`, `order_views.py`, Dec 2026). What a printed job shows is a read only (`job_sheets.py`).

| Event | Payload | Projects |
|---|---|---|
| `work_order.linked` | id, how, other, on | `links` [`{how, other, on}`] on the job; `how` `repair_from`: `WorkOrder FOLLOWS_UP WorkOrder`, as a finding's repair job has |
| `work_order.unlinked` | id, how, other, on | takes it off |
| `work_order.copied` | id, from, instructions, checklist, needs, planned_parts, parts_store, on | what the copy says, and `copied_from` |
| `action.failure_said` | id, work_order_id, position_id, failure_mode_id, text, was {failure_mode_id, text, reason}, on, by, by_name; for a replacement fitment_id, reason; for a job closed with nothing recorded made {kind, on, on_fitment} | `Action FOUND FailureMode` moves to the one named (none: null); the fitment's `end_reason` and `failure_mode_id`; `made`: the action itself; and `failure_changes` on the job, one entry each time |
| `order_view.saved` | id, name, tab, filters, owner, on | an `OrderView` node: the whole view as it is now |
| `order_view.removed` | id, on | `removed` on it |

- **A link is an event for each of its two jobs**, and names the other as `job_<its id>`. The two can be on different
  assets, and an operator erasing one asset's history couldn't take an event, or pass by a node, that holds an id of the
  other's ("Erasing part of a workspace"). `how` on the other job is `waited_for_by` or `same_cause`.
- **Waiting is a warning.** An open job's `waits_for` lists the open ones it waits for; nothing refuses to start it.
- **A copy is for no task.** Its `work_order.opened` names none, so no `FOR` edge is made: closing it renews nothing and
  the plan doesn't take it for a visit. `work_order.copied` then puts on it what its original said, from the original as
  it was then: `needs` has a row for each task that said what it needs, with no `task_id` (`job_needs.py` reads those as
  the job's own), and `checklist` its lines unanswered. People and priority follow as their own events.
- **A view's `owner`** is a member's account id, and null for everyone's. Its filters are the words of the page's
  address, so opening one is going there.

## A job's record: who did it, and a close put right

Who did each thing on a job, its history, and a wrong close put right (`who_did.py`, `job_history.py`,
`close_events.py`, `close_corrections.py`, Dec 2026).

**Who did it.** From December 2026 the events in `who_did.SIGNED` say it themselves: `by` (the account) and `by_name`
(what it was called then) are put in the payload as it's written, and the projectors keep them beside what they already
kept. A job from before has none, and nothing on its node says so. When it's read, the log is asked for its events
(`events_about`, on both logs), which have always had the account, and the names go in what's answered, never in the
graph: the graph stays what the payloads say, so a rebuilt one equals the live one and no `PROJECTION_VERSION` changes.
Where an old tick may have moved to another line since (a line was taken off), nobody is named. A member is shown by the
name they have now, somebody who has left by the name in the log.

**A close put right** is the job opened again and closed again, in one step. A close writes many events, and none says
what was there before, so an undo written by hand for each would be a second set of rules to keep in step with the
first. Instead the log is replayed up to the close on a throwaway graph, and every record and link the close wrote is
noted as it was. Putting those back undoes it, and closing it again goes through `close_work_order`, the code of any
other close.

| Event | Payload | Projects |
|---|---|---|
| `work_order.reopened` | id, on, reason, by, by_name, correcting, was, back [[id, fields]], unlink [[type, from, to]], link [[type, from, to, props]], struck {actions, fitments, readings, parts, items}, stock, reread | `back`: each record as it was before the close. `struck`: an action becomes a `StruckAction` (nothing that counts work finds it), a fitment and a reading are `voided`, a part's line `removed`, an item it made that's used for nothing else retired. `stock`: parts back where they came from. `corrections` on the job gets an entry with the first version. `correcting`: it's closed again at once |
| `work_order.close_reworded` | id, notes, reason, on, by, by_name, was, legal? | only what nothing else rests on: `close_notes`, with `legal` what's said of work required by law (all of it, as it should have been), and an entry in `corrections` |

- **`close_id`** is on every event a close writes, so which are its own is certain. In a close from before, they're the
  events around its `work_order.closed` by the same account, each within two seconds of the next, that name the job or
  what it recorded. When one of them could be anybody's, nothing is guessed: it's refused.
- **What stands in the way** is a later event whose mark is still on something the close wrote: the item it fitted has
  come out again, a task was done again, a visit was restarted. It's refused, naming each with its job. Opening that job
  again takes its mark away. Stock and counters don't stand in the way: they're worked out again.
- **`corrects`** on `work_order.closed` says it's the corrected one, so the job still says who closed it first.
- **Jobs raised since** from the old answer: one nobody has started is cancelled when its date is no longer right, and
  raised again on the right day; one that has been worked on is left, and said.
- **Approvals.** All three events ask the rule on closing jobs, at what the job costs now or would, whichever is more.
- **What's said of work required by law** (below) is on the job, so opening it again takes it back, and closing it again
  puts it on as corrected.
- It's worked out with nothing locked (`long_work.when_settled`), over at most 100,000 events, and tried whole on a copy
  before the first event is written.
- Refused too: a job that came in with an import, a cancelled one, and one closed inside a bigger change (an issued
  draft's, a design change's).

## Work required by law: who inspected it, the result and the proof

(`legal_results.py`, `legal_work.py`, Dec 2026.) A task whose `source` is `statutory` has to be shown to have been done.

| Event | Payload | Projects |
|---|---|---|
| `work_order.legal_answered` | id, on, answers [{task_id, who?, result?, number?, expires?}] | `legal` on the job: {task id: {who, result, number, expires}}. Only what isn't there yet is filled in |

- **It's on the job, not the task.** A job opened again takes its answers along, and a task's own dates never depend on
  them, so nothing about a visit or a plan draft changes when a certificate is added months later.
- **Nothing needs it.** A close from a device or a script that doesn't know of it is recorded as before. What's missing
  is worked out when it's read, never stored.
- **A file on a job** is a `Document` with `OF` to the WorkOrder, by the events every document has (`document.added`,
  `document.removed`...). When it's on a job those carry the job's id too (`target_id`), so its history finds them.
- **Failed** moves the task's date like any work done. The list goes by the last result anybody gave, on a job that did
  the task or on the repair job raised from it (`FOLLOWS_UP`), where the same task may be answered for again without
  having been done again.
- **The list** reads each kind of record once (`performance/facts.py`), so 2,000 tasks cost no more reads than ten, and is
  kept until something is written.

## Work order numbers

A work order's number comes from the event log's counter
(`log.next_number(org, "WorkOrder", highest)`), as a failure report's does, so
two server processes sharing one log never give out the same one. The counter
starts from the highest number already there; no number given before changes.
Numbers may skip: one given to a change that is then refused isn't used again. A
device's change runs on a throwaway copy of the workspace, which takes its
numbers from the workspace's counter too.

### Raising thousands in one run

What a `Maintenance` works out is forgotten at every event, because any event may change
it. A run that raises 6,000 jobs writes 12,000 events, so a list over the whole workspace
made for each job costs more the bigger the workspace is: 2,000 assets with three packages
each didn't finish in 25 minutes.

`Maintenance._until_written(name, made_from, work_out)` keeps such a list from one event to
the next until a node or an edge it's made from is written. The store counts what it writes
by label and edge type (`marks.py`), and counts everything at once when the graph may have
changed in a way it didn't see: a rebuild, a rollback, another process's events. Kept this
way: which package each task is in, the positions in products' designs, the failure
reports' linked jobs and the hourly rates. The number counter is seeded from the graph once
a run. The same 2,000 assets now take 23 seconds.

`made_from` must name everything the list reads, and nobody may change the list they're
given. A list that a job's own event changes (one over every work order) gains nothing here.

## Stock counts and spares for the year

- **A dated count.** `stock.counted {part_id, location_id, counted, delta, on,
  by, reason, was}` records what was on the shelf on the day it was counted.
  The service works out `delta` (the count less what the system held that
  day, so anything received or issued after the count still stands) and the
  projector applies it like `stock.adjusted`, keeping the latest count on the
  stock node as `counted {on, quantity, by}`. A part read carries each store's
  `counted` and the part's `counted_on` (the oldest store's last count; none
  while a store holding it was never counted) and `counted_days_ago`.
  `Maintenance.count_stock_sheet` takes a whole sheet, all rows checked first.
- **Spares for the year** (`backend/maintenance/spares_year.py`, engine in
  `backend/services/spares_year.py`): one row per part a failure or a task
  uses in a scope (a position and what's inside it, a location, a class, a
  product's items or a planned fleet, the workspace). Demand is the failures
  (from each item's age; over a lead time counted exactly by
  `backend/services/renewal_counts.py`, over the year a renewal simulation
  unless the rate is constant) plus the planned jobs falling
  due (package visits, a shutdown's `older_than` deciding each job on the
  item's age then; other tasks on RePyability's due dates), and a
  fixed-interval task renews the item. Reads only; nothing is stored. The
  class forecast's spares and its headline failures come from the same runs.

## Stores: moves, shelves, parts on order, and what the work needs

- **A store** is any location parts are kept at: one with stock, a reorder
  point, a level or a shelf, one a place draws on, or one an order is coming to
  (`stock_places.StoreFinder`). It's worked out, never marked.
- **Moving stock** is one event, `stock.moved {id, part_id, from_id, to_id,
  quantity, on, out_reason, in_reason}`: two would leave parts nowhere if the
  second were lost. Both stores' moves carry `moved`, and the use over a year
  leaves them out. The projector does nothing when the first store no longer
  holds that many (two servers, one part), and the service then says so.
- **`stock.kept {part_id, location_id, changes: {shelf?, keep_up_to?}}`** sits
  on the stock node beside the reorder point.
- **Which store a job draws on:** `work_order.store_set` on the job, else the
  only store, else `(:Location)-[:DRAWS_ON]->(:Location)` (`location.store_set`)
  on the nearest place at or above the work, else none.
- **Parts on order:** `(:PartOrder)-[:ORDER_OF]->(:Part)` and
  `-[:COMES_TO]->(:Location)`; not `OF` and `AT`, which readers of a part's
  stock follow. `part_order.placed`, `.changed`, `.received`,
  `.receipt_undone`, `.cancelled`. Receiving is one event that adds to the
  stock and to the order. It carries `n`, which of the order's receipts it is,
  and the projector takes only the next one: two people booking the same
  delivery book it once. An order's status and whether it's late are worked
  out when it's read. A price paid stays on its receipt; the part's
  `unit_cost` changes only by a `part.updated` somebody asked for.
- **What's needed** (`backend/maintenance/part_needs.py`) is never stored, so
  nothing stays reserved by a job that was cancelled. Open jobs' parts come
  from the needs copied when they were raised, or the job's own
  `planned_parts` (`work_order.part_planned`), less what's recorded on them;
  coming visits' from the kept plan's year (`kept_year.py`, "The calendar"), so
  their dates are the plan's. Needs are met in date order from what's on hand
  and what's due by that date. With 2,000 assets and 5,400 tasks, 3,600 of them
  naming parts, "will I run out" in a month takes about 0.4 seconds after a
  change; reads hold no lock. With more tasks than the kept year adds up, the
  year is worked out a few hundred assets at a time instead, for those with parts.
- **What's short** for one piece of work is that same answer everywhere: a job's
  page, My work, a plan's visits, and `short_parts` on the calendar's entries for
  the next 30 days (`work_short`, kept until the graph changes).
- The spares for the year and a critical spare's `min_on_hand` keep their own
  meaning: neither counts what's needed or on order.

## A task's cost each time

One figure per task, kept with the task on its position, so the RCM reads it
rather than asking for it again (`backend/maintenance/task_costs.py`).

- **Typed:** `task.cost_set {id, cost}` sets the task node's `cost` (a number;
  `null` clears it). It stands in place of the LSA's figure.
- **From the LSA:** each labour line's people × hours at its trade's hourly rate
  (a line with no trade takes the task's), plus spares at their part's
  `unit_cost` and consumables' `cost`. `trade.rate_set {id, trade, rate}` puts
  a `TradeRate` node (id from the trade's name, case and spacing aside, so a
  trade has one rate; `rate: null` clears it). The hours a week a trade has are a
  record of their own (`trade.hours_set`, under The calendar). What can't be priced is listed
  (`missing_rates`, `missing_prices`, and `unpriced_labour`: the hours of each
  trade with no rate) and the figure is marked partial.
- **Reads:** every task view and task-table row has `cost` {amount, source
  (`typed` | `lsa` | null), typed, lsa}. A failure mode's tasks in the RCM
  reads carry `cost` {amount, source, complete}, with `unpriced_labour` and
  `missing_prices` where the amount leaves something out. A decision whose linked
  saved calculation (on-condition, failure-finding, optimal replacement) used
  another figure for its task than the task has now gets `cost_changed`; the
  decision keeps its saved figures until it's calculated again.

## Settings, and readings taken at a work order

Some things on a position aren't measured but **set**: a chlorinator's output %,
a pump timer's hours a day, a solar controller's setpoint. They change at a
work order (the seasonal change-over) and the history should say so.

- **A point kind, not a new node.** `MeasurementPoint.kind` takes `setting`
  beside `counter` and `condition` (`point.added` with `kind: "setting"`). An
  existing point changes kind through `point.updated` (`changes.kind`): a
  condition point and a setting swap; a counter no task by use goes by can
  become either; nothing becomes a counter (add one). A condition point a
  task's trigger watches stays one. Optional `range_min` / `range_max` (in
  `point.added`, or `point.updated` changes) refuse a value outside them when
  it's entered: a sanity check, never an alarm.
- **Its values are readings.** `reading.added` as before; a setting never
  checks alarm limits or raises a work order, and the app never marks it due.
  Reads give `changes` (newest first): each time the value changed, what it
  changed `from`, and the work order. A reading that repeats the value it held
  is kept but changes nothing.
- **Readings taken at a work order.** `reading.added` gains optional
  `work_order_id` and `task_id` (Nov 2026; older events carry neither and
  replay as before). The projector copies them onto the `Reading` and adds
  `(:Reading)-[:READ_DURING]->(:WorkOrder)`; a `reading.corrected` keeps them
  on the corrected reading. They come from `work_orders.close` and
  `work_orders.update` (`readings: [{point_id, value, unit?, on?, task_id?,
  note?}]`, all checked before any is written, an empty value skipped), the
  app's `POST /api/maintenance/work-orders/{id}/readings` (the page's Record)
  and `measurements.record` with `work_order_id`. The task defaults to the one
  whose LSA tool, trigger or counter names the point, else the work order's
  only task.
- **What a work order asks for.** `work_order().reading_points`: the
  hand-read points its tasks' LSA tools name (`resources.tools[].point_id`),
  the point a task's trigger watches, a task by use's counter, and every
  setting on what each task (or the work order) is on, each once with `why`
  and whether a value was taken at it. `readings_taken` lists what was;
  `readings_by_task` counts them per task ("Readings: 2 of 3 recorded").

## Life models on positions (the Models tab's Life models)

A position (a functional location, or a position of a product's design) can
carry the life models that describe it: a Weibull fitted to its own history,
its class's model, a Bayesian update of a baseline with its history, or any
saved model assigned by hand. Code: `backend/maintenance/position_models.py`.

- **A link, never a copy.** `position.model_linked {id, position_id,
  model_type, model_id, role, failure_mode_ids, name, note, source, on}` makes
  a `ModelLink` node and `(:Position)-[:HAS_MODEL]->(:ModelLink)`.
  `model_type` names the store the model lives in (`model`,
  `recurrent_model`, `degradation_model`, `alt_model`): the models stay in
  MongoDB, so a refit or rename there shows on every position that links it.
  `role` says how it came: `assigned`, `fitted`, `class`, `design` or
  `bayesian`; `name` is the model's name when linked (history and reads that
  can't open it); `source` what a fit used (scope, failures, suspensions,
  class) or the design position a built one came from.
  `position.model_unlinked {id, on}` marks it removed and drops the edge.
  `position.model_relinked {id, model_id, name, note}` points a link at
  another saved model of the same kind and sets its name and note (the
  ready-made product's links moved from the shared library's records to the
  workspace's own); everything else on the link stays.
  `position.model_rate_set {id, usage_rate, on}` gives a link on a life on
  two clocks its own usage rate (its second clock per unit of the first:
  starts per hour, landings per flight hour; null: back
  to the rate from the position's operating plan).
- **Predictions.** A parts-count prediction of a position (role `prediction`)
  is saved as a reliability prediction and an exponential model at its rate;
  the link names the model, and `source` the prediction, the environment and
  the counts. It's computed from the parts lists at the position and inside
  it (on a product design, plus the bill-of-materials parts they don't list; a
  part on both is counted once, from the parts lists). No new event:
  it's a `position.model_linked` like any other.
- **Covariate models** (accelerated life, proportional hazards) are linked as
  they are; the link carries no stress (that's set where the model is used).
- **RBDs** (role and `model_type` `rbd`): a saved diagram linked to a
  position, built from the positions inside (`source.built_from`, the child
  ids) or linked as it is. Blocks take each child's model in use; a child with
  none gets a placeholder (`placeholder: true`). No new event for the link.
- **The model in use.** `position.model_in_use_set {position_id, link_id}`
  sets `in_use` on that link and clears it on the position's others. With none
  set, the in-use row is the latest life model, else the RBD, else the
  prediction (`in_use_link`); unlinking the set one falls back to that.
- **For which failures.** `failure_mode_ids` are the position's own failure
  modes it describes; none means every failure there. A fit for some modes
  counts failures by the others as suspensions.
- **Built items.** `build_item` emits `position.model_linked` (role `design`)
  for each copied position, its failure modes matched by their words, as it
  copies the RCM; a later change to the design doesn't reach the item.
- **Reads.** `Maintenance.position(id).models`; `all_position_models()` for
  the tree; the REST read (`GET /api/maintenance/position-models`) adds each
  model's summary (kind, headline numbers with bounds, counts, a one-word
  quality), `stale` (failures recorded since a fit or update) and `used_by`
  (RCM decisions linking the model as evidence, the reader's RBD blocks on it).
- **The RCM.** A failure mode's evidence picker offers the position's models
  first (those for that mode at the top, and picks one for that mode when
  nothing's linked yet); the interval calculators start from them when the
  decision has no evidence.
- **A Bayesian update** (`backend/services/bayes_life.py`, SurPyval's
  `fit_bayes`) is saved as an ordinary non-repairable model with
  `method: "bayesian_update"`, its parameters the posterior medians with 90%
  credible intervals and its recipe (the data and the prior) in its spec; the
  calculators and RBDs rebuild it from the recipe (about a third of a second)
  rather than storing the posterior grid.

## Making Neo4j the primary store later

Worth it when Neo4j is close to Cloud Run (AuraDB Professional in
australia-southeast1, or a VM there): then start-up no longer replays the log,
and every instance shares one graph.

1. Create the instance; put its settings in Secret Manager and the service's
   environment as above.
2. `MAINTENANCE_GRAPH=neo4j` (and drop `MAINTENANCE_GRAPH_MIRROR`). The graph
   lives in namespace `graph-v<PROJECTION_VERSION>` (prefixed by
   `MAINTENANCE_GRAPH_NAMESPACE`), built from the log by the first instance to
   start. A new projection version builds a new namespace beside the old one,
   which instances still on the old version keep using; remove old ones with
   `neo4j_store.delete_namespace`.
3. Each event is one statement: its writes and `applied` advanced together,
   only if `applied` was still the event before. Two instances never apply one
   event twice or pass one over (tested).
4. Check with `verify --target graph` before switching traffic.

Rolling back is the config: unset `MAINTENANCE_GRAPH`, and instances replay the
log into SQLite as before. The log stays in Mongo throughout; Neo4j is only
ever a projection of it.
