# ForecastLinks

**Forecast: Cost · Spares · Hours**: a position's visible way to the left menu's forecast tool, filled in from that position and everything below it (its models, ages, operating plan and costs). In code: `components/ForecastLinks.jsx`; the addresses come from `forecastLinks` in `explorerTasks.js`, the same ones as the Maintenance tab's row menu **Open in ›** (see `ContextMenu`).

## Where it goes

- The Explorer's **Summary** tab, for a position on an asset: a `Section` titled "Forecast", after Operations.
- The **Operations** tab: in the heading (`SlimHeader`'s `actions`, before the "…") on a wide screen; on a phone, where the heading isn't drawn, at the top of the position's Operations pane.
- Not on a product's design (nothing is operated there), a location or an item.

The rule it keeps (Derryn, 23 Nov 2026): quick tools live in the left menu; the Explorer links out. These are links, nothing is computed or saved in the Explorer.

## Look

- A small `text-secondary` lead, "Forecast" (`fs-13`/`lh-13` at 500), then one `secondary sm` button per view, `space-2` apart. The lead is a plain label: no chevron, nothing that reads as a link (people clicked "Forecast ›" and nothing happened). Where a heading already says Forecast (the Summary's `Section`), `lead={false}` leaves it out.
- It wraps on a phone (40px touch targets come from the phone rule); in a heading it stays on one line.
- Each button's name for a screen reader says what and where: "Cost forecast for P-201".

## Props

- `row` — the tree row (`{type: "pos", key, ref: {name}}`).
- `root` — the asset opened (`?root=`), passed on so the tool stays inside it.
- `design` — true on a product's design: draws nothing.
- `className` — extra classes (`fc-links-pane` in the Operations pane).
- `lead` — false: no "Forecast" label (under a heading that already says it).
