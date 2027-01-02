# TaskChange

The one question asked when a task's timing changes, or a task stops: what else it touches, and what to do about it. The file is `frontend/src/components/TaskChange.jsx`, its words and choices `taskImpact.js`; the server works out the answer on a copy (`POST /api/maintenance/plan/impact`).

## Use it

```jsx
const change = useTaskChange();
await change({ change: { task_id, interval, unit }, run: () => updateMaintenanceTask(task_id, body) });
```

- `change` — what changes, as `planImpact` takes it (`timingChange` makes one from an edit's body), or a list. `null` when the timing stays: it's saved without asking.
- `run` — makes the real change. What it returns is what `change()` resolves to.
- `ask` — a confirm's options (title, body, button), for a change that asks first anyway, such as retiring a task. There's one question, never two in a row. `withFigures` is a shorter body for beside the figures, when the body's own words say the same as they do.

Every place that changes a task's timing uses it: the task's own page, the RCM tab, Optimise, a proposed interval, a failure report's change to the plan.

## Rules

- Nothing to put right, nothing asked: it shows only when the task's package no longer suits it, or an open work order is left with a line for it.
- Now and After side by side in one `table table-compact`; the package's fixes are `Radio`s, each work order's line a `Checkbox`. Visited more often than it's wanted, every Nth visit is picked to start with, never moving it or taking it out. Visited less often, the first fix that gives the interval asked for is, even out of its package; "Leave it as it is" says it's less often than was asked. It opens on the figures with that fix, so nothing on show changes until the person picks something.
- The figures are those of what will be saved: they're worked out again with each fix and each work order picked.
- A work order that has started keeps the line and says why. There's no box to tick.
- Taking the line off a visit the plan still has the task on skips that visit for it, and says which. Where a law requires the task, a `Callout` says so and the button waits for "I've checked that it may be skipped", as skipping a visit does.
- The change and what goes with it are one save. Held by a team's rule, all of it goes for approval together: `change()` rejects with `SentForApproval`, and a part that's refused stops the rest. Where only skipping a visit needs approval, the change is saved and the skip waits.
- Closing it saves nothing and rejects with `Cancelled`, which `saveErrorText` and `useSendOnce` leave unsaid.
- The question is a help, not a gate: if the answer can't be read, the change is saved as it always was.
