# ForecastChart

A fleet forecast's bars: the expected failures in each period, with each one's likely range as a whisker. Where items are replaced at an age, the planned replacements stand beside them as a second set of bars, with a legend.

`frontend/src/components/ForecastChart.jsx`

- `forecast`: the forecast as the server gives it.
- `returns`: true with a warranty limit, so the axis says "Expected returns".
- `ranges`: draw the 90% ranges, with the line under the chart that says what they are.
- `height`: 260 by default.

A whisker runs from the range's low end to its high end, the figures `ForecastPeriods` lists, even when the bar's own top is outside it (an expected 0.04 with a range of 0). The axis always reaches at least 0.1 (`countAxisRange`), so a month of 0.0001 failures doesn't fill the chart.

What the bars are comes from `chartBars` in `src/fleetStrategy.js`. Up to 36 periods there's a bar for each. Past that, a horizon of three years or more is drawn by year, because 120 months can't be told apart; a line under the chart says so, and the periods stay in `ForecastPeriods`. A year takes the same name as in the strategy card's table: "2027–28" with its months in the axis title, or the day it starts when it isn't twelve whole months.

Used on the forecast's own page and on its shared copy (a shared copy without the by-year answer adds up its months). Follows it: `ForecastPeriods`.

Built on `Plot`, with its Table, PNG and SVG buttons; the page above it gives the heading ("Expected failures per month"). Colours are the chart's own (`ACCENT`, `INK`; `CATEGORY.teal` for the planned replacements).
