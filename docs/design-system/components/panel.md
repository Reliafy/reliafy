# Panel

One component for every place that shows one record, or groups a record's figures: a row's details beside a table, the same details across it, a card on a page, a phone sheet. The look is **ruled rows**: a white head over a hairline; the key facts in one bordered box of rows (label left, value right over its bound); each section its own bordered card with a ruled head; a white footer last. Files: `frontend/src/components/Panel.jsx`, `Panel.css`, and its rules in `panel.js` (tested in `panel.test.js`).

## Anatomy, always in this order

1. **Head.** A kind line: the kind's icon, the kind in words, and where it is after a "·" ("Failure mode", "Life model · Weibull"), with Expand ⤢ (or Back to table ⤡), More ⋯ and Close × on the same row. Under it: the name, a status (chips), the answer in one sentence, then one primary action (and at most one secondary).
2. **Key facts.** Three to five figures, each a ruled row: the label left in `text-secondary`, the value right in tabular numerals at 600, its bound under it in 12/16 `text-secondary`. A way deeper sits on the row itself ("AIC 412.6 ›"), never as a row of buttons.
3. **Sections.** Each is a bordered card with a ruled head: the title, a count, an optional "?", one small action. Sections fold; folded, the head says what's inside ("2 positions · 1 RBD"). The body is a table (the shared table styles), a chart or a form.
4. **Footer.** The record's own actions at the left, a save status where it autosaves ("✓ Saved"), and one destructive action last, in outline (`danger-text` on a `danger-border` outline, never a red fill). It stays in view at the panel's foot.

Leave out what isn't needed; never draw a part by hand.

## Modes

`panelMode({ phone, expanded, inline })` (in `panel.js`) gives the mode from what the caller knows.

- **side**: beside a table, tree or canvas; a click opens it. In the Explorer it is 320px wide in a 1280px window, 400px at 1440 and 440px at most (300px at the least), and takes 40%, up to 600px, while an interval is worked out in it: a calculator's fields sit side by side where they fit (`ivc-fields`), its answer over them with Use in it.
- **wide**: across the table, the tree kept beside it; a double-click, Enter or Expand opens it, "Back to table" or Esc returns. Its content keeps a readable width (47.5rem).
- **inline**: a card on a page. No kind line and no ×; the key facts run across. `compact` puts the facts flush in one card, one per row: the model page's side column.
- **sheet**: a phone. The whole screen, with "‹ Back" first; never an Expand.

Never a modal. Opening, closing and Expand are the caller's, as before: the Panel only draws them and runs Esc (collapse a wide panel first, then close; never from a field, a dialog the panel opened, or once something else handled it).

## Props

`Panel`:

- `mode`, `ariaLabel` (the region's name: "Details" beside a table).
- Head: `kind`, `kindIcon` (`LevelIcon` from `PanelKind.jsx` for RCM and task rows), `where`, `title` (an `h2` with `headingRef`, `h3` inline) or `heading` (a node of your own: the RCM's editable title), `path` (a line above the name: the way up), `sub` (a quiet line under it), `status`, `answer`, `actions`, `aside` (at the right of the title row), `more` (items for ⋯, as `MoreMenu`'s) with `moreLabel`.
- Tools: `onExpand` and `onCollapse` (both, or neither), `onClose` and `closeLabel`.
- `facts`: `[{ key?, label, value, bound?, text?, onClick?, ariaLabel?, title? }]`; null and blank entries drop out, so `cond && {…}` works. `text: true` is for sentences somebody wrote (what an investigation found): under their label, from the left, in the text's own weight. A figure or a name stays at the right, in bold.
- `footer`: a `Panel.Footer`.
- `escIgnore`: the fields whose Esc is their own (default: inputs, textareas, selects and the shared Select); `""` for none.
- `bare`: the children are the whole panel (a form that draws its own `Panel.Head`, `.pnl-body` and `Panel.Footer`, so its submit sits in the footer: a task).
- `compact`, `className`, `bodyClassName`, `busy`.
- `locked`: a form in the panel is saving, so × (‹ Back on a sheet) is greyed and Esc doesn't close it. `PanelHead` takes it as `closeDisabled`.

`Panel.Section` takes `Section`'s props (`title`, `count`, `action`, `tip`, `aside`, `label`, `id`, `headingLevel`) plus `summary` (said while folded), `fold` (default on), `defaultOpen` (default open), `open` / `onToggle` to control it, and `page` (a section standing on its own on a page: a page card, see `Card.md`). With no `title` it's a plain card, for a body with its own structure. Its `tip` is the shared `Tip` (`Tip.md`): the same "?" disc and help line as `Section`'s.

`Panel.Facts` and `Panel.Fact` are the key-fact rows on their own, for a section that holds figures (an FME(C)A position's item criticality).

`Panel.Footer`: children (the actions), `status`, `danger` (`{ label, onClick, disabled? }`).

`boundText({ lo, hi, unit, level, side })` writes a bound in the row form, through `formatBound` in `format.js` (the one bound wording; see [`format.md`](format.md)): "7,150–9,870 h · 90% two-sided", or "≥ 1,640 h · 90% one-sided" for a B-life (a lower bound on life). New code calls `formatBound(value, { lower, upper }, { side, level, unit })` directly. A bound wraps only at its " · ".

## Rules

- **Tables are not the Panel's.** A table inside a section keeps the shared table styles; rows, columns, sorting, filters and the tree are unchanged.
- The answer first: the key facts are what someone came to read, each with its unit and its bound named.
- One primary action in the head. Everything else is secondary, or in ⋯.
- Don't nest a grey panel in a section; divide with rows or a second section.
- The heading holds the fold's button (`<h3><button aria-expanded>`), so a section keeps its heading for screen readers.
- On a phone (720px and under) every tool is 40px (`control-lg`), a section head 44px (`control-touch`), and the section's toggle inside it a 40px target.
- `.rw-panel` stays on the side, wide and sheet panels as the Explorer frame's layout hook (its width, the inputs' look) until `TablePane` moves over.

## What uses it

- The Explorer's row panels: the RCM and FME(C)A details, an RCM position, a life model, a measuring point, a mission, a task (its form), a work package, trade rates, and the empty "Pick a row" panel.
- The model page's side column (`LifeAside`, a compact inline Panel), and every other card on a model page's tabs, each a compact inline Panel: a repairable model's side cards (`RecurrentAside`) and its Effects baseline (`RecurrentCharts`), Model characteristics, the Diagnostics column (fit statistics) and a regression model's "Does the model hold?" (`RegressionChecks`), Effects, the Data tab's cards and `ScrollCard` (a compact Panel whose body scrolls inside it), a condition and life model's Data cards (`JointResultView`), and the degradation, accelerated life, wear process (its Data tab's two cards, side by side) and competing risks pages, and `GoodnessOfFit`. Where inputs come before the figures they set (ALT's use stress, a degradation model's induced life), the figures are `Panel.Facts` in the body under the inputs.
- The RBD builder's Phased mission editor (`RbdPhasesPane`, side, beside the canvas so the diagram stays in view while each phase's blocks are picked; a sheet on a phone): its form in the body, Cancel and Save phases in the footer, Remove the phases as the footer's destructive action.
- Edit fit on a model page (`EditFitPane`): a side Panel beside the model's tabs (`.mf-split` in `ModelFrame.css`), so the plot and the numbers stay in view while the columns change; a sheet on a phone. Its footer is Cancel and **Refit & update**, sent once through `useSendOnce` with FormModal's one error place, `locked` while it refits; closing with changes not yet refitted asks first (`useConfirm`). So does leaving the page with them (`usePaneGuard` in `useLeaveGuard.js`: the menu, Back, a reload), and on a phone Back closes the sheet as ‹ Back does and the page stays.
- The fault tree editor's selected node (`NodePanel`, side), the RCM study worksheet's details (side; a sheet on a phone) and the Data model page's details (side).
- The RBD block dialogs (`LifeModelModal`, `StandbyModal`, `KNodeModal`, `CountModal`) stay modals by decision, with the modal's own head and footer; inside, their groups are `Panel.Section`s and a model's mean and median are `Panel.Facts` rows.
- The Explorer's panel beside the tree (`TreeDetail`, a bare wide Panel keeping the frame's own layout); a failure report (wide in place of the list, a sheet on a phone; × and Esc go back to the list); a measuring point, sensor channel or consumable (their figures as key-fact rows, their parts as sections, inside the row's Panel, with no Back link of their own); the life model's panel (a one-sentence answer, Shape β and Scale η as key facts with their bounds, the parameter table labelled by meaning).
- A record's own page (a position, item, part, work order or place): a bare inline Panel at page width, each card a `Panel.Section` (one standing on its own, as a class's forecast, is `Panel.Section page`: the page card's hairline shadow, no margin of its own; tasks, photos, structure, work done, a package's lines and visits, and the orders due list are the same sections). A field report opened under its table is an inline Panel with its status changes in the footer and Delete content last.
- The calculators' side rails (a compact inline Panel per card: Inputs, Parameters, Life on this schedule, Over a window, Next failure, From now on, Enter a unit, a regression model's Life): `Calculator`, `TvcResult`, `AltCalculator`, `JointResultView`, `RecurrentCalculator`, `RegressionLife`, `CompetingRisksResult`. Their shared rules are in `CalcRail.css` and `calcRail.js`.
- A library entry's detail, opened in place (a compact inline Panel: its first rows or its parameters; the owner's Update from the original and Remove in the footer).
- The dataset page's side column, "Models from this dataset" (a compact inline Panel).
- The lists on Forecasts (Fleets, Position classes) and Reports (Your reports, Saved analyses, Shared links): an inline Panel each, the table in a section.

The old card family (`gof-card`, `gofh`, `gofr`, `gk`, `gv`, `gof-metrics-card`, `calc-rail-card`) is gone, with its CSS; `panel.test.js` fails if it comes back. `gof-sub` (a quiet note after a value) stays as a text style.
