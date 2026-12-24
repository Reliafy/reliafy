# Toast

One component for a short message that something just happened, with at most one action (Undo). Files: `frontend/src/components/ui/Toast.jsx`, `Toast.css`, and its rules in `toast.js` (tested in `toast.test.js`, which also guards against the old copies). `DeletedToast` (in `DeleteTree.jsx`) is a Toast with the delete's Undo wired in. See `../consolidation.md` (role 19).

## Props

- `message`: what happened, past tense, one sentence: "Deleted Pump 3.", "Moved 2 failure modes to Gearbox." Empty shows nothing.
- `action` (optional): `{label, onSelect, busy, busyLabel, title, disabled}`, drawn as a small secondary button. Busy, it's disabled and reads `busyLabel` ("Undoing…"). At most one; Undo is the usual one.
- `onClose`: called by ✕ and when `duration` runs out. The page clears its toast state here.
- `duration`: ms before it goes by itself; `null` keeps it until dismissed (while an action is busy, or with more to read). The clock starts again when the message changes and stops while the pointer or keyboard focus is on it. Give the Toast a `key` that changes with each new toast when the same words can come twice in a row.
- `tone`: `"danger"` for a failed action ("Couldn't undo it: …"): danger border and text.
- `placement`:
  - `"screen"` (the default): fixed at the bottom centre over the page, its own width up to 640px, `shadow-lg`, `radius-lg`, `z-toast`. It sits under an open dialog: when one opens while a toast is showing, the dialog's buttons stay clear, and the toast is still there if the dialog closes before its time is up.
  - `"inline"`: a box in a pane's flow (the prediction pane's note above its result), wrapping on a narrow pane; `border-subtle`, `radius-md`.
  - `"toolbar"`: a bold `accent-text` line filling a toolbar's gap, two lines at most, no box and no ✕ (the RBD builder; see `RbdToolbar.md`). A message longer than the gap holds (60 letters, `toolbarLong`) floats under the row whole, in a small box (`is-long`); on a narrow builder every one does.
- `live`: `false` when the page already announces the same words through its own live region (the Explorer's `sr-only` status), so a screen reader doesn't hear them twice.
- `className`.

## Behaviour

- `role="status"` (polite), `role="alert"` for `tone="danger"`; none with `live={false}`.
- ✕ is a labelled button ("Dismiss"), at least `control-md` tall.
- One toast at a time: the page keeps one in state and replaces it.
- Ctrl+Z / Cmd+Z for an Undo is the page's (or `DeletedToast`'s) to handle, while the toast shows; the action's `title` says so ("Undo (Ctrl+Z or Cmd+Z)").
- Usual durations: 5 s for a plain note, 12–15 s while it offers Undo (30 s when the change reorders what's on the page, a score: the new order is read first), about 2.6 s for a toolbar line, longer for a longer one (`readingTime`, about 60 ms a letter, 10 s at most).

## Words

Past tense, what happened and to what, sentence case, a full stop. A failure says what to do next where there's something to do.

## Not a toast

A field's own "Saved" beside its label (`field-saved`), a save status in a toolbar, and the "Copied" on a copy button stay where they are: they belong to that control.

## Retired

`.rcm-toast` and `.undo-toast` (one rule set copied twice), `pred2-toast`, `rbd-tb-flash`. `toast.test.js` fails if any of them, or any new `*-toast` class, comes back.
