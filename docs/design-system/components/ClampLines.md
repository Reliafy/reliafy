# ClampLines

Long free text (a description, notes) kept to a few lines, with "Show all" under it when there's more; "Show less" folds it again. Short text shows as it is, with no button. The text keeps its line breaks. File: `frontend/src/components/ui/ClampLines.jsx`, `ClampLines.css`.

## Props

- `text` — the words (nothing renders without them).
- `lines` — how many lines show folded (2 by default).
- `what` — what it is, for the button's spoken name ("Show all of the description").
- `className` — on the wrapper (layout only); `textClassName` — on the text (`.clampl-text`), for its size (`text-muted sm`).

## Rules

- Use it for a record's own long text in a panel, a row or a card. It's the one way to shorten text: never a CSS line clamp of your own, and never a `title` holding the rest (a hover can't be read on a phone).
- The button is a small `link` button at 13/20; the text wraps anywhere, so a long word or a URL never pushes the panel wider.
- Not for a fold-out of extra fields or settings: that's `Fold`. Not for "more detail" under a result: that's `ResultDetails`.
- RcmNotes' own copy of the clamp is to move onto it (`../consolidation.md`, role 21).
