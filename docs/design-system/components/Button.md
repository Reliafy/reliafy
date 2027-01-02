# Button

The app's buttons: a bare `<button>` is the primary style; the other variants are classes on it, so plain markup and the component look alike.

**The default stays (December 2026).** A bare `<button>` is drawn as the primary (`index.css`, the `button` rule). There are still far more raw `<button>`s than `<Button>`s (about 1,190 against 340), so making the bare button quiet would restyle the app at once; it isn't changed now (`consolidation.md`, job 38). Write `<Button>` for an action; give a `<button>` that draws nothing of its own the `plain` class (below).

## Variants

- **primary** (no class) — the ONE next-step action in a view: `accent` fill, `text-on-fill` text, `fs-14` at 600, `radius-md`, `shadow-sm`; hover `accent-hover`.
- **secondary** — every other action, a record's own section buttons among them (Add photos, Add a counter, Connect): `bg-surface`, a `border-control` outline, 500. Hovered, it takes an `accent` outline on `accent-wash` with `accent-text`: that accent-outlined look (a "Calculate again" button under the pointer) is secondary's hover, not a variant of its own, and there is no other accent-outlined button.
- **ghost** — low-emphasis actions in toolbars and rows: a transparent outline, `text-secondary`, 500.
- **danger** (`secondary danger`) — destructive actions: `danger` text and outline. Never a red fill.
- **link** — an inline text link that runs an action. With `size="sm"` (`.link.sm`) it's the small text button in a table row or a sentence ("Edit", "remove", "Record the first addition"); never borrow a breadcrumb's `crumb-link` for it. Underlined like every link in text; standing alone add `className="quiet"` (see `Link.md`).
- `size="sm"` (`.sm`) — the compact size used in toolbars, rows and cards: `fs-13`. In a row of `sm` controls (a `SegmentedControl size="sm"`, a compact field) use `sm` buttons too, so they sit flush.

## Props

`variant` ("primary" | "secondary" | "ghost" | "danger" | "link"), `size` ("sm"), `className`, `type` (default "button"), `reason`, and any `<button>` attribute.

- **`reason`** — why the button is greyed. While it's `disabled`, the words show beside it as a muted line (`Reason`, `components/Reason.md`), tied to it with `aria-describedby`; enabled, nothing shows. `<Button disabled={!picked} reason="Pick a dataset first">Fit</Button>`.

## Heights

One height per size, the same as inputs, selects, the list search and segmented controls, so a button and a field sit flush in a row:

| Variant | Default | `sm` | Phone (720px and under) |
| --- | --- | --- | --- |
| primary, secondary, ghost, danger | 32px (`control-md`) | 28px (`control-sm`) | at least 40px (`control-lg`) |
| link | its line of text | its line of text | its line of text |

- The primary's padding makes its height; the outlined variants (secondary, ghost, danger), whose 1px border would make that 30px, take `min-height: control-md` (`control-sm` small). The minimum is written at no weight (`:where`), so a button that sets its own size on purpose (the "?" tip, an `IconButton`) keeps it and the phone's touch rule still wins (December 2026; before, they were 30px at both sizes).
- The page header's buttons, its ⋯ (`.ovm-trigger`) included, are all `control-md` (`control-lg` on a phone) (`PageHeader.md`). "Read the guide" (`HelpLink`) is a `ghost sm` button on the purpose line, so it is `control-sm`.
- On a phone the touch rule (`index.css`, at no weight) lifts every button but `link` to at least `control-lg`.
- A button that is only an icon is an [`IconButton`](IconButton.md): square, on the same heights.

## Plain buttons

A `<button>` that is a button for the keyboard and screen readers but draws nothing of its own (a list or tree row, a section or panel title, a disclosure such as `Fold`'s head, a text action inside a sentence) takes `className="plain …"`:

- `button:where(.plain)` takes away the primary's fill, border, shadow and padding, on hover too, and takes the font and colour from where it sits.
- It weighs the same as the bare `button` rule, so any single class beats it: the component's own class adds what it needs (its padding, colour, hover, `text-align`, `white-space`).
- Don't write `background: none; border: 0; box-shadow: none; padding: 0; font: inherit` (or `all: unset`) in a component's rule again. `plainButtonGuard.test.js` counts what's left per stylesheet and may only go down.
- `plain` takes the font from where the button sits, where the bare button set 14px at 600: a plain button whose words need a size or weight says so in its own rule.
- Moving an `all: unset` rule onto `plain`: the bare button's `display: inline-flex`, centred items, `white-space: nowrap` and radius stay, so restate what the rule relied on (`display`, `align-items: stretch` in a column, `text-align: left`, `white-space: normal`), and `min-height: 0` where the element was smaller than the phone's touch size on purpose (a tree's chevron).
- `plain` is not a variant of `Button`: a real action is `Button` (`ghost` for a quiet one, `link` for words in a sentence).

## Rules

- One primary per view; if there are two candidates, one of them is secondary.
- Labels are verbs in sentence case ("Fit a model", "Compare fits"); "…" when it opens a step that asks for more.
- Icons inside are `icon-md` (16px), `icon-sm` (14px) with `sm`.
- **A greyed button says why on the page** (`reason`, or a `Reason` beside a plain `<button>`), never only in `title`: a phone and a keyboard never see a hover title. `title` stays on an icon-only button beside its `aria-label` (a shortcut, "Undo (Ctrl+Z)"). `reasonGuard.test.js` counts what's left per file.

Source: `frontend/src/components/ui/Button.jsx`; styles in `frontend/src/index.css` (the `button` rules, `button:where(.plain)`).
