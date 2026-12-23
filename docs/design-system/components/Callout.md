# Callout and InlineError

The one box for an error, a warning or a note inside a page or panel (`Callout`), and the one line of error text beside an action or a control (`InlineError`). A failed load is never a callout: it's `LoadFailed`. A field's own error is `Field`'s `error` (which renders an `InlineError`). A notice for the whole app is `NoticeBanner`.

Never write an error or warning box or line by hand: no `card error`, bare `.error`, `calc-warn`, `detail-note warn`, `xcn-warning`, `muted-line warn`, `combo-err`, `confirm-error`, `rbd-…-error(s)`, `is-error`, `lp-error`, `td-error`, `rc-error`, `chat-error` or `error-text`. `frontend/src/components/calloutGuard.test.js` fails on any of them, in a component or a stylesheet. See `../consolidation.md` (role 2).

## Which one

- **Something failed or can't be done** (a save, a delete, a calculation, a refused import) and the person needs to read it: `Callout tone="danger"`.
- **It worked, but read this first** (a caveat on a result, rows left out, a plan limit, an answer outside the data): `Callout tone="warning"`. The answer-outside-the-data warning is `ExtrapolationNote`, which is a warning Callout.
- **A note** that isn't good or bad news: `Callout tone="info"`, or plain muted text when it needn't stand out.
- **Something needs Pro:** `ProPrompt` (an info Callout with the Pro mark), never a warning. See [`ProPrompt.md`](ProPrompt.md).
- **One sentence beside the button or control it's about** (a picker that couldn't list, a value that's out of range, a row's action that failed), or a list of reasons under a form: `InlineError` (`as="ul"` for the list).
- **A read failed** (a list, a panel, a page): `LoadFailed`, with Try again when it can load again.

## Callout

`tone` ("danger" | "warning" | "info"), `title` (optional, one line, said first), children (what happened, then what to do), `actions` (optional buttons, under the words), `role`, `className` (layout only), and any other attribute (`style`, `id`, `data-*`, a `ref`).

- **Look:** the tone's `-bg` box with its `-border` (info: `bg-subtle` and `border`), `-text` words at 13/20, `radius-md`, `space-2` × `space-3` padding. A round glyph before the words (✕ danger, ! warning, i info, white on the tone's fill) so the tone isn't colour alone; it's `aria-hidden`, the words carry the meaning. Links and link buttons inside take the words' colour, semibold, and wrap from the left like them. A `Fold` inside keeps the words' colour.
- **Placement:** `space-3` above and below it, none above when it's the first thing in its container and none below when it's the last; `className` moves it (`mt-0`, a grid column), never recolours it.
- **Roles:** danger is `role="alert"` (read out as it appears); warning is `role="status"` (read politely); info has none. A warning or note that's on the page from the start, rather than appearing after an action, passes `role={null}` (or `"note"`), so it isn't read out on load.
- **Words:** say what happened, then what to do next ("Couldn't save the plan. Check the dates, then save again."). Never a raw server message; `plainLoadError` turns one into words. A server's sentence written for people (a 4xx's "That name is taken.") is kept. Don't start the words with "⚠", "!" or "Error:": the glyph says it.

## InlineError

`children` (the sentence), `id` (point the control's `aria-describedby` at it when it belongs to a control), `as` ("p" default, "span" in a row or a line of text, "div", "ul" for a list of `<li>` reasons), `warning` (the amber form, for a value that's allowed but probably not what was meant), `role`, `className` (layout only). Renders nothing without words.

- **Look:** `help` type (12/16, weight 500), `danger-text` (or `warning-text`), with a round "!" before it; the same look as a field's error, because `Field` renders one. A list drops the glyph and indents its items.
- **Role:** `role="alert"` (the warning form: `role="status"`).

## Replaces

The toned note boxes (December 2026, round two): `detail-note` (Best fit's choice on an ALT model), `lib-disclaimer` (the library's "Not endorsed" note; the class stays as a test hook), `maint-ask` (a photo's location, a work order's warranty, a redundancy group), `chat-confirm` and the Agent's `agent-approve-inline` (a question with its buttons as `actions`), `rbd-ccf-impact` (a warning) and `rbd-band-note` (an info note under the RBD chart). `card error` (99 uses) and bare `.error` (about 70), `calc-warn`, `detail-note warn`, `xcn-warning`, `mf-notice` as an error box (the model frame places a Callout itself; `mf-notice` is left only as the frame's slot for its muted lines), `muted-line warn`, `rbd-sched-warn`/`rbd-sched-error`, `.chat-error` (defined twice); the text-only `combo-err`, `confirm-error`, `rbd-costs-errors`, `rbd-mission-error`, `rbd-capacity-error`, `rbd-dlg-echo is-error`, `lp-error`, `td-error`, `rc-error`, `error-text`. `ErrorNotice` (StorageCap.jsx: a refused save past the Free cap becomes a `ProPrompt`) shows anything else as a danger Callout, or an `InlineError` with `inline`. With `onRetry` (a fit or a run, where `busy` greys it while it runs again), an error that never got an answer or failed on the server ("Failed to fetch", a 5xx: `isRetryable` in `loadFailed.js`) shows `plainLoadError`'s words and a secondary **Try again** in the Callout's `actions`; a refusal the server wrote for people stays as written, with no Try again. Every fit page passes it.

Source: `frontend/src/components/ui/Callout.jsx`, `Callout.css`.
