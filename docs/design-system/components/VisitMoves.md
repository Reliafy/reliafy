# VisitMoves

Deferring and skipping a visit, wherever one shows: a job's page, a package's next visit, a task. One pair of buttons and one dialog, so the same act looks and reads the same everywhere. A visit is the next time a task on its own, or a work package, is due, its job raised or not.

Three pieces share this page: `VisitMoves` (defer and skip, notice), `ServiceReturnDialog` (back in service) and `WorkingDays` (working days and holidays).

## VisitActions

`<VisitActions targetId={wo.id} stamp={wo.due} title="When it's due" onChanged={refresh} />`

It reads the visit itself and draws nothing where there's none to move (a corrective job, a task done on its package's visits), so a page adds one line and no condition.

- `targetId`: the task, the package or the open job.
- `stamp`: anything that changes when the visit may have (the job's status and due date): it's read again.
- `settings`: also how early its job is raised and what it does on a non-working day, in one line with **Change…**.
- `title`: drawn as a page's section with this heading; without it, a stack for a panel or a section that's there already.
- `onChanged(text)`: after a change, read the page again; `text` says what was done.

What it shows, in order: what moved the visit in one sentence, with the original date, how many times, why, who and when; then **Defer…**, **Skip…** and, once moved, **Undo** (`Button` secondary, secondary, ghost, all `sm`). On a closed job only the sentence stays, with whether it was done inside its original window.

- Off a non-working day, the sentence gives both days with their weekday. Where the law is why it went to the working day before instead of after, it says so: "Due Sat 2 Jan 2027, which isn't a working day. It's required by law, a regulation or a standard, so it's on Thu 31 Dec 2026."
- One done with a bigger package's visit says whose: "Due 25 Oct 2027, done with Annual overhaul on 2 Nov 2027." One linked to another that stays on its own date says why ("Shutdown has no visit before it's due"). The words are in `visitsMeet.js`, shared with "When visits meet" and the strategy view.
- The original date is never replaced: the new date shows with "moved from 23 Jan 2027" (`movedFrom`) under it in a table.
- Why one is greyed is a `Reason` beside the buttons (a job that has been started). Someone who may only read the page gets the buttons greyed and Change… left out; why is said once, under the page's heading (`ViewOnlyNote`, see [`ViewOnly.md`](ViewOnly.md)).
- From a row's ⋯ menu, "Defer…" and "Skip…" open the same dialog through `MoveVisitDialog`, which reads the visit first and says why when there's none to move. `to` fills in the new date: the day a visit was dropped on, on the calendar (see [`Calendar.md`](Calendar.md)).
- **Edit work order** shows a planned visit's date as text with **Defer…** (`Button` secondary, `sm`) beside it, never a date box: a later date is a deferral. The dialog opens over the form, which stays open with what was typed. Other work keeps its date box.

## The dialog

A `FormModal`, titled with the act and the task or package ("Defer Check the seal").

1. When it's due (Defer), or what a skip does: not held, counts as missed, when the next one is, the job that's cancelled. A package's visits that have passed since stay due; a `Checkbox` ("Skip the 2 since as well") takes them too, and the sentence changes with it.
2. Every deferral so far, oldest first.
3. For a task a law, a regulation or a standard requires: a warning `Callout` naming it and its reference, and a `Checkbox` to tick before the button works.
4. The new date (or, by use, a date or a reading), limited to after its date now and before the next one.
5. Why. Always needed.
6. What a deferral does to the record.

The button says **Defer it** or **Skip it**. What's missing is the footer's note.

**Cancel work order** on a planned visit's job asks what becomes of the visit with `ChoiceChips`: **Keep it due** (chosen) says "It's still due: a new work order is raised on the next run." (`stillDueText`), and **Skip this visit** shows `SkipFields`, the Skip dialog's own fields, with its reason required; the button then says **Cancel and skip**. One that has been started, or work that isn't a visit, has no choice to make.

The dialog behind **Change…** (notice, and what it does on a non-working day) has an info `Callout` when a law, a regulation or a standard requires the task, or one in the package: which, and that it never moves later.

## ServiceReturnDialog

`<ServiceReturnDialog id={position.id} name={position.name} onClose={…} onDone={(text) => …} />`

One `ChoiceTile` for all the tasks, **Keep the dates** first and chosen: keep, carry on, start again, each saying what it would do here. Under it the tasks, what came due while it was out first, each with its own `Select` naming the date each choice gives. A task that has no choice (a law requires it, it goes by use, it's done on a package's visits) says so instead of showing one.

## WorkingDays

The working days and holidays in force in one sentence, with **Change…** (or **Set its own…** at a place that takes the workspace's). `WorkingDaysCard` is the card on Settings and a team's page. A visit on another day stays, or moves to the working day before or after.

## Words

- "Defer" and "skip", never "postpone", "suppress" or "cancel the visit". "Window" for the days it's on time within.
- "The one due 23 Jan 2027", not "the occurrence".

Source: `frontend/src/components/VisitMoves.jsx`, `ServiceReturnDialog.jsx` and `WorkingDays.jsx`; the words and checks are in `frontend/src/visitMoves.js`, `serviceReturn.js` and `workingDays.js`, each tested beside it.
