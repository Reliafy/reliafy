# Reason

Why a greyed control can't be used, said on the page: a short muted line beside or under the control, like `FormModal`'s `missing` note. A hover title is never the only place a reason lives: a phone has no hover, and a keyboard user never sees one.

## Use

- **On a `Button`:** pass `reason`. While the button is `disabled`, the words show beside it as a `Reason`, tied to the button with `aria-describedby`; enabled, nothing shows.

```jsx
<Button disabled={!picked} reason="Pick a dataset first" onClick={fit}>Fit</Button>
```

- **On anything else** (a plain `<button>`, a checkbox, a segmented control's group): put a `Reason` next to it, shown only while it's greyed.

```jsx
<button disabled={!name.trim()} onClick={save}>Save this model</button>
{!name.trim() && <Reason>Name the model beside Save first</Reason>}
```

- `under` puts it on its own line below the control (full width in a row that wraps, or inside a checkbox's label); the default sits beside it, in the row the control is in.
- It's always a `<span>` (`text-muted sm`), so it can sit inside a label or a button. An empty reason renders nothing.
- `id` and `className` (layout only) as usual. `title` only where the line is cut short (the whole reason in its tooltip, the Explorer's locked switch); it never replaces the words on the page.

## A missing field stays muted until the user tries to submit

A form that opens with a required field empty (Add task's How often, What's done) says so as this muted reason beside the greyed submit (`Panel.Footer`'s `status`, `FormModal`'s `missing`), never as a red field error at once. The field's own error turns red only once the user tries to submit (Enter in a field: a greyed submit fires nothing, so the form listens for it) or edits that field and leaves it wrong. A field the user broke while editing a saved record is red at once: they made the change.

## Where else a reason goes

- **A dialog's submit:** `FormModal`'s (and `ImportPane`'s) `missing`, the footer's note beside the buttons.
- **A panel's footer:** `Panel.Footer`'s `status`.
- **A menu item:** the menu's own reason line: a `ContextMenu` item's `reason`, or `<span className="ovm-why">` inside a toolbar menu's `ovm-item`.
- **A choice:** `ChoiceTile`'s `reason` (shown in the tile), `SegmentedControl`'s `disabled="…why…"` (shown beside it), `EmptyState`'s action `reason` (beside the button).
- **Already said on the page** (a step's warning line beside Next, a note under the form): don't repeat it as a `title`.

## Wording

The reason says what to do, in a few words: "Save this diagram first", "Tick two or more finished runs", "Type a time in Evaluate at t first". Not "Disabled" and not "Not available".

## Don't

- Don't put the reason in `title` on the disabled control. `reasonGuard.test.js` counts, per file, tags with both `disabled` and `title` (icon-only buttons with an `aria-label` aside) and fails if a file gains one; the baseline (`reasonGuard.baseline.json`) may only shrink.
- Don't hide a control instead of greying it when the user would look for it there; grey it and say why.

Source: `frontend/src/components/ui/Reason.jsx` (`Reason.css` for `under`); `Button`'s `reason` in `frontend/src/components/ui/Button.jsx`.
