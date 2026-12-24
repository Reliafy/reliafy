# TaskExtras

A task's optional extras, **Cost**, **Labour**, **Parts** and **Tools and method** (tools, consumables, access, method and instructions), each a `Fold` with one line saying what's set ("$40 each time", "1.5 h mechanic", "Spindle kit × 1"). One component for both tabs (Derryn, 23 Nov 2026): the Maintenance tab's task panel has them among its fields (with a corrective response's "Cost of the failure itself", and **Checklist**, its lines and what each asks for: [`ChecklistLine.md`](ChecklistLine.md)); the RCM tab's task panel has them under **Cost and needs** (`RcmTaskNeeds.jsx`), filled in there with the same fields (`TaskNeeds.jsx`), so writing up a job doesn't take a trip to the other tab. The file is `frontend/src/components/TaskExtras.jsx`; the words come from `taskExtras.js`, the same as the tree's rows under a task.

## Props

- `items` — `[{key, title, summary, body, id?, ref?}]` in order; a `null` is skipped.
- `open` (`{key: true}`) and `onToggle(key, open)` — which are open (a tree row's `?msec=` opens one).
- `className`.

## Rules

- The summary says what's set, in the words of `taskExtras.js`; nothing set, the title alone. A cost worked out (nothing typed) says so, and what it leaves out: "$45 each time, from its labour and parts", "$180 each time, without 1.5 h Fitter (no rate)" (`taskCosts.js` `workedCostLine`).
- Folds sit `space-1` apart; don't add help paragraphs between them.
- On the RCM tab nothing in the panel waits for a Save, nor do they: a box is kept as you leave it (or press Enter), a pick or a line taken out at once, with "✓ Saved" by **Cost and needs**. A line not finished says what it wants ("Give the hours for Fitter to save it."), and leaving with one (another row, another tab, the panel's close) asks first. One the server refuses stays as typed, with why and **Try again**. "Open in Maintenance ›" goes to the whole task.
- Labour and Parts opened with nothing set start on a blank line. A blank line is never saved and isn't a change.
- A spare typed by name has no price: "No price · Give it one…" makes it a part (the New part form, its number and name filled in), and the line takes that part. A priced one says "$180 each".
- To someone who can't edit, the same fields, disabled, and no Save.
