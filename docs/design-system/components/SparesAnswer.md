# SparesAnswer

A fleet forecast's spares answer, read-only: how many to hold (or the size of a repair pool), what that costs, when to reorder, the demand over the forecast, and the hold period by period, folded.

`frontend/src/components/SparesAnswer.jsx`

- `forecast`: the forecast as the server gives it (`spares`, `period_label`, `start_date`, `fit_uncertainty`). Draws nothing until the spares answer is worked out (`spares.status` is `ok`).
- `children`: what the forecast's own page puts between the figures and the table (the rule, "If we hold …").

Used on the forecast's own page (inside `FleetSparesCard`, under its inputs) and on its shared copy and in reports, so all three say the same. The words come from `src/sparesPlan.js`.

- **A hold that rises says both ends**, and so does its cost: "0 → 4" and "$0 → $1,680".
- **A repair pool isn't bought by the year**: its demand is labelled "Sent for repair over the forecast", not "Needed", and nothing asks for its stock to say what to buy.
- **A repair pool isn't reordered**: no "Reorder at", in the tiles or by period, and its card asks for the repair turnaround in place of a lead time and a review.
- **Two ranges on one page say how they differ.** The demand over the forecast is chance only; when the forecast's own range allows for the fit too, the demand's says "chance only".
- **No tile stands alone on a row**: the figures for the whole forecast join the first row while the two make four tiles or fewer, else they have a row of their own. The expected use over the lead time is the line under the tiles.
- **The table by period shows the periods the stock changes**, with "Show every month" beside it (six or fewer are all shown). When to reorder reads as in its tile (`reorderText`): "one for one", never a level equal to the hold.
- Figures are `ResultSummary` tiles, never a table of one row a figure: at 400 px a long range would scroll the page.
- The shared copy says the lead time, turnaround and price it was worked out for (`sparesTermsText`): nobody there can see the settings.

Built on `ResultSummary`, `Fold` and the `.table` styles; it adds no styles of its own.
