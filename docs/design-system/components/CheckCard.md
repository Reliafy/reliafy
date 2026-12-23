# CheckCard

One check on a model page's Diagnostics tab: its question, the technical name in brackets, its test's figure in the head, one line of what it found, then a chart or a short table. `ChecksGrid` lays the checks out with a side column. Component: `frontend/src/components/model/ModelLayouts.jsx` (`CheckCard`, `CheckFigure`, `ChecksGrid`).

## Props

`question` ("Do the failure times follow the model?"), `term` ("Cramér-von Mises"), `figure` (optional: the test's statistic and p-value, from `checkFigure` in `modelChecks.js`), `finding` (optional: one line of labelled figures, "Largest gap: 4.1 percentage points, at 1,200 hours"), `chart` (the children are a filling chart; otherwise they scroll inside the card), `footer`, `className`.

## Rules

- **The head shows numbers only.** `figure` is the test's statistic with its symbol and its p-value, as a neutral `Chip`: "χ² 3.21 · p = 0.201", "W² 0.0412 · p = 0.31", "p < 0.001". `checkFigure({ symbol, statistic, p, fmtP })` writes it; pass `fmtP` so the p-value reads as it does in the card's own line. A check with no test (a residual plot, a ranking, a count) has no figure.
- **Never a reading.** No "✓ OK", "! Check", "✕ Problem", "Passes", "Borderline", "Fails", and no tone colour on the head: whether a p-value matters is the analyst's call, and what the test means belongs in the guide.
- `finding` is labelled figures, the way a `StatTile` is: "Units beyond ±2.5: 3 of 120", "Lowest AICc: Linear". A test that couldn't run says why ("Can't tell: only one stress level").
- Several checks that can't be run for one shared reason aren't several empty cards: one muted line under the grid names them and says why ("Residual plots (Schoenfeld, martingale, deviance). Not available for interval (inspection) data: …").
- A table of tests (the model's own assumption checks) has a Statistic column and a p-value column, never a verdict column.
