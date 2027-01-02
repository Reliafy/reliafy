// The chance of running out against how many are held: one bar a stock level with its chance written on it, the
// stock to hold and the stock in hand named under theirs, and the levels the service level rules out in grey.
// Read off the answer's own risk curve (sparesPlan.js riskBars), so it always agrees with the tiles above it.
// ``over``: the time the stock covers, in words, when it isn't the answer's own lead time.
import Plot from "./Plot.jsx";
import { ACCENT, REFERENCE } from "../plotTheme.js";
import { formatNumber } from "../format.js";
import { levelText, overText, riskBars, riskText } from "../sparesPlan.js";

export default function SparesRiskChart({ answer, over = overText(answer.repairable, answer.review) }) {
  const { hold, stock = null, service_level: level } = answer;
  const bars = riskBars(answer.risk_curve, { hold, stock });
  if (bars.length < 2) return null;
  const few = bars.length <= 14;
  const under = (b) => [formatNumber(b.stock), b.stock === hold ? (answer.repairable ? "pool" : "hold") : null,
    b.stock === stock ? "in stock" : null].filter(Boolean).join("<br>");
  const named = bars.filter((b, i) => few || b.stock === hold || b.stock === stock || i % Math.ceil(bars.length / 10) === 0);
  return (
    <>
      <Plot label={`Chance of running out over ${over}, by how many are held`}
            data={[{ type: "bar", x: bars.map((b) => b.stock), y: bars.map((b) => b.risk),
              marker: { color: bars.map((b) => (b.stock >= hold ? ACCENT : REFERENCE)) },
              ...(few ? { text: bars.map((b) => riskText(b.risk)), textposition: "outside", cliponaxis: false } : {}),
              customdata: bars.map((b) => `With ${formatNumber(b.stock)}: ${riskText(b.risk)}`), hovertemplate: "%{customdata}<extra></extra>" }]}
            layout={{ height: 240, bargap: 0.35, showlegend: false, uniformtext: { mode: "hide", minsize: 10 },
              xaxis: { title: { text: "How many are held" }, tickmode: "array", tickvals: named.map((b) => b.stock), ticktext: named.map(under) },
              yaxis: { title: { text: "Chance of running out" }, tickformat: ".0%", rangemode: "tozero", nticks: 5 } }} />
      {level != null && hold > 0 && <p className="text-muted sm mt-1 mb-0">Grey: more often than the {riskText(1 - level)} a {levelText(level)} service level allows.</p>}
    </>
  );
}
