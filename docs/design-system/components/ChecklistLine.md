# ChecklistLine

A line of a checklist that can ask for more than a tick: what it asks for, set on the task (`ChecklistField`), and its answer on the job (`ChecklistLine`). The same on a job from one task and on each line of a package's visit.

## ChecklistField

`<ChecklistField value={form} onChange={setForm} points={{ task_id }} />`

A `Field` with a `TextArea`, one step per line, as it's always been. Under it a `Fold`, **Ask for more than a tick**, with a `Select` for each line: **A tick**, **Pass or fail**, **A number** (its unit, lowest and highest, and **Also a reading of**, the asset's own measurements), or **One of a few choices** (a `TextArea`, one per line). Folded, it says how many lines ask for more.

- `value`, `onChange`: `checklistForm(task)`. Correcting a line's words keeps what it asks for (`retyped`).
- `points`: the task, or what a new one is on, for the measurements a number can be a reading of. With none near, the field isn't there.
- `folded={false}`: inside a `Fold` already (the Explorer's task panel), so the lines are just listed: never a fold in a fold.
- What's missing goes in the form's own note beside its button (`formProblem`), and under the line.

## ChecklistLine

`<ChecklistLine wo={wo} index={i} open={open} onChanged={setWo} />`

A tick is a `Checkbox`. Any other line is its words with its limits beside them ("should be at most 4.5 mm/s") and its control at the end: `ChoiceChips` for pass or fail and for up to four choices, else a `Select`; a `QuantityInput` for a number. Each is saved as it's chosen, a number on Enter or on leaving the box, and choosing a chip again takes the answer back.

- An answer that failed or is outside its limits says so in words under it, in `danger-text`. Then a box for what was wrong, never required, and **Raise a repair job** (`Button` secondary, `sm`). Nothing is raised until it's pressed; once raised, the button is the job's number.
- Who ticked or answered it, and the day, is under it in muted `sm` text (`LineBy`, [JobRecord](JobRecord.md)). Nothing when the record doesn't say.
- On a closed job, or for someone who may only read it, the answer is text.
- A line with no answer never stops the job closing. The close form names the ones still blank.

## Words

- "Raise a repair job", never "follow-up", "defect" or "non-conformance". "Should be", for limits, never "tolerance".

Source: `frontend/src/components/ChecklistField.jsx` and `ChecklistLine.jsx`; the words and checks are in `frontend/src/checklistAnswers.js`, tested beside it.
