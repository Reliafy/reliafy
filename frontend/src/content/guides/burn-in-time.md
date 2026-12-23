---
title: "Choose a burn-in time for early failures"
task: "A few units fail early. How many hours of burn-in would cut the warranty returns?"
category: "Life data modelling"
prerequisites: "The share of weak units and their life (a Weibull with a shape below 1), or a dataset with both kinds of failure in it."
related_href: "/models/new?mode=params"
related_label: "Enter parameters"
order: 6
---

Some units come off the line with a weak joint or a bad part. They fail early
(infant mortality) and the rest go on to wear out much later. **Burn-in** runs
every unit for a while before it ships, so the weak ones fail in the factory
instead of at the customer. The question is how long.

A model's **Calculator** answers it with two fields. **Age now** is the burn-in,
the hours a unit has survived when it ships. **Further time** is the warranty.

The example: 3% of drives have a weak solder joint, whose life is a Weibull with
scale 150 hours and shape 0.7. The warranty is 4,000 hours of use. Returns from
the weak ones should be under 10 per 1,000 shipped.

## Enter the weak units

1. Go to **Modelling → Models → Non-repairable**, press **New model** and choose
   **Enter parameters**.
2. Name it, keep **Weibull**, set the unit to hours, and type the scale (150) and
   the shape (0.7).
3. Open **More: a share that can fail, an offset** and set **Share that can ever fail (p)** to 0.03. The other
   97% never fail from this fault. The model's headline then says **3% can ever
   fail**.
4. Press **Create model**.

If you have the data instead of the figures, fit the **Mixture model** to it: it
finds the two groups and the share in each, and the steps below then give the
returns of both groups together.

## Read the returns for a burn-in

1. Open the model's **Calculator** and set **Function** to **Probability of
   failure F(t)**.
2. Leave **Age now** blank and type 4000 as the age: 3.00%, or 30 returns per
   1,000 with no burn-in.
3. Type a burn-in in **Age now**. The other field becomes **Further time**; keep
   it at 4000. The answer is the chance of a return for a unit that has survived
   the burn-in.

| Burn-in | Returns from weak units, per 1,000 shipped | Weak units failing in burn-in, per 1,000 built |
|---|---|---|
| None | 30.0 | 0 |
| 48 hours | 19.3 | 10.9 |
| 96 hours | 14.7 | 15.6 |
| 168 hours | 10.4 | 19.8 |
| 180 hours | 9.8 | 20.4 |
| 336 hours | 5.3 | 24.8 |

A week (168 hours) just misses 10 per 1,000, and 180 hours meets it. The last
column is the same model's **Probability of failure** at the burn-in itself, with
**Age now** blank.

## Count the good units too

Burn-in doesn't touch the returns from units that are sound. Make a second model
for them and read the same thing. If their life is a Weibull with scale 60,000
hours and shape 1.1, about 5% fail within the warranty with or without a
burn-in, so the returns in all go from 78 per 1,000 to 60.

A shape above 1 is wear-out, and burn-in then uses up life for nothing. Each
hour in the factory makes the unit's further time slightly less reliable. Burn-in
helps only while the shape is below 1, or while there is a weak share to remove.

## What next

- [Forecast the warranty returns](/guides/forecast-fleet-failures-and-spares) of
  what you've sold, month by month.
- [Compare two suppliers or two designs](/guides/compare-groups) in one dataset.
- [Fit your own returns](/guides/fit-your-first-model) to get the share and the
  lives from data.
