# StatTile

One key figure: a short label, the value (with its unit and bound) and an optional hint. `ResultSummary` lays up to four of them out in a row, so a figure looks the same wherever it stands. Component: `frontend/src/components/ui/StatTile.jsx`.

## Props

`label` ("B10 life", "Optimal replacement age"), `value` (already formatted through `format.js`, unit included), `hint` (optional, one line: a bound worded by the README's bound rule, or the basis), `title` (optional: the exact value when the shown one is shortened, such as "< 0.0001" from `formatExpected`, given by `expectedTitle`), `tone` (optional: "good" | "caveat" | "bad", always with its ✓ ! ✕), `className`. Value in the `heading` style with tabular numerals; label in `caption`; several tiles share one hairline-divided strip (`.stats`), at most four together.

## Width and layout

- Every tile is the same fixed width, 232px (four fit a desktop result card), whatever the number of tiles: a strip of one tile is one tile wide, never the whole row. The strip is only as wide as its tiles and sits at the left. In a report (`.report`), whose column is narrower, a tile is 208px, so four still fit one row.
- When the row runs out of room the tiles wrap onto the next row of the same strip; at phone width (720px and below) they go two to a row across the width.
- Three short figures that add up (Downtime: Not planned, Planned, Total) stay in one row of three beside a tree or a panel, narrower than 232px if they must be: `className="rs-three"` on `ResultSummary`. Wrapped, the third would sit beside an empty cell.
- At most four tiles. A result with more key figures picks the four that answer the question first and puts the rest as rows in `ResultDetails` ("› Details") under the chart. The RBD Calculator does this: the reliability at the time asked about, common cause with and without, MTTF, B10, a design life at a target other than 90%, B50, in that order; the failure probability, the block count and the common-cause groups are always Details rows. On a shared page or in a report, a reliability at a time nobody chose (the middle of the chart) is a Details row that says so, and the lives are the tiles. With a common-cause group, every life beside the with/without tiles says it is "with common cause" ("MTTF, with common cause"), and the MTTF without it is a Details row.

- The label names the quantity; the value is a number with its unit, or a factual state ("Run to failure", "Not met"). Never a verdict ("Improving", "Deteriorating", "stands out") or advice.
- The unit goes with the value ("8,737 hours"), never in the label ("MTTF (Hours)").
- A reliability or another chance of surviving is always a percentage ("22.05%", four significant figures of its smaller side so it never rounds up to 100%: `reliabilityPct` in `rbdCalcText.js`, `formatChanceSig` in `format.js`), never a decimal (0.2205).
- Two figures that differ by one assumption are two tiles with the difference in their labels ("Reliability over the first 5,000 hours, with common cause: 79.21%" and "…, without common cause: 79.43%"), never a sentence ("Common cause cuts…").
- `tone` only for a test against a target the user set (met ✓ / not met ✕) or a figure that rests on a placeholder (!). Never to say a number is good or bad on its own.

## Replaces

The same list as `../consolidation.md`, role 14 (counts from the December 2026 review, round two): `.stats` / `.stat` written by hand (23 uses in 6 files; the RBD Calculator's five-tile `.params` strip is gone), `calc-answer` (29 in 4), `alt-metric` (24 in 4: the ALT calculator, outage history, the RBD's next failure and its availability costs), the RBD calculator's answer card `rbd-answer` (`AnswerCard`: the availability and safety-function answers; the non-repairable answer box and `rbd-design-life` are gone), and about 10 big-number one-offs. They move over as they're next touched. (`gof-metrics-card` is already gone, with the old card family: `panel.test.js`.) `StatTile` is used through `ResultSummary`; the hand-written `.stats` strips take the same fixed width from the shared CSS.
