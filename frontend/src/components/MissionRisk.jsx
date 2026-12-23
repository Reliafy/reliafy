import Plot from "./Plot.jsx";
import { ACCENT, INK } from "../plotTheme.js";
import { itemDots, partBars } from "../missionRisk.js";

// A mission's risk as a picture, beside its figures: which built item is least likely to complete
// (a design's mission, MissionPane's Built items) and which part that chance comes from (an item's,
// its Answers). One hue: the bars are one quantity, named and written at their ends.

// A row for each thing: its name down the side, its figure beside its mark. `rows` can share a name (two pumps
// of one design), so a row's place is its own, not its name's.
function Rows({ rows, trace, range, percent, right, top = 8, label, download }) {
  const at = rows.map((_, i) => i);
  return (
    <Plot
      label={label}
      download={download}
      data={[{
        y: at, x: rows.map((r) => r.value), text: rows.map((r) => r.text), cliponaxis: false, textfont: { color: INK, size: 12 },
        customdata: rows.map((r) => r.tip), hovertemplate: "%{customdata}<extra></extra>", ...trace,
      }]}
      layout={{
        height: 36 + top + 30 * rows.length, showlegend: false, margin: { l: 8, r: right, t: top, b: 24 },
        xaxis: { tickformat: percent, range, nticks: 6 },
        yaxis: { tickvals: at, ticktext: rows.map((r) => r.name), range: [rows.length - 0.5, -0.5], showgrid: trace.type === "scatter", tickfont: { color: INK, size: 12 } },
      }}
    />
  );
}

export function ItemRisk({ items, name = "Mission" }) {
  const { rows, of, from } = itemDots(items);
  if (!rows.length) return null;
  return (
    <figure className="m-0">
      <div className="ds-section-h">Chance of completing</div>
      <Rows rows={rows} trace={{ type: "scatter", mode: "markers+text", textposition: "middle right", marker: { color: ACCENT, size: 12 } }}
            range={[from, 1]} percent=".3~%" right={56} label="Each built item's chance of completing the mission" download={`${name} — each item`} />
      {of > rows.length && <figcaption className="text-muted sm">The {rows.length} least likely to complete, of {of}.</figcaption>}
    </figure>
  );
}

export function PartRisk({ result, name = "Mission" }) {
  const { rows } = partBars(result);
  if (!rows.length) return null;
  return (
    <figure className="m-0">
      <div className="ds-section-h mt-3">Share of the chance of not completing, by part</div>
      <Rows rows={rows} trace={{ type: "bar", orientation: "h", width: 0.55, textposition: "outside", marker: { color: ACCENT } }}
            range={[0, Math.max(...rows.map((r) => r.value)) * 1.14 || 1]} percent=".0%" right={28} top={28 /* the longest bar is the first: under the download buttons, not behind them */}
            label="Each part's share of the chance of not completing the mission" download={`${name} — by part`} />
      <figcaption className="text-muted sm">A part&apos;s share is how much of that chance would go if the part never failed. Parts that back each other up can add up to more than 100%.</figcaption>
    </figure>
  );
}
