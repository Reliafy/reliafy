---
family: recurrent
title: "Recurrent-event models"
description: "Repairable systems — how often a fleet fails over time, whether it's changing over time, and how to read the reliability-growth parameter."
---

These describe **repairable systems**, which is a genuinely different problem
from the life distributions. A distribution asks *how long until this item
fails?* — one failure, then the item is gone or replaced. A recurrent-event
model asks *how often does this system fail, and is that rate changing?* — the
system is repaired and keeps running, accumulating failures over its life.

Using a Weibull where you need one of these is the most common serious mistake
in reliability analysis. The tell is in the data: if your records are
*times between failures on the same unit*, or a list of dates when a system was
repaired, you are here, not in life-data.

The central quantity is the **mean cumulative function**, `M(t)` — the expected
number of failures by time `t`. Its slope is the **rate of occurrence of
failures**, `λ(t)`. Whether that slope rises, falls or holds flat is usually the
whole answer:

* **falling** — failures are coming slower as time goes on.
* **flat** — a steady failure rate.
* **rising** — failures are coming faster as time goes on.

Reliafy fits any of the models below to the same event history, so the
comparison between them is direct.

**How Reliafy reads the trend.** A fit to data reports the growth parameter with
its 90% confidence interval, and shows it beside the no-trend value (β = 1)
without a verdict: the analyst decides what it means. Two trend tests run
alongside, each testing every system over its own observation window: the
**Laplace** test and the **MIL-HDBK-189C** test (the chi-squared test of the
power-law shape). A **Cramér-von Mises** test, with a bootstrap p-value, checks
the fitted model against the event times; a small p-value means the model's
shape doesn't match the data.

The ROCOF and the instantaneous MTBF are reported at the end of observation
with 90% bounds, along with the **demonstrated MTBF** — its one-sided 90% lower
bound, "MTBF ≥ X at 90%". For a Crow-AMSAA fit to a time-terminated test (every
system from 0 to the same end) or one system run to its last failure these are
Crow's exact bounds, as tabulated in MIL-HDBK-189C; otherwise they are Wald
(delta-method) bounds.

**In Python:** these are [SurPyval](https://github.com/derrynknife/SurPyval)'s
recurrent-event models. Its
[recurrent event modelling docs](https://surpyval.readthedocs.io/en/latest/Recurrent%20Event%20Modelling%20with%20SurPyval.html)
fit them in code.

## crow_amsaa

**The standard reliability-growth model** — a non-homogeneous Poisson process
with a power-law intensity, also known as the Crow-AMSAA or power-law process.

```
M(t) = λ · t^β
λ(t) = λ · β · t^(β−1)
```

`β` is the whole story, and it reads much like a Weibull shape — but means
something different, because it describes a *rate of events* rather than a
time to one failure:

* `β < 1` — failures are getting **less** frequent.
* `β = 1` — constant rate; this reduces exactly to the HPP.
* `β > 1` — failures are getting **more** frequent.

**Use it as** the default for repairable-system event data, for tracking a
development programme, and for projecting how many failures a fleet will see
next year. **Watch out:** it assumes *minimal repair* — the system is returned
to the condition it was in just before the failure, not to new. It also assumes
one smooth trend, so a system that improved and then began wearing out will fit
a misleading average of the two; look at the mean cumulative function (Failures over time) before trusting `β`.

## duane

**The original graphical reliability-growth method**, and the ancestor of
Crow-AMSAA. Plots cumulative MTBF against cumulative time on log-log axes, where
growth appears as a straight line.

```
Cumulative MTBF = t / M(t),   linear on log-log
```

**Use it for** the familiar Duane plot, and when reporting to an audience that
expects it — it remains the convention in defence and aerospace development
programmes. **How Reliafy fits it:** by maximum likelihood, not by the classic
straight-line (least-squares) fit to the cumulative points. Those points are
not independent, so the line fit is less efficient and its apparent tightness
overstates the confidence. Fitted by maximum likelihood, Duane is the same
power law and the same likelihood as Crow-AMSAA, written with other
parameters (Duane's α is Crow-AMSAA's β), so its curve, rates and bounds
match Crow-AMSAA's. The Duane plot on Diagnostics still shows the cumulative
points and their slope. Use it to communicate in Duane's terms.

## hpp

**A constant failure rate over time** — the homogeneous Poisson process, the
recurrent-event counterpart of the exponential distribution.

```
M(t) = λ · t
λ(t) = λ         (constant)
```

**Use it as** the null model. Fit it alongside Crow-AMSAA: if `β`'s interval
covers 1, the extra parameter isn't earning its place and you should report a
steady rate rather than a trend. It's also the right model for a mature system
in steady state, and the assumption behind most spares and availability
calculations.

**Watch out:** assuming an HPP when the rate is genuinely rising is how
a rising rate gets missed until it's expensive. Always look at the trend before
settling on a constant rate.

## cox_lewis

**A log-linear trend in the failure rate** — the Cox-Lewis non-homogeneous
Poisson process, where the rate changes by a fixed *proportion* per unit time
rather than following a power of time.

```
λ(t) = exp(α + β·t)
M(t) = exp(α) · (exp(β·t) − 1) / β
```

Here `β` is a slope, not a shape: `β > 0` means failures come faster over time, `β < 0` slower,
and `β = 0` is the HPP. Its 90% interval is shown beside 0.

**Use it as** the alternative to Crow-AMSAA when the trend doesn't look like a
power law — a rate that was already well above zero at the start and grows
steadily, as wear-out in an old system often does. Compare the two by AIC and
the goodness-of-fit test. **Watch out:** with `β < 0` the expected total number
of failures levels off at `exp(α) / −β`, so long-range predictions from a
fit with falling rate can be optimistic; and growth projection and the demonstrated-MTBF
exact bounds are Crow-AMSAA methods only.

## goel_okumoto

**The standard software reliability growth model** — a non-homogeneous
Poisson process for faults found in testing, where the faults are finite and
each one is found at the same constant rate.

```
M(t) = a · (1 − e^(−b·t))
λ(t) = a · b · e^(−b·t)
```

In words: `a` is the number of faults you would find if you tested for ever
(the curve levels off at it), and `b` is how quickly each one is found. The
failure rate falls by the same proportion in every hour of testing. So the
faults still to find after testing to `T` are `a − M(T)`, and the testing that
finds 95% of all faults is `ln(20) / b`.

**Use it for** software or firmware testing, or any test-fix programme where
a fixed stock of faults is being worked down: it answers *how many are left*,
which Crow-AMSAA can't (a power law keeps predicting new failures for ever).
Reliafy shows the faults left with a 90% two-sided interval, the testing to
find 95% of them, and the failure rate now. **Watch out:** the bounds on the
faults left are Wald bounds, and with few faults found, or little of the
levelling off seen yet, the upper one is too low. A Cox-Lewis fit with a
falling rate is the same curve written another way, so the two tie on AIC.

## yamada_delayed_s

**An S-shaped growth curve** — Yamada's delayed S-shaped model, for testing
where faults are first *detected* and then take time to be *isolated* and
counted, so finds start slowly, peak, then tail off.

```
M(t) = a · (1 − (1 + b·t) · e^(−b·t))
λ(t) = a · b² · t · e^(−b·t)
```

`a` is again the total number of faults expected; `b` sets how fast they are
found. The failure rate rises at first, peaks at `t = 1 / b`, then falls.

**Use it when** the cumulative count of faults found is S-shaped: slow at the
start of a test campaign (people learning the system, tests still being
written), then faster, then levelling off. **Watch out:** if finds were fastest
at the very start, Goel-Okumoto fits better; compare the two by AIC.

## inflection_s

**A flexible S-shaped curve** — Ohba's inflection S-shaped model, which
ranges between Goel-Okumoto and a strongly S-shaped curve with one extra
parameter.

```
M(t) = a · (1 − e^(−b·t)) / (1 + ψ · e^(−b·t))
```

`a` is the total number of faults expected and `b` a rate. `ψ` is the
inflection parameter: some faults can be found straight away, and the rest
only once others are fixed. With `ψ = 0` it is Goel-Okumoto; with `ψ > 1`
finds peak at `t = ln(ψ) / b` before falling.

**Use it when** neither Goel-Okumoto nor the delayed S-shaped model follows
the data. **Watch out:** three parameters need more data than two: with few
faults found, `ψ` is poorly determined (look at its interval) and the faults
left can have a very wide range. If it doesn't beat Goel-Okumoto by AIC, use
the simpler model.

## musa_okumoto

**A logarithmic growth model** — the Musa-Okumoto logarithmic Poisson model,
where each fault found lowers the failure rate by a fixed *proportion*, so
early fixes help most and failures never quite stop.

```
M(t) = ln(1 + λ₀ · θ · t) / θ
λ(t) = λ₀ / (1 + λ₀ · θ · t)
```

`λ₀` is the failure rate at the start of testing and `θ` how much each fix
lowers it.

**Use it for** large systems where new faults keep being found, only ever
more slowly, and when you want the failure rate now rather than a count of
faults left. **Watch out:** it expects failures without limit, so it has no
total and no "faults left": Reliafy shows its failure rate now, and the
Calculator gives the failures to expect over more testing.

## jelinski_moranda

**A fault-count model** — Jelinski and Moranda's: the software starts testing
with `N` faults, a whole number, and each causes failures at the same rate `φ`
until it is found and fixed, so the rate steps down by `φ` at each fix.

```
time to failure i ~ exponential with rate φ · (N − i + 1)
faults left = N − n,   failure rate now = φ · (N − n)
```

**Use it for** one test campaign, when you want the faults left as a whole
number. **Watch out:** its likelihood says little about how large `N` may be:
Reliafy's ranges are likelihood-ratio ones, and an upper end with no limit
means the data don't rule out any number of faults. Data that show no growth
can't be fitted.

## littlewood_verrall

**A rate-uncertainty model** — Littlewood and Verrall's: each time between
failures is exponential with a rate that is itself uncertain (gamma with shape
`α` and rate `ψ(i) = β₀ + β₁ · i`), falling on average as failures are fixed,
but a fix may leave the software better or worse.

```
time between failures i ~ Pareto:  S(t) = (ψ(i) / (ψ(i) + t))^α
```

**Use it for** one test campaign where fixes don't always help. **Watch
out:** it has no fixed number of faults, so no faults left; and when the gaps
are no more scattered than a steadily changing rate gives, `α` has no
estimate and the fit is refused: use Musa-Okumoto, Goel-Okumoto or
Jelinski-Moranda then.
