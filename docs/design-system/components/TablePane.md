# TablePane

What fills the Explorer's table area, the tree kept beside it. Two things use that room, by one mechanism in `views/AssetExplorer.jsx` (`expanded` / `wideDetails`: the table's columns give way and the details or the pane take their room):

- **A row's details, across the table** — the panel that opens beside the table on a click (a task, a work package, a measuring point, a model, an RCM or FME(C)A row, a position's RCM or criticality panel), widened. Its head carries **Expand the details** (⤢) beside, and **Back to table** (⤡) across; `is-expanded` on the panel. These details are the shared `Panel` (side and wide modes, see `panel.md`), which draws the head and runs Esc.
- **Work in the table's room** — `components/TablePane.jsx`: Fit a life model…, Add a prediction…, the RBD builder, Optimise…, Package the tasks…, New mission… and a mission (its setup, phases and answers), and a product's Apply to built items… and New revision… (`DesignApplyPane`: the design's changes and the items in two ticked tables, Check (dry run), then Apply; Follow the design again opens in the same pane, in place of the tables). Outside the Explorer, the Organisation page (local accounts) uses it the same way for Add a person and a person's new sign-in: it replaces the people table at its full width, × or Esc back to the table, and on a phone it takes the screen. A spreadsheet import is one too ([`ImportPane`](ImportPane.md)): Import worksheet… and Import maintenance plan… in the Explorer's table room, and an RBD from an Excel workbook in place of the RBD list. A heading saying what it does and for which position, × to go back (Esc does the same). On a phone it takes the screen, with ‹ Back.

## Double-click opens it across the table, everywhere (Derryn, 23 Nov 2026)

- **A single click** picks the row and opens its details beside the table.
- **A double-click** (or Enter, or Open in its menu) opens them across the table, the tree kept beside them.
- **Esc, or Back to table**, puts them beside the table again; Esc once more (or ×) closes them.
- **One rule decides which rows**: `opensWide(r)` in `explorerRcm.js`, read by `TreePane`'s row double-click. Never a per-table list. A row kind whose details open beside the table goes in it (`WIDE_KINDS`, or `opensPanel` for the RCM's rows and positions); its tab's `table.onOpen` opens its details with `setExpanded(true)` on a wide screen; its side panel takes `expanded`, `onExpand`, `onCollapse`, shows ⤢ / ⤡, and its Esc collapses before it closes.
- **A cell edited in place keeps its double-click** (an RCM worksheet cell, a name being edited, a measurement input): `TreePane` skips fields, buttons, links, the chevron and `.rw-c` cells, so the row's double-click applies on the rest of the row.
- **A phone has no "across"**: the details are a sheet that takes the screen, edge to edge, with no margin of its own. `TablePane.css` sets both for `rw-panel` too, so a pane outside the Explorer needs no rule of its own.

Rows that open nothing beside the table have no double-click: a position on the Maintenance, Monitoring, Models, Missions and Operations tabs (it's picked; its tabs above the table are its details), a heading row. The Summary tab is the plain tree, not a table: its panel is beside the tree, with no table to cover.

## A form in the pane

A form here (Add task, New mission, Package…) puts its submit in the footer. While a required field is empty the submit is greyed and the footer says why as a muted reason ([`Reason`](Reason.md)); the field's red error waits until the user tries to submit or edits that field. Never red the moment the pane opens.

## Props (TablePane.jsx)

- `title`, `subject` — "Add a prediction · Controller".
- `busy` — saving: × is disabled.
- `headingRef` — focused when it opens.
- `actions` — more in the heading, before × ("Open full page").
- `closeLabel` — ×'s name, when "Close <title>" doesn't read ("Close the RBD").
- `bare` — no heading row on a wide screen: the work puts × and its actions in its own toolbar (the RBD builder). The heading stays for screen readers and focus; a phone keeps the row, for ‹ Back.
