# Feeds for Reliafy Maintenance

Two things can arrive on their own: a measurement point's **readings**, and
another system's **history** (items fitted, removed and failed: [below](#history-from-another-system)).

## Readings

A measurement point either **counts use** (run hours, cycles, km) or shows
**condition** (vibration, temperature, wear). Its readings are entered by hand,
or **fed automatically**: a sensor, a PLC, a historian or Home Assistant posts
them to Reliafy under the point's **tag**.

- Manual readings are records in the maintenance event log.
- Fed readings go to the time-series store; only what they cause (an alarm
  crossed, a work order raised) goes into the log.
- To be told about an alarm in another system, set up a webhook: [api.md](api.md#webhooks-being-told-when-maintenance-work-changes).
- A counter's feed drives tasks by use: the due date is projected from its
  recent rate. A condition feed past an alarm limit opens an inspection, one at a
  time per point.

### Set up a fed point

1. In Reliafy Maintenance, open the position, **Add a measurement**, choose
   *A feed* and give the tag your feed will send (e.g. `sensor.pool_pump_hours`).
2. In **Settings → API access**, create a token with the **ingest** scope.

### The endpoint

```
POST /api/ingest/maintenance/readings
Authorization: Bearer rlf_…
Content-Type: application/json

{"readings": [{"tag": "sensor.pool_pump_hours", "value": 1234.5, "time": "2026-10-13T10:00:00+10:00"}]}
```

`time` is optional (now), ISO 8601 or seconds since 1970. CSV works too
(`Content-Type: text/csv`, columns `tag,value,time`). Up to 10,000 readings a
request; 120 requests a minute. The response says how many were stored, any
tags no point uses, and any inspections raised.

### Home Assistant

`configuration.yaml`:

```yaml
rest_command:
  reliafy_reading:
    url: "https://reliafy.com/api/ingest/maintenance/readings"
    method: POST
    headers:
      Authorization: !secret reliafy_token   # "Bearer rlf_…"
      Content-Type: application/json
    payload: '{"readings": [{"tag": "{{ tag }}", "value": {{ value }}}]}'
```

An automation sending the pool pump's run hours every hour (a `history_stats`
or utility-meter sensor gives the hours):

```yaml
automation:
  - alias: "Reliafy: pool pump hours"
    trigger:
      - platform: time_pattern
        minutes: 0
    action:
      - service: rest_command.reliafy_reading
        data:
          tag: sensor.pool_pump_hours
          value: "{{ states('sensor.pool_pump_hours') }}"
```

A temperature on change works the same way, with a `state` trigger.

## History from another system

For a site that keeps its own maintenance system: a script or an integration
posts what changed (an item fitted, removed, failed), as often as it likes.
Bring what's there already in once with the sheet import
([api.md](api.md#maintenance-records-from-another-system)); this is for what
comes after it, with the same rows.

```
POST /api/ingest/maintenance/history
Authorization: Bearer rlf_…
Content-Type: application/json

{"rows": [
  {"position": "Plant 1 > Unit 2 > Feed pump", "external_id": "10004711",
   "item": "KSB Etanorm 80", "serial": "E-1001", "fitted": "2018-04-03",
   "removed": "2026-11-09", "failed": true, "failure_mode": "Bearing seized"},
  {"position": "Plant 1 > Unit 2 > Feed pump", "external_id": "10006033",
   "item": "KSB Etanorm 80", "serial": "E-1002", "fitted": "2026-11-10"}
]}
```

The token needs the **ingest** scope. The API is a Pro feature.

- **Every row needs an ID**: the item's `external_id` (or, for a position with
  nothing fitted, its `position_id`). A row without one is refused, because the
  ID is how a row sent twice is known to be one.
- **Send it again, nothing changes.** A row already taken in is counted in
  `already_there`. Overlapping batches are fine, and so is sending the last
  month every night.
- **An item that has come out since**: send its row again, now with `removed`
  (and `failed`, `failure_mode`). It is taken out that day (`removals`). Send it
  with its replacement's row or before it: if the new item arrives first, the
  old one is read as coming out unfailed that day, and `notes` says so. Nothing
  else already here is changed by a row.
- **All or nothing.** Every row is checked first. If one is wrong the answer is
  a 422 and nothing is written: `detail` says what, `problems` lists it
  (`[{rows, column, text}]`, the first row being 1) and `refused` counts the
  rows with something wrong.
- **Dates** are days in the workspace's time zone. A time with an offset
  (`2026-11-09T20:30:00Z`) is the day it was there.
- **`dry_run`**: `true` checks every row and says what would be made.
- **CSV** works too (`Content-Type: text/csv`), with `?dry_run=true` and
  `?profile=…` in the address. `profile` is a mapping saved in the app, for an
  export with its own headings and codes; in JSON it is a field beside `rows`.

At most 5,000 rows and 120 requests a minute. The answer:

```json
{"new": 2, "already_there": 0, "refused": 0, "dry_run": false,
 "positions_created": 3, "items_created": 2, "fitments": 2, "removals": 0, "failures": 1,
 "summary": "2 new rows, 0 already here. Added 3 positions, 2 items, 2 fitments and 1 failure.",
 "notes": []}
```

From Python, `reliafy.push_history(rows)` (or `file="history.csv"`,
`profile="Plant system"`); from a shell, nightly:

```bash
reliafy ingest history changes.csv --profile "Plant system"
```
