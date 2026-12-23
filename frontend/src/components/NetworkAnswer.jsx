import Plot from "./Plot.jsx";
import { connectedWords, networkRows, reliabilityPercent, tiedTop } from "../rbdMission.js";
import ResultSummary, { ResultDetails } from "./ui/ResultSummary.jsx";
import { fitLine, pointMarker } from "../plotTheme.js";
import { formatChanceSig, formatCount, formatNumber, formatWithUnit } from "../format.js";
import { unitInText } from "./unitText.js";
import ScrollCue from "./ui/ScrollCue.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import "./RbdMission.css";

// A network's result: the chance its points stay connected at a time, the mean time until they part,
// the curve, and under Details each block's importance, every pair of points and what parts them. The
// Calculator tab (RbdNetworkPanel.jsx), a shared page and a report section (PublicRbd.jsx) all show it.

const PAIRS_SHOWN = 10;
const pct = reliabilityPercent;
const pointsOf = (v) => (v == null ? "—" : formatNumber(v * 100));

// A tile for the block that leads on one measure, or the blocks that tie on it.
function leadTile(one, many, tied, hint) {
  if (!tied.length) return null;
  const names = tied.map((r) => r.label).join(", ");
  return tied.length > 2
    ? { label: many, value: `${formatCount(tied.length)} blocks tie`, hint: hint ? `${names}: ${hint}` : names }
    : { label: tied.length > 1 ? many : one, value: names, hint };
}

export default function NetworkAnswer({ result, unit, name, dim, labels }) {
  // The terminals as the From and To lists name them (an unnamed junction: "Junction 1, joining …").
  const term = (end) => labels?.get(end.id) || end.label;
  const u = unit ? ` ${unitInText(unit)}` : "";
  const time = (v) => formatWithUnit(v, unitInText(unit || ""));
  const simulated = result.method === "simulated";
  const rows = networkRows(result.importance); // the most to gain first, as a block diagram's table
  const gain = tiedTop(result.importance, "improvement");
  const lead = tiedTop(result.importance, "birnbaum");
  const pairs = result.pairs || [];
  const cuts = result.cut_sets;
  const place = (id) => labels?.get(id) || result.terminals?.find((p) => p.id === id)?.label || id;
  const how = [
    simulated
      ? `Simulated from ${result.simulation?.n_samples ? formatCount(result.simulation.n_samples) : "many"} networks.`
      : "Worked out exactly.",
    "Nothing is repaired: a failed block stays failed. With repairs the chance would be higher.",
    result.t_given === false ? "No time was given, so it's read where it's about 90%." : null,
  ].filter(Boolean).join(" ");
  const stats = [
    { label: `Reliability at ${time(result.t)}`, value: pct(result.reliability),
      hint: connectedWords((result.terminals || [result.source, result.target]).map(term)) },
    { label: "Mean time until they part", value: result.mttf == null ? "—" : time(result.mttf) },
    // Two questions, two tiles: what never failing would add, and what a failure would take away.
    leadTile("Most to gain", "Most to gain", gain, gain.length
      && `the reliability rises ${pointsOf(gain[0].improvement)} points if ${gain.length > 1 ? "one of them" : "it"} never fails`),
    leadTile("Most important block", "Most important blocks", lead, lead.length
      && `the reliability is ${pointsOf(lead[0].birnbaum)} points lower with ${lead.length > 1 ? "one of them" : "it"} failed than working (Birnbaum)`),
  ];
  const c = result.curve || {};
  return (
    <div className={"rbd-mission-body" + (dim ? " is-stale" : "")}>
      <ResultSummary stats={stats}>{how}</ResultSummary>
      {c.t?.length > 1 && (
        <Plot
          data={[
            fitLine({
              x: c.t, y: c.sf, name: "Connected",
              hovertemplate: `t = %{x:,.4~g}${u}<br>P(connected) = %{y:.4~%}<extra></extra>`,
            }),
            { ...pointMarker(), x: [result.t], y: [result.reliability], hoverinfo: "skip" },
          ]}
          layout={{
            height: 280,
            showlegend: false,
            xaxis: { title: { text: unit ? `Time (${unit})` : "Time" } },
            yaxis: { title: { text: "Chance they're connected" }, range: [0, 1.02], tickformat: ".0%" },
          }}
          download={`${name || "Network"} — connection reliability`}
        />
      )}
      <ResultDetails summary="Importance and details">
        {(result.importance || []).length > 0 && (
          <ScrollCue className="rbd-avail-imp-scroll">
            <table className="table table-numbers">
              <thead>
                <tr>
                  <th>Block</th>
                  <th>Points gained <ColumnTip about="Points gained">Improvement potential: how many percentage points the connection's reliability would rise by if this block never failed</ColumnTip></th>
                  <th>Birnbaum <ColumnTip about="Birnbaum">Birnbaum importance: the connection&rsquo;s reliability with this block working less its reliability with the block failed</ColumnTip></th>
                  <th>Criticality <ColumnTip about="Criticality">Of the times the points are parted, the share where mending this block alone would join them again</ColumnTip></th>
                  <th>Its own reliability</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{r.label}</td>
                    <td>{pointsOf(r.improvement)}</td>
                    <td>{formatNumber(r.birnbaum)}</td>
                    <td>{r.criticality == null ? "—" : formatChanceSig(r.criticality)}</td>
                    <td>{pct(r.reliability)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollCue>
        )}
        {pairs.length > 0 && (
          <div className="rbd-set">
            <div className="rbd-section-head">
              Each two points
              {pairs.length > PAIRS_SHOWN && ` — lowest ${PAIRS_SHOWN} of ${formatCount(pairs.length)}`}
              <ColumnTip about="Each two points">The chance these two are connected, whatever happens to the other points, the lowest first</ColumnTip>
            </div>
            <ScrollCue className="rbd-avail-imp-scroll rbd-net-pairs">
              <table className="table table-numbers">
                <thead><tr><th>Points</th><th>Connected at {time(result.t)}</th></tr></thead>
                <tbody>
                  {pairs.slice(0, PAIRS_SHOWN).map((r) => (
                    <tr key={`${r.a} ${r.b}`}><td>{place(r.a)} to {place(r.b)}</td><td>{pct(r.reliability)}</td></tr>
                  ))}
                </tbody>
              </table>
            </ScrollCue>
          </div>
        )}
        {cuts?.n > 0 && (
          <div className="rbd-set">
            <div className="rbd-section-head">
              What parts them
              {cuts.n > cuts.sets.length && ` — smallest ${formatCount(cuts.sets.length)} of ${formatCount(cuts.n)}`}
              {cuts.up_to ? ` — up to ${formatCount(cuts.up_to)} blocks together` : ""}
              <ColumnTip about="What parts them">Minimal cut sets: the blocks on a line all failing is enough to part the points, and none of them can be left out</ColumnTip>
            </div>
            <ul>
              {!cuts.sets.some((s) => s.length === 1) && <li>One block alone (N-1): none</li>}
              {cuts.sets.map((s, i) => <li key={i}>{s.join(" · ")}</li>)}
            </ul>
          </div>
        )}
        <p className="text-muted">
          Each block is a line or a point that can fail, and each
          connection is a link that works both ways and never fails ({result.n_blocks} block{result.n_blocks === 1 ? "" : "s"},{" "}
          {result.n_links} link{result.n_links === 1 ? "" : "s"}). Importance is at {time(result.t)}.
          {" "}{[result.method_reason, ...(result.notes || [])].filter(Boolean).join(" ")}
        </p>
      </ResultDetails>
    </div>
  );
}
