# ReportProblem

**Report a problem**: the button, and the form it opens. Anyone who can open the workspace may use it, somebody who can only view it included. What's sent waits in Requests.

```jsx
<ReportProblem on={position} />            {/* an asset's, an item's or a place's page */}
<ReportProblem onSent={() => refresh()} />  {/* My work, Requests: the form asks what it's on */}
```

## Where it goes

- In a page's header actions, secondary; primary only on Requests, where it's the page's own action.
- In the form that closes a job, a quiet link after "Found something on another asset?": a job records on its own asset and what's inside it, and the report opens over the form, so nothing typed is lost.
- On an asset's, item's or place's page: `desktop`, beside the other actions. On a phone `PhoneAsset` has it instead, the page's width, first thing under the header. It's the primary there for somebody who can change nothing else.
- Never on a product's design: nothing is fitted there to have a problem.
- It greys only when the server says so (`access.report`), never by `useViewOnly()`. A page that has it passes `report` to [`ViewOnlyNote`](ViewOnly.md), which says so.

Another way to record what went wrong has other words: a **failure report** is the investigation, filed in the Explorer by whoever looks into it.

## The form

A [`FormModal`](FormModal.md). In order: what it's on (said, or a `Select` that can be left at "Not sure, or none of these"), **What's wrong?**, what's open on the same asset already, how urgent, photos.

- Only "What's wrong?" is needed. How urgent is [`ChoiceChips`](ChoiceChips.md) at Normal, so it's an answer from the start. Don't add a field: somebody standing at a pump sends it or doesn't.
- "Already open on Pump 1" is an info `Callout` under the words: the jobs on it and inside it, and the reports nobody has answered on it, inside it, on what it's part of and on the place it's in, each saying what it's on when that isn't the asset itself (`waitingText`). It never stops anybody sending, and shows nothing when there's nothing.
- In a team, choosing Urgent says under the choice that nobody is messaged, so to tell somebody directly as well.
- The photo button is a button, not a drop area: a phone offers its camera from it. Each photo is a square with an × on it. A photo the browser can't draw shows its file name.
- The request goes first, then each photo. One that fails keeps the form open with the rest marked as sent, and **Send the rest** goes on from there. The words and the priority are fixed by then.
- A `Toast` says it went, with its number. In a team it also says that nobody is messaged and that **My work** shows what becomes of it, with that as its button; an urgent one's stays until it's dismissed. If somebody ever is messaged, `sentText`, `TELL_SOMEBODY` and the guide change together.

## PhoneAsset

The top of an asset's page at phone width, for somebody standing at it (a scanned label opens the page): Report a problem, then **Reported, not answered yet** (the same reports as the form lists, each opening its request), then **Work here**, the open jobs and what's due with no job yet, each a `maint-card-row` with one button. Start (mine, or nobody's), Take it (my group's), or nothing (somebody else's: it opens). Starting work that has no job raises it, or its package's visit, and opens it under way. It draws nothing at desktop width, where the page has all of this already.

Source: `frontend/src/components/ReportProblem.jsx`, `ReportProblem.css`, `PhoneAsset.jsx`; the words in `frontend/src/maintenanceRequests.js`.
