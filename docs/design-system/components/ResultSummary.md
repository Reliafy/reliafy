# ResultSummary

A result's key figures, first: at most four labelled tiles (`StatTile`), then (outside this component) one chart, then the rest folded under `ResultDetails`.

**Numbers, not words.** A result is labelled numbers with units and ranges, plus test results, method and assumptions. The app never writes a sentence or a verdict that interprets the outcome ("Replace at…", "About 7% will still fail", "β > 1 means…", "Deteriorating", "proven"): what the result means is the analyst's call, and what a quantity means belongs in the guide. So there is no sentence slot.

`ResultDetails` is the shared `Fold` (see `Fold.md`): one quiet "› Details" line, its body shown only when open. It opens to begin with when `open` is set, and opens again whenever `open` turns true; it never closes under someone typing. It is also the one fold for "more, less often needed" in a form: the Data step's **More columns** (`ColumnMapper`'s `more` rows: late entry, item, readings, failure mode, state, second clock) uses it, opened while any of its rows is in use, so a role in use is never hidden.

## Props

- `stats` — `[{label, value, hint?, tone?, title?}]`, at most 4 (more are dropped: put the rest in `ResultDetails` rows), each a fixed-width `StatTile` aligned left (see `StatTile.md`, Width and layout); values formatted by the caller (`formatNumber`, `formatPercent`, `formatBound`; an expected count or a chance as a decimal through `formatExpected`, with `title: expectedTitle(v)`). Label the quantity, not the decision: "Optimal replacement age: 4,340 h", "Cost rate vs run to failure: −59%", "Shape β: 1.8 (90%: 1.2–2.6)".
- A factual state is a tile too, written as a label, not advice: "Minimum cost rate: Run to failure", never "You shouldn't replace". A test against a target the user set may carry a tile `tone` ("Target 99%: Not met" with ✕).
- `tone` — "neutral" (default) | "caveat". Caveat when the note says whether the method holds (few failures, the fit didn't converge, bounds unavailable, placeholder lives, an input problem): the note then shows as a warning `Callout`.
- children — an optional short note under the tiles: the method, assumptions or basis ("Ranges are 90% two-sided"), or the caveat. Never a reading of the outcome. Conditional children that all come out `false`, `null` or empty (`{stale && "…"}{rough && "…"}`) count as no note: nothing renders, never an empty warning box, whatever the `tone`.
- `wt` — a guided walkthrough's anchor.

Don't add a new big-number class (`calc-answer`, `alt-metric`, `rbd-answer-*`): use `StatTile`. Don't put a sentence box or a coloured answer box beside the tiles either: the RBD Calculator's common-cause sentence (a warning box) and its answer box are now two tiles (with and without common cause) and the first tile. See `../consolidation.md` (role 14).
