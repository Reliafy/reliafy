# FormModal

The one form in a dialog: a [`Modal`](Modal.md) with the form, Cancel and the submit. Use it for every dialog that asks for fields and saves them (a new record, an edit, a move). A question before an action is `useConfirm` (see Modal.md), not a FormModal; work that needs the page beside it is a table pane.

## What it gives

- **Cancel, then the submit, primary last.** Both are the shared `Button`. They sit together at the footer's end, with or without a note before them, so they don't move as it comes and goes. `danger` makes the submit the danger button (a destructive form, such as retiring with a reason).
- **`cancelLabel`.** What the Cancel button says, "Cancel" by default. Where the submit itself cancels something, two buttons saying Cancel are easy to misread: pass `cancelLabel="Keep it"`, as `useConfirm`'s questions do ("Keep it", then "Cancel work order"). It still closes the dialog and changes nothing.
- **Busy wording.** While `onSubmit`'s promise runs, the submit says `pendingLabel` ("Saving…" by default; "Creating…", "Moving…", "Deleting…"), is `aria-busy`, and both buttons wait.
- **Sent once.** A second click, a double-click or Enter sends nothing more (a ref set before React draws again).
- **`locked` while busy.** Escape, × and an overlay click don't close it mid-save.
- **One error place.** A refusal shows as one danger `Callout` (`role="alert"`) under the form, just above the footer: the server's words, or "Couldn't save. Check your connection and try again." when there was no answer. The form keeps what was typed, to fix and try again. A save refused at the Free plan's storage limit shows in the same place as a `ProPrompt` (`role="alert"`): its words, then "See what Pro adds".
- **`missing`.** A greyed submit always says why: pass the words, naming the field ("Give the product a name to create it."). They show as the footer's note beside the buttons (never only as a tooltip), tied to the greyed submit with `aria-describedby` so a screen reader hears why, and the note's place is kept so the footer doesn't jump.
- **Steps.** A dialog that goes in steps keeps one FormModal and changes its props per step. (A spreadsheet import, a file, then its sheet, then its columns, is a pane instead: [`ImportPane`](ImportPane.md), with this same footer.) `onBack` adds a secondary **Back** between Cancel and the submit (`backLabel` names it), waiting while busy. The step's action is the submit ("Next: map columns", then "Add to …"), each with its own `pendingLabel` and `missing`. A step with nothing to send yet (choose a file) keeps the submit greyed with `missing` saying what to do.
- **`note`.** What the submit will do, in the footer's note place while nothing is missing ("Adds 2 functions · 4 failure modes."). When the submit is greyed, `missing` takes that place instead.
- **`submitOnEnter`.** Enter in a one-line field sends it, once (a name-and-go dialog: New study, New forecast). Not in a text area, and not when a dropdown took the Enter.
- **`className`** goes on the Modal (its width: `modal-sm`, `modal-xl`, or the dialog's own class).
- **A submit that edits in place.** A block dialog that changes the diagram and asks no server (Add block, Update group, Done) passes an `onSubmit` that returns nothing: it's done at once, with no "Saving…" flash and no lock; a throw still shows in the error place.
- **`start`.** One quieter action at the footer's start, away from Cancel and the submit: a destructive one, such as removing what the form edits, asks with `useConfirm` first (the Phased mission editor that used it is now a pane, its "Remove the phases" in the Panel footer). Pass `({busy}) => …` to make it wait while the request runs. Never a second primary; a step's Back is `onBack`.
- The error scrolls into view when it shows, so a long form's refusal isn't missed.
- **Fields that wait.** Pass the children as a function, `({ busy }) => …`, to disable a field or a link in the body while the request runs.
- Focus, Escape and the focus trap are the Modal's.
- **A long form asks before it's thrown away.** Where closing would lose real work (the block dialog, New dataset), pass `onClose` through `guardedClose` with `useTypedLeaveGuard` (`useLeaveGuard.js`): nothing typed, it closes at once; otherwise one question, Discard or Keep editing.

## Props

`title`, `submitLabel` (the action, never "OK"), `pendingLabel`, `onSubmit` (returns a promise, or nothing when it edits in place; throw to show a refusal), `onClose`, `cancelLabel`, `canSubmit`, `missing`, `danger`, `onBack` and `backLabel`, `note`, `submitOnEnter`, `className`, `start`, children (the fields: `Field` with the shared controls, laid out in a column; or a function of `{ busy }`).

A dialog whose work is done (a list of what was saved, with links) is a plain `Modal` with one **Done** button, drawn once the FormModal has sent: not a FormModal with nothing left to send.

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

`modalGuard.test.js` fails on FormModal imported from anywhere but `components/ui/`, on a new hand-rolled form in a `Modal`, on a private delete dialog, and on a FormModal with `canSubmit` and no `missing` (two move dialogs, whose own line above the footer says it, are listed there).

Source: `frontend/src/components/ui/FormModal.jsx` (the send: `ui/useSendOnce.js`, also used by forms drawn in a panel).
