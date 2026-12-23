# Table

Every table in the app looks like the Explorer's tree table (`TreeTable`): a grey header band in caption type, 13px rows 30px tall with a hairline between them, a blue tint on hover and on the selected row with an accent bar down its left edge, and chips sitting in the cells. Derryn, 2 Dec 2026: the tree table is the reference; every other table follows it, and the tree table itself doesn't change.

It is a set of classes, not a component: `frontend/src/table.css`. The tree table's own rules (`views/AssetExplorer.css`, `components/RcmWorksheet.css`) read the same variables, so there is one source for the look. See `../consolidation.md` (role 3).

## Which table

- **Record table** (`table`): a list of things. Names left, a quiet header, a row usually opens its record. Assets, saved RBDs, work orders, parts, team members.
- **Numbers table** (`table table-numbers`): figures to compare. The first column is the label (left); every other column is right-aligned with tabular digits, so the figures line up. Results, parameters with their intervals, importance measures, costs by block.
- **Compact** (`table-compact`, with either): the denser rows (26px) for a small table inside a panel or a card section, such as a model's parameters or a check's figures.
- **A tree with columns** is `TreeTable` (`TreePane` given `table`), never a `table` with hand-made indents: it brings folding, Focus, Pin, column filters and the details beside it.

A `table` in a record table can still have a column of figures: mark it `num`. A numbers table can have a second text column: mark it `lbl`.

## Classes

| Class | On | What it does |
|---|---|---|
| `table` | `<table>` | The one look: header band, row height, hairlines, 13px text, cell padding (12px at the outer edges, 8px between). |
| `table-numbers` | `<table>` | Tabular digits throughout; every column after the first right-aligned and kept on one line. |
| `table-compact` | `<table>` | 26px rows. |
| `table-sticky` | `<table>` | The header stays put while the rows scroll under it (inside a scrolling box). |
| `table-pin` | `<table>` | The first column stays put while the rest scrolls sideways under it, so a phone reads each figure beside its month. Inside a `ScrollCue`; for a short first column (a month, a name), never one that takes most of a phone. |
| `num` | `<th>`, `<td>` | A column of figures: right, tabular digits, one line. Put it on the heading too. |
| `lbl` | `<th>`, `<td>` | A text column in a numbers table that isn't the first: left. |
| `tfoot` (element) | `<table>` | A totals row ("In all"): bold, a line over it. No class needed. |
| `th-unit` | `<span>` in a `<th>` | The column's unit (or level) on its own line under the heading: "Failure rate" / "per million hours", "Lower" / "90% two-sided". |
| `cell-range` | `<span>` in a cell | A figure's interval (or a row label's unit) on its own line under it: "2,433" / "(2,426–2,440)". For a table of several figures with intervals, so the columns fit beside a panel and on a phone. Add `text-muted sm`. Designs side by side (`designs-box`) wrap their cells on a phone, so an interval never widens the column past its figure. |
| `is-clickable` | `<tr>` | A row that opens something: pointer, the hover tint, a keyboard focus ring drawn inside the row. Give it `onClick` (and a link or `tabIndex` for the keyboard). |
| `is-selected` | `<tr>` | The row picked: `accent-subtle` with the 3px accent bar on its first cell. `aria-current="true"` draws the same. |
| `is-highlighted` | `<tr>` | The row the arrow keys are on in a picker (the hover tint). |
| `table-scroll` | a wrapper `<div>` | A wide table scrolls sideways inside it, never the page (`maint-scroll` and `ScrollCue` do the same with their own extras). |

Only rows marked `is-clickable` take the hover tint: a row that opens nothing doesn't pretend to.

### List cells

A record table's own pieces, also in `table.css`:

| Class | On | What it does |
|---|---|---|
| `lib-name` | the name (`a`, `span` or `div`) in the first cell | The row's name at the table's 13px and the row-label weight (500, as a body `th`), its chips wrapping under it. As an `a` it is the row's keyboard link: no link blue, the accent and an underline on hover and focus. |
| `lib-acts` | a `div` in the last cell | The row's icon actions (Open, Delete…), right-aligned 28px squares with the hover tint; `control-lg` on a phone. |
| `lib-group` | a `tr` holding one `th colSpan` | A group heading inside the rows (one "Samples" over the shared samples): the header band again. |
| `lib-opt` | `th` and `td` | A column a phone leaves out (under 720px): the row still opens the record with everything in it. |

A table that needs a rule of its own (a column's width, a phone layout that turns rows into cards, cells that wrap and read from the top) puts it on the box round the table (`.reg-list`, `.rt-list`, `.pk-grid`) or on a cell or `col` class, never a class on the `<table>`: the guard counts those.

## Look

The values are variables in `table.css` (on `:root`), built from the design tokens, and the tree table reads them too:

- Header: `--table-head-bg` (`bg-subtle`), `--table-head-text` (`text-secondary`), `--table-head-size` (`fs-12`) at `--table-head-weight` (600), a `--table-head-line` (`border`) under it.
- Rows: `--table-text-size` (`fs-13`, `lh-13`), `--table-row-h` (30px; compact `--table-row-h-compact`, 26px), a `--table-row-line` (`border-subtle`) between them, none under the last.
- Cells: `--table-cell-pad` (`space-2`) between columns, `--table-cell-pad-first` (`space-3`) at the outer edges.
- States: hover `--table-hover` (`accent-wash`), selected `--table-selected` (`accent-subtle`) with `--table-selected-bar` (a 3px `accent` inset).

Change a value there, never in a table's own rule. Every rule is written with `:where()`, so it weighs a single class: a table's own class can still set a column's width or keep a cell on one line.

## Content

- Figures follow `format.md`: a bound in a cell is the row form ("980–1,450 h · 90% two-sided"); a column whose every cell has the same level says it once under the heading (`th-unit`).
- Units under the heading, not in every cell.
- A cell with nothing to show is a dash with why in its tooltip, never a made-up value.
- Status in a cell is a `Chip`.
- **A column's help is a `ColumnTip`** after the heading's words (`<th>Order <ColumnTip about="Order">Number of basic events in the cut set</ColumnTip></th>`): the "?" `Tip`, its words on press. Never a `title` on the `<th>`, which a phone and a keyboard never show. A `title` on a heading is only for a heading cut short or shortened (the whole name). See `ColumnTip.md`.
- On a phone a wide table scrolls inside its card (`table-scroll`, `maint-scroll` or `ScrollCue`); the page never scrolls sideways.

## Don't

- Don't add a new `*-table` class for a look: `tableGuard.test.js` fails on a new one, and on the retired base styles `lib-table`, `calc-table`, `mini-table`, `ml-params`, `preview-table` and the row class `lib-row`.
- Don't right-align a label column, or left-align a column of figures.
- Don't put margins on a table; space it from what's around it with the layout it sits in.
