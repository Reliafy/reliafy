# ExponentialLifeField

The one way to type in an exponential life (a constant failure rate). Use it in every form that takes one, so an MTBF is never typed into a rate box by mistake (#1010: 2,500 typed as a rate saved a mean life of 0.0004 h).

- **Explorer:** Add a life model…, Enter parameters… and Edit parameters… (`ModelTable`).
- **Models › New model › Enter parameters** (`ParamsPanel`).
- **Tools that take typed parameters** without a Mean choice (`ModelPicker`: the quick forecasts, Compare two models, optimal replacement). Pickers with a Mean choice (RBD blocks, fault-tree events, failure finding) take the MTBF there, first, and keep their rate check.

## Look

One figure in a shared `Field`, the **MTBF** by default, labelled with its unit ("MTBF (mean flight hours between failures)"). The other figure sits under it as the field's help ("Failure rate 0.0004 per flight hour"). Under the field, a quiet link button switches to the other figure ("Give a failure rate instead" / "Give the MTBF instead"), clearing the box. No radio group: a supplier's MTBF is the common case and one box is all a first-timer sees (#1013: the radios and the field read as three near-identical MTBF choices). A figure that means an MTBF under about an hour (in the unit's hours; under one of a unit of use) shows a `field-warning` line under it with a link button that takes the same number the other way.

## Props

- `value`: the figure as typed (a string).
- `as`: `"mtbf"` (default) or `"rate"`.
- `onChange({ value, as })`: on every change. The rate to save is `exponentialRate(as, value)` (`explorerModels.js`), NaN until a number above 0 is typed.
- `unit`: the model's unit, or `""`.
- `counts`: opt-in (`ParamsPanel`), `{ failures, time, stopped }`. A second quiet link, **Give failures in a total time instead**, sets `as` to `"counts"` and swaps the box for **Failures**, **Total running time** (a `QuantityInput` in the model's unit, taking "9.1 million") and a tick for a test stopped at its last failure; `onChange` then carries `counts` too. The rate and MTBF they give sit under the time as its help (`countsReading`, `constantRate.js`). With no failures the field says there's no rate to estimate and links to Test planning.

## Words

The box takes a figure with its own words too ("412 FIT", "35 per million hours", "12 years"); an empty failure-rate box says so under it, since a supplier's rate is rarely given per hour. Never change the number for the user. Say what the figure means in both terms ("2,500 failures every flight hour is an MTBF of 0.0004 flight hours: it fails more than once an hour"), then offer the other reading.
