# ForecastPeriods

A fleet forecast's figures one period at a time, folded under its chart ("Month by month").

`frontend/src/components/ForecastPeriods.jsx`

- `forecast`: the forecast as the server gives it (`per_period`, and each period's 90% range where the method has one).
- `returns`: true with a warranty limit, so the column says "Expected returns".
- `open`: open to begin with, as on a shared page and in a report (paper shows only what's open). A forecast of more than 36 periods stays folded.

Rows come from `periodRows` in `src/fleetStrategy.js`: the period's dates (its number when it has no calendar length), its expected count, its likely range and the running total. Nothing is shown for a forecast of one period. On a phone a period is named by its first day and its range goes under its count.

Used on the forecast's own page and on its shared copy, so both show the same table. A chart keeps its bars for the shape; the numbers someone copies into a budget come from here or from Export CSV.

Built on `ResultDetails` (the shared Fold), `ScrollCue` and the `.table` styles; it adds no styles of its own.
