# Checkbox

A checkbox with its label beside it, and its sibling `Radio`. Both are in `frontend/src/components/ui/Controls.jsx` (the same file as `TextInput`) and render the `.check` row. About 100 uses; there is no raw `<input type="checkbox">` left in the app, and one raw radio (`TaskTreeTable`'s package picker), to move when touched.

## When

- **`Checkbox`:** a yes/no in a form that waits for Save ("Counted in running hours"), or picking rows in a table.
- **Not:** a setting that applies at once is a `Switch`. A saved value from a few short options is `ChoiceChips`; a view is a `SegmentedControl`.
- **`Radio`:** one choice of several where an option carries long text, a hint under it, or a control of its own ("Only these levels: …"). Short options are `ChoiceChips` or a `SegmentedControl`.

## Props

- `Checkbox`: `checked`, `onChange(event)`, `label` (a node), `disabled`, `name`, `className`, `aria-label`, `title`, `style`.
- `Radio`: the same, plus `value`; its `name` groups it, so ← → move within the group.
- `title` and `style` go on the whole row (the `<label>`); everything else on the native input, so `input[type=checkbox]` selectors and `getByRole("checkbox")` keep working.

## Look

- The whole label is the target. A 16px (`icon-md`) native box in `accent` (`accent-color`), `space-2` from the label; the label in `body` (14/20) `text`, wrapping beside the box; the row has `space-1` above and below.
- Disabled: the label turns `text-disabled` and the cursor says not allowed. Say why beside it, not only in a `title` (`Tip.md`, "Hover text").
- On a phone (720px and under) the row is at least 40px (`control-lg`) and the box centres on it.

## Without a label

With no `label`, `Checkbox` is the box alone (`.check-bare`): a row-select box in a table, or a box under a column heading that names it.

- Pass `aria-label`; it names the row ("Use pump 3").
- No row padding, so the table row keeps its height; on a phone an invisible 40px target surrounds the box.

## Groups

Several of them (which failure modes a task prevents; a set of radios) go in one `<Field as="fieldset">`, whose label names the group, or a `role="group"` / `role="radiogroup"` with an `aria-label`.

## Rules

- Never a raw `<input type="checkbox">` or `type="radio"`: `Checkbox` / `Radio`.
- Never restyle `.check` in a page's stylesheet beyond layout (a gap, a margin); a smaller or greyer label (the RBD Calculator's "Off") is a fault to fix, not a variant.

Source: `frontend/src/components/ui/Controls.jsx` (`Checkbox`, `Radio`); styles `.check` in `frontend/src/index.css`. See also `Field.md`.
