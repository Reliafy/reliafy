# List page

The one template for a section's landing page and its children's list pages (Models › Non-repairable, Data, RBDs, RCM studies…): a header, at most one starter, then the list. All of it is in `frontend/src/components/SectionPage.jsx`. A list that can't be a `SectionList` (its rows come from the server a page at a time, it groups rows under headings, it opens a row in place) still uses its bar, `SectionToolbar`, and the same table and phone rows (below). Where the pages stand is job 32 in `consolidation.md`.

## The parts, top to bottom

1. **`SectionHeader`**: the page's `PageHeader` with the section's words. Title; the purpose (up to two lines, its full text on hover) with the page's help after it (`HelpLink`: "Take the tour" when the section has a walkthrough, else "Read the guide"); the main action ("New …") top right, any secondary actions before it, a ⋯ `menu`. On a child page its menu entry shows above the title as a linked crumb (`section`, the entry's id in `navigation.js`); a section's own landing page has none. It also sets the top bar's "?" to open this page's guide.
2. **`SectionStarter`** (optional, at most one per page): a banner with an icon, a bold title, one muted line, an optional quieter line of a standard's vocabulary (`terms`), and a "Start →" link or button (`cta`). For a way in that isn't "New …" (the RBDs' safety starter).
3. **`SectionList`**: the section's full list, on the page (not in a card):
   - **The bar**, `SectionToolbar` (below): the count ("12 models", or "3 of 12 models" while filtered), tag chips that filter (`tagsOf`: a row must have every chip that's on, with Clear), then at the right the type filter (`types` with `typeOf`: an "All types" `ListFilter`, shown only when two or more types are present) and the search (`ListSearch`, matching `fields(row)` and the id).
   - **The table**: one shared `table` in a `lib list-rows` wrapper; `head` gives the `<th>` cells and `render(row)` each `<tr>`. Rows come in two groups, "Yours" then "Samples" (`SampleGroups`, with the band headers only when both are there). Each row's name is the row's link (`lib-name`), and it ends with one ⋯ (`RowActions`; see `ContextMenu.md`).
   - **States**: `Loading card` while `rows` is null; `LoadFailed` with Try again when the read failed (`loadError`, `onRetry`), never "Loading…" under it; when there are no rows at all, `SectionEmpty` (an `EmptyState`: what goes here, the main action, and the two ways in: the samples, or the guide); when a search or filter matches nothing, one quiet "Nothing matches." line under the table.
4. Anything else the section offers (a saved-run list, a second table) goes after the list, as a `Section` with `className="ruled section-more"` and `headingLevel={2}`: a hairline a card's gap under the first list, the heading, an "All … →" link at the head's right if it has one (`link quiet sm section-all`, in `aside`), then its own `SectionToolbar` (the count at least) and the same `lib list-rows` table with ⋯. Reports (Saved analyses, Shared links), Forecasts (Position classes) and RCM studies (On your asset tree) are built this way. Never a titled `Panel` or a `Card` round it.

## Props

- `SectionHeader`: `section`, `title`, `purpose`, `help` (`{walkthrough?, guide?}`), `primary`, `actions`, `menu`, `children` (under the meta line).
- `SectionStarter`: `icon`, `title`, `body`, `terms`, `to` + `state` (a link) or `onClick` (a button), `cta` (default "Start").
- `SectionList`: `rows`, `noun` (`[one, many]`), `fields`, `types` + `typeOf`, `tagsOf`, `head`, `render`, `empty` (`{title, body, action}`), `help`, `placeholder`, `className` (on the `lib` wrapper), `initialType` (a link's `?kind=`), `loadError`, `onRetry`.
- `SectionEmpty`: `title`, `body`, `action`, `help`.

- `SectionToolbar` (`components/SectionToolbar.jsx`, re-exported from `SectionPage.jsx`): `count`, `start` (things that sit right after the count: tag chips, a List / Structure switch), `children` (the filters, at the right before the search), `search` (`{ value, onChange, placeholder, label? }`), `className` (layout only). `countText(shown, total, [one, many])` writes the usual count.
- `ListFilter`: `label` (its accessible name, "Type", "Status"), `value`, `onChange`, `options` (`[{ value, label }]`, the "show everything" choice first with value `""`); `searchable` as `Select`'s, for a long list to find one in (every asset and place).

## The bar: `SectionToolbar`

One row: the **count** at the left, then `start`, a gap, then the **filters** and the **search** at the right. On a phone the count takes a row of its own and the search the full width. Every list page and every list in a tab uses it, through `SectionList` or on its own (an answer line above the list, `maint-answer`, and tabs between lists sit above the bar). Its classes (`tablebar`, `section-tablebar`, `section-type-filter`) are written only in `SectionToolbar.jsx`; its look is in `SectionList.css` (the base `.tablebar` rules in `index.css`). `sectionListGuard.test.js` fails on a hand-built bar or a page's own variant of it.

## One type filter: `ListFilter`

A list filters by type, kind or status with **one drop-down**, `ListFilter` (a `Select`): the first choice shows everything and says so ("All types", "Every kind", "Active and paused"). It sits at the right of the bar, before the search.

- **Tag chips** (`tagsOf`) are for what a row holds, where several can be on at once ("Covariates", "Repairable"); they sit right after the count.
- **`SegmentedControl`** switches a view (List / Structure), never filters a list. A filter with two or three fixed choices is still a `ListFilter`, so every list's filter is in the same place and looks the same.
- A filter that isn't a type (a place, a horizon, "Show all") goes in the bar's `children` too, before the type filter.

## The table

- **The row's name** is the first cell: `RowLink` (it is the `lib-name`), its chips beside it, any quiet line under it (`text-muted sm`); a name that opens in place (a position class's forecast) is a button, `link quiet lib-name` (see `Link.md`). Either way it is in the text colour at weight 500, the accent and an underline only on hover or focus (`table.css`): never link blue, never grey.
- **Status in a table is a `Chip`**, never grey text ("Active", "Paused", "New", "3 supported"; see `Chip.md`). The tone means something (warning for a caveat, danger for late), neutral otherwise.
- **The last cell is the row's ⋯** (`RowActions`).
- Columns that can go on a phone are `lib-opt`. A list under 720px of its own width (a container query on `list-rows`: a 768px window, the menu folded) leaves them out too, so the name, the key figures and the ⋯ stay on screen. A row's compare box (a `Checkbox` picking rows) is the first cell, `td.lib-pick`. Group rows (`tr.lib-group`: Yours, Samples, Late, a package's tasks) head the rows under them.

## On a phone: one row look

At 720px and under, a `list-rows` table is a list. Each row is **the name** (the first cell, or the one after `lib-pick`) on its own line in the text colour; **one meta line** under it, every other cell that isn't `lib-opt`, in order, joined by " · " and wrapping like a sentence (a cell that is only a number, or a date that could be read as another, says what it is with `data-label`: "Positions 4 · Items 9", "Next due 14 Jan"; a cell with nothing to say, a dash or "None", takes `is-none` and is left out); and **the ⋯** at the right, centred on the row (the compare box at the left, where there is one). A tap on the row opens it. A page whose phone row needs words the cells don't have (Orders: "18 days late · North depot") draws the same look itself (`maint-cards`: the name, a meta line and the ⋯).

## Rules

- Every list page is `SectionHeader` + `SectionList`; a list that can't be one uses `SectionToolbar` and the same table. Never a hand-built `tablebar`, count, search row or "Yours / Samples" split.
- The table sits on the page, not in a card or a titled `Panel` (Models, Data and RBDs are the reference). `sectionListGuard.test.js` fails on a `<table>` or a `SectionList` inside a `Panel` (or a page's own wrapper of one) on a page with a `SectionHeader`, or in a component it imports.
- One type filter, the drop-down (`ListFilter`); tags are chips. Not a segmented control, not a row of type chips.
- The row name is the link; the row's actions are its ⋯; a double-click or Enter opens the row (README, "A list row's actions"). Status is a chip.
- On a phone each row is the name, one meta line and the ⋯ (`list-rows`), never a table to scroll sideways.

Source: `frontend/src/components/SectionPage.jsx` (`SectionHeader`, `SectionStarter`, `SectionList`, `SectionEmpty`, `ShowMe`), `SectionToolbar.jsx` (`SectionToolbar`, `ListFilter`, `countText`), `SectionList.css`; guard `sectionListGuard.test.js`; `frontend/src/components/LibRows.jsx` (`SampleGroups`, `RowActions`). 34 pages use `SectionHeader` and 15 `SectionList` (December 2026).
