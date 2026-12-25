# Reliafy design system

Reliafy is reliability engineering software for asset-intensive organisations: it turns failure and condition data into decisions — when to replace, when to inspect, how many spares to hold. The interface is an instrument: a warm paper ground, one cobalt accent, hairline borders, and numbers set to be read.

This is version 2: the app's look, with every value following a few rules.

## Where it lives

- **`tokens.json` (this folder) is the source** of every colour, type size, space, radius, shadow and control height, for both themes. Change values here, never in CSS.
- **`frontend/src/tokens.css` is generated from it**: run `npm run tokens` in `frontend/`. `tokensSync.test.js` fails if the two differ, and `tokenNames.test.js` fails on a name from before v2.
- **`frontend/src/index.css` is only the ordered list** of the shared stylesheets in `frontend/src/styles/` (the order is the cascade): where this folder says a rule is "in `index.css`", it is in one of those files. The focus rule and the `body` base are in `styles/base.css`, the phone touch block in `styles/forms.css` and the phone layout in `styles/phone.css`; a new rule goes in the file that owns its subject, never in `index.css`.
- **`components/`** holds one guideline per shared component (`frontend/src/components/ui/` and `RowMenu`). Update the guideline in the same change as the component.
- **The logo and icons** are the app's own: `frontend/public/favicon.svg`, `frontend/src/components/Logo.jsx`, `frontend/src/components/icons.jsx`.
- **The Reliafy design system artifact** on claude.ai is the browsable copy of this folder, for reading and sharing. It is refreshed from here after a change merges; edits made there don't reach the app.

## The rules in one place

- **Two themes, one set of names.** Light and dark use the same token names; only the values behind them change.
- **Colour comes in ramps.** Eight colours, each in eleven steps from 50 (lightest) to 950 (darkest). A step number means the same lightness in every colour, so a step does the same job everywhere (below).
- **Components use roles, not ramps.** Build with `text`, `bg-surface`, `accent`, `danger-text`, … These semantic tokens point at ramp steps. Reach for a raw step (`teal-200`) only for something no role covers.
- **Eight type sizes, each with its own line height** on a 4px grid: 12/16, 13/20, 14/20, 16/24, 20/28, 24/32, 32/40, 40/48. Always use `fs-N` with `lh-N`, or a named style.
- **Three weights:** 400 for reading, 500 for labels, 600 for headings and emphasis. Never 700.
- **Buttons:** a bare `<button>` is the primary style, on purpose, for now (`components/Button.md`); write `<Button>` for an action, and give a `<button>` that draws nothing of its own (a row, a title, a disclosure) the `plain` class rather than resetting it in your own rule.
- **Everything sits on a 4px grid:** spacing, line heights and control heights.
- **One control height per size:** buttons (outlined ones too), inputs, selects, the list search and segmented controls are all 32px (`control-md`), or 28px compact (`control-sm`), or 40px on a phone (`control-lg`); an icon-only button is an `IconButton`, square on the same heights; every tab is 40px (`control-lg`); the "?" tip is a 20px disc, a 40px target on a phone. A text box is exactly that height (`.ctl` sets `height`, not just a minimum), so padding or a font never adds a pixel. The app's frame has two more: the top bar's workspace picker and help button are 36px (`control-bar`); on a phone the frame's own targets (menu button, help, workspace picker, the drawer's close button and rows) are 44px (`control-touch`). The sidebar's fold toggle and sub-menu rows are `control-md`.
- **Touch on a phone:** at 720px and under (`usePhone`), every button, input, select, tab, segment and sidebar entry is at least 40px tall (`control-lg`), icon-only buttons 40px wide, and anything you type into uses 16px text. One block in `index.css` does it at no weight, so a control that sets its own size on purpose keeps it. A shared part whose own minimum would beat it (the `Select` trigger, a fold head) restates `control-lg` in its own phone rule (job 31 in `consolidation.md`).
- **Shared components, checked:** `npm run lint:js` (`frontend/eslint.config.js`, run in CI) fails on a raw `<select>`: use the shared `Select`.

### One component per job

- **Before building any UI, use the shared component `consolidation.md` lists for the job.** Where it's planned and not built yet, use the nearest existing shared component until it is.
- **Never add a new class family for a job that already has one** (another `*-field`, `*-empty`, `*-toast`, `*-table`…).
- **A PR that touches a file with a listed duplicate moves that spot onto the shared component**, or says in the PR why not.
- **Bounds: one helper, two layouts, never any other wording.** The level rule (`levels.js`) picks the side: a life (B-life, mean or median life, life left) and a chance of surviving (the reliability over a time, the chance of no failure or stoppage) get a 90% one-sided lower bound, a chance of failing a 90% one-sided upper bound, everything else (a plotted band included) a 90% two-sided interval, and every result says which. Take the level from `LEVEL_TEXT` / `levelPct`, never a typed "90%". `formatBound` (in `format.js`, guideline [`components/format.md`](components/format.md)) writes both layouts; `boundText` (`panel.js`) is its row form for older callers.
  - **Row form**, only where the bound has its own line or cell (a `Panel` fact row, a table cell): **low–high · 90% two-sided**, **≥ low · 90% one-sided** or **≤ high · 90% one-sided**. "7,150–9,870 h · 90% two-sided"; "≥ 1,640 h · 90% one-sided". The value sits on its own line above.
  - **Sentence form**, everywhere else (running text, notes and hints): **value (low to high, 90% two-sided)**, **value (at least low, 90% one-sided)** or **value (at most high, 90% one-sided)**. "4,570 h (3,810 to 5,330, 90% two-sided)"; "B10 life 418 h (at least 359, 90% one-sided)"; "Chance of failing 2.1% (at most 3.4%, 90% one-sided)".
  - In both, a unit goes once: after the range in the row form, after the value in the sentence form; a % goes on every number ("57%–80%", "57% to 80%"). Never "at 90%", "≥" in a sentence or "to" in a row.
- **No fixed-preset horizons: every horizon uses `Horizon`** (Derryn, 2 Dec 2026). Any horizon or time window a user picks (how far ahead, how long, how far back) takes any value and a unit the caller offers; presets are shortcuts only, never the only choice, and never a hard-coded window. A server's limit is said in the control as a check, never a silent clamp, and every result says the horizon it used. Guideline [`components/Horizon.md`](components/Horizon.md); the places still to move are job 26 in `consolidation.md`.
- **Numbers use one locale, through `format.js`** (comma thousands, point decimals, whatever the browser's language). Never call `toLocaleString()` bare or with a locale of your own, and never `toPrecision` for display. `formatGuard.test.js` counts what's left per file and fails if any file gains one.

## Colour

### How the ramps work

Every colour has the same steps, and each step does one job:

| Step | Job | Contrast it guarantees |
| --- | --- | --- |
| 50 | Page canvas (neutral); the background of a status or kind box | — |
| 100 | Hover and selected tints; subtle fills; quiet dividers | — |
| 200 | Borders of tinted boxes; standard dividers | — |
| 300 | Decorative strokes, chart axes | — |
| 400 | Disabled text and icons only | ≈2.3:1, never readable text |
| 500 | Control borders, icons, chart marks | ≥3:1 on white and canvas |
| **600** | **First step safe for text.** Solid fills with white text; icons | ≥4.5:1 on 0, 50, 100 and its own 50 |
| 700 | Coloured text on its own tint; hover of a 600 fill; secondary text | ≥5.5:1 on its own 100 |
| 800–950 | Strong text, headings on tints; 950 is the main text colour | — |

So the colour of a thing is a role plus a step. For example, a teal kind is a `teal-50` box with a `teal-200` border and `teal-600` dot. A warning is an `amber-50` box with a `amber-200` border, an `amber-600` icon and `amber-700` text.

### The colours

- **Neutral** is a warm grey, tinted towards the paper canvas, so text, lines and backgrounds all belong together. (Before, the text was a cool blue-black on warm paper.)
- **Blue** is the brand and the only accent.
- **Green, amber, red** mean something: good, a caveat, bad. Nothing else.
- **Teal, violet, pink** are for telling kinds apart: model kinds, RBD blocks, fault-tree gates, maintenance types. They never mean good or bad. Pink replaces the old amber kind, which looked like a warning. Grey (`cat-grey`) is the "other" kind.

### Roles

- **Grounds:** `bg-canvas` for the page; `bg-surface` (white) for cards, controls, menus; `bg-subtle` for recessed fills such as table headers, wells and addons.
- **Lines:** `border` for cards and tables, `border-subtle` for inner dividers. Use `border-control` for anything you type into or press. It meets 3:1, so the box is visible; hover makes it `border-control-hover`.
- **Text:** `text` for content, `text-secondary` for labels and meta lines, `text-tertiary` for hints and placeholders. `text-disabled` is for disabled items only. `text-on-fill` goes on any solid 600 fill.
- **Accent:** `accent` is the fill of the one primary button, the switch "on" state and selection markers. `accent-hover` is its hover/pressed fill and `accent-text` is for links and accent words. A chosen chip or segment gets `accent-subtle` with an `accent-border`, and hovered rows get `accent-wash`. Never use the accent for decoration.
- **Status:** each of `success`, `warning` and `danger` has four tokens: the colour itself (icons, fills), `-text`, `-bg` and `-border`. Always pair a status colour with a word or a ✓ ! ✕, because green and red differ by hue more than lightness.
- **Kinds:** each of `cat-teal`, `cat-violet` and `cat-pink` has a `-bg` and a `-border`; `cat-grey` has neither. Text on a kind tint stays `text`.
- **Other:** `icon-standard` is the RCM performance-standard icon. `scrim` dims the page behind modals and `scroll-shade` marks a table edge with more to scroll to. `brand-mark` (#2f6df6) is the logo square only, and never changes with the palette.

### Dark theme

There are two themes, `light` and `dark`, built from the same ramps. Only the roles change, so a component written with roles works in both without changes.

- **Grounds go darker as they recede.** `bg-canvas` is `neutral-975`, `bg-surface` (cards) `neutral-950` and `bg-subtle` `neutral-925`. A card is lighter than the page, the reverse of light mode, which is how depth reads on dark.
- **Text flips to the light end.** `text` is `neutral-50`, `text-secondary` is `neutral-300` and `text-tertiary` is `neutral-400`. All of them are 7:1 or better.
- **Coloured text uses the 400 step** instead of 700 (`accent-text`, `success-text`, …). That step is 6.6:1 or better on every dark ground.
- **Solid fills stay at 600** (`accent`, `success`, `warning`, `danger`), so white text on them keeps 5:1 or better in both themes.
- **Tints are quiet.** Status, kind and accent backgrounds are their colour at about 16% over the surface, and borders are at about 45%. A full-strength dark red box shouts.
- **Shadows get heavier** (black at 40–60%), because a soft grey shadow disappears on a dark ground. The focus ring becomes `blue-400` with a gap in the surface colour.
- **Charts:** `chart-1` becomes `blue-400` and `chart-7` becomes `violet-400` (the indigo is 2:1 on dark). Gridlines and axes move to the dark neutrals.
- **Known gap:** the `danger` fill is 2.95:1 against the dark surface, just under 3:1. The ✕ and the word carry the meaning.

Turn it on with `data-theme="dark"` on `<html>`. To follow the system setting, set the attribute from `prefers-color-scheme` and let a toggle override it. Set `color-scheme: dark` too, so native selects and scrollbars match.

### Focus

Every control shows one ring on keyboard focus: a 2px gap, then a solid 2px ring in `focus-ink` (`blue-600` in light, `blue-400` in dark; 5:1 or better on any surface).

- **It's one global rule** in `index.css`: `:focus-visible { outline: 2px solid var(--focus-ink); outline-offset: 2px }`. Drawn as an outline, it never fights a component's own shadow, and no control falls back to the browser's ring. Don't write your own focus style.
- **Where an outer ring would be clipped** (a row in a scroller, a tab, a segment, a joined group), set only `outline-offset: -2px` on that element's `:focus-visible` (or `box-shadow: var(--focus-ring-inset)` with `outline: none`).
- **Text fields** keep their accent border plus `focus-ring` on any focus, mouse included, so you can see where you're typing.
- Never remove focus without replacing it.

## Charts

Series carry a role, not a colour of their own:

- The fitted curve is `chart-1` (the accent) and its confidence band is `chart-band`.
- Observed data is `chart-data-ink`; a band around it is `chart-band-neutral`.
- Reference lines are dashed `chart-reference`. An optimum is a `text` marker with a label.
- Several comparable series take `chart-1` … `chart-8` **in order, never by rank**. Series 2–8 are unchanged from the app: they were checked for colour-vision deficiency on adjacent pairs.
- Colour is never the only cue. Lines a reader has to tell apart beside a solid one differ in dash too (`seriesDash`), lines of equal standing (stress levels, groups, items) each take a dash and a marker (`lineDash`, `seriesSymbol`) and a name in the legend, and two kinds of bar on one chart differ in fill: one solid, one hatched (planned outages).
- Use a transparent background with `chart-grid` on the y-axis only. Axis lines and ticks are `chart-axis`, axis titles use the `small` style in `text-secondary`, and the legend sits top-left above the plot. Bars get `radius-sm` corners.
- Write numbers in full ("12,000") and dates day first ("1 Nov 2026").

## Type

IBM Plex Sans for everything; IBM Plex Mono for IDs, code and dense numeric readouts. Both load from Google Fonts.

- **The base is `body`:** the page's `body` is 14/20 (`index.css`), so text with no size of its own (a bare `dd`, a link, a list) is on the scale, never the browser's 16px, and anything that sets only a size inherits a 20px line, never `normal`.
- **Each named style is a class**, `.type-<style>` (`.type-heading-xs`, `.type-small`, `.type-mono`…), generated into `tokens.css` from `type.groups` in `tokens.json` by `npm run tokens`: size, its line height, weight, tracking and family, all from tokens. Use the class on an element that only needs a style; a component's own rule may instead write the same tokens.
- **A rule that sets a size sets its line height too:** `font-size: var(--fs-N)` always comes with `line-height: var(--lh-N)` in the same rule. A deliberate exception (a one-line pill or badge at `line-height: 1`, a tight title row) says so in a comment.

| Style | Size / line | Weight | Use |
| --- | --- | --- | --- |
| `display-lg` | 40/48, -0.02em | 600 | Landing hero only |
| `display` | 32/40, -0.02em | 600 | Public-page article and section titles |
| `heading-lg` | 24/32, -0.01em | 600 | Page titles; article h2 |
| `heading` | 20/28, -0.01em | 600 | Section headings; stat values |
| `heading-sm` | 16/24 | 600 | Card titles |
| `heading-xs` | 14/20 | 600 | Section titles inside a card or form (`Section`, `Panel.Section`: always 14/20) |
| `body-lg` | 16/24 | 400 | Ledes |
| `body` | 14/20 | 400 | Default text, controls |
| `body-strong` | 14/20 | 600 | Buttons, emphasised values |
| `small` | 13/20 | 400 | Subtitles, meta lines, dense table cells |
| `label` | 13/20 | 500 | Field labels, breadcrumbs, small buttons |
| `caption` | 12/16 | 500 | Chips, table headers, counts |
| `help` | 12/16 | 400 | Field help, footnotes |
| `mono` | 13/20 | 400 | IDs, code, numeric readouts |

- Only the 32px and larger display sizes are for public pages. The app tops out at `heading-lg`.
- **Muted text is one class at four sizes:** `text-muted` (`body`), `text-muted sm` (`small`), `text-muted xs` (`help`), `text-muted lg` (`body-lg`, public-page intro lines only), in `text-secondary` at regular weight (`frontend/src/text.css`, [`components/MutedText.md`](components/MutedText.md)). No other class sets muted text; a class beside it carries layout only.
- Numbers that are compared (stats, tables) use tabular numerals.
- Controls use 16px text on a phone so iOS doesn't zoom.

## Space, shape, depth

- **Spacing:** `space-N` is N × 4px: 4, 8, 12, 16, 20, 24, 32, 48, 64.
  - Inside a control: `space-3` horizontal.
  - Between related things: `space-2`.
  - Between fields: `space-3`.
  - Between sections: `space-4`.
  - Card padding and the gap between cards: `space-6` (the page or the layout gives the gap; a card has no margin). An inner box (`Card size="inner"`): `space-4`, or `space-3` when small.
  - Between page regions: `space-8`.
  - **Two fine steps, for dense things only:** `space-0-5` (2px) and `space-1-5` (6px). Use them inside chips, badges, compact controls and table cells, where 4px or 8px would visibly change a row's height or a chip's shape. Never use them between blocks, fields or sections. Any other off-grid value (1, 3, 5, 7, 10, 14px…) snaps to the nearest step.
- **No px for space, type size, radius or layer.** Write `var(--space-N)`, `var(--fs-N)`, `var(--radius-*)` and `var(--z-*)`; 0 stays 0.
- **Radius:** `radius-md` (6px) for controls, buttons, chips and menus. `radius-lg` (12px) for cards, modals, drawers and result boxes. `radius-sm` (4px) for small marks and chart bars. `radius-full` for switches, avatars, discs and pills.
- **Layers (`z-index`):** one scale, lowest first. Local layers order things inside one scroller or component: `z-raised` 1, `z-sticky` 2 (sticky rows, columns, footers), `z-sticky-head` 6 (a table's sticky header). Page-wide layers: `z-float` 10, `z-dropdown` 20, `z-popover` 30, `z-navbar` 40, `z-chat` 50, `z-canvas-menu` 60, `z-drawer` 70, `z-sheet` 90 (phone sheets), `z-sheet-menu` 95, `z-toast` 98 (under an open dialog, so it never covers the dialog's buttons), `z-overlay` 100 (dialogs), `z-overlay-menu` 200 (menus and drawers over a dialog), `z-fullscreen` 1000, `z-top` 1100. To sit one step above or below a layer, write `calc(var(--z-sheet) - 1)`, never a new number.
- **Borders, not shadows.** Cards get a 1px `border` plus `shadow-sm` as a hairline lift. `shadow-md` is for sticky bars and dragged items; `shadow-lg` is for menus, popovers, modals and drawers.
- **Icons:** `icon-sm` 14, `icon-md` 16, `icon-lg` 20.
- **Motion:** every transition and animation names a duration token, never a typed time: `duration-base` (150ms) on colour, border, shadow and opacity, the default; `duration-fast` (120ms) for small moves inside a control (a caret turning); `duration-slow` (200ms) for things that slide in (the phone menu, drawers, sheets), and nothing longer for a control's own state; `duration-cue` (450ms) for a one-off cue on something new; `duration-loop` (1.2s) and `duration-wait` (1.6s) for one beat of a loop (the agent's typing dots; the wait pulse); `duration-instant` (0s) for a change made at once after a delay. Curves: `ease-standard`, `ease-enter` (something arriving), `ease-loop` (a pulse). Nothing bounces, and anything that moves stops under `prefers-reduced-motion`.
- **Control heights:** a control's `height` or `min-height` is `control-sm` (28px), `control-md` (32px), `control-lg` (40px, every control on a phone) or `control-touch` (44px, the frame's touch targets), never a typed px value between 24 and 48.

## Content fundamentals

Write like an engineer briefing a manager: **the figures first, then the detail.**

- Use plain words and short sentences, with no jargon the user didn't bring. Say what a thing does, not how clever it is.
- **Results are labelled numbers, never interpreted.** Show each figure with its label, unit and range, plus test results, method and assumptions: "Optimal replacement age: 9,800 h", "Cost rate vs run to failure: −31%", "Shape β: 1.8 (90%: 1.2–2.6)". The app never writes a sentence or a verdict that reads the outcome ("Replace at 9,800 hours to cut…", "About 7% will still fail", "β > 1 means failures come faster", "Deteriorating", "proven"): what a result means is the analyst's call, and what a quantity means belongs in the guide. Kept: factual warnings on whether the method holds (few failures, no convergence, bounds unavailable, input problems), factual states written as labels ("Minimum cost rate: Run to failure"), errors that say what to do, and a page's purpose line and form help.
- Use sentence case everywhere: buttons, tabs, headings, chips.
- Address the user as "you". Use British/Australian spelling: organisation, colour.
- Always show the unit ("14,210 h", "Weibull · hours"). Write numbers in full ("12,000", never "12k") and dates day first ("12 Nov 2026").
- Errors say what to do: "Enter a time above 0."
- Distribution parameters use SurPyval names in code and the API (Weibull `alpha`, `beta`); on screen they are labelled by meaning with the usual symbol (Scale η, Shape β), from the shared parameter labels.
- No emoji. Glyphs carry meaning: ✓ good, ! caveat, ✕ bad, ⋯ more, › disclosure, · separator.

## Layout

- The app has a sticky top bar on `bg-surface` with a `border` bottom edge, and a collapsible sidebar. Content sits on `bg-canvas`.
- **The sidebar starts folded from 721 to 1100px** (a 60px rail of icons), so a 768px window gives the page 708px, not 563px. Its toggle still opens it; that choice lasts until the window crosses 1100px or the page reloads, and never changes the choice remembered for a wide window (`AppShell`). Above 1100px it is open unless the person folded it.
- A page is a `PageHeader` (breadcrumb, name, one meta line, one primary action), then cards.
- A result page is a `ResultSummary` (at most four labelled `StatTile`s, no sentence), then one chart, then the details folded away. Tiles are a fixed width (232px, four to a desktop card), aligned left, and wrap; a reliability is always a percentage and a unit goes with its value.
- Nothing scrolls the page sideways at 400px wide: wide tables scroll inside their own container.
- **A list page** is the list-page template: `SectionHeader`, at most one `SectionStarter`, then `SectionList`, the table on the page ([`components/ListPage.md`](components/ListPage.md)). One bar, `SectionToolbar` (the count, one type filter as a drop-down, `ListFilter`, and the search); status as a `Chip`; a ⋯ at the end of each row; on a phone each row is its name, one meta line and its ⋯. A list that can't be a `SectionList` still uses `SectionToolbar` and the same rows.
- **A tool page** (a Decisions tool that works out an answer: Strategy, Forecasts, a new maintainability prediction) is the tool-page template: `SectionHeader`, what chooses the view (a mode switch or the tabs), then one card with the inputs, **Calculate** at the end of them on the left, and the answer; one gap between each ([`components/ToolPage.md`](components/ToolPage.md)). One run verb everywhere, **Calculate** ("Calculating…", "Calculate again" once an input changed), from `RunButton`; a model's source switch is always **Saved model | Type parameters**.
- **A page's tabs go on the page, under its header** (`PageHeader`, then the tab row, then the panel), never inside a card, and never a `<Tabs>` inside a tab panel: views inside a tab are a `SegmentedControl` ([`components/Tabs.md`](components/Tabs.md), "Where tabs go"; `guardTabs.test.js`). Every tab is `control-lg` tall.
- **Rows and stacks are the layout utilities:** `stack` (a column), `cluster` (a wrapping row) and `actions` (a row of buttons, primary last, at the end of a dialog's or pane's foot), with `gap-N`, `items-*`, `justify-*`, `flex-nowrap` and `inline-flex`, or the `Stack`, `Cluster` and `Actions` components ([`components/Layout.md`](components/Layout.md)). Never a new stylesheet rule that only sets flex and a gap: `layoutGuard.test.js` counts them per file and they may only go down.
- **Breakpoints are window widths, not content widths.** Even with the sidebar folded, a 768px window leaves a page 632px inside its padding (888px at 1024), less than the desktop layout had at 1280. So a layout that splits into columns or panes decides by its own width with a container query (below), not the window: the model pages' tab body stacks under 680px (`mfresult`), a list leaves out its `lib-opt` columns under 720px (`listrows`), the Explorer's heading over the columns wraps under 560px (`tthead`). Check a new layout at 768 and 1024 as well as 1280 and 400.
- **One phone breakpoint: 720px** (`usePhone`). The phone layout, the touch sizes and the 16px text in fields (so iOS doesn't zoom) all start there: `@media (max-width: 720px)`, and `(min-width: 721px)` for desktop-only rules. Two wider steps are allowed, each for a layout that runs out of room before a phone does: **900px** (two columns become one: the landing page, API docs, blog, billing, calculators beside their inputs, the data model, the fault tree) and **1100px** (a side panel or more columns: the agent panel floats, the pricing grid, the landing nav). Their opposites are 901px and 1101px. No other width: they're listed in `tokens.json` (`breakpoint`), and `breakpointGuard.test.js` fails on any other `@media` or `matchMedia` width, since CSS can't put `var()` in a media query. A pane that changes with its own width, not the window's (the Explorer's table pane, a worksheet column), uses a container query (`@container`), which can use the width the pane needs.

## Components

`components/` holds the shared primitives: `Button`, `IconButton` (a button that is only an icon), `Card`, `Chip`, `ChoiceChips`, the one large choice with a line of explanation, `ChoiceTile`, `ContextMenu`, `Field`, the one date and time field, `DateTimeInput` (day first and 24-hour whatever the browser's language), `HelpLink`, `InputGroup`, a number with its unit, `QuantityInput`, the one horizon or time window (any value and unit, presets as shortcuts), `Horizon`, `SegmentedControl` (with `stack` for a narrow column), `Select`, `Switch`, `Checkbox` and `Radio` (`components/Checkbox.md`), `Tabs`, `PageHeader` (and its `Breadcrumbs`, used alone only inside a pane), `Section` and `ResultSummary`, the one "?" tip by a heading (and the rule for hover text), `Tip`, and by a column heading, `ColumnTip`, one line on what each figure in a panel means, `FigureMeanings`, why a greyed control can't be used, said beside it, `Reason` (or `Button`'s `reason`), the list-page template (`SectionHeader`, `SectionStarter`, `SectionList`; `components/ListPage.md`), the tool-page template and its one run button (`ToolPage`, `RunButton`; `components/ToolPage.md`), the one loading state, `Loading` (inline or block), the one error state for a load, `LoadFailed`, the one box for an error, a warning or a note in a page and the one line of error text beside an action, `Callout` and `InlineError`, the one warning that an answer lies outside its data, `ExtrapolationNote`, the one line saying how a changing covariate is applied (proportional hazards or cumulative wear) and what is held, `CovariateMethod`, the Explorer's tree with a tab's columns, `TreeTable` (with Focus here and Pin this branch), a tree-table column's filter (and picking several rows), `ColumnFilter`, the dialog, `Modal`, rows and stacks, `Stack`, `Cluster` and `Actions` (`components/Layout.md`), the one form in a dialog, `FormModal` (Cancel then the submit, "Saving…" while it runs, one error place, `missing` for a greyed submit; in `components/ui/`), the one confirmation, `useConfirm` (with a dry run's counts when the server has to be asked what goes), the one search box for filtering a list, tree or picker, `ListSearch`, and the one search for everything in the top bar, `GlobalSearch`, a fold-out for optional extras with a line saying what's set, `Fold`, a task's Cost, Labour and Parts as folds (both task panels), `TaskExtras`, the one question asked when a task's timing changes, `TaskChange`, the days of a month or a week with what's on them, `CalendarDays` (`components/Calendar.md`), the one detail panel for a record (beside a table, across it, a card on a page or a phone sheet: a head with the kind line, key facts as ruled rows with their bounds, sections that fold, a footer), `Panel`, and a row's kind icon, `LevelIcon` (`PanelKind`). The one chart, `Plot` (downloads, and a visible "Reset zoom" whenever a chart is zoomed or panned), is in `components/` too. The RBD builder's toolbar (`RbdToolbar`) sets out an editor's toolbar: one primary, its settings in one popover, a save status instead of a Save button (autosave, with Undo and Redo), and a check that runs by itself. Every other table uses the one table look taken from the tree table, `Table` (`table`, `table-numbers`, `table-compact`, the classes in `src/table.css`). `WhereItLives` is the one cell that says where a rolled-up record lives in a flat table (the Explorer shows a node's records and everything below it). Every text link has one look, `Link` (`link` underlined in running text, `link quiet` standing alone; `components/Link.md`). The one colour key, a dot, square, bar or line tying words to a chart's or diagram's colour, is `Swatch`, and a key outside a chart is `Legend` (`components/Swatch.md`). `ScrollCue` (a strip that scrolls sideways and says so), `ClampLines` (long text to a few lines, "Show all"), `MoreMenu` (an item's ⋯), `InlineAdd` (adding a row in place) and `Controls` (the text boxes, drop-down, checkbox and radio) have short guidelines too. Their guidelines are in `components/`; the design system artifact shows a preview of each.

- Use one primary button per view; everything else is secondary or ghost. Destructive actions are `danger` text and outline, never a red fill.
- Don't nest grey panels in a card; divide it with `Section`s.
- **Every place that shows one record, or groups a record's figures, uses `Panel`** (`components/panel.md`); no hand-built detail heads. One head, key facts as ruled rows (value over its bound), sections as cards that fold, one footer; never a modal.
- A thing's own actions go in a `ContextMenu` on right-click, and also behind its ⋯ button, never only on right-click. Every such menu follows the one standard (`menuStandard.js`, see `ContextMenu`): Open · Rename… · Move to… · Focus › · Pin this branch · Copy link on top, the contextual items in the middle, one red Delete…, Retire…, Unlink… or Remove from… last after a line; at most 10 items a level.
- **A list row's actions are one ⋯ button** (`RowActions` for a table row, `RowMore` for a list item or tree row, both in `LibRows.jsx` and both the shared row menu): Open or Edit…, the row's own actions, then the one destructive item after a line, asking first (`useConfirm`). A double-click, or Enter on the focused row, opens it (`rowOpenProps`). Never a row of icons or Edit / Remove links, and never a bare delete bin beside Open. A row whose only action is Open keeps a plain Open button. The only exception is a chip or line whose single job is to go (a picked item, a line of a form being typed in): it keeps its ✕ (Derryn, 2 Dec 2026; `rowActionsGuard.test.js`).
- A page's help is one `HelpLink` after its purpose: "Take the tour" or "Read the guide", never "Show me how".
- **A tree-table row's details open across the table** (Explorer: Models, Measurements, Maintenance tasks): a double-click, or Enter on the focused row, on a wide screen. The tree and its folding stay and the table pane is replaced by the details, which carry a "Back to table" button; Esc does the same, back to the same scroll position and selection. A single click opens the details beside the table as before. On a phone the details already fill the pane. This is the shared `expanded`, `onExpand`, `onCollapse` behaviour of the Explorer's side panels (`ModelSide`, `TaskSide`); a tab that opens a row's details adopts it rather than building its own. The RCM and FME(C)A tabs have it already.
- **Focus in any tree (`TreeTable`; Focus › "Focus here", or "Focus tasks", "Focus failure modes", "Focus measurements", "Focus models", "Focus missions" on a tab with its own table)** closes every other branch and opens that row at every level, so all its tasks, failure modes or points show; Focus to a depth › opens 1, 2 or 3 levels. It never hides or pins. "Focused: <name>" with Clear focus sits in the tree column's header (the ⋯ menu has Clear focus too) and puts back what was open. Pin this branch is the one that filters to a subtree.
- **A tree-table's columns filter from their headers** (`ColumnFilter`): the values come from the rows open in the tree, a filter keeps the way down to each match, and the tree column's header says "Filtered by …" with a one-click Clear. A table that acts on several rows lets you pick them with click, Shift-click, Ctrl/⌘-click or a row's box, and its right-click menu acts on all of them.
- **A tree-table has no inner views** (the Explorer's Maintenance tab, Derryn, 22 Nov 2026): what would be a sub-tab is rows of the one table. A record that belongs to several rows sits at the lowest level they all share (a work package at the meeting point of its tasks), with references to them under it (`mpref` rows, "on <position>" after the name). **No forecasts in the tree** (23 Nov 2026): a quick forecast is a left-menu tool (Decisions › Forecasts: Spares, Hours and Cost forecast, one page with three views, each a quick forecast, not saved), a deliberate one a mission; a row's **Open in ›** opens the tool filled in from it. A cell that can't be known is blank, with why said in the row's details (never only in a hover title: see Tooltips), never made up (Next due).
- Pick a saved value from a few with `ChoiceChips`, and one of a few large choices (each with a line saying what it means) with `ChoiceTile`. Switch a view with `SegmentedControl`, move between panels with `Tabs` (more panels than fit: `Tabs` with `overflow`, the rest under "⋯ N"), and apply a setting at once with `Switch`.

## Tooltips

A hover title (`title`) never shows on a phone or to the keyboard, so it never carries something the user needs:

- **A greyed control says why on the page:** a short muted line beside or under it, `Reason` or `Button`'s `reason` (`components/Reason.md`), like `FormModal`'s `missing`. In a menu, the menu's own reason line; in a dialog, the footer's note. A Maintenance page someone may only read says why once, under its heading (`components/ViewOnly.md`).
- **A column's help** is a `ColumnTip`, the "?" `Tip` after the heading's words (`components/ColumnTip.md`).
- **`title` stays for** the whole value of text cut short (an ellipsis, a shortened heading) and on an icon-only button beside its `aria-label`.
- Never a popover or a hover card for help; the `Tip` shows its words on press.

## Iconography

Use the app's own icon set, `frontend/src/components/icons.jsx`: a 24px grid, 1.7px hairline strokes, round caps and joins, drawn in `currentColor`. The logo is `frontend/src/components/Logo.jsx`; set the name beside it in the `heading` style.

## Guards

- **CSS:** `npm run lint:css` (in `frontend/`, and in CI's frontend job) runs stylelint (`frontend/.stylelintrc.json`) on every stylesheet but `tokens.css`. It fails on a hex, `rgb()` or `hsl()` colour; on px or rem for margin, padding, gap, font-size or border-radius; on a `z-index` that isn't a `--z-*` token; on a `height` or `min-height` typed in px between 24 and 48 (a control height: `--control-*`); and on a transition or animation time typed in s or ms (a `--duration-*` token).
- **The baseline:** what was there when the guard came in is counted in `frontend/stylelint-baseline.json`, per file and rule, so only new violations fail. A file's count may go down, never up. After removing some, run `npm run lint:css -- --update` and commit the smaller baseline. Never raise a count to make a change pass: use the token.
- **Button resets:** `plainButtonGuard.test.js` counts, per stylesheet, the rules that reset a button by hand (background none, border none and box-shadow none, or `all: unset`) instead of the `plain` class; a file's count may only go down.
- **Hover-only words:** `reasonGuard.test.js` counts, per file, greyed controls with a `title` (icon-only ones with an `aria-label` aside) and `<th>`s with a `title`, and fails if a file gains one (`reasonGuard.baseline.json`, shrink only). See Tooltips above.
- **A size with its line height:** `lineHeightGuard.test.js` counts, per stylesheet, the rules that set `font-size` with no `line-height` (or `font`) beside it, and fails if a file gains one (`lineHeightGuard.baseline.json`, shrink only). It also fails on `fs-N` beside another step's line height (`fs-13` with `lh-20`): none is allowed.
- **Inline styles:** `inlineStyleGuard.test.js` counts, per file, the JSX `style={…}` values that type a margin, padding, gap, font size, line height, radius or z-index (a number or a px/rem/em string, 0 aside) or a transition time, and fails if a file gains one (`inlineStyleGuard.baseline.json`, shrink only). Use a class, or the token in `var()`.
- **Colours in JS:** `jsColourGuard.test.js` fails on a hex or `rgb()`/`rgba()`/`hsl()` colour in a `.js`/`.jsx` file outside `plotTheme.js`, the logo and the sign-in page's Google mark; a chart takes its colours from `plotTheme.js` (`ACCENT`, `INK`, `REFERENCE`, `COLORWAY`, `withAlpha(…)`). What's left is in `jsColourGuard.baseline.json` (shrink only).
- **Own boxes:** `cardGuard.test.js` fails when a component writes the `card` class itself and when a stylesheet draws a box of its own (a 1px solid border, a large radius and padding) outside `Card` and `Panel`; the boxes left are listed with why in `cardGuard.baseline.json` (shrink only). Each finished job in `consolidation.md` names its own guard the same way.
- **Dead CSS:** `deadCssGuard.test.js` fails on a class a stylesheet styles that no `.js`/`.jsx`/`.html`/`.md` file in `src` names (a name built from a prefix, `chip-${kind}`, counts as used; other libraries' classes and the spacing utilities' scale are exempt). Delete the rule; `deadCssGuard.baseline.json` is empty and stays so.
- **Phone width (smoke):** `frontend/smoke/phonewidth.spec.js` opens the main pages at 400px and fails when a visible control is under 40px tall (allowed ones by signature in `phonewidth.allow.json`, shrink only), when anything sticks out past the screen outside a scroller, or when a table scrolls sideways in a plain box (it should be a `list-rows` list, or in a `ScrollCue`: `components/ScrollCue.md`). It opens them again at 768 and 1024px (with the Explorer's RCM and Operations tabs) and fails when anything sticks out there.
- **Type scale (smoke):** `frontend/smoke/typescale.spec.js` measures the share of characters drawn at a scale pair (fs-N with lh-N): on the same pages and the nine API docs pages at 1280px, and on the same pages at 400px, where the lists have rules of their own. It fails below each width's floor in `typescale.floor.json`, which may only rise.
- **Tokens:** `tokensSync.test.js` fails when `tokens.css` isn't what `tokens.json` generates; `tokenNames.test.js` fails on a token name from before v2.
