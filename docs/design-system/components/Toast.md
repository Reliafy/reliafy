# Toast

**Planned: not built yet.** Until it is, use `DeletedToast` for an undo. See `consolidation.md` (role 19).

A short message at the bottom of the screen that something happened, with at most one action (Undo, Open). It grows from `DeletedToast`, which then uses it.

## Intended props

`message` (what happened, in past tense: "Deleted Pump 3."), `action` (optional `{label, onSelect}`), `onClose`, `duration` (ms; stays while hovered or focused), `tone` (optional "danger" for a failed action), `className`. `role="status"` (`alert` for danger); `z-toast`; `shadow-lg`, `radius-md`; one toast at a time.

## Replaces

`.rcm-toast` (rule for rule the same as `.undo-toast`), `.undo-toast` as its own class, `pred2-toast` and `rbd-tb-flash`.
