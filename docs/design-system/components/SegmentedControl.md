# SegmentedControl

A row of mutually exclusive options: sans, sentence case, the chosen option tinted in the accent (`accent-subtle` fill, `accent-text` text, an `accent-border` outline).

## Sizes

One height per size, the same as buttons and fields, its 1px outline included:

| Size | Height | Text |
| --- | --- | --- |
| default | 32px (`control-md`) | `fs-14` |
| `size="sm"` | 28px (`control-sm`) | `fs-13` |
| phone (720px and under), both sizes | 40px (`control-lg`) per segment | as above |

The segments are 2px shorter than the control (`control-md` − 2px, `control-sm` − 2px) so the outline makes up the height. A page doesn't set a segment's height or vertical padding; on a phone no page lifts its segments past `control-lg` (the data step's, the calculator's, the RBD window's and the data model's 44px went to 40, December 2026). Beside `sm` segments use `sm` buttons, so a row of controls sits flush.

## Props

- `options` — `[{value, label, title?, disabled?, icon?, ariaLabel?}]`. `icon` is a node shown before the label (hidden from screen readers); `ariaLabel` names an option whose label alone is short (a level's "1" is "Open to level 1").
- `value`, `onChange(value)`.
- `label` — accessible name of the group (shown above it with `showLabel`).
- `fill` — opt-in: the control spans the full width and the segments split it equally (`flex: 1 1 0`), never a short row inside a long outline.
- `size` — "sm" for the compact size inside cards and toolbars.
- `stack` — one option per row, across its column: for a column too narrow to hold the options on one line (the model Calculator's rail). See "When the options don't fit".
- `iconOnly` — show only the icons: each option's label becomes its accessible name and tooltip. Only where every option has an icon that's clear on its own and the space is truly short; words are the default (the Explorer's Positions · Locations · Classes keeps its words).
- `disabled` — `true`, or a sentence saying why: the control stays on show, greyed, the chosen option still marked, the sentence beside it as a muted line (`Reason`), and every choice refused (the Explorer's arrangement on the RCM tab).

## Keyboard and screen readers

A `radiogroup` of `radio` buttons named by `label`. Tab reaches the chosen option (else the first enabled one); ← → (and ↑ ↓) move and choose, skipping disabled options and going round the ends; Tab leaves.

Use to switch a VIEW of the same thing (a chart's plot, a scale), or the way in to one step (where a fit's data comes from: Saved data · Paste or type · Upload a file; a mission's Start: Now · On a date, and Calendar: Linked to Operations · Its own duty, each showing the fields under it); the History tab's Reports · Ranking, compact, above the panel it switches). For a value that's saved, use `ChoiceChips`; for navigation between panels, `Tabs`.

## Where it's used for more than a view

The Data model page's What to show and Show as, the Signals chart's axes (Hz · Orders, Linear · Log), a library's Records · By component, and the outline level buttons (1 · 2 · 3 · All, with the level the outline is open to marked). The tree's ⋯ menu shows its levels with the same `.seg` look, as menu radios inside the menu. A big choice with a line of explanation is a `ChoiceTile`. `guardChoices.test.js` fails on a hand-built group.

## Width rule

One rule everywhere: the control is only as wide as its options (`width: fit-content`, `max-width: 100%`), with the same `space-3` padding on every segment, even inside a column or a form field that would stretch it. It never stretches by default, at any screen width. Where a full-width control is wanted (for example a primary choice on a phone), pass `fill`: the segments then split the width equally. Don't add `align-self` or `width` overrides in a page's CSS; use `fill` or the default.

When its column is narrower than its options (a side panel, a phone), the segments shrink and their words wrap onto a second line. A segment is never clipped by the outline.

## When the options don't fit

Wrapping inside a segment is the safety net, not the design: "Time at / reliability" over two lines reads as two options. Where it sits, at desktop width, the options should fit on one line. If they don't, in this order:

1. **`size="sm"`**, if it's in a card, a rail or a toolbar and isn't already.
2. **Shorter labels**, if the words can lose something without losing their meaning; the full words go in the option's `title`.
3. **`stack`**: one option per row across the column, each on one line, left-aligned, the chosen one tinted as usual. The keys don't change (↑ ↓ already move). It's for a narrow column that holds the control on its own (the model Calculator's rail: At a time · Time at reliability · Remaining life).
4. **A `Select`**, when there are more than four options or they're long sentences: a drop-down with the same label.

Never let the outline clip a segment, never let the segments wrap onto a second row of segments (that reads as two controls), and never add a page's own `flex-wrap` or width override: use one of the four above. (Older block-model pickers still wrap their source segments onto a second row with `.seg.picker-seg`; they move to this rule when touched.)
