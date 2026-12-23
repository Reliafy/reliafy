# Numbers, units and bounds (`format.js`)

Every number a person reads is written by `frontend/src/format.js`, in its one locale (comma thousands, point decimals, whatever the browser's language), and every bound's level by `frontend/src/levels.js`. Callers format; components only display. Tested in `format.test.js`; `formatGuard.test.js` stops number formatting of a file's own from growing (see [Guard](#guard)). Dates are a separate rule: `dates.js` ("1 Nov 2026", "14:05"), guarded by `dates.test.js`.

## Which helper

| The number | Helper | Example |
|---|---|---|
| A measured or fitted value | `formatNumber(v, { sig = 3 })` | 4573.2 → "4,570"; 0.58371 → "0.584"; 2.5e8 → "2.5e8" |
| The same, keeping every figure (a shape judged against 1) | `formatNumber(v, { sig, keepZeros: true })` | 1 → "1.00" |
| A figure that must not pass its exact value on one side (a lower bound, a required test time) | `formatNumber(v, { sig, round: "down" \| "up" })` | 4.447 down → "4.44"; 1,944.9 up (sig 4) → "1,945" |
| The same, with its unit | `formatWithUnit(v, unit, opts)` | (4573.2, "hours") → "4,570 hours"; (1, "hours") → "1 hour" |
| A count (rows, units, failures) | `formatCount(v)` | 12345 → "12,345" (never rounded) |
| A value as entered or read (a typed interval, a meter reading, money) | `formatDecimals(v, { max = 3, min = 0 })` | 12345.6 → "12,345.6"; (1234.56, { max: 1 }) → "1,234.6"; (12.5, { min: 2, max: 2 }) → "12.50" |
| A value at set decimals with a true minus (a column lined up: z values, a boundary table) | `formatFixed(v, { decimals = 2, signed })` | (-1.16) → "−1.16" (never "-1.16"); (2.06) → "2.06"; (-0.001) → "0.00"; (0.5, { signed: true }) → "+0.50" |
| A value someone acts on, never scientific | `formatPlain(v, { sig })` | 2.01e-7 → "0.000000201" |
| An expected count (failures, outages, repairs over a window) or a chance as a decimal | `formatExpected(v, { sig = 3, approx })`, with `expectedTitle(v)` as the element's `title` | 0.000834 → "0.000834"; 8.3e-6 → "< 0.0001" (title "0.0000083"); 0 → "0"; (3.21, { approx: true }) → "≈ 3.21" |
| A probability as a decimal (a fault tree's top event, gates, basic events, cut sets) | `formatProbability(v, { sig = 3 })` | 0.000579 → "0.000579" (never "5.79e-4"); below 0.0001 as a power of ten: 1e-9 → "1.00 × 10⁻⁹" (never "0.00000000100" or "1e-9"); 0.1025 → "0.103"; 0.999421 → "0.999421" (never "1"). Its shares of the top event are percentages (`faultTree.js` `shareText`) |
| A very small or large constant, for reading | `formatReadable(v)` | "5.16 × 10⁻²⁶" |
| A fraction as a percentage | `formatPercent(f, { sig })` | 0.5714 → "57%"; 0.0532 → "5.3%"; with no `sig`, 10% and above round to a whole percent; a `sig` given holds there too: (0.10083, { sig: 3 }) → "10.1%" |
| A chance near 0 or 100% | `formatChanceSig(f, { sig = 3 })` | 0.99973 → "99.973%" (never rounds up to 100%) |
| A percentage at decimals chosen for it (a simulation's precision, a column lined up) | `formatPercentDecimals(f, { decimals, trim, signed })` | (0.95123, { decimals: 2 }) → "95.12%"; (0.999996, { decimals: 2 }) → "99.9996%" (never "100.00%"); (2e-32) → "< 0.0001%"; (0.0123, { decimals: 1, signed: true }) → "+1.2%" |
| A chance as a whole percentage | `formatChance(f)` | ">99%", "<1%" |
| A target as typed | `formatTarget(f)` | 0.995 → "99.5%" |
| A data cell in a preview table | `formatCell(cell)` | as recorded, up to 8 digits; a computed number's longer fraction at four figures, or one place past the point; ids untouched |
| **A range** | `formatRange(lo, hi, fmt)` | (980, 1450) → "980–1,450"; (−5, 3) → "-5 to 3"; (0.012341, 0.012349) → "0.01234–0.01235"; (0, 0) → "0"; (1e-12, 8e-6, formatExpected) → "< 0.0001" |
| **A value with its bound** | `formatBound(value, { lower, upper }, { side, level, unit, form, fmt, credible })` | below |

Missing, `NaN` and infinite values never show raw: the helpers give "—" (or leave the bound out).

**Small figures and ranges.** An expected count is never written in scientific notation or as a "0" that hides a real value: `formatExpected` writes "< 0.0001" under 0.0001, with the exact figure in the title. Two different ends of a range never read the same: with `formatNumber`, `formatPlain` or `formatExpected` as the formatter, `formatRange` and `formatBound`'s two-sided forms add figures (up to 6) until the ends differ, and ends that still read the same are written once ("< 0.0001", or "0" for a range of whole counts from 0 to 0), never "0–0". A formatter of your own (a lambda) isn't widened.

## Bounds: `formatBound`

The level rule (`levels.js`) picks the side: a life (B-life, mean or median life, life left) and a chance of surviving get a one-sided **lower** bound, a chance of failing a one-sided **upper** bound, everything else (parameters, ratios, rates, forecast ranges, plotted bands) a **two-sided** interval. `ruleBound(fn)` gives the side for a function.

```js
formatBound(value, { lower, upper }, {
  side: "two" | "lower" | "upper",   // default "two"
  level,                              // a fraction (0.9) or percentage (90); default the app's 90%
  unit,                               // written once
  form: "row" | "sentence" | "bracket", // default "row"
  fmt,                                // formats each number; default formatNumber
  credible,                           // true: a Bayesian credible interval
});
```

- `level` text always comes from `levels.js` (`levelPct`): 0.9 → "90%", 0.955 → "95.5%". Never type "90%" yourself. Pass the result's own level (`ciLevelOf(result)`, a bound's `confidence`) when it has one.
- `fmt` formats numbers: `(n) => formatNumber(n, { sig: 4 })` to compare close values, `formatPercent` or `formatChanceSig` for chances (the % then goes on every number, so leave `unit` empty). A value or bound passed as text is taken as already formatted.

### Row form

Only where the bound has its own line or cell: a `Panel` fact row (the value on the line above), a table cell. `boundText` in `panel.js` is this form for older callers.

| side | Output |
|---|---|
| two | `980–1,450 h · 90% two-sided` |
| lower | `≥ 980 h · 90% one-sided` |
| upper | `≤ 4% · 90% one-sided` |

The unit goes once, after the range or number. With the side's bound missing (or a two-sided interval missing an end, or an end infinite) it gives `""`: the value stands alone, and nothing is relabelled one-sided (its level would be wrong).

### Sentence form

Everywhere else: running text, summaries, result sentences.

| side | Output |
|---|---|
| two | `1,200 h (980 to 1,450, 90% two-sided)` |
| lower | `1,200 h (at least 980, 90% one-sided)` |
| upper | `2.1% (at most 3.4%, 90% one-sided)` |

The unit goes once, after the value. With the bound missing it gives the value alone (`1,200 h`); with the value missing, "—".

### Bracket form

The sentence form's bracket alone, beside a value already shown on its own (a bold figure, a big number), so the value isn't written twice. The unit goes after the bound, since there is no value to carry it.

| side | Output |
|---|---|
| two | `(980 to 1,450 h, 90% two-sided)` |
| lower | `(at least 5,810 h, 90% one-sided)` |
| upper | `(at most 8.8%, 90% one-sided)` |

With the bound missing it gives `""`, so the caller leaves the bracket out.

### Credible intervals

A Bayesian update's intervals are credible, not confidence: pass `credible: true` and every form says so after its sides: `1.5–2.6 · 90% two-sided credible`, `3.03 (2.33 to 3.93, 90% two-sided credible)`, `(at least 3,810, 90% one-sided credible)`. Never patch the text afterwards.

### A column of bounds

A table column whose every cell is a range at the same level (a forecast's likely range by month) may say the level once, as a second line under the header (`Likely range` / `90% two-sided`, from `LEVEL_TEXT`), with `formatRange` in the cells. Repeating "· 90% two-sided" on every row made the column too wide for a phone. Anywhere the level could differ between rows, use the row form in each cell.

### Examples

```js
import { formatBound, formatChanceSig, formatNumber, formatWithUnit } from "../format.js";
import { ciLevelOf } from "../levels.js";

// A B10 life in a Panel fact: value on its row, the bound under it.
{ label: "B10 life", value: formatWithUnit(b10.value, unit),
  bound: formatBound(b10.value, { lower: b10.lower }, { side: "lower", level: b10.confidence, unit }) || null }

// A parameter's interval in a table cell.
formatBound(beta, { lower: ci[0], upper: ci[1] }, { level: ciLevelOf(result) })   // "1.38–2 · 90% two-sided" (beta 1.6, ci [1.38, 2.0])

// A chance of surviving in a sentence (four figures).
formatBound(0.9359, { lower: 0.87109 }, { side: "lower", form: "sentence", fmt: (n) => formatNumber(n, { sig: 4 }) })
// "0.9359 (at least 0.8711, 90% one-sided)"

// A chance of failing as percentages.
formatBound(0.021, { upper: 0.034 }, { side: "upper", form: "sentence", fmt: (n) => formatChanceSig(n) })
// "2.1% (at most 3.4%, 90% one-sided)"
```

Never write any other wording: no "X (90% two-sided A–B)", "(≥ X at 90%, one-sided)", "at 90%", "≥" in a sentence or "to" in a row.

## Don't

- Call `toLocaleString()` on a number, bare (a German browser shows "1.234" for 1,234) or with a locale of its own ("en-AU", "en-GB", "en-US"). Use `formatNumber` or `formatCount`.
- Make an `Intl.NumberFormat` outside `format.js`.
- Call `toPrecision` for display. `formatNumber(v, { sig })` rounds to significant figures with separators.
- Write a local `sig`, `fmt` or `fmtLife` helper: add a case to `format.js` instead.
- Round for display with `toFixed`: `formatDecimals(v, { min, max })` for decimals, `formatPercentDecimals` for a percentage at set decimals, `formatChanceSig` for a chance near 0 or 100%. `toFixed` is for machine text only (an SVG path's coordinates).
- Add " credible" to a bound's text by hand, or wrap a bound in brackets yourself: `credible: true`, `form: "bracket"`.
- Type "90%" next to "one-sided" or "two-sided". Use `formatBound`, or `LEVEL_TEXT` / `levelPct` where the text isn't a bound.

## Guard

`frontend/src/formatGuard.test.js` counts, in each file under `frontend/src` (tests and `format.js` aside, comment lines skipped): `toLocaleString(` calls, `Intl.NumberFormat`, `toPrecision(`, `toFixed(`, and a typed "90%" beside "one-sided" / "two-sided". What's left in the baseline is machine text: SVG path coordinates, and a number typed into a field for the user. `formatGuard.baseline.json` holds the counts when the guard came in; a file may never go over its count, and a file not listed must have none. When you move a file onto `format.js`, lower its count in the same PR (or run `UPDATE_FORMAT_BASELINE=1 node --test src/formatGuard.test.js`, which refuses to raise any count). Moving a screen can change how a number rounds: that's an intentional change, listed in What's new.
