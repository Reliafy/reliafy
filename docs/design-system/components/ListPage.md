# List page

The one template for a section's landing page and its children's list pages (Models › Non-repairable, Data, RBDs, RCM studies…): a header, at most one starter, then the list. All of it is in `frontend/src/components/SectionPage.jsx`. This guideline says what's there today; the pages not on it yet are job 32 in `consolidation.md`.

## The parts, top to bottom

1. **`SectionHeader`**: the page's `PageHeader` with the section's words. Title; the purpose (up to two lines, its full text on hover) with the page's help after it (`HelpLink`: "Take the tour" when the section has a walkthrough, else "Read the guide"); the main action ("New …") top right, any secondary actions before it, a ⋯ `menu`. On a child page its menu entry shows above the title as a linked crumb (`section`, the entry's id in `navigation.js`); a section's own landing page has none. It also sets the top bar's "?" to open this page's guide.
2. **`SectionStarter`** (optional, at most one per page): a banner with an icon, a bold title, one muted line, an optional quieter line of a standard's vocabulary (`terms`), and a "Start →" link or button (`cta`). For a way in that isn't "New …" (the RBDs' safety starter).
3. **`SectionList`**: the section's full list, on the page (not in a card):
   - **The bar** (`tablebar section-tablebar`): the count ("12 models", or "3 of 12 models" while filtered), tag chips that filter (`tagsOf`: a row must have every chip that's on, with Clear), then at the right a type filter (`types` with `typeOf`: an "All types" drop-down, shown only when two or more types are present) and the search (`ListSearch`, matching `fields(row)` and the id).
   - **The table**: one shared `table` in a `lib` wrapper; `head` gives the `<th>` cells and `render(row)` each `<tr>`. Rows come in two groups, "Yours" then "Samples" (`SampleGroups`, with the band headers only when both are there). Each row's name is the row's link (`lib-name`), and it ends with one ⋯ (`RowActions`; see `ContextMenu.md`).
   - **States**: `Loading card` while `rows` is null; `LoadFailed` with Try again when the read failed (`loadError`, `onRetry`), never "Loading…" under it; when there are no rows at all, `SectionEmpty` (an `EmptyState`: what goes here, the main action, and the two ways in: the samples, or the guide); when a search or filter matches nothing, one quiet "Nothing matches." line under the table.
4. Anything else the section offers (a saved-run list, a second table) goes after the list, as `Section`s.

## Props

- `SectionHeader`: `section`, `title`, `purpose`, `help` (`{walkthrough?, guide?}`), `primary`, `actions`, `menu`, `children` (under the meta line).
- `SectionStarter`: `icon`, `title`, `body`, `terms`, `to` + `state` (a link) or `onClick` (a button), `cta` (default "Start").
- `SectionList`: `rows`, `noun` (`[one, many]`), `fields`, `types` + `typeOf`, `tagsOf`, `head`, `render`, `empty` (`{title, body, action}`), `help`, `placeholder`, `className` (on the `lib` wrapper), `initialType` (a link's `?kind=`), `loadError`, `onRetry`.
- `SectionEmpty`: `title`, `body`, `action`, `help`.

## Rules

- Every list page is `SectionHeader` + `SectionList`. Never a hand-built `tablebar`, count, search row or "Yours / Samples" split (13 copies are left in 9 files, job 32).
- The table sits on the page, not in a card or a titled `Panel` (Models, Data and RBDs are the reference).
- One type filter, the drop-down; tags are chips. Not a segmented control, not a row of type chips.
- The row name is the link; the row's actions are its ⋯; a double-click or Enter opens the row (README, "A list row's actions").
- On a phone the table scrolls inside its wrapper. The planned phone row (job 32's default) is the name, one meta line and the ⋯, as Orders does.

Source: `frontend/src/components/SectionPage.jsx` (`SectionHeader`, `SectionStarter`, `SectionList`, `SectionEmpty`, `ShowMe`), `frontend/src/components/LibRows.jsx` (`SampleGroups`, `RowActions`). 34 pages use `SectionHeader` and 15 `SectionList` (December 2026).
