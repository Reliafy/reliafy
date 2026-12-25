# Layout: Stack, Cluster and Actions

The one way to lay things out in a column or a row. Three utility classes on the spacing tokens, with a few modifiers, and a component for each. Files: `frontend/src/utilities.css` (the classes), `frontend/src/components/ui/Layout.jsx` (the components), `frontend/src/components/ui/layoutClass.js` (the class list they write).

Before them, about 300 stylesheet rules did nothing but `display: flex` and a gap (`.x-foot`, `.y-actions`, `.z-row`), each a class of its own, in 84 combinations.

## The three

| Class | Component | What it is | Default |
|---|---|---|---|
| `stack` | `Stack` | Things one under another | a column, children stretched, gap `space-2` |
| `cluster` | `Cluster` | Things side by side that wrap: chips, a label and its control, a toolbar's controls | a row, wrapping, centred, gap `space-2` |
| `actions` | `Actions` | A row of buttons: the foot of a form, a card or a pane | the same as `cluster`; named for what it holds |

```jsx
<div className="stack gap-3">…</div>
<div className="cluster items-baseline">…</div>
<div className="actions justify-end"><Button>Cancel</Button><Button variant="primary">Save</Button></div>

<Stack gap={3}>…</Stack>
<Cluster align="baseline" wrap={false}>…</Cluster>
<Actions end><Button>Cancel</Button><Button variant="primary">Save</Button></Actions>
```

## Modifiers

Add them beside the class (the components write them from props):

- **Gap:** the spacing utilities `gap-0`, `gap-0-5`, `gap-1`, `gap-1-5`, `gap-2`, `gap-3`, `gap-4`, `gap-5`, `gap-6`, `gap-8` (prop `gap={0…8}`). Use the README's spacing roles: `space-2` between related things (the default), `space-3` between fields, `space-4` between sections. The fine steps (`0-5`, `1-5`) only inside dense things.
- **Cross axis:** `items-start`, `items-center`, `items-end`, `items-baseline`, `items-stretch` (prop `align`). A row is centred and a stack stretched unless you say.
- **Main axis:** `justify-end`, `justify-between`, `justify-center` (prop `justify`; `Actions end` is `justify="end"`).
- **No wrapping:** `flex-nowrap` (prop `wrap={false}`): only when the row must stay on one line and its children can shrink (a toolbar that scrolls, a label that ellipsises).
- **Inline:** `inline-flex` (prop `inline`): the row sits in a line of text.
- **Spacing round it:** the margin utilities (`mt-3`, `mb-4`, `ml-auto`…), or let the parent's `stack` give the gap. A layout class has no margin of its own.

## Actions: where the buttons go

- **Primary last.** Cancel, then the action, as in `FormModal` and `useConfirm`. One primary per view (`Button.md`).
- **At the end** (`justify-end`, `Actions end`) in a dialog's or a pane's foot. **At the start** under a form or in a card, where the eye already is after the last field.
- A quieter extra action (Back, Remove…) goes at the far start, away from the primary; a destructive one is outlined in `danger`, never filled.
- On a phone the row wraps; give buttons that must be touch-sized `control-lg` from their own component, not the row.

## When not to use them

- **A grid** (columns that line up from row to row): CSS grid in the component's stylesheet.
- **A component that already lays itself out:** `Panel`, `Card`'s head, `FormModal`'s footer, `PageHeader`, `SectionList`, `Field`. Don't wrap them in a cluster to space their insides.
- **A rule that does more than lay out** (a border, a padding, a sticky foot): keep the class for that and put `stack` / `cluster` beside it, or keep the layout in the same rule when a phone rule changes it.

## Guard

`layoutGuard.test.js` counts, per stylesheet, the rules that set only `display: flex` (or `inline-flex`), a gap, and perhaps `align-items`, `flex-wrap`, `justify-content` or `flex-direction`, and fails when a file gains one. What's left is in `layoutGuard.baseline.json` and may only shrink: move the element onto the classes as you touch it, delete the rule, and lower the count.

## Don't

- Write a new `.something-actions { display: flex; gap: … }` rule.
- Type a gap in px, or a gap that isn't a space step.
- Use the `row` class for new work: it is the older row with a `space-4` top margin and a `space-3` gap, kept for its 280-odd uses.
