# Controls

The app's form controls, in one file: `TextInput`, `TextArea`, `Select`, `Checkbox` and `Radio` (`frontend/src/components/ui/Controls.jsx`). One look for every input, text area and drop-down (`.ctl` in `index.css`): white, a 1px `border-control` line, `control-md` (32px) tall, or `control-sm` (28px) compact, 14px text (16px on a phone, so iOS doesn't zoom), the accent border and ring on focus, red on an error. Inside a `Field` they take its id, help and error wiring.

## Parts

- `TextInput` — a one-line box; `size="compact"` (or a compact `Field` round it) gives `control-sm`.
- `TextArea` — starts at one line (`rows` 1) and grows with its text; no resize handle.
- `Select` — the shared `Select` (`components/Select.jsx`, see `Select.md`) written like a native `<select>`: `<option>` children and an `onChange` that gets `{ target: { value, name } }`, so form code reads the same as for `TextInput`.
- `Checkbox` and `Radio` — a box or a radio with its label beside it (`.check`); see `Checkbox.md`.

## Rules

- Every field is a `Field` round one of these (`Field.md`); a number with a unit is `QuantityInput`, a date or time `DateTimeInput`. Never a raw `<input>`, `<textarea>` or `<select>`: `npm run lint:js` fails on a raw `<select>`, and `fieldGuard.test.js` counts the raw inputs and text areas left per file and fails on a new one.
- `className` is for layout (a width); never restyle the box, its height or its focus.
- A control in a table cell is compact, named by `aria-label` or its row's own label.
