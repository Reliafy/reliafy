# QuantityInput

The one way to show a number with a unit. A number and its unit as one control: "10 | flight hours ▾", "8 | h a day", "50 | %". One `border-control` box, one `focus-ring` round the whole thing (never one per half), a number box sized to the numbers it takes, and the unit inside the box, so the value is always read with it. It's an `InputGroup` underneath. The file is `frontend/src/components/ui/QuantityInput.jsx`.

## Props

- `label` — the number's accessible name ("Length", "Hours a day"). Put the visible words on the `Field` round it; the group itself has no name, so a label finds one control.
- `value`, `onChange(text)` — the number as typed, a string; the caller parses and checks it.
- The unit, one of:
  - `suffix`, or `unit` on its own — fixed words in an `Addon` ("h a day", "%", the model's unit);
  - `units` (`[{value, label}]` or strings), `unit`, `onUnitChange(value)` — a choice of units as an embedded `Select`; `unitLabel` names it (default "<label> unit").
- `chars` — the number box's width in digits (default 6; 3–4 for a percentage or days a week, 8 for an age).
- `type` — `"number"` (default: a spinbutton with the browser's spinners hidden) or `"text"` where people type "9,000" or a time with its unit ("6 months").
- `validate(text)` — checked as you type: return a message and it shows under the box as an `InlineError` (linked by `aria-describedby`, the box marked invalid), or `null`. For a check the caller already shows as the `Field`'s `error`, leave it out.
- `size` — `"compact"` for `control-sm`; inside a `Field size="compact"` it's taken from the field.
- Anything else (`onBlur`, `onKeyDown`, `name`, `autoComplete`, `autoFocus`, `aria-*`) goes on the number box, so Enter and blur handling stay the caller's.
- `min`, `max`, `step` (default `any`), `inputMode` (default `decimal`; `numeric` for whole numbers), `placeholder`, `disabled`, `invalid`, `id`, `title`.

Inside a `Field`, the number takes the field's id, help and error (the box turns red with it); the unit drop-down gets `<field id>-unit`, so ids stay unique.

## Rules

- A percentage is `PercentField` (built on this, `unit="%"`, `type="text"`): it keeps percent.js's parsing (95 means 95%) and asks "Did you mean 99%?" for a value of 1 or less.
- A percentage box that keeps its own checks (a CCF shock chance, a mixture's share, a target unavailability) is this with `suffix="%"`, and its `Field`'s help shows `percentReadAs(text)` when a value under 1 is typed ("Read as 0.5%, not 50%."), so a 0–1 number is never read silently (NET-J06).
- Never a hand-made unit span (`cov-unit`, `xcn-unit`, `rbd-plan-with-suffix` are retired; `fieldGuard.test.js` checks).

- Use it for every number that has a unit: a mission's length, a phase's duration, a duty's hours a day and days a week, an age, a percentage, a task's How often ("Every [50 | operating hours ▾]") and its second limit, a response's labour hours. Never a bare number box with the unit as loose text beside it, and never a number box and a separate drop-down side by side.
- It's only as wide as it needs (`width: fit-content`, never wider than its column). Don't stretch it to a column's width.
- No spinners: people type numbers. Arrow keys still step a `type="number"` field.
- The help under it says what the number is in, in a few words ("In flight hours. Cycles or km need a rate per hour.").
- A sentence with fields in it ("About [8] hours a [day ▾]", Operations' duty) is a different pattern and stays one.
