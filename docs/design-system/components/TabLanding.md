# TabLanding

An Explorer tab's empty state for the position picked: a heading that says there's nothing here yet, one line on what the tab's records are for, the ways to add the first one, and the tab's guide. An empty tab never shows only blank column headers.

`TabLanding` and `SectionEmpty` are to grow into the one `EmptyState` (planned); until then use one of them, never a new empty class. See `../consolidation.md` (role 4).

## Props

`title` ("No missions here", "No model on Pump 1 yet"), `children` (the line under it), `actions` (`[{id, label, onSelect, primary, disabled, reason}]`, the buttons), `none` (the words shown in place of the buttons when nothing can be added here, saying why), `guide` (the guide's slug, for Read the guide), `className` (the tab's own name for it, for tests).

## Placement and look

- Where the details would be: beside the table (the Models tab), or across the table area (the Missions tab, where the table has nothing to show).
- A `card` (`radius-lg`, `space-6` padding), at most 68 characters wide. Heading `heading-sm` (16/24, 600); the line `body` in `text-secondary`; `space-3` between them. The card sets `body` (14/20) itself, so a line or a form inside it (Add a life model…) is never in a larger type than its fields.
- Its buttons and text wrap: it never makes the page wider than a 400px phone.
- Buttons in a wrapping row, `space-3` apart, then Read the guide as a link. At most one primary (the usual way to add); the rest secondary. More ways than two or three stay in the row's ⋯ menu, and the line says so.
- A disabled action keeps its reason as the tooltip, as in the row menu.
- Not on a phone where the tree is the screen: the row's ⋯ menu has the same actions there.

Source: `frontend/src/components/TabLanding.jsx` and `TabLanding.css`; used by the Explorer's Missions tab (`MissionTable.jsx`, `MissionsLanding`) and Models tab (`AssetExplorer.jsx`).
