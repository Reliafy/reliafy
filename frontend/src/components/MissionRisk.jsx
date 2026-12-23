import Plot from "./Plot.jsx";
import { ACCENT, INK } from "../plotTheme.js";
import { itemBars, partBars } from "../missionRisk.js";

// A mission's risk as a picture, beside its figures: which built item is least likely to complete
// (a design's mission, MissionPane's Built items) and which part that chance comes from (an item's,
// its Answers). One hue: the bars are one quantity, named and written at their ends.

// A row a bar: the name down the side, its figure at the end of the bar.
function Bars({ rows, label, xTitle, download, percent = ".0%" }) {
  // Two rows can share a name (two pumps of one design), so a row's place is its own, not its name's.
  const at = rows.map((_, i) => i);
  const top = Math.max(...rows.map((r) => r.value));
  return (
    <Plot
      label={label}
      download={download}
      data={[{
        type: "bar", orientation: "h", y: at, x: rows.map((r) => r.value), width: 0.55,
        marker: { color: ACCENT }, text: rows.map((r) => r.text), textposition: "outside", cliponaxis: false,
        textfont: { color: INK, size: 12 }, customdata: rows.map((r) => r.tip), hovertemplate: "%{customdata}<extra></extra>",
      }]}
      layout={{
        height: 62 + 30 * rows.length, showlegend: false, margin: { l: 8, r: 16, t: 8, b: 40 },
        xaxis: { title: { text: xTitle }, tickformat: percent, range: [0, top * 1.14 || 1], nticks: 6 },
        yaxis: { tickvals: at, ticktext: rows.map((r) => r.name), range: [rows.length - 0.5, -0.5], showgrid: false, tickfont: { color: INK, size: 12 } },
      }}
    />
  );
}

export function ItemRisk({ items, name = "Mission" }) {
  const { rows, of } = itemBars(items);
  if (!rows.length) return null;
  return (
    <figure className="mission-risk m-0">
      <Bars rows={rows} xTitle="Chance of not completing" percent=".3~%" label="Each built item's chance of not completing the mission" download={`${name} — each item`} />
      {of > rows.length && <figcaption className="text-muted sm">The {rows.length} least likely to complete, of {of}.</figcaption>}
    </figure>
  );
}

export function PartRisk({ result, name = "Mission" }) {
  const { rows } = partBars(result);
  if (!rows.length) return null;
  return (
    <figure className="mission-risk mt-3 mb-0">
      <div className="ds-section-h">By part</div>
      <Bars rows={rows} xTitle="Share of the chance of not completing" label="Each part's share of the chance of not completing the mission" download={`${name} — by part`} />
      <figcaption className="text-muted sm">A part&apos;s share is how much of that chance would go if the part never failed. Parts that back each other up can add up to more than 100%.</figcaption>
    </figure>
  );
}
