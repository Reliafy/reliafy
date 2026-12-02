# ChoiceTile

**Planned: not built yet.** Until it is, use `ChoiceChips` or `Radio` with a hint. See `consolidation.md` (role 20).

One of a few large choices, each with a title and a line saying what it means (how to model redundancy, a role, a kind of evidence). For short options use `ChoiceChips` (a saved value) or `SegmentedControl` (a view).

## Intended props

`options` (`[{value, title, body, icon?, disabled?, reason?}]`), `value`, `onChange(value)`, `label` (the group's accessible name), `columns` (on a wide screen; one column on a phone), `className`. A `role="radiogroup"`; the chosen tile is `accent-subtle` with an `accent-border` and a ✓, so it isn't colour alone; `radius-md`, `space-4` padding.

## Replaces

`option-tile`, `ds-choice`, `role-option`, `redundancy-choice` and `evidence-option`.
