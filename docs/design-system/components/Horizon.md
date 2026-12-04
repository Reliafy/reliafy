# Horizon

The one control for a horizon or time window: how far ahead a list looks, how long a forecast runs, how far back a lookback goes. It takes **any value in any unit the caller offers**; presets are shortcuts only (Derryn, 2 Dec 2026). The file is `frontend/src/components/ui/Horizon.jsx`; its logic and the calendar conversions are in `frontend/src/horizon.js`.

It's built from two shared controls, with no style of its own beyond the row they sit in:

- the presets as a compact `SegmentedControl`, ending in **Custom** ("7 days · 30 days · 90 days · Custom");
- Custom shows a `QuantityInput` beside them: the number and a drop-down of the caller's units ("45 | days ▾").

With no presets it's the `QuantityInput` alone.

## Props

- `label` — the accessible name ("Look ahead", "Due within"). It names the group, the number box and (with "unit") the unit drop-down; the presets are "<label>: shortcuts".
- `value` — `{value, unit}`. The value is a number, the unit one of `units`.
- `onChange({value, unit})` — at once for a preset; for a typed value, only once it passes the check and typing has paused (`delay`, default 400 ms), or at once on Enter. A value that fails the check is never passed on.
- `presets` — `[{value, unit}]` shortcuts (optional). Their labels are written for you ("30 days", "1 week").
- `units` — the units offered, `[{value, label}]` or strings: calendar units (`CALENDAR_UNITS`: hours, days, weeks, months, years), operating hours, or the diagram's, model's or part's own unit. Offer only what the caller can use.
- `whole` — whole numbers only (a server that counts whole days).
- `max` — the longest horizon the caller takes, `{value, unit}`; `maxWhy` says why, after the limit. Past it the box turns red with "At most 366 days (about 52.2 weeks): the longest the due list looks ahead.", and the box's tooltip says the limit. Never clamp a value without saying so.
- `size` — `"compact"` (`control-sm`) in a toolbar or card head.
- `delay`, `className`.

## Helpers (`horizon.js`)

- `convertHorizon(h, unit)`, `horizonDays(h)`, `wholeDays(h)` (rounded up, never fewer days than asked) — through the app's one calendar convention in `unitConvert.js` (24 hours a day, 7 days a week, 365.25 / 12 days a month, 365.25 days a year). Units off the calendar (operating hours, cycles) give `null`: the caller reads them.
- `horizonText(h, units)` — "30 days", "1 week", "2.5 years". Use it wherever a result says the horizon it used.
- `checkHorizon(text, unit, {whole, max, maxWhy})`, `typedHorizon(...)`, `validHorizon(h, {units, fallback, ...})` — the check as you type, and reading a horizon from a link or a remembered value.
- `rememberedHorizon(key, opts)`, `rememberHorizon(key, h)` — a per-viewer convenience in `localStorage`, every read and write in try/catch; the control works without it.

## Keyboard and screen readers

The presets are a radio group (Tab reaches the chosen one, ← → move and choose); Tab then reaches the number box and the unit drop-down. The check's message is an `InlineError` linked to the box by `aria-describedby`, and the box is marked invalid.

## Rules

- **No fixed-preset horizons.** Every horizon or time window a user picks is a `Horizon`: never a `Select` of "Next 7 / 30 / 90 days", never a bare number box with the unit as loose text, never a hard-coded window the user can't change.
- **Every result says the horizon it used**, in `horizonText` words: "Due in the next 6 weeks", "12 due in 6 weeks", "Due in 6 weeks" as a column heading. When the server answers for a horizon other than the one chosen (still loading, or brought within its limit), say the server's.
- **Say the server's limit in the control** (`max`, `maxWhy`), as a check with a plain message, not a silent clamp.
- One shared choice where several screens show the same thing: the due horizon (`DueHorizon`, `components/DueHorizon.jsx`: 7, 30 or 90 days, or any number of days or weeks up to 366) is one remembered choice on Orders' Due soon, Home's "Due and at risk" and the Assets list.
- It's only as wide as it needs and wraps at 400 px: the presets first, the number and unit under them.

## Where it's used

Orders › Due soon (and its Create work orders), Home's "Due and at risk" and the Assets list's Due column, all through `DueHorizon`. The places still to move are listed in `consolidation.md` (job 26).
