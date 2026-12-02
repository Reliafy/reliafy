# Callout and InlineError

**Planned: not built yet.** Until it is, use `LoadFailed` for a failed load and `Field`'s `error` for a field; don't add another error class. See `consolidation.md` (role 2).

The one box for a warning, an error or a note inside a page or panel (`Callout`), and the one line of error text beside an action (`InlineError`). A failed load is never a callout: it's `LoadFailed`. A notice for the whole app is `NoticeBanner`.

## Intended props

- `Callout`: `tone` ("danger" | "warning" | "info"), `title` (optional, one line), children (what happened, then what to do), `actions` (optional buttons), `className`. A `-bg` box with its `-border`, an icon (✕ ! i) so the tone isn't colour alone, `-text` words, `radius-md`. "danger" carries `role="alert"`; the others `role="status"`.
- `InlineError`: children (the sentence), `id` (for `aria-describedby` on the control it's about). `danger-text`, `help` type, with `role="alert"`.

## Replaces

`card error`, bare `.error`, `calc-warn`, `detail-note warn`, `xcn-warning`, `mf-notice`, `muted-line warn`, `.chat-error`; the text-only `combo-err`, `confirm-error`, `rbd-*-error`, `lp-error`, `td-error`, `rc-error`.

Words say what to do next ("Enter a time above 0."), never a raw server message.
