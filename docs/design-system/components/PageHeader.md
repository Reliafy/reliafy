# PageHeader

A page's header: breadcrumb, the item's own name, one muted meta line, and actions on the right — one primary (the next step), the rest secondary, and a ⋯ menu that also holds "Copy ID".

## Props

- `crumbs` — `[{label, to | onClick}]`, the parents only; the title names the page. Drawn by `Breadcrumbs` (see `Breadcrumbs.md`).
- `title` — the item's name (`fs-24`, 600).
- `badges` — chips after the title (Sample, Shared, Unsaved).
- `meta` — one muted line (kind, unit, when saved).
- `primary` — the one primary button, if this view has a next step.
- `actions` — secondary buttons, shown before the primary.
- `menu` — `.ovm-item` buttons for the ⋯ menu (share, delete last).
- `id` — adds "Copy ID" to the menu.
- `children` — extra content under the meta line.

Always show the unit in the meta line.

Every page uses it: no hand-built `<header>` with its own `<h1>`, and no hand-built breadcrumb. A section's landing page uses `SectionHeader` (`SectionPage.jsx`), which is PageHeader with the purpose and its "Read the guide" link in the meta line. A pane inside a page that needs the way up uses `Breadcrumbs` alone.

The only pages with their own `<h1>` are the public site's articles and marketing pages, the sign-in pages and the FMEA print layout (`H1_EXEMPT` in `frontend/src/components/headingsGuard.test.js`, each with its reason). The guard fails on any other `<h1>` outside PageHeader. See `../consolidation.md` (role 8).
