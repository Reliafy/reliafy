// Each system of a repairable fit by itself: its failures, how long it was watched, its own failure rate with the
// exact interval of a constant rate, and its trend test, in one scale down the column. Called by the name of the
// file's own column ("Each part by itself"), where that's a word. SystemRatesPlot draws the same rates and ranges.
import Panel from "./Panel.jsx";
import Plot from "./Plot.jsx";
import ScrollCue from "./ui/ScrollCue.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import { formatCount, formatNumber } from "../format.js";
import { ciPct } from "../levels.js";
import { pText } from "../modelChecks.js";
import { ACCENT, DATA_INK, INK, legendBg } from "../plotTheme.js";
import { endNumber, ratePoints, systemRates } from "../recurrentResults.js";
import { systemNoun } from "../systemNames.js";
import usePhone from "../usePhone.js";

const capital = (s) => s[0].toUpperCase() + s.slice(1);
const short = (name) => (name.length <= 12 ? "rec-short" : undefined);

export default function SystemRates({ r }) {
  const s = systemRates(r);
  const phone = usePhone();
  if (!s) return null;
  const noun = systemNoun(r);
  const range = <ColumnTip about="range">Two-sided and exact (chi-square), for a constant rate.</ColumnTip>;
  const halves = <ColumnTip about="first and second half">{`The failures in each half of the ${noun}’s record.`}</ColumnTip>;
  const trend = <ColumnTip about="trend test">{`The Laplace test over the ${noun}’s own record, its p-value: how likely a split between the ends of the record at least this uneven is, if the rate is constant. Under two failures there’s no test.`}</ColumnTip>;
  const u = s.unit ? ` (${s.unit})` : "";
  const inHalves = (row) => (row.halves ? `${row.halves[0]} / ${row.halves[1]}` : "—");
  return (
    <Panel mode="inline" compact className="mf-flex-none" title={`Each ${noun} by itself`}
           sub={`failure rate ${s.per}`}>
      {phone ? (
        // No room for seven columns: the range under its rate, the time under the name, the halves under the count,
        // so the trend is on the screen too.
        <ScrollCue>
          <table className="table table-numbers table-compact">
            <thead><tr><th>{capital(noun)}</th><th>Rate, {ciPct(r)} range {range}</th><th>Failures, by half {halves}</th><th>Trend test, p {trend}</th></tr></thead>
            <tbody>
              {s.rows.map((row) => (
                <tr key={row.system}>
                  <td className={short(row.system)}>{row.system}<span className="cell-range text-muted sm">over {endNumber(row.time)}</span></td>
                  <td>{row.rate}<span className="cell-range text-muted sm">{row.range}</span></td>
                  <td>{formatCount(row.failures)}<span className="cell-range text-muted sm">{inHalves(row)}</span></td>
                  <td>{row.p == null ? "—" : pText(row.p).replace(/^p (= )?/, "")}</td>
                </tr>
              ))}
              {s.free > 0 && <tr><td>{formatCount(s.free)} more, each<span className="cell-range text-muted sm">over {endNumber(s.rows[0].time)}</span></td><td>0</td><td>0</td><td>—</td></tr>}
            </tbody>
          </table>
        </ScrollCue>
      ) : (
        <ScrollCue>
          <table className="table table-numbers table-compact">
            <thead>
              <tr>
                <th>{capital(noun)}</th><th>Rate</th><th>{ciPct(r)} range {range}</th>
                <th>Failures</th><th>Watched{u}</th><th>First / second half {halves}</th><th>Trend test {trend}</th>
              </tr>
            </thead>
            <tbody>
              {s.rows.map((row) => (
                <tr key={row.system}>
                  <td className={short(row.system)}>{row.system}</td><td>{row.rate}</td><td>{row.range}</td><td>{formatCount(row.failures)}</td><td>{endNumber(row.time)}</td>
                  <td>{inHalves(row)}</td>
                  <td>{row.p == null ? "—" : pText(row.p)}</td>
                </tr>
              ))}
              {s.free > 0 && <tr><td>{formatCount(s.free)} more, each</td><td>0</td><td>—</td><td>0</td><td>{endNumber(s.rows[0].time)}</td><td>—</td><td>—</td></tr>}
            </tbody>
          </table>
        </ScrollCue>
      )}
    </Panel>
  );
}

// Each system's own rate with its range, side by side, and a line at the average of them all.
export function SystemRatesPlot({ r, name }) {
  const p = ratePoints(r);
  const phone = usePhone();
  if (!p) return null;
  const all = `All together ${formatNumber(p.all, { sig: 3 })}`;
  const range = `${ciPct(r)} range`;
  const data = [
    { type: "scatter", mode: "markers", cliponaxis: false, name: `Failure rate, ${range}`, x: p.names, y: p.rate,
      marker: { color: ACCENT, size: 9 },
      error_y: { type: "data", symmetric: false, color: DATA_INK, thickness: 1.5, width: 5,
        array: p.hi.map((v, i) => v - p.rate[i]), arrayminus: p.lo.map((v, i) => p.rate[i] - v) },
      text: p.words, hovertemplate: "%{x}: %{y:.3~g} (%{text})<extra></extra>" },
    { type: "scatter", mode: "lines", name: all, x: p.names, y: p.names.map(() => p.all), hoverinfo: "skip",
      line: { color: INK, width: 1.25, dash: "dash" } },
  ];
  const layout = {
    margin: { t: 8, r: 12, b: 44 },
    legend: { orientation: "h", x: 0, xanchor: "left", y: 1.02, yanchor: "bottom", bgcolor: legendBg() },
    xaxis: { type: "category", automargin: true, ...(phone ? { tickangle: -45 } : {}), title: { text: capital(systemNoun(r)) } },
    yaxis: { title: { text: `Failure rate ${p.per}` }, rangemode: "tozero" },
  };
  return <Plot fill data={data} layout={layout} download={`${name || "Repairable model"} — rate of each ${systemNoun(r)}`} />;
}
