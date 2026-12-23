# Card

A white card: the page's unit of content. Forms and results sit directly on it; don't nest grey panels inside. File: `frontend/src/components/ui/Card.jsx`; its rules are `.card` and `.card-inner` in `index.css`.

## Sizes

- **Page card** (`size="page"`, the default) renders `.card`: `bg-surface`, a 1px `border` border, `radius-lg` (12px), `space-6` (24px) padding and `shadow-sm` (the hairline shadow).
- **Inner box** (`size="inner"`) renders `.card-inner`: the same surface, border and radius, **no shadow**, and `space-4` (16px) padding (`pad="md"`, the default) or `space-3` (12px) with `pad="sm"` (`.card-inner.card-inner-sm`). It's a box inside a card or a pane: a calculator's answer, a result box, a group of inputs, an endpoint in the API reference, a chart's frame.

A section standing on its own on a page (a record's parts, a class's forecast) is `Panel.Section` with `page`: Panel's bordered section with the page card's hairline shadow (`.pnl-sec-page`, see [`panel.md`](panel.md)).

## No margin: the page gives the gap

A card carries no margin of its own. Where cards follow each other in the page's flow (direct children of the page's `.app`, or of a Settings tab's `.set-section`), the page puts `space-6` above each card after the first thing (`:where(.app > *, .set-section > *) + .card`, at one class's weight so a layout can still set its own). Anywhere else (a grid, a flex column, a pane, a tab's body) the layout gives the gap with its own `gap`. Never give a card a `margin-top` by class or `style` to space it; give its parent a `gap`.

## Props

`Card`:

- `size` — `"page"` (default) or `"inner"`.
- `pad` — `"md"` (16px, default) or `"sm"` (12px); inner boxes only.
- `as` — the element: `"div"` (default), `"section"`, `"aside"`, `"form"`, `"p"`, `"a"`, `"details"`, `"fieldset"`, or a component (`as={Link}`).
- `className` — the layout of this one card (its width, its grid area, a sticky top); never its own border, radius, padding or background.
- Everything else (`role`, `aria-*`, `id`, a `ref`) goes to the element.

`cardClass({ size, pad, className })` gives the same class string, for a shared component that takes a `className` (a `Section` drawn as a card: `className={cardClass()}`) or a class chosen at run time.

`CardHeader` is the card's heading row:

- `title` (node) — `heading-sm` (16/24, 600). Leave it out when it would only repeat the page's title: the subtitle then heads the card.
- `subtitle` (node, optional) — `small` (13/20) in `text-secondary` under it (max 68ch).
- `actions` (node, optional) — buttons, a select or a figure on the right.
- `level` — heading level, 2 by default (3 inside a section).
- `id` — the heading's id (for a section's `aria-labelledby`, or a link to it).
- `headingRef` — a ref on the heading, which then takes focus (a view that opens in a pane).
- `spaced` — a heading that starts a later part of a card (after a chart, a table or a form): `space-5` above it, `space-2` below.

Every heading at the top of a card, or of a part of one, is a `CardHeader` (16px, 600); a titled group inside a form or a panel's body, with its content, is a `Section` (14px, 600, with a count, a tip and one small action). Don't give a heading a class of its own for its size or margins: `headingsGuard.test.js` ratchets the ones left.

## Rules

- Consumer provides the children. Don't put a page card inside a page card; divide one with a `Section`, or put an inner box in it.
- A record's details, or a group of a record's figures, is a `Panel` (see `panel.md`): inline, it's a card with the shared head, key facts and sections. Plain `Card` stays for forms and charts that aren't a record.
- Don't write the `card` class yourself, and don't draw a box with a class of its own (a border, a large radius and padding): use `Card`. `cardGuard.test.js` fails on both; the boxes still drawn by their own class are listed, each group with why, in `cardGuard.baseline.json`, which may only shrink.
- A toned box (info, warning, danger) is a `Callout`, not a card.
- **No box inside a card for its own sake.** Two halves of a form (Compare's two sides) sit straight on the card, a `border-subtle` hairline between them; a group that needs a frame is an inner box (white), never a grey panel. A shared part that draws its own box (`Panel.Facts`) inside a box already (a Diagnostics check) shows its rows ruled top and bottom, without the sides and radius.
- **One inner radius: `radius-lg` (12px).** Every box inside a card or a pane takes it: an inner Card, a table's or a list's scroll frame (the dataset picker, a data preview, a lifetimes table, a picker list). `radius-md` (6px) stays for what isn't a box: controls, chips, menus, a `Callout`, a code block.
