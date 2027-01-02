# ChoiceTile

One of a few large choices, each a tile with a title and a line saying what it means: how to start a model, how positions back each other up, which evidence or saved model to link, which roles you have. For short options use `ChoiceChips` (a saved value) or `SegmentedControl` (a view).

## Props

- `options` — `[{value, title, body?, badge?, disabled?, reason?}]`. `body` is the line under the title (beside it at `size="sm"`); `badge` a node after the title (a `Chip`, such as "Primary" or "Suggested"); `reason` why a disabled tile can't be chosen, shown in the tile as a muted line (`Reason`).
- `groups` — instead of `options`: `[{title, options}]`, a heading over each (where the choices come from).
- `value`, `onChange(value)` — the chosen value, `null` for none. With `multiple`, an array and the new array, in the order picked (the first is the primary).
- `label` — the group's accessible name; or `labelledBy`, the id of a visible heading.
- `multiple` — tick any number: checkboxes in a `group`.
- `moveOnly` — arrows move the focus only; Enter, Space or a click chooses. For tiles whose choice moves on at once (a page's first question: New model's Fit to data · Enter parameters).
- `columns` — `1` (a list, the default), `2`, `3` or `"auto"` (as many 14 rem columns as fit). One column on a phone.
- `size` — `"sm"`: compact tiles for a list or a dialog (title `fs-13`, the line beside it `fs-12`, 44 px tall on a phone).
- `disabled`, `className`, `id`.

## Look

`radius-md`, `space-4` padding (`space-2`/`space-3` at `sm`), `border` outline on `bg-surface`. Hover: `accent` outline on `accent-wash`. Chosen: `accent-subtle` fill, an inset `accent` ring and a ✓ at the end, so it isn't shown by colour alone. Focus: the shared focus ring. Disabled: dimmed, `not-allowed`. A list too long for its place goes inside a scrolling box of the page's own (`.evidence-picker`).

## Keyboard and screen readers

A `radiogroup` of `radio` buttons (with `multiple`, a `group` of `checkbox` buttons). Tab reaches the chosen tile (else the first enabled one); ← → (and ↑ ↓) move and choose (only move with `moveOnly`), skipping disabled tiles and going round the ends; Tab leaves. Each tile's name is its title and line.

## Replaced

`option-tile` (the decision dialogs' answers are now `ChoiceChips`; "Add another task" is a small secondary `Button`), `ds-choice`, `role-option`, `redundancy-choice` and `evidence-option`. `guardChoices.test.js` fails if any of them, or a hand-built radio button, comes back.
