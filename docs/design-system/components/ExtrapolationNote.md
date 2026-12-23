# ExtrapolationNote

The one warning that an answer lies outside the data behind it. Use it wherever a number is read off a fitted curve beyond what was observed, so the warning looks and reads the same everywhere.

- **A life model's Calculator:** a time typed or found before the first failure in the data, or past the oldest age seen (the fit's `data_range`).
- **A repairable model's Calculator:** a time past the end of the record ("30,000 hours is past the end of the record (24,000 hours)").
- **An accelerated life model:** a use stress outside the tested stresses, on Life-stress and the Calculator.
- **A regression model's Calculator:** a covariate typed outside the data's range for it ("hours_aged 1,635 is past the data's range (0 to 1,000)"), said with the time's note when both apply.

## Look

A warning `Callout` (see [`Callout.md`](Callout.md)): `warning-bg` with a `warning-border` edge and `warning-text`, `radius-md`, 13/20 text, the round "!" glyph so the tone isn't colour alone. It is `role="note"`, and screen readers hear "Extrapolation:" first.

## Props

- `words`: the sentence, from `extrapolation.js` (`timeExtrapolation`, `recordExtrapolation`, `stressExtrapolation`, `covariateExtrapolation`). Renders nothing when empty.
- `className`: optional extra class.

## Words

Say where the answer is against the data, in the data's units, then what the answer rests on: "833 hours is before the first failure in the data (1,500 hours). The answer comes from the fitted curve's shape alone…". Never a verdict. Show the answer anyway; the analyst decides.
