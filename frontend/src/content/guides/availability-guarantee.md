---
title: "Check an availability guarantee: how many months will miss it?"
task: "The average looks fine, but the contract counts each month. How often will a month fall short?"
category: "Reliability block diagrams"
prerequisites: "How often the equipment fails on average, how long a repair takes, and the guaranteed availability with the period it's counted over."
related_href: "/systems/rbds"
related_label: "Open your RBDs"
order: 36
---

An average can meet a guarantee that single months miss. An escalator that fails
every 200 hours on average and takes 10 hours to repair is available 95.24% of
the time in the long run: 200 ÷ (200 + 10). A service company that guarantees 93% *every
month* still misses it often, because some months hold more breakdowns than
others.

## 1. Draw the equipment

1. Go to **System models › RBDs** and press **New diagram**. Choose
   **Repairable**.
2. Add a block for the escalator. Under its life, give a mean time between failures
   of 200 hours; under its repair, a mean of 10 hours.
3. Open the **Calculator** tab and press **Calculate**. **In the long run** reads
   95.24%.

A machine with several parts works the same way: one block for each part that
can stop it.

## 2. Set the guarantee

1. In the answer, on the **Guaranteed availability** line, press **Check a target
   for each month or period**.
2. Type the **Target availability** (93) and the **Contract period**: 720 hours
   for a 30-day month. Leave the penalty empty unless you want it priced.
3. Press **Set target**. The availability stays as it was.

The guarantee is saved with the diagram. It's also under **⋯ › Costs…**, in the
diagram's toolbar, with the penalty, bonus and cap.

## 3. Run the simulation

Nothing exact gives the spread from month to month, so the line now offers
**Run simulation**. It plays out thousands of months and counts the ones below
the target. A full run is Pro; a quick estimate is free a few times a day.

The answer then reads **Chance a month falls below 93%**: about 22%, with its 90%
one-sided upper bound, or between 2 and 3 months a year. Under it, the months are
drawn either side of the target, with the median month and its 90% band.

Each month starts from the same state: every block new, or the blocks' states
today with **As of now** ticked. The number a year takes every month as like that
one.

## 4. A guarantee on output or energy

With no capacities on the blocks, the target counts the hours the system is up.
A paper mill with one stock pump of three down is up, but short of stock, so a
contract on output needs the output counted instead.

1. Give each block its **Capacity**, as in
   [Measure production, not just uptime](/guides/production-availability).
2. Set the target on the **Guaranteed output or availability** line and run the
   simulation as above.

The answer then has two chances, each saying what it counts:

- **Chance a year falls below 98%, by output**: what the year delivers, as a
  share of the demand (of the full output with no demand set). An hour at half
  output counts as half.
- **Chance a year falls below 98%, by hours**: the hours with any output at all.
  An hour at half output counts in full.

The years are drawn by output; **Hours with any output against 98%**, under them, opens the
same picture by hours. **Compare with…** counts the chance on the same simulated years as the answer, so
this diagram's figure is the same in both.

They can be far apart. Three pumps, each failing every 2,900 hours and repaired in
29, feeding a cleaner that fails every 26,000 hours and is repaired in 65, miss 98%
in about 12% of years by output, against all three pumps' output, and about 3% by hours. A
penalty is priced on the hours.

## 5. Price it, or change it

- With a **Penalty per point short**, the answer adds the expected penalty a
  month and its 95th percentile.
- To see what would bring the misses down, change the repair time or the time
  between failures on the block, and calculate again.
- The **Targets** tab answers another question: what each block needs for a
  *long-run* availability.

## Next

- [Repairable systems and availability](/guides/repairable-availability)
- [Measure production, not just uptime](/guides/production-availability)
- [Costs, intervals and what to improve](/guides/rbd-costs-and-intervals)
