# TreeTable

The Explorer's tree with a tab's columns beside it: one scroll, one set of rows, the tree as the first column. In code it is `TreePane` (`components/TreePane.jsx`) given `tree.table`; the page (`AssetExplorer`, its parts in `features/explorer/`) holds the state. `TreePane` takes its props in seven groups (`pane`, `tree`, `rows`, `tools`, `arrange`, `pin`, `slots`: the comment over it says what each holds). The RCM, FME(C)A, Maintenance tasks, Measurements, Modelling and Missions tabs use it. On the other tabs (Summary, Failure reports, the Maintenance and Monitoring views drawn in the panel) the same `TreePane` draws the plain tree, with the same row menu.

The tree pane and a tab's table are the same tree, not two: what's open, the row picked, a pin and a focus carry from tab to tab in the same arrangement.

## Rows

- Each position (or place) has the tab's own rows under it: its functions and failure modes, its tasks, its measuring points, its models, its missions. Each level rolls up what's at and below it.
- A position's tag is said quietly after its name ("Transfer pump 2 P-302"), unless the name already has it (`rowTag`, `assetTree.js`): it's what the plant calls it. It takes the place of the "in …" below.
- A position, place or item whose name another row of its kind has too (a "Hydraulic pump" in each of four rigs) says the row it sits in after its name, quietly: "in Rig 2" (`markTwins`, `assetTree.js`). A name used once says nothing more.
- A click picks a row and opens its details beside the table; a double-click (or Enter) opens them across the table, with "Back to table" and Esc to return (`expanded`, `onExpand`, `onCollapse`). Which rows do is one rule, `opensWide` (`explorerRcm.js`): see `TablePane`.
- **With a row's details beside the RCM's table, the columns they already say give way**: Failure effects and Consequence go until they close, and Decision, Task, Interval and Evidence check (once evidence is linked) read whole, the tree column trimmed to make the room (`tableCols` `beside`, `treeBeside` in `explorerRcm.js`). A set somebody chose in Columns…, and a tree width they dragged, stay. A click on a cell that a double-click edits waits for the second click before the details open, so nothing moves under the pointer.
- **A count that asks for work goes to it**: "2 to decide" on a row of the RCM table opens the way down to the first failure mode with no decision and its details (`firstToDecide`).
- In the tree column the name wins: what follows it ("in Pump", "on Motor", "Then, if found: …") is cut short first, all of it.
- A member of a redundancy set carries its badge ("1 of 2", "Standby set") after the name and the tag, only where there's room for all three: it shows whole or not at all, and the name's tooltip says the set either way. Two pumps told apart by their last word must not both read "Cooling water …".
- A cell is one line: a second line would be cut in half. More than fits goes after the first words and into the cell's tooltip.
- **The first time the Maintenance, RCM or FME(C)A tab opens on a row, the tree opens down to the tab's own rows** (its tasks, its failure modes) when that shows 40 rows or fewer, so the table isn't empty beside a closed tree. Once for each row and tab: what's opened or closed after that is the person's (`explorerOpenDown.js`).
- **A column's heading and a level's roll-up are never cut:** its least width (`min`) holds both. Where the full label is too long for the narrow table, `head` is the short heading ("Action" for Recommended action); the tooltip, the Columns menu and the exports keep the label.
- In a table whose cells are typed in one after another (the FME(C)A tab: `clickEdits`), a click on a cell of the row already picked edits it; a double-click does too. A row of cells copied from a sheet pastes across (`onPasteRow`), every one checked before any is written.
- On a tab with no table (the plain tree of the Summary tab), work that belongs in the table's room takes it with `TreePane`'s `slots.sideWide` (a product's Apply to built items…): the side widens as an expanded panel does, the tree kept beside it.
- A task's extras (Maintenance) are rows under it, only when set: "Labour · 1.5 h mechanic", "Part · Spindle kit × 1", "Cost · $40 each time" (`taskExtras.js`), each with a quiet dot. They aren't tasks: no roll-up counts them, they take no pick or filter, and a click opens the task's details at that fold-out (`?msec=`). A work package has its tasks' extras together under it the same way ("Labour · 3 h fitter", "Cost · $120 a visit"); a click opens the package.
- A work package's row (Maintenance) has no tasks under it (only its tasks' extras): its tasks show under their own positions only (their Packaged cell names it), and its details list them, each name picking the task in the tree.
- No forecasts in the tree (Derryn, 23 Nov 2026): quick one-off work lives in the left menu's tools, the saved work in the Explorer. A row's **Open in ›** opens a tool filled in from it (see `ContextMenu`).
- A parent row's roll-up runs across the columns (`rollupOf`). `rollupLead` names columns it keeps as cells before the roll-up, drawn by `renderLead`: the Maintenance tab's **Next due** comes first, and a level shows the soonest next due at and below it.
- A column with `sort` sorts from its header: a button, with ▲ or ▼ and `aria-sort`. `sortWords` names its two orders (Next due: "soonest first", "latest first"); a third click goes back to the tree's order. Each level's rows sort among themselves (tasks, then packages, then positions), blanks last either way.
- A cell that can't be known is a dash with why in its tooltip, never a value made up to fill it (Next due: no record of when a task was last done).
- Columns filter from their headers (`ColumnFilter`); a table that acts on several rows lets you pick them with no row checkboxes: click, Shift-click a range, Ctrl/⌘-click to toggle, Space and Shift+arrows, **Select** on a phone (`table.multi`, see `ColumnFilter`).

## Focus and Pin

Two different things, in every row's menu (`ContextMenu`) on every tab, with the same words. Both sit in the menu's general section: **Focus ›** (one entry; its submenu holds the items below and Clear focus) then **Pin this branch**.

- **Two sections, each under a small label** (a `heading` item in the submenu: not an item, the arrow keys pass over it), a line between them:
  - **What** — the kinds of row the open tab's table has inside this row, one item each, opening the way down to them and leaving them closed: Focus tasks, Focus packages (Maintenance); Focus functions, Focus failure modes, Focus tasks, then Focus on incomplete rows (RCM); Focus functions, Focus failure modes (FME(C)A); Focus measurements (Monitoring); Focus models, Focus missions (Models). Only the kinds that are inside the row. A tab with no kinds (Summary, Operations, the plain tree) has **Focus here**: everything in the row opened. (`treeIsolate.js` `FOCUS_KINDS`, `focusKinds`, `isolateKindOpen`.)
  - **Depth** — "1 level", "2 levels", … only as deep as the row goes (`levelsBelow`; 5 at most).
- A row with nothing inside it has only **Focus here**, with no labels.
- The other branches stay on show, closed: nothing is hidden.

Focus never pins, and never changes the address. After a focus, rows open and close by hand as usual.

Which rows offer Focus: positions, places, items and classes with something inside them, the RCM and FME(C)A rows, and a tab's own rows that have rows inside them (a model with its Strategy row, a mission with its phases). A tab's leaves (a task, a measuring point) don't: their level's Focus here shows them.

### The way back

While a focus is on (`pin.focused`: `{name, onClear}`):

- The tree column's header says **Focused: <name>** in the accent pill (the look of the filter's pill) with a **Clear focus** button. On a phone (no column headers) the pill sits on its own line under the search box.
- The tree's ⋯ menu has **Clear focus** at the top (beside Show whole tree), and every row's menu has Clear focus after its Focus items.
- Clear focus opens the tree as it was before the first focus (focusing again moves the focus; Clear still goes back to the start). The row picked stays picked.
- A level chosen for the whole tree (the ⋯ menu's levels, Close everything, Reset) ends the focus. A focused row that leaves the tree (deleted, outside a pinned branch) ends it too.

### With the other tools

- **Column filters:** a focus decides what's open; the filters apply inside it. A filter on keeps the way down to its matches as usual, and the filter's values come from the rows open, so focusing a branch narrows the values offered to it.
- **Multi-select:** focusing closes branches, so picks in them leave (picks off screen are dropped, as for any close).
- **Details:** a focus doesn't close the details beside or across the table; the focused row is picked and brought into view.
- **Open in › and the tab's own actions** stay in the same menu, in its middle section, after Focus › and Pin (the general section) and before the one destructive item.

## Look

- Rows are 30px tall on a wide screen (56px with two lines on a phone: the 40px first line, its touch targets, then a 16px meta line whose descenders clear the row's edge), indent 16px a level, the tree column sticky at the left with a `border` right edge.
- The arrangement switch (Positions / Locations / Classes, `ArrangeSwitch`) sits on the pane's title line. Where the tree pane is under 420px (its default 320px, and a phone) its words go to `fs-12` with tighter padding and the title gives way first (over 14 characters, a product's name, it takes two `fs-12` lines in the same 32px; longer still it is cut short, whole in its tooltip): a choice is never an icon alone, and the switch never takes a second line (the tree keeps its rows).
- **What was just done is said in the heading's one line**, beside the way up, which folds behind "…" to make room. One too long for the line (an import's list of what it added) is cut short with **Show all**, which opens it whole as a toast until it's dismissed. Never a toast nobody asked for over the rows.
- **The bar over the tree is 48px on every tab, so the pane title beside it never moves.** On a wide screen the title, the switch and the fold button share one line, and under them one line across the cell, cut short with the whole text in its tooltip: a message (an error, the filter's matches) or else the locked switch's reason ("Tasks are by position on this tab", short enough to fit at any desktop width). Never a second or third line that grows the bar. On a phone the reason takes the same one line under the title and the switch, cut short with its tooltip, its room kept on every tab (the phone's messages stay under the search box), so the tabs, the search box and the tree don't move when a tab locks the switch.
- **A narrow heading over the columns** (under 560px of its own width, a container query on `tt-headslot`: a 768px window, or the menu open at 1024px): the name takes its own line, whole, its roll-up wrapping under it, and the tab's actions, the ⋯ and Full screen go on a line under it at the right. The bar grows there rather than anything running off the edge; at a desktop width it stays the one 48px line.
- **Cut text always shows an ellipsis, with the whole text in its tooltip** (truncation may use a `title`): column headings (`tt-h-lbl`), a cell's text, a link in a cell (one line, never wrapping out of its row), a heading's roll-up and the link at its end (each cut on its own, never the link clipped away whole). The tree column's heading and the "Shift/Ctrl-click: select several" hint are two spans a gap apart; the hint gives way first.
- On a phone there's no empty state beside the tree: a tab's main add action for the picked row goes on that row's second line as a `link` button (the Models tab's **Add a life model…** on a position with no model of its own).
- The look is the one every table shares (`Table`): the header band, row height, hairlines, hover and selected row read the `--table-*` variables in `src/table.css`, so a change there changes both. The header row is `bg-subtle`, `fs-12` at 600 in `text-secondary`. Pills in it (Pinned, Focused, Filtered by) are `accent-subtle` with an `accent-border`, `radius-full`, `fs-12` at 500 in `accent-text`; they cut short with the whole text in the tooltip.

## A question under a row (the plain tree)

- **`tree.ask` ({key, node}) puts one question in a gap under a row** (`TreeAsk.jsx`: "Backs up Controller?" with **Either will do**, **Standby**, **No, both needed** as small secondary buttons and a × to leave it unanswered). The Summary tab's plain tree only, never a tree-table. The gap is a whole number of rows (two, three where the tree is under 360px or on a phone), the rows after it move down by it, its content wraps inside it, and it is `accent-wash` with the row line under it. One question at a time.
- **`tree.fresh` (a set of keys) marks rows just added** (`is-new`: `accent-wash`, the picked row's own fill wins). The Explorer passes the ones under the row picked, so after **New position inside** the parent stays picked and the new rows show where they went.
