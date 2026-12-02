# StatTile

**Planned: not built yet.** Until it is, use `ResultSummary`'s `stats`. See `consolidation.md` (role 14).

One key figure: a short label, the value (with its unit and bound) and an optional hint. Taken out of `ResultSummary`, which keeps using it, so a figure looks the same wherever it stands.

## Intended props

`label` ("B10 life"), `value` (already formatted through `format.js`), `bound` (optional, worded by the README's bound rule), `hint` (optional, one line), `tone` (optional: "good" | "caveat" | "bad", always with its ✓ ! ✕), `className`. Value in the `heading` style with tabular numerals; label in `caption`; several tiles wrap in a row, at most four together.

## Replaces

`.stats` / `.stat`, `calc-answer`, `alt-metric`, `rbd-answer-*`, `gof-metrics-card` and about 10 big-number one-offs.
