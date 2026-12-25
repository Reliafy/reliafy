# InlineAdd

Adding to a list in place: the dashed "+ Add …" row ends the list; pressed, it becomes a new row of the list with a box where the row's text goes. Enter, or leaving the row, saves; Esc or an empty box drops it; a refusal keeps the text with the reason under it. Once saved, the add row is back and focused, ready for the next one. File: `frontend/src/components/ui/InlineAdd.jsx` (the rules in `src/inlineAdd.js`). Used by the RCM worksheet and the RCM function standards.

## Parts

- `useInlineAdd({ onSave, errorText, check, startToken, disabled })` — the state. `onSave(text)` returns a promise that rejects (or resolves a string) with a refusal; `check(text)` says why it can't be saved yet; a changed `startToken` opens the row (a row menu's Add …).
- `InlineAddRow` — the new row, drawn as the list's own row (`as`, `className`) so it looks like the rows above it: its leading column (`lead`), the box (`label`, `placeholder`), anything else the row needs (`children`), and one line under it, the refusal or else `help`.
- `InlineAddButton` — the dashed add row (`Section`'s `AddRow`) that starts it.

## Rules

- Use it where a list grows one short line at a time (a failure mode, a function, a standard). A record with several fields to fill is a `FormModal` or a pane, not this.
- The refusal is the shared error line (`field-error`, as `InlineError` draws), under the box; a saving row says "Adding…" to a screen reader.
- The list draws the new row itself; don't style a separate "new row" look.
