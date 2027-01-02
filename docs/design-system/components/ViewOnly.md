# View only: MaintenanceDoor, ViewOnlyNote and useViewOnly

What a Maintenance page shows someone who may read it and not change it (a team's member without Pro, a team whose owner's Pro has ended, a person whose own Pro has ended), and someone who doesn't have it (a Free account). One rule: nothing is offered that the server would refuse, and the reason is said once, on the page.

## Which one

- **A page of the rest of Maintenance** (work orders, packages, parts, products, requests): wrap its route in `MaintenanceDoor` (`AppShell.jsx`). Someone Pro would open it to gets the page's title, what Pro adds and the way to their assets; everyone else gets the page.
- **Any page with something to change:** `ViewOnlyNote` straight under its heading, and `useViewOnly()` for its buttons.
- **The asset tree and its failure reports** (positions, items, locations, failure modes): `useViewOnly({ tree: true })`. They still change after a person's own Pro ends, within the Free limits; everything else is `useViewOnly()`.
- **Keeping or deleting what a request says**: `useViewOnly({ keepReports: true })`. The two choices that decide the day its content goes, so they too stay after a person's own Pro ends.
- **Reporting a problem** is open to everybody who can read the page: [`ReportProblem`](ReportProblem.md) asks `access.report`, never `useViewOnly()`.
- **Assets**, which everyone has: `MaintenanceNote` under the heading. One notice at a time: why it's view only, else the Free plan's limit when it's reached (`limit`), else what Pro adds.

## useViewOnly

Returns the reason as text ("View only: your Pro plan has ended."), or `null` where changes may be made. The server decides (`GET /api/maintenance/access`); this only reads its answer.

- **Buttons in the page:** grey them (`disabled={!!viewOnly}`), so the page looks the same to everyone and says what it does. The note under the heading is their reason: don't repeat it beside each one, and never put it in a `title` (see [`Reason.md`](Reason.md)).
- **Menu items, row actions and forms:** leave them out. A menu of greyed items, or a form nobody can send, is only noise. A row that opened its edit form on a click no longer does.
- **A long form that's also where the figures are read** (a task's labour and tools): `ViewOnlyFields` round the fields greys them as a group and keeps its links. Keep folds and tabs outside it, because it would stop those too.
- Reading is never greyed: opening a photo, a document, a chart, an export, a forecast.

## ViewOnlyNote

A `ProPrompt` where the reader's own Pro would change it; an info `Callout` for a member of a team whose owner's Pro has ended, since only the owner can. Shows nothing to someone who may change the page. Put a sentence inside it only for what can still be done on this page ("You can still keep or delete a request."). `report`, on a page with Report a problem, says that one.

Source: `frontend/src/components/MaintenanceDoor.jsx`, `MaintenanceDoor.css`; the words in `frontend/src/maintenanceAccess.js`.
