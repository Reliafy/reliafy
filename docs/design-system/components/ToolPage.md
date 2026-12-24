# Tool page

The one template for a page that works out an answer from what you type: the Decisions tools (Strategy's Optimal replacement, Compare two models, Failure finding, Overhaul and replace, Test planning; Forecasts' Spares, Hours and Cost forecast) and the new maintainability prediction. A list page is `ListPage.md`; a record's page is a `PageHeader` with its cards. All of it is in `frontend/src/components/ToolPage.jsx` (`ToolPage`, `RunButton`, `runLabel`) and `ToolPage.css`.

## The parts, top to bottom

1. **The header**: `ToolPage` draws the section's `SectionHeader` (title, the purpose, "Read the guide" or "Take the tour"), exactly as a list page has it.
2. **What chooses the view** (optional): a `SegmentedControl` for the tool's modes (Age replacement · Shutdown calendar; Spares · Hours · Costs), or the page's `Tabs` (Test planning's kinds of test), and any one-line note ("From: …" when the Explorer opened it, a pointer to a better tool).
3. **The tool's card**: its inputs, then **the run button**, then the answer (a `ResultSummary`, one chart, details folded), in one `Card`. A tool whose answer is long gives it a card of its own under the inputs card (the forecast tool), never a card inside a card.
4. **Its saved list** (Strategy): `SavedOfKind`, a card.

**One gap.** Under the header, the section pages' gap (`space-3`, the same as a list page); between everything else on the page `space-4`; a card after a card, a card's gap (`space-6`, README). `ToolPage.css` sets these on the page's children, so a page never adds its own margin (no `style={{ marginBottom }}` on the mode switch, no `ft-views` margin).

## The run button: `RunButton`

- **One verb: Calculate.** "Calculating…" while it runs; **"Calculate again"** once an input changed since the answer on show (pass `stale`). Never Compute, Work it out, Work out, Recalculate (Derryn, 5 Dec 2026). `runLabel({ busy, stale })` gives the same words where the button can't be a `RunButton` (a row that holds other messages, the Prediction page's `pred-actions`, a model's Optimal overhaul panel).
- **Where:** at the end of the inputs, on the left, on a row of its own (`actions`, a field's gap under the last input) — not inside the row of fields, not at the right. Notes that explain the inputs sit above it; the answer below.
- **The answer comes into view.** On a page whose form is taller than the window, a new answer landing below its foot scrolls just far enough to show the figures and the chart (`src/useAnswerInView.js`: put its ref on the answer's card); nothing moves when they already show.
- **Why it's greyed:** `reason` (the tool's `…Missing()` sentence, "Enter both costs."), shown beside it while it can't run (`Button`'s `reason`, `Reason.md`). `disabled` greys it without a sentence where each field already says what's wrong (a percent out of range).
- **Inside a form:** `type="submit"`, so Enter in any field calculates (the forecast tool).
- **Cancel:** a long run's Cancel goes in as `children`, after it on the row (the shutdown calendar).
- A tool's other actions (Save analysis, Download as Python, Export CSV) belong to the answer, not this row.

Smaller calculators inside other pages (the model Calculator's rail, a task's interval calculator, the RBD panels) keep their own place but use the same words: "Calculate", "Calculating…", "Calculate again"; a button that names what it calculates starts with the verb ("Calculate availability", "Calculate at use level", "Calculate the p-value"), and an opener says "Calculate…". A line that says what is being waited for can name it ("Working out the forecast…").

## The model switch

A tool that takes a life model uses `ModelPicker`: its source switch is always **Saved model | Type parameters**, in that order (then **Mean** where the tool takes one, the RBD's and the fault tree's blocks), a `SegmentedControl` under the picker's label. A tool with its own model source (Overhaul and replace's repairable model) uses the same two words in the same order.

## Props

- `ToolPage`: `section` (the menu entry, as `SectionHeader`), `title`, `purpose`, `help` (`{walkthrough?, guide?}`), `actions`, `menu`, `className` (beside `app tool-page`), `children` (parts 2–4).
- `RunButton`: `onClick`, `type`, `busy`, `stale`, `disabled`, `reason`, `children` (after it on the row), `className`, and any button attribute (`data-wt` for a walkthrough).
- `runLabel({ busy, stale })`: the words; `RUN_WORD`, `RUN_BUSY`, `RUN_AGAIN`.

## Rules

- A Decisions tool is `ToolPage` with its card; its run button is a `RunButton`.
- The verb is Calculate. `runVerbGuard.test.js` counts, per file, strings that start with an older verb (Compute, Computing, Work it out, Work out, Working it out, Recalculate) and fails when a file gains one (`runVerbGuard.baseline.json`, shrink only: the RBD Calculator's five, which its own job moves, and the reading's "Work it out from the date" choice, which isn't a run button).
- The model switch reads Saved model | Type parameters.
- No margins of a page's own between the header, the switch, the card and the saved list.

Source: `frontend/src/components/ToolPage.jsx`, `ToolPage.css`; pages `views/StrategyReplacement.jsx`, `StrategyCompare.jsx`, `StrategyFailureFinding.jsx`, `StrategyOverhaulReplace.jsx`, `StrategyTestPlanning.jsx`, `ForecastTool.jsx`, `MaintainabilityNewPage.jsx`; guard `components/runVerbGuard.test.js`.
