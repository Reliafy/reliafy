# Modal

A dialog over the page, for a short, self-contained step (a confirmation, a small form, a picker). Work that needs the page beside it opens in a table pane instead (the first UI principle); a modal is the exception.

## Behaviour (every modal, no opt-in)

- **Focus moves in** when it opens: to the dialog itself, or to the field inside that took it (`autoFocus`).
- **Focus stays in.** Tab and Shift+Tab go round the dialog's own controls and never reach the page behind it. A dropdown inside that uses the Tab itself (picking its highlighted option) keeps it.
- **Focus goes back** to whatever had it (the button that opened it) when the dialog closes, however it closes: Escape, ×, a click on the overlay, or one of its own buttons. A dialog that navigated to another page leaves that page's focus alone.
- **Escape closes only the topmost** dialog when one opens another; a dropdown that takes the Escape to close its list keeps the dialog open.
- `locked` (a request in flight): Escape, × and the overlay don't close it.

The help drawer follows the same focus rules (`useDialogFocus` and `trapTab` in `components/focusTrap.js`). The confirm dialog and the phone menu drawer have their own equivalent code.

## Props

`title` (the heading, which names the dialog for screen readers), `onClose`, `locked`, `footer` (its buttons, primary last), `className`, `overlayClassName` (e.g. a dialog that becomes a sheet on a phone), children.

## A form in a dialog: FormModal

Every form in a dialog is [`FormModal`](FormModal.md) (`components/ui/FormModal.jsx`): Cancel and the submit (primary last), "Saving…" while it runs, `locked` meanwhile, one error place and `missing` for a greyed submit. Don't hand-roll a busy state, an error line or a footer round a form in a `Modal`; `modalGuard.test.js` fails on a new one.

## A confirmation: useConfirm

A question before an action ("Delete this diagram?", "Remove this PDF?") is the app's confirm, `useConfirm()` (`components/ConfirmProvider.jsx`), never a dialog or an inline "Remove? Yes/No" of its own:

- `title` asks the question; `body` says what happens; `confirmLabel` names the action ("Delete 3 positions", never "OK"); Cancel first, the action last (red when `destructive`, the default).
- `other` (`{label, value}`) adds a third button after them, the way out that loses nothing ("Save…" beside "Leave without saving"); the question then answers with `value`. Only for a question about leaving unsaved work.
- A delete names what goes and what goes with it: `lines` (one each, counts in words), a quiet `note` (it can be undone, the history is kept) and an amber `warning`.
- When the server has to be asked first (a dry run), pass `load`: the dialog opens at once saying `loadingLabel` ("Counting what's inside it…"), then shows the answer's `title`, `body`, `lines`, `note`, `warning` and `confirmLabel`; its `blocked` (why it can't go yet) or a refusal keeps the action greyed, with the reason.
- `also`: something worth knowing that nobody has to wait for ("Issue 1 of … keeps its own copy"). The question can be answered at once; what it finds is added as a `note` when it comes, and nothing is said if it can't be read. `load` is for what the person has to know first.
- `run` (with `pendingLabel`) does the work in the dialog: it stays open, the button saying "Deleting…", until it settles; a refusal shows in it.
- `typeToConfirm` ({label, value}): a delete that takes a whole workspace waits for its name, typed.

The agent chat's confirm (a tool asking for the go-ahead) is the one exception: it stays in the chat thread (`chat-confirm`), with the shared `Button`s, Cancel then the action.

## Look

`radius-lg`, `shadow-lg`, over the `scrim`. The close button is the × at the top right, on every dialog with something to fill in or read: a name asked for with `useAskText()` ("Rename this diagram") has it too. A question (`useConfirm()`) is answered with its buttons and has none. A dialog that only asks for a name before a save (Save RBD, Save fault tree, a rename) is `modal-sm`, with any notice first and then the "Name" field.

Source: `frontend/src/components/Modal.jsx`.
