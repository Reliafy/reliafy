# PageHeader

A page's header: breadcrumb, the item's own name, one muted meta line, and actions on the right — one primary (the next step), the rest secondary, and a ⋯ menu that also holds "Copy ID".

## Props

- `crumbs` — `[{label, to | onClick}]`, the parents only; the title names the page. Drawn by `Breadcrumbs` (see `Breadcrumbs.md`).
- `title` — the item's name (`fs-24`, 600).
- `badges` — chips after the title (Sample, Shared, Unsaved).
- `meta` — one muted line (kind, unit, when saved).
- `primary` — the one primary button, if this view has a next step.
- `actions` — secondary buttons, shown before the primary.
- `menu` — `.ovm-item` buttons for the ⋯ menu (delete last). It opens leftwards, or rightwards where that would run off the screen, and stays within it (`OverflowMenu.jsx`). Share is a button in `actions`, not in here. A download with more than one form is a labelled menu in `actions` (`OverflowMenu` with `label="Export CSV" look="secondary"`), each choice with a line saying what it is.
- `id` — adds "Copy ID" to the menu.
- `children` — extra content under the meta line.

Always show the unit in the meta line.

## Layout

- **One title position.** A page's own header (`.app > .page-header`) always keeps its breadcrumb's line: empty (`.ph-crumb-space`) on a page with no parents, and hidden but kept (`visibility: hidden`) on a section's landing page at 900px and wider. So the title's top is in the same place on a list, a model, an RBD, an order and a package. The model page and the RBD page use `.app`'s top padding (`space-8`, `space-5` on a phone), not their own. A header inside a pane (the Explorer's) stays compact, with no empty line.
- **Actions on the title's line**, not the breadcrumb's (at 721px and wider), centred on each other.
- **One button height.** Every button in the header is `control-md` (`control-lg` on a phone, the touch rule), the ⋯ trigger (`.ovm-trigger`) included: it is `control-md` square, not 42px, so it never stretches the row.
- **"Read the guide"** (`HelpLink`, in a `SectionHeader`) sits on the purpose's first line (baseline-aligned), not halfway down a purpose that wraps; with no room beside it, it takes its own line, flush left. It is a `ghost sm` button, so `control-sm` (28px; `control-lg` on a phone): it belongs to the 13px purpose line, not to the title's row of `control-md` actions.

Every page uses it: no hand-built `<header>` with its own `<h1>`, and no hand-built breadcrumb. A section's landing page uses `SectionHeader` (`SectionPage.jsx`), which is PageHeader with the purpose and its "Read the guide" link in the meta line. A pane inside a page that needs the way up uses `Breadcrumbs` alone.

The only pages with their own `<h1>` are the public site's articles and marketing pages, the sign-in pages and the print layouts (the FMEA's, a failure report's) (`H1_EXEMPT` in `frontend/src/components/headingsGuard.test.js`, each with its reason). The guard fails on any other `<h1>` outside PageHeader. See `../consolidation.md` (role 8).
