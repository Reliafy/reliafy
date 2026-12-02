# SegmentedControl

A row of mutually exclusive options: sans, sentence case, the chosen option tinted in the accent (`accent-subtle` fill, `accent-text` text, an `accent-border` outline; buttons `control-md` tall).

## Props

- `options` — `[{value, label, title?, disabled?, icon?, ariaLabel?}]`. `icon` is a node shown before the label (hidden from screen readers); `ariaLabel` names an option whose label alone is short (a level's "1" is "Open to level 1").
- `value`, `onChange(value)`.
- `label` — accessible name of the group (shown above it with `showLabel`).
- `fill` — opt-in: the control spans the full width and the segments split it equally (`flex: 1 1 0`), never a short row inside a long outline.
- `size` — "sm" for the compact size inside cards and toolbars.
- `iconOnly` — show only the icons: each option's label becomes its accessible name and tooltip. Only where every option has an icon that's clear on its own and the space is truly short; words are the default (the Explorer's Positions · Locations · Classes keeps its words).
- `disabled` — `true`, or a sentence saying why: the control stays on show, greyed, the chosen option still marked, the sentence as its tooltip, and every choice refused (the Explorer's arrangement on the RCM tab).

## Keyboard and screen readers

A `radiogroup` of `radio` buttons named by `label`. Tab reaches the chosen option (else the first enabled one); ← → (and ↑ ↓) move and choose, skipping disabled options and going round the ends; Tab leaves.

Use to switch a VIEW of the same thing (a chart's plot, a scale), or the way in to one step (where a fit's data comes from: Saved data · Paste or type · Upload a file; a mission's Start: Now · On a date, and Calendar: Linked to Operations · Its own duty, each showing the fields under it); the History tab's Reports · Ranking, compact, above the panel it switches). For a value that's saved, use `ChoiceChips`; for navigation between panels, `Tabs`.

## Where it's used for more than a view

The Data model page's What to show and Show as, the Signals chart's axes (Hz · Orders, Linear · Log), a library's Records · By component, and the outline level buttons (1 · 2 · 3 · All, with the level the outline is open to marked). The tree's ⋯ menu shows its levels with the same `.seg` look, as menu radios inside the menu. A big choice with a line of explanation is a `ChoiceTile`. `guardChoices.test.js` fails on a hand-built group.

## Width rule

One rule everywhere: the control is only as wide as its options (`width: fit-content`, `max-width: 100%`), with the same `space-3` padding on every segment, even inside a column or a form field that would stretch it. It never stretches by default, at any screen width. Where a full-width control is wanted (for example a primary choice on a phone), pass `fill`: the segments then split the width equally. Don't add `align-self` or `width` overrides in a page's CSS; use `fill` or the default.

When its column is narrower than its options (a side panel, a phone), the segments shrink and their words wrap onto a second line. A segment is never clipped by the outline.
