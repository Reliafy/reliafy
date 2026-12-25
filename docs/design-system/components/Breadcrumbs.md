# Breadcrumbs

The one breadcrumb: the way up to where you are, each step a link or a button, "/" between them, 13px `text-secondary` at 500; a step darkens to `text` and underlines on hover.

`PageHeader` draws it above every page title (its `crumbs` prop). Use `Breadcrumbs` on its own only where there's no page header to host it: a pane inside a page. Today that's the Explorer panel's heading (`SlimHeader` in `TreeDetail.jsx`, small and on one line) and the RCM worksheets' "in …" way up for a row (`RcmWorksheet.jsx`, `RcmStudyWorksheet.jsx`).

## Props

- `items` — `[{ key?, label, to?, onClick?, title?, ariaLabel? }]`. With `to` the step is a link, with `onClick` a button, else plain text. Falsy entries drop out, so `cond && {…}` works.
- `label` — the navigation's name: "Breadcrumb" (default), "Inside" for a row's way up.
- `lead` — a node before the first step, with no "/" after it (the RCM's "in").
- `size` — `"sm"`: 12px with no space under it, for a pane's heading.
- `fit` — `"wrap"` (default) wraps onto more lines; `"fold"` keeps one line with whole names, only the nearest cut short, and clips, so the caller can measure what doesn't fit (`components/useFoldedCrumbs.js`) and fold the steps above into a first "…" step. In the RCM worksheet's way up "…" shows them all, wrapped; in the Explorer's heading, which can't grow, it goes to the nearest one folded and its tooltip has them all. Never cut every step short ("Hi… / High…" says nothing).
- `title` — the tooltip on the whole breadcrumb (the full way up).
- `ref` — forwarded to the `<nav>`.

## Rules

- The steps are parents only; the page's or panel's title names where you are.
- It's a `<nav aria-label>` holding an `<ol>`, the "/" hidden from screen readers.
- On a phone each step's hit area grows to 44px without moving the layout, except in the Explorer's fixed-height heading row (`sm` + `fold`).
- Never hand-build one (`crumb`, `crumb-link`, or the retired `tt-crumb`, `rw-crumbs`, `rsw-crumbs`). `crumb-link` is the step's own class, not a small link button: that's `Button variant="link" size="sm"`. `headingsGuard.test.js` fails on all of these.

Source: `frontend/src/components/ui/Breadcrumbs.jsx`, `Breadcrumbs.css`.
