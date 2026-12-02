# FormModal

The one form in a dialog: a [`Modal`](Modal.md) with the form, Cancel and the submit. Use it for every dialog that asks for fields and saves them (a new record, an edit, a move). A question before an action is `useConfirm` (see Modal.md), not a FormModal; work that needs the page beside it is a table pane.

## What it gives

- **Cancel, then the submit, primary last.** Both are the shared `Button`. `danger` makes the submit the danger button (a destructive form, such as retiring with a reason).
- **Busy wording.** While `onSubmit`'s promise runs, the submit says `pendingLabel` ("Saving…" by default; "Creating…", "Moving…", "Deleting…"), is `aria-busy`, and both buttons wait.
- **Sent once.** A second click, a double-click or Enter sends nothing more (a ref set before React draws again).
- **`locked` while busy.** Escape, × and an overlay click don't close it mid-save.
- **One error place.** A refusal shows as one danger `Callout` (`role="alert"`) under the form, just above the footer: the server's words, or "Couldn't save. Check your connection and try again." when there was no answer. The form keeps what was typed, to fix and try again.
- **`missing`.** A greyed submit always says why: pass the words, naming the field ("Give the product a name to create it."). They show as the footer's note beside the buttons and as the button's tooltip, and the note's place is kept so the footer doesn't jump.
- Focus, Escape and the focus trap are the Modal's.

## Props

`title`, `submitLabel` (the action, never "OK"), `pendingLabel`, `onSubmit` (returns a promise; throw to show a refusal), `onClose`, `canSubmit`, `missing`, `danger`, children (the fields: `Field` with the shared controls, laid out in a column).

```jsx
<FormModal title="New product" submitLabel="Create" pendingLabel="Creating…"
           canSubmit={!!name.trim()} missing={name.trim() ? null : "Give the product a name to create it."}
           onClose={onClose} onSubmit={async () => onDone(await createProduct({ name }))}>
  <Field label="Name"><TextInput autoFocus value={name} onChange={(e) => setName(e.target.value)} /></Field>
</FormModal>
```

## Don't

- Hand-roll a busy state, an error line or a footer round a form in a `Modal`.
- Put examples in a placeholder (it reads as a value already filled in): they go in the field's help line ("Such as PS-200").
- Build a delete dialog or an inline "Remove? Yes/No": use `useConfirm`.

`modalGuard.test.js` fails on FormModal imported from anywhere but `components/ui/`, on a new hand-rolled form in a `Modal` and on a private delete dialog.

Source: `frontend/src/components/ui/FormModal.jsx` (the send: `ui/useSendOnce.js`, also used by forms drawn in a panel).
