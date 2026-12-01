# ExponentialLifeField

The one way to type in an exponential life (a constant failure rate). Use it in every form that takes one, so an MTBF is never typed into a rate box by mistake (#1010: 2,500 typed as a rate saved a mean life of 0.0004 h).

- **Explorer:** Add a life model…, Enter parameters… and Edit parameters… (`ModelTable`).
- **Models › New model › Enter parameters** (`ParamsPanel`).
- **Tools that take typed parameters** without a Mean choice (`ModelPicker`: the quick forecasts, Compare two models, optimal replacement). Pickers with a Mean choice (RBD blocks, fault-tree events, failure finding) take the MTBF there, first, and keep their rate check.

## Look

"Give it as" (two radios, **MTBF** first and chosen by default, then **Failure rate**), then the one figure in a shared `Field` labelled with its unit ("MTBF (mean flight hours between failures)"). The other figure sits under it as the field's help ("Failure rate 0.0004 per flight hour"). A figure that means an MTBF under about an hour (in the unit's hours; under one of a unit of use) shows a `field-warning` line under it with a link button that takes the same number the other way. Radios wrap at phone width.

## Props

- `value`: the figure as typed (a string).
- `as`: `"mtbf"` (default) or `"rate"`.
- `onChange({ value, as })`: on every change. The rate to save is `exponentialRate(as, value)` (`explorerModels.js`), NaN until a number above 0 is typed.
- `unit`: the model's unit, or `""`.

## Words

Never change the number for the user. Say what the figure means in both terms ("2,500 failures every flight hour is an MTBF of 0.0004 flight hours: it fails more than once an hour"), then offer the other reading.
