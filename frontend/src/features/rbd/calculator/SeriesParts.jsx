// The parts a diagram has in series, each with its reliability at the time asked, multiplying to the
// system's: the working behind the answer.
import ColumnTip from "../../../components/ui/ColumnTip.jsx";
import { formatPercentDecimals } from "../../../format.js";
import { seriesPartRows } from "../../../seriesParts.js";

// Two decimals down the column, so the figures line up and multiply out as printed.
const pct = (v) => formatPercentDecimals(v, { decimals: 2 });

export default function SeriesParts({ result, t, reliability, when = "", anyTime = false }) {
  const rows = seriesPartRows(result, t, { anyTime });
  if (!rows || reliability == null) return null;
  // One unit's own chance beside its part's, so a low answer can be traced to it: two pumps at 55.72%, one at 33.45%.
  const alone = rows.some((r) => r.unit != null);
  return (
    <section aria-label="Parts in series">
      <div className="rbd-section-head">Parts in series{when ? ` at ${when}` : ""}</div>
      <table className="table table-numbers">
        <thead>
          <tr>
            <th>Part</th>
            <th>Must work <ColumnTip about="Must work">How many of the part&rsquo;s blocks must work for it to work. One path through: its blocks are wired in more than one way, and one whole path must work.</ColumnTip></th>
            {alone && <th>One unit alone <ColumnTip about="One unit alone">The reliability of one of the part&rsquo;s units by itself, over the same time.</ColumnTip></th>}
            <th>Reliability <ColumnTip about="Reliability">The part&rsquo;s own reliability, with everything outside it working. They multiply to the system&rsquo;s.</ColumnTip></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => <tr key={r.key}><td>{r.name}</td><td>{r.need}</td>{alone && <td>{r.unit != null ? pct(r.unit) : "—"}</td>}<td>{pct(r.r)}</td></tr>)}
        </tbody>
        <tfoot>
          <tr><th scope="row">The system (all multiplied)</th><td />{alone && <td />}<td>{pct(reliability)}</td></tr>
        </tfoot>
      </table>
    </section>
  );
}
