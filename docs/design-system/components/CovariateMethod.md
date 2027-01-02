# CovariateMethod

The one line that says how a changing covariate is applied, and what is held at the edge of the model's data. Use it beside any answer worked out on a covariate that changes (a schedule on an RBD block, or a mission's phases), so the words read the same everywhere.

- **The RBD Calculator:** under the answer at the time asked about.
- **The Explorer's mission cards:** under the chance of completing (Missions tab).

Proportional hazards (the current value only) and cumulative wear (accelerated failure time or accelerated life: wear carried into the next level) give different answers on the same schedule, so the answer always says which one it used.

## Look

Plain text in the caller's answer style (`rbd-answer-words` in the Calculator; `mission-method`, 13/20 `text`, on a mission card). The block's name in 600 weight, then the sentence. No box and no colour: it explains the method; it isn't a warning. A held value is said on the same line, after the method.

## Props

- `schedules`: the result's `covariate_schedules` (`rbd_tvc.info_of`: `{label, method, held}` per block). Renders nothing when empty; a block with neither a method nor a held value is left out, and each block shows once.
- `as`: the element each line is: `span` (default), `p` or `li`.
- `className`: the line's class.

The words come from the server (`rbd_tvc.method_words`); the pure parts are in `covariateMethod.js` (`methodText`, `methodLines`, and `heldSaidBeside`, which keeps a held warning from repeating in the notes or warnings).

## Words

Name the method, say what it means in words, and, for proportional hazards, what to fit instead for wear that builds up: "The changing load_pct is applied as proportional hazards: at each moment the failure rate is the one for the load_pct then, and wear done at one level isn't carried into the next. For wear that builds up with use (cumulative exposure), fit an accelerated failure time model such as Weibull AFT." A held value: "load_pct 50% is held at 60%, the lowest in the model's data, for 8 of every 24 hours". Never a verdict.
