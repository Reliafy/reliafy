# StatTile

One key figure: a short label, the value (with its unit and bound) and an optional hint. `ResultSummary` lays up to four of them out in a row, so a figure looks the same wherever it stands. Component: `frontend/src/components/ui/StatTile.jsx`.

## Props

`label` ("B10 life", "Optimal replacement age"), `value` (already formatted through `format.js`, unit included), `hint` (optional, one line: a bound worded by the README's bound rule, or the basis), `tone` (optional: "good" | "caveat" | "bad", always with its ✓ ! ✕), `className`. Value in the `heading` style with tabular numerals; label in `caption`; several tiles share one hairline-divided strip (`.stats`), at most four together.

- The label names the quantity; the value is a number with its unit, or a factual state ("Run to failure", "Not met"). Never a verdict ("Improving", "Deteriorating", "stands out") or advice.
- `tone` only for a test against a target the user set (met ✓ / not met ✕) or a figure that rests on a placeholder (!). Never to say a number is good or bad on its own.

## Replaces

`.stats` / `.stat` markup written by hand, `calc-answer`, `alt-metric`, `rbd-answer-*`, `gof-metrics-card` and about 10 big-number one-offs; those move over as they're next touched.
