# Card

A white card: the page's unit of content. Forms and results sit directly on it; don't nest grey panels inside.

`Card` renders `.card` — `bg-surface`, a 1px `border` border, `radius-lg` (12px), `space-6` (24px) padding, `shadow-sm`, `space-6` between cards.

`CardHeader` is the card's heading row:

- `title` (node) — `heading-sm` (16/24, 600).
- `subtitle` (node, optional) — `small` (13/20) in `text-secondary` under it (max 68ch).
- `actions` (node, optional) — buttons, a select or a figure on the right.
- `level` — heading level, 2 by default (3 inside a section).
- `id` — the heading's id (for a section's `aria-labelledby`, or a link to it).
- `headingRef` — a ref on the heading, which then takes focus (a view that opens in a pane).
- `spaced` — a heading that starts a later part of a card (after a chart, a table or a form): `space-5` above it, `space-2` below.

Every heading at the top of a card, or of a part of one, is a `CardHeader` (16px, 600); a titled group inside a form or a panel's body, with its content, is a `Section` (14px, 600, with a count, a tip and one small action). Don't give a heading a class of its own for its size or margins: `headingsGuard.test.js` ratchets the ones left.

Consumer provides the children. Don't put a card inside a card; use a `Section` to divide one.

A record's details, or a group of a record's figures, is a `Panel` (see `panel.md`): inline, it's a card with the shared head, key facts and sections. Plain `Card` stays for forms and charts that aren't a record.
