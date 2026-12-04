# One component per job: what to use, and what to retire

A review of the frontend (December 2026) found the same job done by several hand-made class families. This page lists, for each job, **the one shared component or rule to use**, the duplicates to move off it, and where the work stands. It's the list the README's "One component per job" rule points at: before building any UI, find the job here and use what it names.

- **Status:** `done` (one way left, guarded or checked), `in progress` (being built now), `planned` (the target is agreed; the component or the move hasn't happened yet).
- **Planned components** have a guideline stub in `components/` marked "Planned: not built yet". Until one is built, use the nearest existing shared component and don't add another one-off.
- **Sizes** are rough: small (a few files), medium (tens of files), large (most of the app).
- When you touch a file that holds a listed duplicate, move that spot onto the shared component, or say in the PR why not.

## Order of work

1. **Number and bound formatting** (role 6). Different locales and bound wordings can show a wrong or misleading number, so this is a correctness issue and comes first.
2. **Quick merges:** loading (5), toasts (19), segmented and toggle groups (20), search boxes (23), and the maintenance trees (9, `NestedList`).
3. **Errors and empty states** (2, 4).
4. **Fields and tables** (1, 3).
5. **Then the rest**, in the order below.
6. **The December 2026 review's jobs** (27–38, the frame round the pages: phone faults, the page header, list pages, links, upgrade prompts, text, cards, hover-only reasons, tabs, swatches, breakpoints, buttons), each marked with the branch building it or "queued".

## Detail panels and card sections: `done`

- **Use:** `Panel` (built; see [`components/panel.md`](components/panel.md)). Every detail panel and card section is on it (December 2026).
- **Retired:** hand-built detail-panel heads, key-fact grids and card sections, and the old card family (`gof-card`, `gofh`, `gofr`, `gk`, `gv`, `gof-metrics-card`, `calc-rail-card`) with its CSS. `panel.test.js` fails if any of the family comes back.

## The jobs

### 1. Form fields: `done` (priority 4)

- **Use:** `Field` with `TextInput` / `TextArea` / `Select`, and `size="compact"` in a dense panel (built, December 2026: `control-sm`, 28px, with the label and help tightened). A number with a unit is always `QuantityInput` (fixed `unit`/`suffix`, or a `units` drop-down; `validate` checks as you type), or `InputGroup` for a non-numeric addon; a percentage is `PercentField`, now a `Field` round `QuantityInput unit="%"`. Guidelines: [`components/Field.md`](components/Field.md), [`components/QuantityInput.md`](components/QuantityInput.md).
- **Label placement (Derryn, 2 Dec 2026):** the label sits **above** its control everywhere, settings panels included; there is no label-left field layout. Dense panels use the `compact` size instead. Read-only facts in detail panels (`Panel.Facts`) keep their label on the left: they are not fields.
- **Stage 1, done (December 2026):** the field families `param-field` (RBD block dialogs and model pickers, now compact Fields), `dist-field`, `sg-field`, `rbd-cost-field`, `calc-row-label`, `ft-field`, `lsa-field`, `rsw-field`, `ds-field`, `fcd-field`; `PercentField`'s own "%" suffix; the hand-made unit spans `cov-unit`, `rbd-plan-with-suffix`, `xcn-unit`; and their CSS.
- **Guard:** `frontend/src/components/fieldGuard.test.js` fails on any retired class in a component or a stylesheet, and counts per file what stage 2 has left (`fieldGuard.baseline.json`, may only shrink): `login-field` uses, raw `<input>` (not checkbox, radio, file, hidden, range or colour) and raw `<textarea>` outside `components/ui/`.
- **Stage 2: done (December 2026).** `login-field` is gone; the guard's baseline keeps only four deliberate raw controls: the global search dialog's combobox, `ListSearch` itself, and the two chat message boxes.
- **Stage 2, models and data group, done (December 2026):** the 31 model, calculator and dataset files are at zero (new-model pages, the Calculator and its repairable, ALT, degradation, competing-risks and time-varying rails, Compare groups, per-demand, maintainability and reliability-prediction builders, the dataset modal and paste boxes). Calculator rails use compact Fields; times with a unit are `QuantityInput`; paste boxes are `TextArea className="paste-area"`. Retired with their CSS: `calc-cov`, `alt-use-field`, `ds-listfield` / `ds-listinput` / `ds-flabel`, the label-left `model-chars-input .calc-t`, and the own looks of `calc-t-input`, `fit-save-name`, `compare-label`, `cov-formula input`, `pd-batch input`, `paste-area`.
- **Stage 2, RBDs and missions group, done (December 2026):** The RBD Calculator, Design, Targets, Fault tree, Outage history, Phases, Save, load-sharing, common-cause, crews, capacity, production, covariate schedule, maintenance plan, repairs and "What to improve" forms, the Explorer's mission and redundancy panes and the fault-tree editor: every field is a `Field` with a shared control (times with the diagram's unit are `QuantityInput`), table cells are compact `TextInput`s with an accessible name, and their hand-made input CSS is gone. Baseline zero for those 23 files.
- **Stage 2, maintenance batch, done (December 2026):** the maintenance and RCM forms (33 files) are at zero. The maintenance forms' own `Field` (`MaintenanceParts.jsx`, the widest `login-field` use) is now the shared `Field` underneath, so every maintenance dialog has the label above, the length note as help and its over-limit message as the field's error; a group of controls in one passes `as="fieldset"`. LSA's `Cell` is a compact `Field`. Every cost, duration, interval and threshold with a unit is a `QuantityInput` (the RCM decision's interval and its unit are one control); the decision modals' own input styling (`.decision-step input`), `.maint-length`, `.lsa-cell-label`, `.rsw-unit`, `.ptc-unit` and `.pkg-rule-n` are gone.
- **Stage 2, fleet and failures batch: done.** Fleet forecasts (settings, strategy, spares, alerts, items table and import), degradation tracking, failure reports and their links, consumables, measurement limits, readings, How often, task measurements, spares for the year and work-order readings are on `Field` + shared controls; every number with a unit is a `QuantityInput` (How often's "Every [n | unit ▾]" too). Table and list-row editors (fleet items, reading rows, work-order readings, a covariate's unit) use compact `TextInput` / `QuantityInput` named by `aria-label` or the row's own label.
- **Size:** large.

### 2. Inline errors, warnings and callouts: `done` (priority 3)

- **Use:** `LoadFailed` for a failed load (existing); `Field`'s `error` for a field (existing; it renders an `InlineError`); `NoticeBanner` for an app-wide notice (existing); `Callout` (a box, `tone` danger, warning or info) and `InlineError` (one line of text, `as="ul"` for a list of reasons, `warning` for the amber form) for everything else, both built (December 2026), see [`components/Callout.md`](components/Callout.md). `ErrorNotice` shows a non-cap error as a danger Callout (or `inline`, an InlineError).
- **Retired (December 2026, two PRs: components, then views):** `card error` and bare `.error` (now Callout; the load failures among them, such as a position's risk, a class's fleet, a task tree's or the Packages page's packages, simulation runs, a measuring point, a sensor channel and a consumable, now LoadFailed), `calc-warn`, `detail-note warn`, `xcn-warning`, `rbd-sched-warn`/`rbd-sched-error`, `muted-line warn`, `mf-notice` as an error box (the model frame places a Callout itself; `mf-notice` stays only as the frame's slot for its muted lines), `.chat-error` (both rules), `combo-err`, `confirm-error`, `rbd-costs-errors`, `rbd-mission-error`, `rbd-capacity-error`, `rbd-dlg-echo is-error`, `lp-error`, `td-error`, `rc-error`, `error-text`, and all their CSS. `ExtrapolationNote` is a warning Callout; LoadFailed's red card has its own rule (`load-failed is-failed`). The run-time tone lines (`tt-msg`, `fr-msg`, `rsw-msg`, `rw-msg` with "error") no longer pick up the old `.error` box: they're red words, as their own rules meant.
- **Guard:** `frontend/src/components/calloutGuard.test.js` fails on any of the old classes in a component (a class string, or `" error"` added to one) or in a stylesheet, past `calloutGuard.baseline.json`, which may only shrink and gives each entry's reason. Left on purpose: the RBD page's own load failure (`views/RbdBuilder.jsx`), a neutral card with two ways on (your RBDs, start a new diagram), which LoadFailed's one link can't give yet.
- **Not moved:** about 115 standalone `field-error` lines outside `Field` (already the one error-text look, the class InlineError renders); they can move to `<InlineError>` as files are touched.
- **Size:** medium.

### 3. Tables: `done` (priority 4; the RCM study worksheet's treegrid moves with role 9)

- **Use:** the one table look, taken from the Explorer's tree table (Derryn, 2 Dec 2026: the reference; it doesn't change): `table` (a record table) and `table table-numbers` (figures: the label left, every other column right with tabular digits), `table-compact` for a small table in a panel, `table-sticky`, the column modifiers `num` and `lbl`, the rows `is-clickable`, `is-selected` (or `aria-current`) and `is-highlighted`, `th-unit` and the `table-scroll` wrapper. All in `frontend/src/table.css`, guideline [`components/Table.md`](components/Table.md). The tree table's own rules read the same `--table-*` variables, so there is one source (its screenshots before and after are pixel-identical). A tree with columns stays `TreeTable`.
- **Stage 1, done (December 2026):** the base styles `lib-table` (84 uses), `calc-table` (51), `mini-table` (47), `ml-params` (6) and `preview-table` (3) are on the shared classes and their CSS is gone, with the clickable row `lib-row` (now `is-clickable`), `selected-row`, `demo-selected`, `maint-plain-row`, the `calc-row-label` cell's flex rule and the dead `coef-table` and `gof-table` rules. Numbers tables put their label column left (`calc-table` right-aligned it); a `mini-table` whose cells already marked `num` became a record table, the rest numbers tables.
- **Guard:** `frontend/src/components/tableGuard.test.js` fails on the retired classes in a component or a stylesheet, and on a new one-off table class (any `*-table` class, or a `<table>`'s own class); `tableGuard.baseline.json` counts the one-offs left, class by class, and may only shrink.
- **Stage 2: done (December 2026)**, in four groups:
  - **RBDs and systems: `done`** (32 classes, 41 uses). Every one is on the shared classes and its CSS is gone. What a table still needs of its own (a minimum width so it scrolls on a phone, inputs' widths, a column kept on one line, a changed or best row in bold) now hangs off its wrapper (`ft-scroll`, `rbd-plan-scroll`, `or-scroll`, `rbd-design-grid`, `rbd-targets-grid`…) or a cell's own class, never the `<table>`. Text columns in those numbers tables are `lbl` (the RBD design, maintenance plan, outage and as-of tables included); the forecast tool's header sub-line is `th-unit`. The last `calc-row-label` cells went with them.
  - **Models and analyses: done (December 2026).** All 30 classes are gone: each table is `table` or `table table-numbers` (with `table-compact` in panels), text columns in numbers tables are `lbl`, the row on screen is `is-selected` (the Fit-best and path rankings' `current`, the fleet items' `selected`), the risk table's rows with a risk are `is-clickable` (its View button keeps the keyboard route). What a table genuinely needs of its own moved to its wrapper: column widths and inputs (`pred-edit`, `bcm-values`, `fleet-items-scroll`, `pred2-lines`, `tvc-table-wrap`, `joint-params`), the flag and global rows (`checks-wrap`), the Gray's-test row (`tr.cr-sig`), the risk table's one-line rows (`tr.risk-row`). Wrappers named `*-table` that held no table were renamed (`mf-effects-card`, `cr-calc-scroll`, `pd-batch-scroll`).
  - **Maintenance, Explorer and assets: done** (December 2026): the 18 classes are gone. The register lists (Assets, Products, the search finds, RCM on the tree), products, data model, forecast, spares for the year, FMEA ranking and print sheet, failure report actions and ranking, packages, readings and tree-sheet problems are the shared table; what's left of their own (column widths, a phone card layout, cells read from the top) sits on the box round the table. The LSA task grid (`pk-table`, a div grid) is a real `<table>` now. A totals row (`tfoot`) is part of the shared look. `fm-matrix` stays: it's the criticality heat map, toned squares in table markup, named in the guard as not a table.
  - **Elsewhere: done** (December 2026): `api-params`, `bill-compare-table`, `org-table` (whose rows no longer pretend to be clickable).
  - **List cells: done** (December 2026): `lib-name` (now the table's 13px at the row-label weight, 500), `lib-acts`, `lib-group` (the header band) live in `table.css` and Table.md, with `lib-opt`; `calc-row-label` is off every cell.
  - **Left, with role 9:** the RCM study worksheet's treegrid (onto `TreeTable`); it is a tree, so it moves with the tree views, not here.
- **Size:** large.

### 4. Empty states: `done` (priority 3)

- **Use:** `EmptyState` (built, [`components/EmptyState.md`](components/EmptyState.md)): the block form (title, line, actions, sample, guide, a quiet last line) for a list, tab, panel or page; `inline` for one quiet line in a small spot. `SectionEmpty` and `RbdEmptyState` are built on it (a section list's words and an RBD tab's words and sketch).
- **Retired (December 2026):** `TabLanding` (grown into `EmptyState`) and `TabEmptyState`; the `.empty` / `card empty` class (25 files) and `section-empty*`; the one-offs `home-none`, `fr-empty`, `ds-part-empty`, `ds-empty-aside`, `rsw-empty`, `tp-empty`, `team-empty`, `chat-empty` (defined twice) and `chat-empty-head`, `empty-note`, `pk-empty`, `pk-none`, `rbd-empty*`, `sg-empty`, `cg-empty`, `alt-calc-empty`, `ft-empty`, `rec-plan-empty`, `pred2-empty`, `pred2-none`, `pr-none`, `mp-empty`, `mp-chart-empty`, `lp-none`, `lp-empty`, `lib-pick-empty`, `rc-empty`, `help-none`, `guides-none`, `ref-empty`, `blog-empty`, `fleet-items-empty`, `maint-empty-add`, `rbd-plan-empty`, `rbd-measure-empty`, `to-none`, `dsp-pane-empty`, `connect-empty`, and the dead `home-empty`, `rw-empty`, `rim-none` rules. Two `card empty` boxes that held a load error are now `LoadFailed`; two that held a wait line ("Working out the spares…", "Working out the forecast…") are now `Loading`.
- **Guard:** `frontend/src/components/emptyStateGuard.test.js` fails on any `empty`, `*-empty`, `empty-*`, `*-empty-*` or `*-none` class in JSX or a stylesheet, and on `TabLanding` / `TabEmptyState`. Left on purpose, listed in the test with the reason: a control's own no-match row (`sel-none`, `cf-none`), a missing-value dash in a cell (`rt-none`, `ms-rec-none`, `ds-tu-none`), the "+ Decision" chip (`chip-empty`), a tree-table cell hint (`tt-empty-hint`), words inside an RBD canvas block (`rbd-comp-empty`), RCM worksheet field values (`rim-empty`, `rw-notes-none`, `rw-basedon-none`), and the state modifiers `is-none` / `is-empty`.
- **Not yet:** "nothing here" lines written in a general muted class (`td-quiet`, `muted-line`, `lib-date`, `hint`) rather than an empty class aren't caught by the guard; they move with the muted-text job (7).
- **Size:** medium.

### 5. Loading: `done` (priority 2)

- **Use:** `Loading` (existing; `inline`, `as="p"`, `label`, `className` for layout only). See [`components/Loading.md`](components/Loading.md).
- **Retired (December 2026):** about 45 hand-written "Loading …", "Reading …" and "Opening …" lines styled with `lib-date`, `muted-line`, `rim-tquiet`, `dsp-quiet`, `sg-note`, `hint`, `td-quiet`, `rs-note`, `tm-help`, `option-hint`, `rim-empty`, `card empty` (now `<Loading card>`), `chat-empty-head`; the `rbd-save-spin` spinner (the RBD save status's dot now pulses) and its CSS.
- **Guard:** `frontend/src/components/loadingGuard.test.js` fails on a hand-written wait line in a `<p>`, `<span>` or `<div>`, or a `*-spin` / `spinner` class. Left on purpose, listed in the test with the reason: a drop zone's own label (`dz-big`) and the spoken `sr-only` label around hand-drawn wait rows (Home). A control's own words (button, `<option>`, placeholder, count line) aren't matched.
- **Size:** small.

### 6. Number, unit and bound formatting: `done` (priority 1, correctness)

- **Use:** `format.js` for every number shown (`formatNumber`, `formatDecimals`, `formatPercent`, `formatPercentDecimals`, `formatChanceSig`, `formatWithUnit`, …), in its one locale; `levels.js` for the level (`LEVEL_TEXT`, `levelPct`, `ciPct`, `ruleBound`). `formatBound(value, {lower, upper}, {side, level, unit, form, fmt, credible})` and `formatRange(lo, hi, fmt)` write every bound: the row form in `Panel` fact rows and table cells, the sentence form in running text, the bracket form beside a value shown on its own, and "credible" after a Bayesian interval's sides. Guideline: [`components/format.md`](components/format.md).
- **Retired:** direct `toPrecision(` calls; the local `sig`, `fmt`, `fmtT`, `fmtLife`, `num` helpers; every `toLocaleString` on a number; hard-coded "90%" beside one-/two-sided; the other bound wordings; the text-replace " credible" patches; hand-rounded `toFixed` percentages and decimals.
- **Guard:** `frontend/src/formatGuard.test.js` counts, per file outside `format.js`, `toLocaleString(`, `Intl.NumberFormat`, `toPrecision(`, `toFixed(` and a typed "90%" beside "one-sided" / "two-sided"; `formatGuard.baseline.json` may only shrink. It started at 432, 3, 158 and 34 in 238 files (December 2026) and is now down to 15 `toFixed(` calls in 5 files, all machine text: SVG path coordinates (HeroPlot, MeasurementTable, RbdCovariateSchedule, MaintenancePosition) and the value an RBD target's "Try …%" button types into its field (RbdTargets). Dates are one rule too (`dates.js`, guarded by `dates.test.js`).
- **Done in:** models; RBDs; forecasts and maintenance; the rest; then the close-out (bracket and credible forms, percentages, the `toFixed` guard). Rounding changes are listed in What's new as intentional.
- **Size:** medium.

### 7. Muted text: `done` (priority 5)

- **Use (Derryn, 2 Dec 2026: one design over several sizes):** one muted-text style, `.text-muted` (`text-secondary` colour, regular weight), at the type scale's sizes as needed: body (14px, the default), `.text-muted.sm` (13px) and `.text-muted.xs` (12px, captions only), plus `.text-muted.lg` (16/24) for marketing and public-page intro lines only. No other class sets muted text. In `frontend/src/text.css`, guideline [`components/MutedText.md`](components/MutedText.md).
- **Stage 1, done (December 2026):** `muted-line`, `hint` (as muted text; a field's help stays `Field`'s), `rim-tquiet`, `td-quiet`, `mf-note`, `rs-note` and `ds-hint` (about 900 uses in about 200 files) are on `text-muted` at the size each rendered at, and their CSS is gone. What they carried besides the look moved to layout only: `mf-pad` (a model frame panel's padded slot), the `m-0` / `mt-1` utilities where a class had zeroed a paragraph's margin, `wrap-anywhere` where `rim-tquiet` broke long words. Rules that set a muted line's size for a context (a modal footer's note, the standby settings, the fault tree's canvas tools, the consent page) became `sm` on the element; co-classes that set a size beside them (`ft-note`, `rc-hint`, `td-sub`, …) now carry layout only. 18 "nothing here" lines among them are `EmptyState inline`.
- **Guard:** `frontend/src/components/mutedTextGuard.test.js` fails on the retired classes in a component or a stylesheet, on a rule round `.text-muted` outside `text.css` that sets its colour or size, and, per file, on more uses of `lib-date` (670 in 86 files) or `muted` (123 in 30), or more `color: var(--text-secondary)` declarations in a stylesheet (673 in 83), than `mutedTextGuard.baseline.json` allows; it may only shrink.
- **Stage 2, `muted`, done (December 2026):** all 123 uses of the `muted` class (30 files, 89 in RBD files) are gone, and the 15 context rules that coloured or sized it. Secondary words (bounds, units, parentheticals, "—" in a table, a hint under a field) are `text-muted` at the size each rendered at; primary content that only rendered in the normal colour dropped the class; two "nothing here" lines in the data model are `EmptyState inline`. The warning-toned lines that sat on `text-muted` with a warning class (`rbd-limit`, `fleet-alert-warn`, `is-warn`, `ds-next-why`, `ft-warn`, `cr-warn`) are `InlineError` (warning form for a caveat or a wait, the red form for an invalid value or a failed action) or a warning `Callout` (the fleet forecast's two settings warnings), and the model frame's error lines with `role="alert"` are `InlineError`; `rbd-limit`, `ft-warn` and `cr-warn` CSS is gone, `ds-next-why` keeps only its max-width. The baseline's `muted` key is empty, so any new use fails.
- **Stage 2, maintenance pages (December 2026):** the 354 `lib-date` uses in the 20 Maintenance views and components are on `text-muted` at the size each rendered at (`sm` in tables, the default in record panels and dialogs); 40 "nothing here" lines among them are `EmptyState inline`, three "Checking…" / "Working it out…" lines `Loading`, and a measurement field's error `InlineError`.
- **Stage 2, the other pages (December 2026):** the last 316 `lib-date` uses (66 files: settings, model and RBD lists, reports, predictions, products, failure reports, packages, forecasts, measurements and operating plans) are on `text-muted` at the size each rendered at (`sm` in tables, `xs` in the spares-for-the-year and prediction tables, the default elsewhere; dates, counts and row sub-lines in lists are `sm`); 23 "nothing here" lines are `EmptyState inline`, five "Checking…" / "Counting…" / "Working it out…" lines `Loading`, four failed reads `LoadFailed`, and the error lines (two `role="alert"` range checks, a package proposal's problem, three "Couldn't read…" lines) `InlineError`. A muted cell in a `.table` keeps tabular digits (`table.css`). The global `.lib-date` rule is gone and the guard bans the class.
- **Stage 2, the stylesheets' grey text (December 2026):** the 691 rules that set text to `text-secondary` (663) or `text-tertiary` (28) in 83 stylesheets are sorted. About 300 that were plain grey words (sub-lines, notes, meta, counts, units, "why" lines) are `text-muted` at the size each rendered at, with the class keeping layout only; about 30 were dead and are gone; a dozen one-off restyles of a shared part (Checkbox and Switch labels, a `.table` row heading, `Loading` inside a wrapper) lost their colour. Lines that were really something else moved: "nothing here" lines to `EmptyState inline`, wait lines to `Loading`, errors (CcfModal, RbdMeanCheck, RbdDegradingStages, the RCM task interval checks, the signal forms, competing-risk shares, the B-lives error, the mixture share check) to `InlineError`, warnings to `InlineError warning` or a warning `Callout` (CcfModal's repairable caveat, the report composer's notes). The 361 left are component parts (table and grid headers, field labels, fact keys, tabs, chips, icons, icon buttons, chart axes, disabled, dimmed, struck and off states, placeholders) in their component's own stylesheet, plus about 30 headings and crumbs left for role 8.
- **The 16px ledes (Derryn, 3 Dec 2026: keep them at 16px):** the five marketing and public-page intro lines (the landing hero, the spotlights, the pricing head, the closing band, and the blog, Learn, Reference, Guides and What's new heads) are `text-muted lg` (16/24, the `body-lg` role) on the element; their rules in `index.css` keep layout only (margin, max-width), and they're off the allow-list. The band and the blog-style heads had no line height of their own (they rendered at `normal` and 20px) and now take 24px.
- **Guard (stage 2):** `secondary-colour` in `mutedTextGuard.baseline.json` is now the component allow-list: each stylesheet with its count and the reason (which component's parts). It counts `text-tertiary` too. A stylesheet not on the list fails on any grey text colour; one on it fails above its count, and asks for the count to come down when it shrinks.
- **Size:** medium.

### 8. Headings and page headers: `in progress` (priority 5; nearly done)

- **Use:** `PageHeader` on every page (existing); `Breadcrumbs` (built, [`components/Breadcrumbs.md`](components/Breadcrumbs.md)), the one breadcrumb PageHeader draws, used alone only inside a pane with no page header (the Explorer's panel heading, the RCM worksheets' way up); `CardHeader` and `Section` for headings in a card (existing); a small link button is `Button` with `variant="link"` and `size="sm"` (`.link.sm`, existing).
- **Done (December 2026):** the hand-built page headers and breadcrumbs in AltNewPage, RecurrentNewPage, DegradationNewPage, ReliabilityAgent (its POC label is now a `Chip`), ApiDocsPage, StrategyAnalysisPage (its load-failed state) and PublicLibraryPage, and the share page's kicker line (PublicArtifact), are on `PageHeader`; ComingSoon was unused and is gone. The breadcrumbs `tt-crumb`, `rw-crumbs` and `rsw-crumbs` are on `Breadcrumbs`, their CSS gone with the old `.crumb` rules in `index.css`. `crumb-link` as a small link button (eight maintenance files) is `Button variant="link" size="sm"`. `headingsGuard.test.js` fails on a page-level `<h1>` outside PageHeader (the public site's articles, the sign-in pages and the FMEA print layout are listed with their reasons), a hand-built breadcrumb, the retired classes, or `crumb-link` outside Breadcrumbs.
- **Done, second pass (December 2026):** of the 153 one-off heading uses, 109 moved and 14 turned out to be shared components' own (Panel, TablePane, EmptyState, the Explorer panel title, the sign-in card), now listed as shared in the guard. Moved: the library pages (`lib-h`, `lib-h3`, `lib-section`), a model's and a mission's panel sections (`ml-h`, `mission-k`), the maintenance lists and structure (`maint-sub`, `maint-section`, `maint-subhead`), the signal cards (`sg-h`, `sg-fitted-head`), the LSA views (`pk-view-name`, `td-sublabel`, `lsa-sec-head`), the test plans (`demo-h`), and the operating plan, forecast tool, fleet, condition-and-life, overhaul, tree sheet and merge headings. `CardHeader` gained `id`, `headingRef` and `spaced`; `Section` passes other attributes to its `<section>`.
- **Done, header layout (December 2026):** one title position: a page's own header always keeps its breadcrumb's line (empty with no parents, hidden but kept on a section page), and the model and RBD pages take `.app`'s top padding, so the title's top is the same on lists, models, RBDs, orders and packages. Header buttons are all `control-md` (`control-lg` on a phone): the ⋯ trigger (`.ovm-trigger`) no longer stretches the row to 42px. "Read the guide" sits on the purpose's first line. See [`components/PageHeader.md`](components/PageHeader.md).
- **Left:** 30 uses in 24 files, each listed in `headingsGuard.baseline.json` with why: the picker's sticky group labels (`lp-pos`, `lp-sec`, with role 17), the Help drawer's and guide indexes' group labels, the model frame's chart title and check question (with role 15), and about 20 single one-off pane or card headings for a next pass.
- **Size:** medium.

### 9. Tree views: `in progress` (priority 2 for the maintenance trees, then 5)

- **Use:** `TreeTable` / `TreePane` (existing) for a tree with columns; `NestedList` (built, [`components/NestedList.md`](components/NestedList.md)) for a plain foldable tree; `PositionTreePicker` (planned, [`components/PositionTreePicker.md`](components/PositionTreePicker.md)) to pick where something moves or merges to.
- **Done (December 2026):** the three copy-paste `maint-node` trees (item classes, conditions, product structure) are on `NestedList`, a real `role="tree"` with the arrow keys and the outline's one chevron; their CSS is gone. `nestedList.test.js` fails if `maint-tree`, `maint-node`, `maint-node-item` or `maint-toggle` come back.
- **Done (December 2026): the two RCM worksheets share one stylesheet.** The RCM study worksheet (`RcmStudyWorksheet`) and the Explorer's RCM tab both use the `rw-*` classes in `RcmWorksheet.css`; `RcmStudyWorksheet.css` (its `rsw-*` copy, 82 of 107 rule bodies the same) is gone, and the typed px left in the worksheet stylesheet are tokens (both files are off the stylelint baseline). Both worksheets look as before (screenshots at 1280 and 400).
- **Left, in this order:** the move and merge pickers in PointMoveModal, RcmMoveModal and MergeAssetPane (onto `PositionTreePicker`, built on `NestedList`); `RcmTree`; the fault tree outline; the second "open to level" control (`NestedList`'s `openToLevel`, not built yet); the other chevron styles; last, `RcmStudyWorksheet`'s own virtualised tree moves onto `TreeTable`. `NestedList` gains `rowActions` and `onAdd` when the first tree that needs them moves.
- **Size:** small (the maintenance trees) to large (the worksheet).

### 10. Row actions: `done` (priority 5)

- **Use:** one ⋯ per row: `RowActions` (a table row's last cell) or `RowMore` (a list item, a chip or a tree row), both in `components/LibRows.jsx` and both the shared row menu (`MoreMenu` → `RowMenu`). The menu is built by `rowMenuItems` (`rowLinks.js`): Open or Edit… first, the row's own actions, then the one destructive item last, after a line, in red (`deleteLabel` names it when it isn't Delete…: Remove…, Revoke…, Stop watching…, Disconnect…; `deleteReason` greys it with why). A row opens on a double-click or Enter (`rowOpenProps`, `rowLinks.js`). The ⋯ is named "Actions for <row name>". Guideline: [`components/ContextMenu.md`](components/ContextMenu.md), "On a list row".
- **Confirmed (Derryn, 2 Dec 2026):** one ⋯ menu per row; double-click or Enter opens the row. The only exception is a chip or row whose single job is to be removed (a picked item in a picker), which keeps its ✕.
- **Done (December 2026):** every inline Edit, Remove, Delete, Rename, Revoke and Unlink button in a list row, and every `act del` icon button, is in its row's ⋯: fleet alerts, tracked items, a share's people and its public links, team members and invitations, API tokens, the RCM study tree (Rename, Add…, Decide…, Delete…, with a new row starting in its name), a position's tasks, failure modes, parts list, connections and documents, conditions, manufacturers, a part's structure, a work order's costs, redundancy sets, an RCM failure mode's tasks and the failure modes a task serves, failure links (causes and effects), watch bands, and the report composer's picker (Rename… in the ⋯, Add stays the row's button). Every delete there asks first through `useConfirm`; the ones that didn't (an alert, a public link, an invitation, a parts-list line, a structure line, a connection, a condition, a work-order cost line, an RCM tree row) now do. Retired with their CSS: `act del` (`.lib-acts .act.del`), `pl-revoke`, `pl-link-acts`, `tree-pencil`, `sg-rowact`, `mp-remove`, `fl-unlink`, `rw-serves-rm`, and the unused `TrashIcon`.
- **Kept as ✕ (the exception):** picked items (an RBD to compare, a library's workspaces, a connection's condition chips, the failure-link picker's "to be written") and the lines of a form being typed in (a fleet forecast's items, a reliability prediction's parts, a maintainability study's lines, RBD design types and trains, phases, shifts, levels, attributes, nameplate fields, a decision's extra tasks, five-whys).
- **Confirmed (Derryn, 3 Dec 2026):** the lines of a form being typed in keep their ✕; they don't move into a ⋯.
- **Guard:** `frontend/src/components/rowActionsGuard.test.js` fails on `act del` in a component or a stylesheet, and on an inline Edit, Remove, Delete, Rename, Duplicate, Revoke or Unlink button inside a `<tr>` or `<li>` (the test's header explains the heuristic; a "×" button passes as the exception). `rowActionsGuard.baseline.json` may only shrink; it holds no counts, and one `notRows` entry (the RCM function PDF chip's Remove…, already an item in its OverflowMenu).
- **Size:** medium.

### 11. Modals: `done` (priority 5)

- **Use:** `Modal` (existing), `useConfirm` for a confirmation, and `FormModal` (`components/ui/FormModal.jsx`) for every form in a dialog. Guidelines: [`components/Modal.md`](components/Modal.md), [`components/FormModal.md`](components/FormModal.md).
- **Stage 1, done (December 2026):** `FormModal` moved out of `MaintenanceParts.jsx` into `components/ui/` (its send, `useSendOnce`, into `ui/useSendOnce.js`), with every import updated and no re-export; its buttons are the shared `Button`s, Cancel then the submit, and its one error place (a danger Callout, `role="alert"`) sits under the form, above the footer. `useConfirm` gained what a delete needs: `lines` (what goes, with counts), `note`, `warning`, a dry run first (`load`, the dialog saying "Counting…" meanwhile; `blocked` or a refusal greys the action) and `typeToConfirm`. Onto it: the private delete dialogs (`DeleteTreeModal`, `DeleteRcmModal`, `DeleteItemModal`, now the hooks `useDeleteTree`, `useDeleteRcm`, `useDeleteItem`, their toasts with Undo unchanged), the team's delete (type the name), a part-list line's remove, and the inline confirms `maint-confirm` (a document's remove) and `rw-pdf-confirm` (an RCM function's PDF), with their CSS and `DeleteTree.css`. The agent chat's confirm stays in the thread, on the shared `Button`s (Cancel, then the action).
- **Guard:** `frontend/src/components/modalGuard.test.js` fails on FormModal imported from anywhere but `ui/`, on `maint-confirm` / `rw-pdf-confirm`, on a new private delete dialog, and on a component that hand-rolls a form in a `Modal` (its own in-flight state with its own error line or footer, or its own footer round fields; the test's header explains the heuristic). `modalGuard.baseline.json` counts what's left per file, grouped by area, and may only shrink; pickers and viewers that trip the heuristic are listed as not forms, with why.
- **Stage 2, done (December 2026):** all 37 files' hand-rolled dialogs are on `FormModal` (three PRs: maintenance and RCM, RBDs, models and data); the sign-out question and "Remove the phases" (which now asks first, naming the phases) are `useConfirm`, as is the block dialog's "this rate looks like an MTBF" question. FormModal gained, additively: `onBack` / `backLabel` (a wizard's Back), `note` (what the submit will do), `submitOnEnter`, `className`, `start` (one quieter footer action), children as a function of `{busy}`, a synchronous `onSubmit` (a block dialog's Apply: no busy wording, no lock), the error scrolled into view, and a Free-plan storage-limit refusal shown as the upgrade card in its one error place. Every greyed submit now says what's missing. The baseline's three areas are empty.
- **Left, as not forms (listed in the guard with why):** the chart axes dialog (applies as you type), the share manager (several separate actions), the interval calculator (two submits, also drawn inline in a task's panel), the library record and failure pickers, "Watch in Risk" and the photo viewer; their footers use the shared `Button`s.
- **Confirmed (Derryn, 3 Dec 2026):** the confirm (`useConfirm`) stays narrow, with no ×. The lines of a form being typed in keep their ✕ (role 10).
- **Pane candidates (Derryn, 3 Dec 2026):** New dataset and the interval calculator stay as dialogs (short and quick).
- **Moved to panes (Derryn, 3 Dec 2026):** Edit fit, a side Panel beside the model page's tabs (`EditFitPane`); the phased mission editor, a side Panel beside the RBD canvas (`RbdPhasesPane`); the RCM worksheet import (the Explorer's table room) and the RBD Excel import (in place of the RBD list), both on `ImportPane`.
- **Size:** medium.

### 12. Stepper and the new-model wizard: `planned` (priority 5)

- **Use:** `Stepper` (planned, [`components/Stepper.md`](components/Stepper.md)), probably inside a shared fit-wizard shell.
- **Retire:** the `.steps` stepper copied in FitFlow, AltNewPage, RecurrentNewPage and DegradationNewPage; `fr-step`.
- **Size:** medium.

### 13. Drop zones: `planned` (priority 5)

- **Use:** `DropZone` (planned, [`components/DropZone.md`](components/DropZone.md)).
- **Retire:** nine inline drag-and-drop copies (their keyboard support and drag state differ); 23 plain file inputs (December 2026 count).
- **Size:** small to medium.

### 14. Key figures: `in progress` (priority 5)

- **Use:** `StatTile` (built, December 2026, [`components/StatTile.md`](components/StatTile.md)), taken out of `ResultSummary`, which uses it. Labelled numbers only: no sentence that interprets the outcome.
- **Retire:** `.stats` / `.stat`, `calc-answer`, `alt-metric`, `rbd-answer-*` and about 10 big-number one-offs.
- **Size:** medium.

### 15. Charts: `planned` (priority 5)

- **Use:** `Plot` with the role helpers in `plotTheme.js` for every trace (existing); `ProbabilityPlot` (gaining several series), `SurvivalPlot`, `ChartPair`, `PlotCard`.
- **Retire:** raw traces that skip the helpers (about 88); AltResultView's own probability plot; hand-built `tonexty` bands; legend placements other than the README's; CSS bar charts.
- **Size:** medium.

### 16. Chips: `planned` (priority 5)

- **Use:** `Chip` (existing), with a `status` variant (planned) for a record's state; `ProTag`.
- **Rule:** a record's status in a table is a `Chip` (status variant), never grey text (Packages shows its status as grey words where RCM shows chips).
- **Retire:** raw `chip chip-*` markup (13 uses); `maint-badge` (18 uses, a pill radius); `td-pill`; about 12 one-off chip classes. `RcmStatusBadge` becomes a `Chip` status.
- **Size:** small to medium.

### 17. Saved-record pickers: `planned` (priority 5)

- **Use:** `SavedRecordList` (planned, [`components/SavedRecordList.md`](components/SavedRecordList.md)).
- **Retire:** the `evidence-picker` radio list re-made in ModelTable (three places), RcmStudyEvidencePicker and EvidencePicker.
- **Size:** medium.

### 18. Icon and close buttons: `planned` (priority 5)

- **Use:** `IconButton` (planned, [`components/IconButton.md`](components/IconButton.md)) on the control-height tokens.
- **Done (December 2026):** the ⋯ trigger (`.ovm-trigger`) is on the control grid: `control-md` square (`control-lg` on a phone), not 42×42.
- **Retire:** `tp-icon-btn` (defined three times), `rw-x` (30px, off the control grid), `rbd-icon-btn`, `chat-iconbtn`, `modal-close` and about 8 more.
- **Size:** small to medium.

### 19. Toasts: `done`

- **Use:** `Toast` (built; see [`components/Toast.md`](components/Toast.md)), with `placement` screen, inline or toolbar. `DeletedToast` is a Toast with the delete's Undo.
- **Retired:** `.rcm-toast` (rule for rule the same as `.undo-toast`), `.undo-toast` as its own class, `pred2-toast`, `rbd-tb-flash`, and their CSS. `toast.test.js` fails if any of them, or a new `*-toast` class, comes back.
- **Size:** small.

### 20. Segmented and toggle groups: `done` (priority 2)

- **Use:** `SegmentedControl` (existing; now with `icon`, `iconOnly`, `disabled` with a reason, and roving arrow keys) to switch a view, `ChoiceChips` for a saved value from a few, `Switch` for a setting that applies at once, and `ChoiceTile` (built, [`components/ChoiceTile.md`](components/ChoiceTile.md)) for a large choice with a line of explanation.
- **Retired (December 2026):** the hand-built button groups in SignalsPanel, LibraryPages, DataModelPage, OutlineBits and TreePane's arrangement switch (all on `SegmentedControl`); TreeControlsMenu's own segment styles (its levels keep menu radio roles inside the ⋯ menu, with the `.seg` look); the tile styles `option-tile` (decision dialogs: `ChoiceChips`), `ds-choice`, `role-option`, `redundancy-choice` and `evidence-option` (all `ChoiceTile`), with their CSS. `guardChoices.test.js` fails if any comes back.
- **Left, with reasons in the guard:** DatasetPicker's rows (rich list rows: the list job).
- **Size:** small.

### 21. Fold and disclosure: `in progress` (priority 5; nearly done)

- **Use:** `Fold` (existing), `ResultDetails` for "more detail" under a result, `ClampLines` for long text.
- **Retire:** native `<details>` (5 left, in 3 files: `MaintenanceTask`, `LsaPanel`, `ApiReference`; December 2026); RcmNotes' own copy of `ClampLines`.
- **Size:** small to medium.

### 22. ⋯ menus: `planned` (priority 5)

- **Use:** `RowMenu` as the one renderer; `OverflowMenu` rebuilt on it (planned), so both behave the same.
- **Retire:** the three hand-built `ovm-menu` popovers in RbdEditor; TreeControlsMenu's own menu.
- **Size:** small to medium.

### 23. Search boxes: `done`

- **Use:** `ListSearch` ([`components/ListSearch.md`](components/ListSearch.md)), now with a compact `size="sm"`, Field support, and `inputRef` / `aria-*` / `role` passed to the input.
- **Retired (December 2026):** the 21 raw `type="search"` inputs and `TextInput type="search"` boxes (tree pane, RCM worksheet, task table, failure reports, link picker, merge pane, move dialogs, report composer, dataset, evidence, model and library pickers, the libraries pages, the model reference, the data model page), the hand-made `tp-filter` box and its CSS, and parents styling a search's input. `guardSearch.test.js` fails if any comes back.
- **Left on purpose:** `GlobalSearch` (the top bar's own dialog box) and `Select`'s type-to-filter in its popover.

### 24. Toolbars and action rows: `planned` (priority 5, low)

- **Use:** the `actions` class (or `Actions`) for a row of buttons (job 36, [`components/Layout.md`](components/Layout.md)); a `FilterBar` for a list's filters (planned).
- **Retire:** the `*-actions` / `*-foot` / `*-btns` classes (103 classes, 190 uses) and the toolbar and filter classes (75 classes, 110 uses), as their files are touched.
- **Also:** the row and stack utilities: job 36 (stage 1 done: 39 `*-actions` / `*-foot` / `*-btns` rules moved onto `actions`).
- **Size:** medium.

### 25. Small items: `planned` (priority 5)

- **Back links:** one glyph, `‹` (the README's disclosure family), never `←` (about 22 `←` on screen against 4 `‹`, December 2026).
- **"?" tips:** `HelpLink` for a page's guide; the shared `Tip` ([`components/Tip.md`](components/Tip.md)) for a section's guidance; one reference tip (`RefLink`) for a term. **Done (December 2026):** `Section` and `Panel.Section` drew their own "?" (`psec-tip`, `pnl-sec-tip`, with different looks); both draw `Tip` now (`tip-btn`), and the two rules are gone. Left: hand-made `ref-link` uses outside `RefLink` (`CompareGroups`, `RbdFaultTree`); `.help-q` is already gone.
- **Pagination:** one pager and one "Show more" button (33 "Show all / more / less" buttons in 7 wordings).
- **Dates:** one date wrapper; a missing date shows "—". `MaintenanceParts.jsx:87` still uses the browser's month input (`type="month"`), which `DateTimeInput` doesn't cover yet.
- **Size:** small.

### 26. Horizons and time windows: `in progress`

- **Use:** `Horizon` (built, December 2026; [`components/Horizon.md`](components/Horizon.md)): any value and a unit the caller offers, presets as shortcuts only, a server's limit said in the control, `{value, unit}` with calendar conversions in `horizon.js`. Rule from Derryn, 2 Dec 2026: every horizon or time window a user picks takes any value and a unit.
- **Done:** Orders › Due soon and its Create work orders (was a Select of 7, 30 or 90 days, and `?days=` was forced back to them), Home's "Due and at risk" (was fixed at 30 days) and the Assets list's Due column (was fixed at 30 days): one remembered choice through `DueHorizon`, any number of days or weeks up to the server's 366.
- **Already editable, to move onto `Horizon` for one look:** the Forecasts tool's "Next" (`ForecastTool.jsx`, `quickForecast.js`, a `QuantityInput` with units), a mission's length (`MissionSetup`), the fleet forecast page's horizon.
- **Still to move:**
  - the RBD calculator's "Out to" (`RbdCalculator.jsx`: inline presets plus Custom, a bare number box with the unit as loose text) and what depends on it; kept out of the first PR because other work was touching the file;
  - the RBD cost horizons (5, 10 or 20 years) and the ownership horizon;
  - the risk horizons (30, 90 or 365 days: `joint.py`, `class_fleet.py`, `PositionRisk.jsx`, `RiskTable.jsx`, `assetTree.js`);
  - the time-to-limit horizons;
  - calendar replacement's 12 months (the backend takes `horizon_months` 1–60; the app never sends it);
  - the Explorer forecast (no years unit) and the class `ForecastCard` (`MaintenanceLists.jsx`: months, quarters or years only, no days or weeks);
  - the lookbacks of What changed and Failure ranking;
  - class economics (years only);
  - the daily digest's 14 days (waiting on a decision);
  - the model calculators' times and their unit conversion (waiting on a decision).
- **Size:** medium.

### 27. Upgrade prompts: `done`

- **Use:** `ProPrompt` (built, December 2026; [`components/ProPrompt.md`](components/ProPrompt.md)): an info Callout with the Pro mark, one sentence on what Pro adds here, and one secondary "See what Pro adds" button to the Billing page; `ProLink` for a muted note or a dialog footer; `ProTag` beside a Pro-only action. Never the warning colour.
- **Done:** all five forms across 28 files: the warning-coloured `card upgrade-nudge` (and its CSS), in-app `cta cta-solid` buttons, plain "Upgrade to Pro" links, the `evidence-link` in fleet alerts, the Settings plan card's `Button`, plus the Agent page's own card. The fleet forecast page's stale-model note and warnings, which borrowed the upgrade card's amber look, are warning Callouts. `rbd-upgrade` and `mission-pro` are gone.
- **Guard:** `frontend/src/components/proPromptGuard.test.js`: "Upgrade to Pro" only in `ProPrompt.jsx` and the Billing page's purchase button; `/billing` links only in an allow-list with reasons; `cta` only on public pages; no `upgrade-nudge`.
- **Size:** medium.

### 28. Colour keys (legend dots and swatches): `done`

- **Use:** `Swatch` (a dot, square, bar or line; size from the `swatch-*` tokens; colour passed in from plotTheme helpers or tokens) and `Legend` (a wrapping row of swatches and words), both in `components/ui/`, guideline [`components/Swatch.md`](components/Swatch.md). `Chip`'s `dot` is a small Swatch.
- **Retired (December 2026), with their CSS:** `combo-dot` (Calculator, Compare two models, Compare groups, Compare result), `rl-dot`, `cr-dot`, `rec-dot`, `chip-dot`, `dm-dot`, `fm-swatch` / `fm-key` / `fm-key-note`, `sg-swatch`, `op-key` / `op-legend` / `op-specific-key` / `op-background-key`, `dm-key-*` and the hand-built legends in the FMEA criticality matrix, the operating plan strip, the vibration spectrum and the data model. The series dots in the Calculator's and Compare groups' tables now show (a bare span in a table cell had no size).
- **Guard:** `frontend/src/components/swatchGuard.test.js` fails on a retired class and on any new `-dot`/`-swatch` class not on its list of non-keys.
- **Left on purpose:** status dots (`chat-tool-dot`, `rbd-save-dot`), SVG data points in the public illustrations (`hp-dot`, `viz-dot`), the blog's `·` separator (`blog-dot`), the stepper's numbered `.dot`, the fault tree's ⋯ button (`ft-row-dots`); `cov-legend` is a fieldset `<legend>` and `rbd-avail-legend` a list of column definitions, not colour keys. The RCM worksheets' `rw-legend` (one class for both worksheets now) goes with role 9.
- **Size:** small.

### 29. Base text and type styles: `done` (review job 6, 4 Dec 2026)

- **Built:** `body` is 14/20; the README's named styles are `.type-<style>` classes generated from `tokens.json`; every `font-size: var(--fs-N)` rule outside the RCM worksheets and the link rules carries its `line-height: var(--lh-N)` (562 rules added). Section titles are one size, 14/20, in every heading level. Unstyled text that fell back to the browser's 16px (a package's facts, "See all N →" under a Strategy tool) is on the scale.
- **Measured** (`ds-review` type script, 32 pages at 1280px): characters on a scale pair 86.5% → 98.8%; size/line pairs in use 21 → 15; text at a scale size with a `normal` line height 10.9% → 0%. What's left off the scale is the RBD canvas (zoomed), the tree pane's title row (`line-height: 1.25` on purpose) and the tree pane's row "+".
- **Guard (December 2026):** `lineHeightGuard.test.js` counts the rules with a size and no line height per stylesheet and may only shrink (94: 53 in the RCM worksheets, 31 in `index.css`, the rest one to three a file).
- **Guard, rendered (December 2026):** `frontend/smoke/typescale.spec.js` measures the main pages at 1280px (98.7% of characters on a scale pair) and fails below `typescale.floor.json`, which may only rise.
- **Left:** the 94 in the guard's baseline, the RCM worksheet stylesheets first (their own job).

### 30. Links: `done` (review job 4)

- **Use:** one link look ([`components/Link.md`](components/Link.md)): in running text accent, weight 500 and underlined, a bare `<a>`/`<Link>` or `link` (on a link or a button, or `Button variant="link"`); standing alone `link quiet` (underlined on hover or focus); quiet by context in a table cell, nav, menu, tab list or tree; `sm` for 13px. Row names, menu entries, breadcrumbs and tabs keep their own classes and are not underlined (Derryn, 4 Dec 2026: defaults).
- **Retired (December 2026), with their CSS:** `evidence-link`, `linkish`, `lib-link` (`RowLink` now renders `lib-name`), `guide-full-link`, the link looks of `sif-card-cta`, `home-panel-all` and `mt-rcm-link` (layout only now), and the container rules `.saved-note a`, `.home-note a`, `.first-run-more a` (and its quiet tour buttons), `.first-run-agent a`, `.recent-models-head a` and the RBD run-history links. Navigating links in running text, which had no underline, now have one; action links already did.
- **Stand-alone links quiet (round two, review job 6):** a Panel's fact rows (`pnl-facts`, `td-kv`), a section's or Panel's head (`psec-head`, `pnl-sec-head`, `pnl-titleaside`) and a table cell's `link` (a form table's "+ type") joined the quiet contexts in the links block of `index.css`. The other 24 stand-alone links the review found underlined, on 35 pages, are `link quiet` by hand (a product's part, serials and RBD links, its life model's Open in Models / Add another… / Unlink…, Expand all / Collapse all, the Explorer's Log an event…, Strategy's See all and saved analyses, Orders' Choose another time zone, a work order's Change, a package's On, the Risk page's channel names, the degradation page's calculator link, test planning's Use β from a saved model, an empty state's Read the guide, Back to Home). Now 0.
- **Guard:** `frontend/src/components/linkGuard.test.js` fails on a retired class or container rule, and on a stylesheet with more `text-decoration` rules than `linkGuard.baseline.json` allows (shrink only). `frontend/smoke/standalonelinks.spec.js` counts underlined stand-alone links on the main pages at 1280px against `smoke/links.allow.json` (empty), and `linkGuard.test.js` keeps that file's total at the baseline's `standalone` (0): the count can only fall.
- **Left:** one-off link modifiers that remove the underline from row names and quiet links (`td-go`, `ptp-name`, `tp-tabs-for-name`, the login page's buttons, the column filter's Clear, and the RCM worksheets' `rim-*`/`rw-basis-*`, which go with role 10); each is in the baseline.
- **Size:** small.

## The December 2026 review: the frame round the pages

A second review (4 Dec 2026) found the parts inside a page each have one way now; what's left is the frame round them. Defaults are Derryn's "defaults will do" (4 Dec 2026). Where each of its 14 jobs is written up:

- **Done:** the review's list of guards (job 39); 1 phone-width faults (job 31 below); 2 the page header (job 8, "header layout", and job 18); 4 links (job 30); 5 upgrade prompts (job 27); 6 base text (job 29); 10 the RCM worksheets' one stylesheet (job 9); 12 colour keys (job 28).
- **In progress:** 3 list pages (job 32), 7 cards (job 33), 8 hover-only reasons (job 34), 9 tabs (job 35), 14 buttons (job 38).
- **Queued:** 13 one phone breakpoint (job 37). 11 layout utilities (job 36): stage 1 done.

### 31. Phone-width faults in shared parts: `done` (review job 1)

- **Done (December 2026):** the two Selects (`components/Select.jsx` and `ui/Controls.jsx`'s) share one look, `control-md` and `control-lg` on a phone by their own rule (the touch rule has no weight); fold heads, Panel section toggles and the Assets disclosure are 40px targets on a phone; the RBD toolbar no longer overlaps at 400px; the Data list's ⋯ column stays on screen; a list's search takes its own row. See [`components/Select.md`](components/Select.md), [`components/Fold.md`](components/Fold.md).
- **Guard (December 2026):** `frontend/smoke/phonewidth.spec.js` checks the main pages (33, the Explorer's Maintenance tab among them) at 400px: visible controls at least 40px, with 7 allowed (QuantityInput's inner number box and unit, the work order page's date-time and notes boxes; `phonewidth.allow.json`, shrink only), and nothing sticking out outside a scroller. It found one: on the Explorer's Maintenance tab the locked arrangement switch's reason ran 300px past the screen (and pushed the pane's title out); it now wraps under the switch.
- **Left:** the 7 allowed controls.
- **Size:** small.

### 32. List pages: one layout, `SectionList`: `done` (review job 3)

- **Use:** the list-page template, guideline [`components/ListPage.md`](components/ListPage.md): `SectionHeader`, at most one `SectionStarter`, then `SectionList`; a list that can't be a `SectionList` uses its bar, `SectionToolbar` (`components/SectionToolbar.jsx`), and the one type filter, `ListFilter` (a drop-down whose first choice shows everything; tag chips only for what a row holds; `SegmentedControl` only to switch a view). Agreed default (Derryn, "Defaults will do", 4 Dec 2026): the table straight on the page (the Models, Data and RBDs way), never in a card or a titled Panel; on a phone each row is the name, one meta line and the ⋯ (the Orders way); one row-name look (`lib-name`); status in a table is a `Chip`.
- **Done:** `SectionToolbar` and `ListFilter` built, and `SectionList` draws its bar with them. The shared phone rows (`list-rows`, `SectionList.css`): every `SectionList` page, the Assets and Products registers (`RegisterList`: their own labelled grid is gone; a number says what it counts with `data-label`) and Simulation runs (its compare box at the left, `lib-pick`). Hand-built bars moved onto `SectionToolbar`: `RegisterList`, Simulation runs (its diagram filter is now a `ListFilter` at the right, the count at the left), the Explorer's Classes and Parts and stock tabs, the asset search's found list; the Help drawer's, the public guides page's and the sub-system picker's search rows are plain rows of their own (no `tablebar`).
- **Done, maintenance lists:** Orders (Open, Due soon, Closed), Packages and Field reports are off their cards (Due soon's titled Panel too: its "Create N work orders" sits above the bar and the count says what's due in the window), on `SectionToolbar` and `ListFilter`. Every work order row has a ⋯ (Open, its package, Cancel work order… for an open one, the work order page's own form), on a phone too (`maint-cards` rows keep their meta line and gain the ⋯); every package row has a ⋯ (Open, Raise this visit or Open work order #N, Resume, Restore, then Retire…, greyed with why while a visit is open). Packages' status is a `Chip` (`packageStatusTone`: active success, paused warning, a late visit danger, retired neutral). Row names are `RowLink` (`lib-name`) everywhere; a field report's in-place name is `link quiet lib-name`. The Due soon and Packages tables and Field reports use the shared phone rows.
- **Done, round two (review job 5):** the last tables in titled Panels or a card are on the page. Reports: Your reports has the bar (count, search), ink row names and a ⋯ (Open, Edit); Saved analyses and Shared links are second lists (`Section` `ruled section-more`, their own bar and ⋯). Forecasts: the fleets' list is the page's list (no Fleets Panel); Position classes is a second list with a ⋯ and the shared row-name look (a `link quiet lib-name` button is ink now, `table.css`). RCM studies: "On your asset tree" is a second list after the studies, with a ⋯ (Open, Open its maintenance tasks). Orders › Due soon: the task name is the row's link (what it's on) and every row has a ⋯ (its work order, its package). Simulation runs: the row name in ink, the status in its own cell, a ⋯ (Open, Open the diagram). Libraries: the search is in `SectionToolbar` with a count, and the sections sit at even gaps. Orders' search placeholders no longer cut ("Search open orders…", "Search closed orders…"). `HomePanel.css` is gone.
- **Left:** nothing in this job. The `maint-badge` pill (warranty, a part's level) stays for chips (role 16).
- **Guard:** `frontend/src/components/sectionListGuard.test.js`: `tablebar`, `section-tablebar` and `section-type-filter` only in `SectionToolbar.jsx` (its `PENDING` list is empty and must stay so); the bar styled only in `index.css` and `SectionList.css`, with no page variants; no `<table>` or `SectionList` inside a `Panel` (or a local wrapper of one) on a `SectionHeader` page or in a component it imports.
- **Size:** medium.

### 33. Cards and boxes: one `Card` with sizes: `done` (review job 7, 4 Dec 2026)

- **Use:** `Card` ([`components/Card.md`](components/Card.md)) with two sizes: a page card (`size="page"`: 24px padding, the hairline shadow) and an inner box (`size="inner"`: a border, no shadow, 16px or, with `pad="sm"`, 12px padding); `as` picks the element. `cardClass()` gives the classes for a shared component that takes a `className`. A section standing on its own on a page is `Panel.Section page`.
- **No margin on a card.** `.card` lost its `margin-top`; the page's flow gives the gap (`:where(.app > *, .set-section > *) + .card`, the same weight as before), and a grid, stack or pane gives its own (the fault tree editor, a new prediction, the library record pages, a package page now set theirs). Checked by measuring the gap above every card on every page, and on every tab of the RBD, model, product, Settings and list pages, at 1280 and 400 before and after: the only changes are cards that had the margin added on top of their grid's or stack's own gap (36 → 24 on library records, 40 → 16 between a new prediction's stacked cards on a phone, 36 → 12 between outage-history cards and library tiles on a phone) and the Missions tab's empty state, which now sits at the pane's 8px instead of 24.
- **Moved:** all 157 `className="card …"` sites in 77 files are `<Card>` (or `cardClass()` where the element is a shared component); the 52 `maint-card` sections are `Panel.Section page`, and `maint-card` is gone.
- **Guard:** `frontend/src/components/cardGuard.test.js` fails when a component writes the `card` class itself or `maint-card`, and when a stylesheet draws a new box of its own (a 1px solid border, a large radius and padding) outside Card and Panel. `cardGuard.baseline.json` lists the boxes left, in groups with why; it may only shrink.
- **Boxes:** 16 own-box classes that were plain boxes are inner cards (calculator answers, interval and covariate results and input groups, the Compare groups settings, RBD measure charts and the as-of note, signal storage, fit options, API reference endpoints and tiles, the share link, reading summaries and changes, the zero-failure bound, work-order actions), their border, radius, padding and white fill gone from their CSS; mixed paddings (8/12, 12/16) became 12 or 16. Three rules no component used went (`calc-covs`, `home-start`, `.detail-panel .plotwrap`). The guard's list is down from 66 to 47.
- **Left:** the toned notes (10) move to `Callout`; the grey boxes (6) need a look at what each is; the rest are floating layers, controls, the model frame's chart cards and the public site, each listed with why.

### 34. Reasons that only show on hover: `in progress` (branch `ds/visible-reasons`) (review job 8)

- **Rule (default), written in [`components/Tip.md`](components/Tip.md) and the README's Tooltips:** a greyed control's reason is a muted line beside it, [`Reason`](components/Reason.md) or `Button`'s `reason` (like `FormModal`'s `missing`); a column's help is [`ColumnTip`](components/ColumnTip.md), the "?" `Tip` in the heading; `title` is only for text cut short and icon-only buttons.
- **Done (December 2026):** greyed controls with a reason only in `title` 75 → 36 (the rest are mostly descriptions on buttons that are sometimes busy, icon-only buttons and cells of dense tables); shared parts say why on the page (`EmptyState` actions, `ChoiceTile`, `SegmentedControl`, the tree's add row; `FormModal`, `ImportPane` and the refit pane no longer repeat their note as a title); column headings with a `title` 95 → 9 (the 9 left are whole names of shortened headings).
- **Guard:** `frontend/src/components/reasonGuard.test.js` (`reasonGuard.baseline.json`, shrink only).
- **Left:** about 400 meaningful `title`s on spans, chips and enabled buttons; reasons inside dense table cells (the LSA tick box, an RBD design row's "must work", a prediction line's own rate) and on icon-only buttons, which need a per-table answer.
- **Size:** large (one PR so far).

### 35. Tabs and tool pages: where things go: `in progress` (rule written; branch `ds/docs-plain-tabs`) (review job 9)

- **Rule (written in [`components/Tabs.md`](components/Tabs.md) and the README's layout):** a page's tabs go on the page, under its header (Settings, Orders). The model and RBD pages, whose tabs sit inside a card, move when they're next touched, not now.
- **Calculators:** not moved (a right rail on a model, a top row on an RBD, a card above the result on a tool), only their spacing fixed. **Done:** the model Calculator's "What to calculate" no longer wraps its words in the rail (`SegmentedControl`'s new `stack`: one option per row); the model picker's source switch (Optimal replacement, Calendar replacement, the RBD block dialogs) no longer touches the "Model" label under it (the picker's parts sit a field's gap apart, its label a label's gap above the switch).
- **Left:** the model and RBD tabs onto the page. (The RBD Calculator's "Confidence band" is a `Field` with the standard `Checkbox` since job 31's pass.)
- **Size:** small.

### 36. Layout utilities (rows and stacks): `stage 1 done` (branch `ds/layout-utils`) (review job 11)

- **Extends** job 24.
- **Use:** `stack`, `cluster` and `actions` with `gap-N`, `items-*`, `justify-*`, `flex-nowrap` and `inline-flex` (`utilities.css`), or `Stack`, `Cluster` and `Actions` (`components/ui/Layout.jsx`). See [`components/Layout.md`](components/Layout.md). A row of buttons is `actions`: primary last, `justify-end` in a dialog's or pane's foot.
- **Done, stage 1 (December 2026):** every stylesheet rule that was a lone class setting only flex and a gap (and align, wrap, justify, direction), whose class nothing else styled as the element itself, is gone: 223 rules in 55 stylesheets, their elements (331 places in 166 files) on the classes. A class that carried a margin as well kept only the margin. A class still named by another rule (`.x-actions button`), a test or a script stays on the element as a hook beside the utilities. Rules that only set flex and a gap: 303 → 129 (84 → 62 combinations); `*-actions` / `*-foot` / `*-btns` classes styled: 96 → 77, written on elements: 194 → 151. `layoutGuard.test.js` fails on a new one (baseline per file, shrink only).
- **What changed on screen:** nothing at one line. Where a row had two gaps (row and column), the one gap is the column gap, so a wrapped row's line gap moved by 2–4px (17 rows: `maint-tz`, `xcn-inline`, `api-args`, `rbd-answer-big` 4 → 8px; `sg-inline-row`, `lib-entry-head` 6 → 8px; `fit-method`, `ma-actions`, `ts-actions`, `rw-bar`, `sg-bar`, `unsaved-fit-actions`, `rbd-improve-sim`, `rbd-measure-adv-body`, `unit-field-row`, `mp-start`, `mp-compute` 8 → 12px). Rows whose two gaps differed by more than 4px were left.
- **Left:** the 129 rules in the baseline: classes another rule also styles (a phone rule, a `:has()`, a parent's override), two classes with flex on one element (`mapper` with `ds-mapper`, `chip-row` with `rbd-intervals-blocks`, `card-head-actions` with `pred-lines-actions`, `reading-change-foot` with `row`), bodies of `Panel.Section` and `Section` (which lay themselves out), and rows with two gaps far apart. The margin-only rules (632 in the review) and the toolbar and filter classes (75) are for later passes, as files are touched.
- **Size:** medium, as touched.

### 37. One phone breakpoint (720px): `done` (branch `ds/breakpoint`) (review job 13)

- **Rule:** the phone layout starts at 720px (`usePhone`), and only there. Two wider steps are allowed for layouts that run out of room first: 900px (two columns become one) and 1100px (side panels, more columns); opposites 721, 901 and 1101px. Listed in `tokens.json` (`breakpoint`) and the README's Layout section.
- **Done (December 2026):** 105 widths moved, in 36 files: every phone-ish `max-width` (480, 520, 560, 600, 620, 640, 700, 760px) is 720px; 820, 860 and 960px are 900px; 1180px is 1100px; `min-width` 701/720px is 721px, 900/960px is 901px, 1100px is 1101px (so no width gets both layouts). The `matchMedia` strings in `Plot`, `CompareGroups` and the data model page moved with their CSS. Fields' 16px text (so iOS doesn't zoom) was at 600px for `.ctl`; it's at 720px now, as the touch block already forced it there for every field.
- **Not moved:** container queries (`@container`), which measure a pane, not the window.
- **Guard:** `frontend/src/breakpointGuard.test.js` reads the widths from `tokens.json` and fails on any other width in an `@media` query or a `matchMedia` string.

### 38. Buttons: share the resets, keep the default: `in progress` (branch `ds/docs-plain-tabs`) (review job 14)

- **Decision (default):** a bare `<button>` stays the primary style (`index.css`); there are 1,143 raw buttons against 75 `<Button>`s, so changing the default now would restyle the app. One header button height came with job 8's header layout.
- **Use:** `className="plain"` for a button that draws nothing of its own (a row, a title, a disclosure, a text action), instead of repeating `background: none; border: 0; box-shadow: none; padding: 0; font: inherit`. See [`components/Button.md`](components/Button.md), "Plain buttons".
- **Done (December 2026):** the `plain` class, and 9 rules moved onto it (a tenth, `linkish`, was retired by the links job) (the failure report rows, the repairable model's cause rows, Assets' "Items of your products", `Fold`'s head, the consent page's sign-out, the RBD cost range toggle, the part type picker's name, the tree's add rows, the libraries' Add… menu), with two hover rules that only undid the primary's hover. `Button.md` now says the heights as they are.
- **Guard:** `frontend/src/components/plainButtonGuard.test.js` counts, per stylesheet, the rules that still write the reset themselves (all of background none, border none and box-shadow none, or `all: unset`; the review's 86 also counted rules that reset only one or two of them): 43, from 52; a file's count may only go down.
- **Left:** the 43, as their files are touched (the `all: unset` ones need their own display, alignment and white-space restated when they move); the outlined variants' 30px height (`Button.md`).
- **Size:** medium, as touched.

### 39. Guards from the review: `done` (review "Guards worth adding")

- **Built (December 2026), each with a baseline that may only shrink:**
  - **Control heights** (stylelint, `declaration-property-value-disallowed-list`): a `height`/`min-height` typed in px between 24 and 48 fails. The 103 that were exactly 28, 32, 40 or 44px are now `control-sm`/`-md`/`-lg`/`-touch` (no change on screen); 67 are left (the 36px ones, 30, 34, 42…), mostly in `index.css`, the RCM worksheet and the Explorer.
  - **Motion token:** `duration-*` (instant 0s, fast 120ms, base 150ms, slow 200ms, cue 450ms, loop 1.2s, wait 1.6s) and `ease-*` (standard, enter, loop) in `tokens.json`; all 69 typed times in transitions and animations (and the RCM tree's inline one) use them. The agent's running-tool dot went from 1s to the 1.2s loop beat; nothing else changed. Stylelint now fails on a transition or animation time in s or ms (baseline 0).
  - **A size with its line height:** `lineHeightGuard.test.js` (94; see job 29).
  - **Inline styles:** `inlineStyleGuard.test.js`, typed space, type size, radius, z-index and times in JSX `style={}` (92, most in Settings, the Calculator and the fleet pages).
  - **Colours in JS:** `jsColourGuard.test.js`, outside `plotTheme.js`, the logo and the Google mark. The charts that typed their own colours now use `plotTheme.js`: the reference diagonals (Diagnostics, Recurrent diagnostics) are `REFERENCE`, the TVC labels `MUTED`, the faint data and bands `withAlpha(INK, …)` and `withAlpha(ACCENT, …)` (Joint, RBD PFD, Result view, ALT life–stress, Demonstration test, Recurrent calculator), and three hand-written hex-to-rgba helpers are `withAlpha`. The faint inks moved from the pre-v2 blue-black to the `text` role. Left: the data model graph's palette (13 in `dataModel.js`), which is the Explorer graph's own key colours.
  - **Dead CSS:** `deadCssGuard.test.js`. The 69 dead classes it found (132 rules, among them `login-field`, the old recent-models list, the joint-model result, the units field, the decision rows, the covariate rail) are gone; the baseline is empty.
- **Elsewhere:** own-box classes (job 33), upgrade prompts (job 27), the list bar (job 32), swatches, links, reasons and plain buttons each have their guard; allowed `@media` widths come with job 37.
  - **Phone width and type scale (smoke):** `phonewidth.spec.js` (job 31) and `typescale.spec.js` (job 29).
- **Left:** the baselines themselves, as files are touched.

