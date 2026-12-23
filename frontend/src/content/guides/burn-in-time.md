---
title: "Choose a burn-in time for early failures"
task: "A few units fail early. How many hours of burn-in would cut the warranty returns?"
category: "Life data modelling"
prerequisites: "The share of weak units and their life (a Weibull with a shape below 1), or a dataset with both kinds of failure in it."
related_href: "/models/new?mode=params"
related_label: "Enter parameters"
order: 6
---

Some units are built with a weak part. They fail early
(infant mortality) and the rest go on to wear out much later. **Burn-in** runs
every unit for a while before it ships, so the weak ones fail in the factory
instead of at the customer. The question is how long.

A model's **Calculator** answers it with two fields. **Age now** is the burn-in,
the hours a unit has survived when it ships. **Further time** is the warranty.

The example: 8% of espresso machines are built with a badly seated seal, whose
life is a Weibull with scale 40 hours and shape 0.55. The guarantee covers 900
hours of brewing. No more than 3% of the machines sold should come back for the seal.

## Enter the weak units

1. Go to **Modelling → Models → Non-repairable**, press **New model** and choose
   **Enter parameters**.
2. Name it, keep **Weibull**, set the unit to hours, and type the scale (40) and
   the shape (0.55).
3. Open **More: a share that can fail, an offset** and set **Share that can ever fail (p)** to 0.08. The other
   92% never fail from this fault. The model's headline then says **8% can ever
   fail**.
4. Press **Create model**.

If you have the data instead of the figures, fit the **Mixture model** to it: it
finds the two groups and the share in each, and the steps below then give the
returns of both groups together.

## Read the returns for a burn-in

1. Open the model's **Calculator** and set **Function** to **Probability of
   failure F(t)**.
2. Leave **Age now** blank and type 900 as the age: 7.97% come back
   with no burn-in.
3. Type a burn-in in **Age now**, say 40. The other field becomes **Further
   time**; keep it at 900. The answer is the chance of a return for a unit that
   has survived the burn-in.
4. Set **Chart over** to **Age now**. The chart then shows that chance for every
   burn-in from none to three times the one you typed: find your target on the
   side and read the hours below it, then type them in to check.

| Burn-in | Returns from weak units, of those shipped | Weak units failing in burn-in, of those built |
|---|---|---|
| None | 7.97% | 0% |
| 5 hours | 5.92% | 2.18% |
| 10 hours | 5.14% | 2.98% |
| 20 hours | 4.18% | 3.96% |
| 30 hours | 3.54% | 4.59% |
| 40 hours | 3.07% | 5.06% |
| 50 hours | 2.7% | 5.42% |

A 40-hour run just misses 3%, and 50 hours meets it. The last column is the same
model's **Probability of failure** at the burn-in itself, with **Age now** blank.

## Count the good units too

Burn-in doesn't cut the returns from units that are sound. Make a second model
for them, with no share this time, and read the same two answers. Say their life
is a Weibull with scale 12,000 hours and shape 1.4: 2.63% fail within the
guarantee with no burn-in, and 2.78% after 50 hours of it.

Then add the two, counting the sound ones by their share of the units shipped:

| Burn-in | Weak units | Sound units | In all, of those shipped |
|---|---|---|---|
| None | 7.97% | 92% of 2.63% | 10.4% |
| 50 hours | 2.7% | 97.3% of 2.78% | 5.41% |

The weak model's answer already counts its 8%, so it goes in as it is. After the
burn-in the sound share is higher, since 54 of every 1,000 built have failed and
don't ship: 920 of the 946 left.

A shape above 1 is wear-out, and burn-in then uses up life for nothing. Each
hour in the factory makes the unit's further time slightly less reliable. Burn-in
helps only while the shape is below 1, or while there is a weak share to remove.

## What next

- [Forecast the warranty returns](/guides/forecast-fleet-failures-and-spares) of
  what you've sold, month by month.
- [Compare two suppliers or two designs](/guides/compare-groups) in one dataset.
- [Fit your own returns](/guides/fit-your-first-model) to get the share and the
  lives from data.
