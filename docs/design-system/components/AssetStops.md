# AssetStops

When an asset was stopped, wherever that's recorded or read: a job's page, a failure report, and **Downtime** on the Explorer's History tab. One list and one dialog, since a stop is one record wherever it shows.

- `StopsSection`: a page's section, **Asset stopped**, with **Add a stop** (`Button` secondary). It draws nothing where nothing could have stopped.
- `StopList`: the list alone, for a card that has its own heading. Each stop is when it was in bold ("2 Nov 2026 13:20 to 18:00"), then what stopped (only when it isn't what the page is about), how long and whether it was planned, its note, and where it was recorded when that's another page, as a link. Its actions are one ⋯ (`RowMore`: Edit…, Remove…, which asks first). One still going has **It ran again…** beside it.
- `StopDialog`: a `FormModal`. **What stopped** (only when there's a choice: what the job is on, or what that's inside), **How long** as `ChoiceChips` (From and to, or Just the hours), **Was it planned?**, and a note. A new one starts from the job's kind: not planned on a breakdown.

`of` is what a new one is recorded on (`{work_order_id}`, `{report_id}`, or `{}` for the asset itself), `starts` the server's `stop_starts`.

Times are on the workspace's clock; the dialog names its time zone when the device's reads differently. Hours have at most one decimal place.

`DowntimePanel` adds them up between two days: `ResultSummary` tiles **Not planned**, **Planned** and **Total**, the list, then what's inside the asset as a table. Time out of service is said under the tiles.

## Words

- "Stopped" and "ran again", never "outage", "incident" or "event". "Downtime" only for the hours added up. "Not planned", never "unplanned" on its own as a verdict.

Source: `frontend/src/components/AssetStops.jsx` and `DowntimePanel.jsx`; the words and checks are in `frontend/src/assetStops.js`, tested beside it.
