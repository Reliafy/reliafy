import Plot from "./Plot.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import { unitInText } from "./unitText.js";
import { COLORWAY, fitLine, lineDash, pointMarker, referenceShape, seriesSymbol } from "../plotTheme.js";
import { designAxis, designRows, targetName, targetRow } from "../reportDesigns.js";
import { blocksThatDiffer } from "../rbdBlocks.js";

// Block diagrams side by side: each figure a row, each design a column, the blocks they don't share, then
// their reliability curves on one chart. `designs`: reportDesigns.js designOf(); `extra`: more rows of the
// same shape; `target`: a fraction the reliability is set against, a row and a line; `href(design)`: what a
// name links to.
export default function DesignsSideBySide({ designs, extra = [], target = null, href = null, download = "Block diagrams side by side" }) {
  const rows = [...designRows(designs), targetRow(designs, target), ...extra].filter(Boolean);
  const blocks = blocksThatDiffer(designs.map((d) => d.graph));
  const axis = designAxis(designs);
  const times = axis ? [...new Set(designs.map((d) => d.t).filter((t) => t > 0 && t <= axis.to))] : [];
  return (
    <>
      <ScrollCue className="table-scroll designs-box">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th aria-label="Figure" />
              {designs.map((d) => <th key={d.index} scope="col">{href ? <a className="link quiet" href={href(d)}>{d.name}</a> : d.name}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <th scope="row">{r.label}</th>
                {r.cells.map((c, i) => (
                  <td key={designs[i].index}>
                    {c.value}
                    {c.hint && <span className="cell-range text-muted xs">{c.hint}</span>}
                  </td>
                ))}
              </tr>
            ))}
            {blocks.length > 0 && (
              <tr className="lib-group"><th colSpan={designs.length + 1} scope="colgroup">Blocks that differ</th></tr>
            )}
            {blocks.map((b) => (
              <tr key={b.name}>
                <th scope="row">{b.name}</th>
                {b.cells.map((c, i) => <td key={designs[i].index}>{c || "—"}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
      {axis && (
        <Plot
          data={designs.flatMap((d, i) => {
            const color = COLORWAY[i % COLORWAY.length];
            const point = pointMarker(color);
            return [
              fitLine({ x: d.time, y: d.sf, name: d.name, legendgroup: `d${i}`, hovertemplate: "%{y:.2%}", line: { color, width: 2, dash: lineDash(i) } }),
              ...(d.t > 0 && d.r != null ? [{ ...point, marker: { ...point.marker, symbol: seriesSymbol(i) }, x: [d.t], y: [d.r],
                name: d.name, legendgroup: `d${i}`, showlegend: false, hoverinfo: "skip" }] : []),
            ];
          })}
          layout={{
            height: 320,
            showlegend: true,
            hovermode: "x unified",
            xaxis: { hoverformat: ",.4~r", title: { text: `t${axis.unit ? ` (${unitInText(axis.unit)})` : ""}` }, range: [0, axis.to] },
            yaxis: { title: { text: "Reliability, R(t)" }, range: [0, 1.02] },
            shapes: [...times.map((x) => referenceShape({ x, line: { dash: "dot" } })), ...(target ? [referenceShape({ y: target })] : [])],
            annotations: target ? [{ xref: "paper", x: 1, xanchor: "right", y: target, yanchor: "bottom", showarrow: false,
              text: targetName(target) }] : [],
          }}
          download={download}
        />
      )}
    </>
  );
}
