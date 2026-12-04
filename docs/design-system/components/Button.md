# Button

The app's buttons: a bare `<button>` is the primary style; the other variants are classes on it, so plain markup and the component look alike.

**The default stays (December 2026).** A bare `<button>` is drawn as the primary (`index.css`, the `button` rule). There are about 1,143 raw `<button>`s against 75 `<Button>`s, so making the bare button quiet would restyle the app at once; it isn't changed now (`consolidation.md`, job 38). Write `<Button>` for an action; give a `<button>` that draws nothing of its own the `plain` class (below).

## Variants

- **primary** (no class) — the ONE next-step action in a view: `accent` fill, `text-on-fill` text, `fs-14` at 600, `radius-md`, `shadow-sm`; hover `accent-hover`.
- **secondary** — every other action: `bg-surface`, a `border-control` outline, 500.
- **ghost** — low-emphasis actions in toolbars and rows: a transparent outline, `text-secondary`, 500.
- **danger** (`secondary danger`) — destructive actions: `danger` text and outline. Never a red fill.
- **link** — an inline text link that runs an action. With `size="sm"` (`.link.sm`) it's the small text button in a table row or a sentence ("Edit", "remove", "Record the first addition"); never borrow a breadcrumb's `crumb-link` for it. Underlined like every link in text; standing alone add `className="quiet"` (see `Link.md`).
- `size="sm"` (`.sm`) — the compact size used in toolbars, rows and cards: `fs-13`.

## Props

`variant` ("primary" | "secondary" | "ghost" | "danger" | "link"), `size` ("sm"), `className`, `type` (default "button"), `reason`, and any `<button>` attribute.

- **`reason`** — why the button is greyed. While it's `disabled`, the words show beside it as a muted line (`Reason`, `components/Reason.md`), tied to it with `aria-describedby`; enabled, nothing shows. `<Button disabled={!picked} reason="Pick a dataset first">Fit</Button>`.

## Heights, as they are

The aim is one height per size, the same as inputs and selects (`control-md` 32px, `control-sm` 28px, `control-lg` 40px on a phone), so a button and a field sit flush in a row. Today:

| Variant | Default | `sm` | Phone (720px and under) |
| --- | --- | --- | --- |
| primary | 32px | 28px | at least 40px |
| secondary, ghost, danger | 30px | 30px | at least 40px |
| link | its line of text | its line of text | its line of text |

- The outlined variants add their 1px border to padding written for the borderless primary, so they come out 30px at both sizes. Bringing them to 32 / 28 changes every toolbar's height, so it is left for a later pass (`consolidation.md`).
- The page header's buttons, its ⋯ (`.ovm-trigger`) included, are all `control-md` (`control-lg` on a phone) since the header layout pass (`consolidation.md`, jobs 8 and 18; `PageHeader.md`).
- On a phone the touch rule (`index.css`, at no weight) lifts every button but `link` to at least `control-lg`.

## Plain buttons

A `<button>` that is a button for the keyboard and screen readers but draws nothing of its own (a list or tree row, a section or panel title, a disclosure such as `Fold`'s head, a text action inside a sentence) takes `className="plain …"`:

- `button:where(.plain)` takes away the primary's fill, border, shadow and padding, on hover too, and takes the font and colour from where it sits.
- It weighs the same as the bare `button` rule, so any single class beats it: the component's own class adds what it needs (its padding, colour, hover, `text-align`, `white-space`).
- Don't write `background: none; border: 0; box-shadow: none; padding: 0; font: inherit` (or `all: unset`) in a component's rule again. `plainButtonGuard.test.js` counts what's left per stylesheet and may only go down.
- `plain` is not a variant of `Button`: a real action is `Button` (`ghost` for a quiet one, `link` for words in a sentence).

## Rules

- One primary per view; if there are two candidates, one of them is secondary.
- Labels are verbs in sentence case ("Fit a model", "Compare fits"); "…" when it opens a step that asks for more.
- Icons inside are `icon-md` (16px), `icon-sm` (14px) with `sm`.
- **A greyed button says why on the page** (`reason`, or a `Reason` beside a plain `<button>`), never only in `title`: a phone and a keyboard never see a hover title. `title` stays on an icon-only button beside its `aria-label` (a shortcut, "Undo (Ctrl+Z)"). `reasonGuard.test.js` counts what's left per file.

Source: `frontend/src/components/ui/Button.jsx`; styles in `frontend/src/index.css` (the `button` rules, `button:where(.plain)`).
