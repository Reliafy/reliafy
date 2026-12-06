# Field

A form field: the label **above** its control (always: settings panels too; there is no label-left field layout), an "optional" marker beside it, a slot at the label's right end (a character counter, or "✓ Saved" for 2 s after a save), the control, then ONE line under it: an error (red, with a round "!" and `role="alert"`) or else the help. Never both.

## Props

- `label` — the words over the control (its accessible name); `labelHidden` keeps it for screen readers only.
- `optional` — "optional" beside the label, quieter (`text-tertiary`), not in brackets.
- `help` — one line of help (`help`: 12/16 in `text-secondary`).
- `error` — the reason a value isn't kept; the control is marked invalid.
- `count` — a node at the label's end (e.g. `<CharCount>`).
- `saved` — a number that changes on each save: "✓ Saved" shows for 2 s.
- `as` — "div" (default) or "fieldset" for a group (comparator + value + unit, a list of checkboxes); the group is named by its label.
- `size` — "md" (default) or `"compact"` for a dense panel (an RBD block dialog, a side panel, a settings rail). The label stays above; the control is `control-sm` (28px) in 13/20 text, the label and "optional" drop to 12/16 and the gap under the label to `space-0-5`. `TextInput`, `TextArea`, `Select` (both) and `QuantityInput` inside take the size from the field (or their own `size="compact"`). On a phone the touch rule still makes every control `control-lg`.
- `title` — a tooltip on the whole field (label and control), for the longer "why" behind a short label.

Wiring: the label's `for` is the control's id (`useId`, or `id`); the help or error line has `<id>-help` and the control's `aria-describedby` points at it; an error marks the control `aria-invalid` and renders an `InlineError` (`role="alert"`).

Read-only facts in a detail panel ("Mean life 10,800 h") are not fields: they're `Panel.Facts` rows, label left.

The control is the child: `TextInput`, `TextArea` (starts at one line and grows) and `Select` render `.ctl` — `bg-surface`, a 1px `border-control` (3:1, so the box is visible), `control-md` tall, `fs-14` (16px on a phone so iOS doesn't zoom), the `focus-ring` ring, `danger` border, `danger-bg` fill and `danger-text` message on an error.

A date or a time is `TextInput type="date"` / `type="time"`, which render the shared `DateTimeInput` fields ("22 Nov 2026", "16:00"), never the browser's own.

`Checkbox` and `Radio` have their own guideline, [`Checkbox.md`](Checkbox.md); in short: `Checkbox` (same file as `TextInput`) is a checkbox with its label beside it (`.check`): the whole label is the target, a 16px (`icon-md`) box in `accent`, the label in `body` text, and the row 40px tall on a phone. Use it for a yes/no in a form that waits for Save ("Counted in running hours"); a setting that applies at once is a `Switch`. `title` and `style` go on the whole row (the label), the rest on the native input, so `input[type=checkbox]` selectors and `getByRole("checkbox")` keep working. Several of them (which failure modes a task prevents) go in one `<Field as="fieldset">`, whose label names the group.

Without a `label`, `Checkbox` is the box alone (`.check-bare`): a row-select box in a table, or a box under a column heading that names it. Pass `aria-label` (it names the row: "Use pump 3"). It adds no row padding, and on a phone an invisible 40px (`control-lg`) target surrounds it, so the row keeps its height.

`Radio` (same file) is one choice of several, on the same `.check` row: a native radio, so its `name` groups it and ← → move within the group. Use it where an option carries long text, a hint under it, or a control of its own ("Only these levels: …"). Short options are `ChoiceChips` (a saved value) or a `SegmentedControl` (a view). A group of them goes in one `<Field as="fieldset">` (or a `role="radiogroup"` with an `aria-label`).

A long `Select` takes `searchable`: a "Find…" box at the top of the list. Every word typed must appear in an option's name or hint; within each group the closest names come first (exact, then starts with, then holds the phrase), the closest match is highlighted, and Enter takes it (`selectSearch.js`).

## Retired, and what's left

Every form field is `Field` with a shared control; a dense form uses `size="compact"`, never its own class. A number with a unit is `QuantityInput`; a percentage is `PercentField` (a `Field` round `QuantityInput unit="%"`, with percent.js's checks and its "Did you mean 99%?" line). Never add a new `*-field` class.

- **Retired (stage 1, December 2026):** the families `param-field`, `dist-field` (and `dist-label`), `sg-field`, `rbd-cost-field`, `calc-row-label`, `ft-field`, `lsa-field`, `rsw-field`, `ds-field`, `fcd-field`; the hand-made unit spans `cov-unit`, `xcn-unit`, `rbd-plan-with-suffix`; `PercentField`'s own suffix (`pct-input`, `pct-suffix`). `frontend/src/components/fieldGuard.test.js` fails on any of them in a component or a stylesheet.
- **Left for stage 2:** `login-field` (used app-wide, not just at sign-in) and raw `<input>` / `<textarea>` outside `components/ui/` (checkbox, radio, file, hidden, range and colour inputs aren't counted). `fieldGuard.baseline.json` counts them per file and may only shrink. See `../consolidation.md` (role 1).

The maintenance forms import `Field` from `MaintenanceParts.jsx`: it is this `Field` underneath, plus `text`/`max`/`hint` for a length limit (the count as the help line as it nears the limit; past it, what to do, as the error). It passes `error` through for the form's own reasons (a number that isn't one); a length over the limit takes the line first. Pass `as="fieldset"` when the field holds more than one control (a rough date's precision and date, an amount and its currency), each with its own `aria-label`.

Errors say what to do ("Enter a time above 0."), not what went wrong in code.
