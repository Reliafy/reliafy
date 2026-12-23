# SparesAnswer

A fleet forecast's spares answer, read-only: how many to hold (or the size of a repair pool), what that costs, when to reorder, the demand over the forecast, and the hold period by period, folded.

`frontend/src/components/SparesAnswer.jsx`

- `forecast`: the forecast as the server gives it (`spares`, `period_label`, `start_date`, `fit_uncertainty`). Draws nothing until the spares answer is worked out (`spares.status` is `ok`).
- `children`: what the forecast's own page puts between the figures and the table (the chart, "If we hold …").
- `overall`: `false` leaves out the demand over the whole forecast, where a card beside it says it (the quick Spares forecast).

Used on the forecast's own page (inside `FleetSparesCard`, under its inputs), on the quick Spares forecast, and on the shared copy and in reports, so all of them say the same. The words come from `src/sparesPlan.js`.

- **Its inputs are `SparesField`**, one field of the question by name (`lead_time`, `turnaround`, `service_level`, `stock`, `unit_cost`, `review`, `per_failure`, `repairable`). A fleet forecast asks them on this card, in the forecast's periods; the quick Spares forecast asks them on its form, each time with a unit of its own (`ownUnits`). The words and defaults are the same in both.
- **The chance of running out at each stock is `SparesRiskChart`**: a bar a level with its chance on it, "hold" and "in stock" named under theirs, and the levels the service level rules out in grey. It draws the answer's own `risk_curve`, so it agrees with the tiles. The Spares forecast opened from the Explorer draws the same chart from its count of failures (`over` names the time it covers); no page draws the chance of enough instead.
- **What it rests on is beside it.** A forecast opened from an asset shows **Running** next to Hold for and the service level: the duty, the hours readings' rate, or "All the time, 24 h a day (no duty set)", with the link to change it (`runningWords`, `src/forecastLines.js`). A fact in the field's own type, not a warning; the callout for lives with no duty stays above it.
- **Several parts are one list** (`SparesParts`, the quick Spares forecast): it leads the page, empty or not, with **Paste a list of parts** (`SparesPaste`, a pane in the same card as a fleet's items are pasted). The columns are found by their headings and folded unless one is missing; the rows that can't be read are named with why; Calculate adds every part at once. Over the table, "Short: 2 of 4 parts" is a count with no colour. A part that is short has its **Short by** in a danger `Chip`, so it stands apart by the tag and not by colour alone; a part that isn't has the plain 0. Short by and the chance of running out follow the part's name, so a phone shows both without a swipe.
- **How it's worked out is folded** under the figures: the rule, the basis and what the range covers.

- **A hold that rises says both ends**, and so does its cost: "0 → 4" and "$0 → $1,680".
- **A repair pool isn't bought by the year**: its demand is labelled "Sent for repair over the forecast", not "Needed", and nothing asks for its stock to say what to buy.
- **A repair pool isn't reordered**: no "Reorder at", in the tiles or by period, and its card asks for the repair turnaround in place of a lead time and a review.
- **Two ranges on one page say how they differ.** The demand over the forecast is chance only; when the forecast's own range allows for the fit too, the demand's says "chance only".
- **No tile stands alone on a row**: the figures for the whole forecast join the first row while the two make four tiles or fewer, else they have a row of their own. What the hold costs is said under it, so it needs no tile of its own.
- **The table by period shows the periods the stock changes**, with "Show every month" beside it (six or fewer are all shown). When to reorder reads as in its tile (`reorderText`): "one for one", never a level equal to the hold.
- Figures are `ResultSummary` tiles, never a table of one row a figure: at 400 px a long range would scroll the page.
- The shared copy says the lead time, turnaround and price it was worked out for (`sparesTermsText`): nobody there can see the settings.

Built on `ResultSummary`, `Fold`, `Field` and the `.table` styles; it adds no styles of its own.
